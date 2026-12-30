"""GPU が外れたら、手の空いたところで PC を自動で再起動する（config.yaml の gpu_watch。2026-12-27 本人）。

タスク「info-digest gpu watch」が5分ごとに動かす。
- GPU が答えない（nvidia-smi）→ 間を空けて確かめ直し、続けて答えなければ「外れた」とみなして Discord に知らせる
- 本人が PC を使っている・定時の仕事や Bot が動いている・もうすぐ次の仕事、のあいだは待つ（判断は pc_sleep.reasons と同じ）
- 空いたら `shutdown /r` で再起動。予告のあいだに `shutdown /a` で取り消せる
- 再起動しても戻らない・再起動できていないときは、くり返さずに知らせるだけ（GPU がまた見えるまで何もしない）
「電源を切る」は使わない: GPU が外れたあとの記録（2026-12-11〜27）では、再起動は7回とも進み、電源を切るは4回とも途中で固まった。
HWiNFO の電圧の記録が止まっていたら、それも1回だけ知らせる（gpu_watch.recording。2026-12-30 本人）。
記録は .local/logs/gpu_watch.log。いまの判断を見るだけ: .venv\\Scripts\\python.exe src\\gpu_watch.py --print（--lost で外れたつもり）
"""
import argparse
import ctypes
import datetime as dt
import re
import subprocess
import sys
import time
from pathlib import Path

import pc_sleep
from common import ROOT, load_config, load_state, post_channel, post_discord, save_state

LOG = ROOT / ".local" / "logs" / "gpu_watch.log"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ADVICE = "手で直すときは「シャットダウン」でなく**「再起動」**を選んでください（外れたあとのシャットダウンは途中で固まります）。"


