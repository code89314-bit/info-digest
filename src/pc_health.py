"""朝のニュースに「PC の見守り」の欄を添える（config.yaml の news.pc_health。2026-12-15 本人）。

GPU が外れる不具合（PCIe のエラー）を受けて、BIOS を 1846 に更新した（2026-12-15）。
BIOS の新しい版や、CPU（Intel 第13世代 Core i7-13700K）の不具合のニュースに気づかないのがリスクなので、毎朝確かめる。

- この PC の状態: BIOS の版・CPU のマイクロコード（レジストリ）、WHEA のエラーの件数（イベントログ）、
  GPU（nvidia-smi: 見えているか・ダミープラグ・電力の上限）
- ASUS の新しい BIOS: ASUS のサポートの API。いまの版より新しいものがあれば、日付・説明・ダウンロードのリンク
- Intel の CPU の不具合のニュース: Google ニュースの検索 RSS。一度出した見出しは出さない
版や数字は取ってきた値だけを使う（LLM は使わない）。
"""
import html
import re
import subprocess
import time
import urllib.parse

import requests

from ai_digest import fetch_rss
from common import load_state, save_state

ASUS_API = "https://www.asus.com/support/api/product.asmx/GetPDBIOS?website=global&model={model}&cpu="
UA = {"User-Agent": "Mozilla/5.0 info-digest"}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)   # 定時の実行で黒い窓を出さない（Windows だけ）
OK, WARN = 0x43A047, 0xFB8C00
# BIOS の説明にこの言葉があれば「大事な更新」として目立たせる
IMPORTANT = re.compile(r"microcode|マイクロコード|security|セキュリティ|CVE|stability|安定", re.I)


def run(cmd: list[str], timeout: int = 60) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, creationflags=NO_WINDOW)


def read_bios_microcode() -> dict:
    """{"bios": "1846", "bios_date": "...", "microcode": 0x12F}（Windows のレジストリ。管理者でなくても読める）"""
    import winreg   # Windows だけにある
    out = {}
    hklm = winreg.HKEY_LOCAL_MACHINE
    with winreg.OpenKey(hklm, r"HARDWARE\DESCRIPTION\System\BIOS") as k:
        for name, key in (("BIOSVersion", "bios"), ("BIOSReleaseDate", "bios_date")):
            try:
                out[key] = str(winreg.QueryValueEx(k, name)[0]).strip()
            except OSError:
                pass
    with winreg.OpenKey(hklm, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
        raw = bytes(winreg.QueryValueEx(k, "Update Revision")[0])
        out["microcode"] = int.from_bytes(raw[4:8], "little")   # 8バイトの後ろ4バイトがマイクロコードの番号
    return out


def whea_count(hours: float) -> int:
    """直近 hours 時間の WHEA（ハードウェアのエラー）の件数。GPU・SSD のつながり口のエラーもここに出る。

    PowerShell に数だけを出させる（wevtutil の XML は、日本語の Windows では文字コードが読みにくい）。
    """
    ps = ("@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-WHEA-Logger';"
          f"StartTime=(Get-Date).AddHours(-{float(hours)})}} -ErrorAction SilentlyContinue).Count")
    r = run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps])
    m = re.search(r"\d+", r.stdout or "")
    if r.returncode != 0 or not m:
        raise RuntimeError((r.stderr or r.stdout or "").strip()[:200])
    return int(m.group(0))


def gpu_status() -> dict | None:
    """{"name", "attached"(ダミープラグ), "power"(W), "gen"}。GPU が見えなければ None。"""
    try:
        r = run(["nvidia-smi", "--query-gpu=name,display_attached,power.limit,pcie.link.gen.max",
                 "--format=csv,noheader,nounits"])
    except (OSError, subprocess.TimeoutExpired):
        return None
    line = (r.stdout or "").strip().splitlines()[0] if r.returncode == 0 and (r.stdout or "").strip() else ""
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 4:
        return None
    try:
        power = float(parts[2])
    except ValueError:
        power = None
    return {"name": parts[0], "attached": parts[1], "power": power, "gen": parts[3]}


