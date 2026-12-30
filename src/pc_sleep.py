"""PC を自動で眠らせてよいかの判断（いまは記録だけ。眠らせる処理はまだ入れていない）。2026-12-27 本人。

タスク「info-digest pc sleep」が10分ごとに動かす。眠らせてよい条件（config の pc_sleep）:
  ・キーボードとマウスに idle_minutes 分触っていない
  ・定時の仕事が動いておらず、次の仕事まで next_job_minutes 分以上ある
  ・Bot が作業中でなく、音声のやり直し待ちも無い
  ・keep_awake（本人が PC を使う時間）ではない
  ・動画の再生などで Windows が「眠らせない」状態でない、GPU が計算中でない、Claude Code が動いていない
調べられなかった項目があるときは、眠らせない側に倒す。
記録は .local/logs/pc_sleep.jsonl。まとめて見る: .venv\\Scripts\\python.exe src\\pc_sleep.py --summary
（あとで本番にするとき: スリープから自動で起きた Windows は、人の操作が無いと120秒でまた眠る設定（UNATTENDSLEEP）なので、延ばすこと）
"""
import argparse
import ctypes
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

from common import ROOT, STATE_DIR, load_config, load_state

LOG = ROOT / ".local" / "logs" / "pc_sleep.jsonl"
SELF_TASK = "info-digest pc sleep"
# 自分と、つけっぱなしのもの（Bot・携帯からの Claude Code の待ち受け）・見張りは「動いている仕事」に数えない
SKIP_TASKS = {SELF_TASK, "info-digest qa bot", "info-digest claude remote", "info-digest gpu watch"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

PS = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
$tasks = @(Get-ScheduledTask -TaskName 'info-digest*' | Where-Object { $_.State -ne 'Disabled' } | ForEach-Object {
    $n = ($_ | Get-ScheduledTaskInfo).NextRunTime
    @{ name = $_.TaskName; running = ($_.State -eq 'Running'); next = $(if ($n) { $n.ToString('yyyy-MM-ddTHH:mm:ss') } else { $null }) } })
$procs = @(Get-CimInstance Win32_Process | ForEach-Object { @{ pid = $_.ProcessId; ppid = $_.ParentProcessId; name = $_.Name; cmd = [string]$_.CommandLine } })
@{ tasks = $tasks; procs = $procs } | ConvertTo-Json -Depth 4 -Compress
"""


# ---- 調べる ----
def idle_minutes() -> float:
    """最後にキーボード・マウスに触ってからの分数。"""
    class Info(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    info = Info(ctypes.sizeof(Info), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        raise OSError("GetLastInputInfo")
    return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 60000


def kept_awake() -> bool:
    """動画の再生などで、アプリが Windows に「眠らせないで」と頼んでいるか。"""
    flags = ctypes.c_ulong(0)
    if ctypes.windll.powrprof.CallNtPowerInformation(16, None, 0, ctypes.byref(flags), ctypes.sizeof(flags)) != 0:
        raise OSError("CallNtPowerInformation")
    return bool(flags.value & 0x3)   # ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED


def windows_info() -> dict:
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", PS], capture_output=True,
                         encoding="utf-8", timeout=90, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    if out.returncode != 0:
        raise RuntimeError("PowerShell: " + out.stderr.strip()[-200:])
    return json.loads(out.stdout)


def gpu_percent() -> int | None:
    """GPU の使用率。GPU が見えない（外れている）ときは None。"""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        return int(out.stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def bot_children(procs: list[dict]) -> list[str]:
    """Bot が動かしている子のプログラム（claude・notebooklm・ffmpeg など）の名前。Bot 自身と conhost は除く。"""
    is_bot = {p["pid"] for p in procs if "qa_bot.py" in p["cmd"] and p["name"].lower().startswith("python")}
    family, grew = set(is_bot), True
    while grew:
        more = {p["pid"] for p in procs if p["ppid"] in family} - family
        family |= more
        grew = bool(more)
    return sorted({p["name"] for p in procs if p["pid"] in family - is_bot and p["name"].lower() != "conhost.exe"})


def age_minutes(paths, now: dt.datetime) -> float:
    """いちばん新しいファイルが書かれてからの分数（無ければ無限大）。"""
    times = []
    for p in paths:
        try:
            times.append(p.stat().st_mtime)
        except OSError:
            pass
    return (now.timestamp() - max(times)) / 60 if times else float("inf")


def collect(now: dt.datetime) -> dict:
    win = windows_info()
    return {
        "idle": idle_minutes(), "kept_awake": kept_awake(), "gpu": gpu_percent(), "tasks": win["tasks"],
        "bot_children": bot_children(win["procs"]),
        "bot_log": age_minutes((ROOT / ".local" / "logs").glob("qa_bot-*.log"), now),
        "claude": age_minutes((Path.home() / ".claude" / "projects").glob("*/*.jsonl"), now),
        "locks": [p.name for pat, hours in (("llm_busy*.lock", 4), ("strata_use*.lock", 2))
                  for p in STATE_DIR.glob(pat) if age_minutes([p], now) < hours * 60],
        "audio_wait": len(load_state("audio_stock").get("items") or []) + len(load_state("qa_bot").get("pending") or []),
    }


# ---- 判断する ----
def in_window(now: dt.datetime, start: str, end: str) -> bool:
    """now が start〜end か。end は "25:00"（翌日1時）のようにも書ける。"""
    def minutes(s):
        h, m = str(s).split(":")
        return int(h) * 60 + int(m)
    a, b, n = minutes(start), minutes(end), now.hour * 60 + now.minute
    return a <= n < b or a <= n + 1440 < b


def reasons(info: dict, cfg: dict, now: dt.datetime) -> list[str]:
    """眠らせない理由。空なら眠らせてよい。"""
    why = []
    idle = cfg.get("idle_minutes", 30)
    if info["idle"] < idle:
        why.append(f"{info['idle']:.0f}分前に操作")
    for w in cfg.get("keep_awake") or []:
        if in_window(now, w["from"], w["to"]):
            why.append(f"PC を使う時間（{w['from']}〜{w['to']}）")
    for t in info["tasks"]:
        if t["name"] in SKIP_TASKS:
            continue
        if t["running"]:
            why.append(f"実行中: {t['name']}")
        elif t["next"]:
            left = (dt.datetime.fromisoformat(t["next"]) - now).total_seconds() / 60
            if left < cfg.get("next_job_minutes", 60):
                why.append(f"もうすぐ: {t['name']} {t['next'][11:16]}")
    if info["locks"]:
        why.append("使用中の目印: " + ", ".join(info["locks"]))
    if info["bot_children"]:
        why.append("Bot が作業中: " + ", ".join(info["bot_children"]))
    if info["bot_log"] < cfg.get("bot_quiet_minutes", 20):
        why.append(f"Bot が{info['bot_log']:.0f}分前に動いた")
    if info["audio_wait"]:
        why.append(f"音声の待ち {info['audio_wait']}本")
    if info["claude"] < idle:
        why.append(f"Claude Code が{info['claude']:.0f}分前に動いた")
    if info["kept_awake"]:
        why.append("アプリが眠らせないように頼んでいる（動画など）")
    if info["gpu"] is None:
        why.append("GPU が見えない（スリープでは直らない。起動し直しが要る）")
    elif info["gpu"] >= cfg.get("gpu_percent", 10):
        why.append(f"GPU 使用中 {info['gpu']}%")
    return why


# ---- 記録する・まとめる ----
def summary(rows: list[dict]) -> list[str]:
    """「眠らせるところ」と「起きたまま」が切り替わった時刻だけを並べる。30分以上空いた所は「記録なし」。"""
    out, prev, prev_t = [], None, None
    for r in rows:
        t = dt.datetime.fromisoformat(r["at"])
        if prev_t and t - prev_t > dt.timedelta(minutes=30):
            out.append(f"{prev_t:%m/%d %H:%M} 〜 {t:%m/%d %H:%M} 記録なし")
            prev = None
        if r["sleep"] != prev:
            out.append(f"{t:%m/%d %H:%M} " + ("眠らせるところ" if r["sleep"] else "起きたまま: " + "／".join(r["why"])))
        prev, prev_t = r["sleep"], t
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", action="store_true", help="記録をまとめて見る")
    ap.add_argument("--print", action="store_true", dest="show", help="いまの判断を表示するだけ（記録しない）")
    a = ap.parse_args()
    if a.summary:
        rows = [json.loads(x) for x in LOG.read_text(encoding="utf-8").splitlines()] if LOG.exists() else []
        print("\n".join(summary(rows)) or "まだ記録がありません")
        return
    cfg = load_config().get("pc_sleep") or {}
    if not cfg.get("enabled"):
        return
    now = dt.datetime.now()
    try:
        why = reasons(collect(now), cfg, now)
    except Exception as ex:   # noqa: BLE001  調べられないときは眠らせない
        why = [f"調べられなかった: {type(ex).__name__}: {str(ex)[:200]}"]
    row = {"at": now.isoformat(timespec="seconds"), "sleep": not why, "why": why}
    if a.show:
        print(json.dumps(row, ensure_ascii=False, indent=1))
        return
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    sys.exit(main())