def log(msg: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")


# ---- 調べる ----
def gpu_answers() -> bool:
    """GPU が使用率を答えるか。nvidia-smi 自体が無いときは例外（外れたとはみなさない）。"""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"], capture_output=True,
                           text=True, errors="replace", timeout=30, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False
    return r.returncode == 0 and r.stdout.strip().split("\n")[0].strip().isdigit()


def gpu_ok(checks: int, wait: float) -> bool:
    """1回でも答えれば見えている（ドライバーの更新中などの一瞬の途切れを、外れたと間違えない）。"""
    for i in range(max(1, checks)):
        if i:
            time.sleep(wait)
        if gpu_answers():
            return True
    return False


def boot_time(now: dt.datetime) -> dt.datetime:
    f = ctypes.windll.kernel32.GetTickCount64
    f.restype = ctypes.c_ulonglong
    return now - dt.timedelta(milliseconds=f())


def blockers(cfg: dict, now: dt.datetime) -> list[str]:
    """いま再起動しない理由。空なら再起動してよい。調べられないときは再起動しない。"""
    try:
        # GPU は外れているのが前提なので、GPU の項目だけは理由にしない
        return pc_sleep.reasons({**pc_sleep.collect(now), "gpu": 0}, cfg, now)
    except Exception as ex:   # noqa: BLE001
        return [f"調べられなかった: {type(ex).__name__}: {str(ex)[:200]}"]


# ---- 判断する ----
def decide(state: dict, ok: bool, why: list[str], now: dt.datetime, boot: dt.datetime, cfg: dict) -> tuple[str, str, dict]:
    """(すること, Discord に出す文, 新しい状態)。すること: none / notify / restart。

    状態: lost_at 外れたと気づいた時刻、restarted_at 再起動を頼んだ時刻、gave_up もう試さない、history 再起動した時刻の一覧
    """
    s = dict(state)
    if ok:
        if not s.get("lost_at"):
            return "none", "", s
        auto = "自動の再起動で" if s.get("restarted_at") else ""
        text = f"✅ {auto}GPU が戻りました（外れたと気づいたのは {s['lost_at'][5:16].replace('T', ' ')}）。"
        if cfg.get("recovered_note"):
            text += "\n" + cfg["recovered_note"]
        return "notify", text, {"history": s.get("history") or []}
    if s.get("gave_up"):
        return "none", "", s
    if s.get("restarted_at"):
        asked = dt.datetime.fromisoformat(s["restarted_at"])
        if boot > asked:
            s["gave_up"] = True
            return "notify", ("⚠️ 自動で再起動しましたが、GPU が戻りません。自動ではもう試しません。"
                              "電源を切り、電源ユニットのスイッチも切って少し待ってから入れ直してください。"), s
        if now - asked > dt.timedelta(minutes=15):
            s["gave_up"] = True
            return "notify", "⚠️ 自動の再起動が取り消されたか、進んでいません。自動ではもう試しません。" + ADVICE, s
        return "none", "", s
    day_ago = (now - dt.timedelta(hours=24)).isoformat(timespec="seconds")
    s["history"] = [t for t in s.get("history") or [] if t > day_ago]
    first = not s.get("lost_at")
    if first:
        s["lost_at"] = now.isoformat(timespec="seconds")
    limit = int(cfg.get("max_per_day", 3))
    if len(s["history"]) >= limit:
        s["gave_up"] = True
        return "notify", f"⚠️ GPU がまた外れました。24時間で{limit}回再起動したので、自動ではもう再起動しません。" + ADVICE, s
    if why:
        text = f"⚠️ GPU が外れました。いまは再起動せずに待ちます（{'／'.join(why)[:600]}）。空いたら自動で再起動します。" + ADVICE
        return ("notify", text, s) if first else ("none", "", s)
    s["restarted_at"] = now.isoformat(timespec="seconds")
    s["history"].append(s["restarted_at"])
    sec = int(cfg.get("warn_seconds", 120))
    return "restart", f"🔄 GPU が外れているので、{sec}秒後に PC を再起動します。止めるなら PC で `shutdown /a`。", s


# ---- 電圧の記録（HWiNFO の CSV） ----
ROW_TIME = re.compile(rb"(?:^|\n)(\d{1,2})\.(\d{1,2})\.(\d{4}),(\d{1,2}):(\d{1,2}):(\d{1,2})")


def last_record(folder: Path) -> dt.datetime | None:
    """フォルダの CSV に書かれた、いちばん新しい行の時刻。ファイルの更新日時は書き込み中に進まないことがあるので使わない。"""
    times = []
    for p in folder.glob("*.csv"):
        with open(p, "rb") as f:
            f.seek(max(0, f.seek(0, 2) - 65536))
            rows = ROW_TIME.findall(f.read())
        if rows:
            d, m, y, hh, mm, ss = map(int, rows[-1])
            times.append(dt.datetime(y, m, d, hh, mm, ss))
    return max(times, default=None)


def decide_recording(state: dict, last: dt.datetime | None, now: dt.datetime, boot: dt.datetime, cfg: dict) -> tuple[str, dict]:
    """(Discord に出す文, 新しい状態)。止まるたびに1回だけ知らせる。状態: since 止まっていると気づいた時刻、told 知らせた"""
    limit = dt.timedelta(minutes=float(cfg.get("stale_minutes", 10)))
    if last and now - last < limit:
        return "", {}
    if now - boot < limit or state.get("told"):   # 起動した直後は、本人が始めるのを待つ
        return "", state
    if not state.get("since"):   # スリープから戻った直後かもしれないので、次の回にも止まっていたら知らせる
        return "", {"since": now.isoformat(timespec="seconds")}
    when = f"最後の記録は {last:%m-%d %H:%M}" if last else "記録がまだありません"
    text = f"📉 電圧の記録（HWiNFO）が止まっています（{when}）。"
    return text + ("\n" + cfg["how_to"] if cfg.get("how_to") else ""), {**state, "told": True}


def check_recording(cfg: dict, now: dt.datetime, show: bool = False) -> None:
    rec = cfg.get("recording") or {}
    if not rec.get("enabled"):
        return
    last = last_record(ROOT / rec["dir"])
    if show:
        print(f"電圧の記録の最後: {last or 'なし'}")
        return
    state = load_state("gpu_watch_recording")
    text, new = decide_recording(state, last, now, boot_time(now), rec)
    if new != state:
        save_state("gpu_watch_recording", new)
    if text:
        log(text)
        notify(cfg, text)
        if rec.get("also_channel_env"):
            try:
                post_channel(rec["also_channel_env"], text)
            except (Exception, SystemExit) as ex:   # noqa: BLE001
                log(f"もう1つのチャンネルに知らせられなかった: {type(ex).__name__}")


# ---- 動かす ----
def notify(cfg: dict, text: str) -> None:
    try:
        post_discord(cfg.get("webhook_env") or "DISCORD_WEBHOOK_AI", text)
    except (Exception, SystemExit) as ex:   # noqa: BLE001  知らせられなくても再起動は続ける（URL を記録に残さない）
        log(f"Discord に知らせられなかった: {type(ex).__name__}")


def restart(cfg: dict) -> None:
    """再起動を頼む。/t が1以上だと、開いているアプリは予告のあとに閉じられる。"""
    sec = max(30, int(cfg.get("warn_seconds", 120)))
    r = subprocess.run(["shutdown", "/r", "/t", str(sec), "/c", "info-digest: GPU lost. Cancel: shutdown /a"],
                       capture_output=True, timeout=30, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
    log(f"shutdown /r -> {r.returncode}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--print", action="store_true", dest="show", help="いまの判断を表示するだけ（知らせない・再起動しない・記録しない）")
    ap.add_argument("--lost", action="store_true", help="--print と一緒に: GPU が外れたつもりで判断する")
    a = ap.parse_args()
    if a.lost and not a.show:
        ap.error("--lost は --print と一緒に使ってください")
    cfg = load_config().get("gpu_watch") or {}
    if not cfg.get("enabled") and not a.show:
        return
    ok = not a.lost and gpu_ok(1 if a.show else int(cfg.get("checks", 3)), float(cfg.get("check_wait_seconds", 40)))
    now = dt.datetime.now()
    state = load_state("gpu_watch")
    why = [] if ok else blockers(cfg, now)
    act, text, new = decide(state, ok, why, now, boot_time(now), cfg)
    if a.show:
        print(f"GPU: {'見えている' if ok else '外れている'}\nいま再起動しない理由: {'／'.join(why) or 'なし'}\nすること: {act}\n{text}")
        check_recording(cfg, now, show=True)
        return
    if new != state:
        save_state("gpu_watch", new)   # 再起動の前に残す（くり返し再起動しないため）
    if not ok:
        log(f"外れている: {act} {'／'.join(why)}")
    if text:
        log(text)
        notify(cfg, text)
    if act == "restart":
        restart(cfg)
    else:
        check_recording(cfg, now)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as ex:   # noqa: BLE001  画面が無いので記録に残す
        log(f"失敗: {type(ex).__name__}: {str(ex)[:300]}")
        raise