def clean_desc(text) -> str:
    t = html.unescape(str(text or ""))
    t = re.sub(r"<br\s*/?>", " / ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"\s+", " ", t).strip(" /")


def parse_bios(data: dict) -> list[dict]:
    """ASUS の API の答えから BIOS の版の一覧（新しい順）。[{"version", "date", "desc", "url"}]"""
    out = []
    for g in ((data or {}).get("Result") or {}).get("Obj") or []:
        if str(g.get("Name") or "").strip().upper() != "BIOS":
            continue
        for f in g.get("Files") or []:
            v = str(f.get("Version") or "").strip()
            if not v.isdigit():
                continue
            url = f.get("DownloadUrl")
            url = (url.get("Global") or "") if isinstance(url, dict) else str(url or "")
            out.append({"version": v, "date": str(f.get("ReleaseDate") or "").strip(),
                        "desc": clean_desc(f.get("Description")), "url": url.split("?")[0]})
    return sorted(out, key=lambda f: int(f["version"]), reverse=True)


def latest_bios(model: str) -> list[dict]:
    r = requests.get(ASUS_API.format(model=urllib.parse.quote(model)), headers=UA, timeout=30)
    r.raise_for_status()
    return parse_bios(r.json())


def cpu_news(hc: dict, seen: set) -> list[dict]:
    """Intel の CPU の不具合のニュースのうち、まだ出していない見出し。"""
    since = time.time() - float(hc.get("news_lookback_hours", 48)) * 3600
    must = [w.lower() for w in (hc.get("news_must") or [])]
    out, keys = [], set()
    for src in hc.get("news_sources") or []:
        try:
            got = fetch_rss(src, since)
        except Exception as ex:   # noqa: BLE001  1つ取れなくても続ける
            print(f"⚠ {src.get('name')} 取得失敗: {ex}")
            continue
        for it in got:
            key = re.sub(r"\s+", "", it["title"])
            if key in seen or key in keys:
                continue
            if must and not any(w in it["title"].lower() for w in must):
                continue
            keys.add(key)
            out.append({**it, "key": key})
    return out[: int(hc.get("max_news", 3))]


def num(v: str) -> int | None:
    m = re.search(r"\d{3,5}", v or "")
    return int(m.group(0)) if m else None


def build_embed(cfg: dict) -> dict | None:
    """news.pc_health の欄（embed 1つ）。only_when_alert で、知らせることが無い日は None。"""
    hc = cfg.get("pc_health") or {}
    state = load_state("pc_health")
    alerts, lines = [], []

    # ---- BIOS とマイクロコード ----
    try:
        local = read_bios_microcode()
    except Exception as ex:   # noqa: BLE001
        print("BIOS の版を読めませんでした:", ex)
        local = {}
    bios = local.get("bios") or ""
    try:
        files = latest_bios(hc.get("model") or "PRIME Z790-P")
    except Exception as ex:   # noqa: BLE001  ASUS が答えなくても欄は出す
        print("ASUS の BIOS の一覧を取れませんでした:", ex)
        files = None
    cur = num(bios)
    newer = [f for f in (files or []) if cur is not None and int(f["version"]) > cur]
    if not bios:
        alerts.append("BIOS の版を読めませんでした")
    elif newer:
        top = newer[0]
        mark = "（**大事な更新**: CPU・セキュリティ・安定性）" if any(IMPORTANT.search(f["desc"]) for f in newer) else ""
        alerts.append(f"BIOS の新しい版 **{top['version']}**（{top['date']}）が出ています{mark}")
        desc = top["desc"][:200] + ("…" if len(top["desc"]) > 200 else "")
        link = f" [ダウンロード]({top['url']})" if top["url"] else ""
        lines.append(f"**BIOS** {bios} → {top['version']}：{desc}{link}")
        if len(newer) > 1:
            lines.append(f"-# ほかに {', '.join(f['version'] for f in newer[1:4])} も。注意書き（先に○○版へ、など）を確かめてから")
    else:
        lines.append(f"**BIOS** {bios}" + ("（最新）" if files else "（ASUS に確かめられませんでした）"))

    mc = local.get("microcode")
    need = int(str(hc.get("microcode_min", "0x12B")), 16)
    if mc is None:
        if local:
            alerts.append("CPU のマイクロコードを読めませんでした")
    elif mc < need:
        alerts.append(f"CPU のマイクロコードが 0x{mc:X} です。Intel の対策（0x{need:X} 以降）が入っていません")
    else:
        lines.append(f"**マイクロコード** 0x{mc:X}（対策済み）")

    # ---- GPU と WHEA ----
    gpu = gpu_status()
    if gpu is None:
        alerts.append("GPU が見えません（外れた可能性があります。再起動で戻るか確かめてください）")
    else:
        bits = [gpu["name"].replace("NVIDIA GeForce ", "")]
        if gpu["attached"].lower() == "yes":
            bits.append("ダミープラグ あり")
        elif hc.get("expect_dummy_plug", True):
            alerts.append("GPU のダミープラグが認識されていません（挿し直してください）")
        want = hc.get("power_limit_w")
        if gpu["power"] is not None:
            bits.append(f"電力の上限 {gpu['power']:.0f} W")
            if want and abs(gpu["power"] - float(want)) > 1:
                alerts.append(f"GPU の電力の上限が {gpu['power']:.0f} W です。管理者の PowerShell で "
                              f"`nvidia-smi -pl {float(want):.0f}`")
        lines.append("**GPU** " + "｜".join(bits))
    hours = float(hc.get("whea_hours", 24))
    try:
        n = whea_count(hours)
        if n:
            alerts.append(f"ハードウェアのエラー（WHEA）が直近{hours:.0f}時間で **{n} 件**。GPU が外れていないか、"
                          "直前に HDMI を切り替えたかを Claude に伝えてください")
        else:
            lines.append(f"**エラー（WHEA）** 直近{hours:.0f}時間 0 件")
    except Exception as ex:   # noqa: BLE001
        print("WHEA の件数を数えられませんでした:", ex)

    # ---- Intel の CPU のニュース ----
    seen = set(state.get("seen_news") or [])
    news = cpu_news(hc, seen)
    if news:
        lines.append("\n**Intel の CPU の不具合のニュース**")
        lines += [f"• [{it['title'].replace('[', '［').replace(']', '］')}]({it['link']})" for it in news]
    state["seen_news"] = (list(seen) + [it["key"] for it in news])[-500:]
    save_state("pc_health", state)

    if hc.get("only_when_alert") and not alerts and not news:
        return None
    body = "".join(f"⚠️ {a}\n" for a in alerts) + ("\n" if alerts else "") + "\n".join(lines)
    return {"title": hc.get("title") or "🖥️ PC の見守り", "description": body.strip()[:3500],
            "color": WARN if alerts else OK}
