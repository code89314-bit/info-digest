"""デスクトップの「ComfyUI 起動」ボタン。Strata / Gemma を止めて ComfyUI に切り替え、使えるようになったら Chrome で開く。

切り替えと「元に戻す」は ANIMA Helper（D:\\Docker\\AnimaWeb、:8190）の「▶ ComfyUI 起動」をそのまま使う（見張りを2つ作らない）:
  - 30分 生成が無ければ Gemma に戻り、さらに20分ほど話さなければ Bot が Strata に戻す
  - 定時の配信は、時間になると自分で Strata に戻す（生成中でも止まる）。直前・実行中は、起動を断る
ルナのお絵描きモード中は Bot が見張っているので、開くだけにする。

  pythonw scripts/comfy_button.py            ボタンと同じ
  python  scripts/comfy_button.py --install  デスクトップにショートカットを作る
"""
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
HELPER = "http://127.0.0.1:8190"
COMFY = "http://127.0.0.1:8188"
LUNA_FLAG = Path(r"D:\Strata\luna-mode.flag")   # Bot（ルナ）が GPU を借りている印
WAIT_SECONDS = 900
NAME = "ComfyUI 起動"


def comfy_up() -> bool:
    try:
        return requests.get(COMFY + "/system_stats", timeout=5).status_code == 200
    except requests.RequestException:
        return False


def open_chrome() -> None:
    for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        exe = Path(os.environ.get(base, "")) / "Google/Chrome/Application/chrome.exe"
        if exe.is_file():
            subprocess.Popen([str(exe), COMFY])
            return
    raise RuntimeError(f"Chrome が見つかりません。ブラウザーで {COMFY} を開いてください")


def detail(r: requests.Response) -> str:
    try:
        return str(r.json().get("detail") or r.text)
    except ValueError:
        return r.text[:200]


def start(say, sleep=time.sleep) -> None:
    """ComfyUI に切り替えて Chrome で開く。できなければ、理由を入れた RuntimeError。"""
    if comfy_up() and LUNA_FLAG.exists():
        open_chrome()
        return
    try:
        r = requests.post(HELPER + "/comfyui/start", timeout=60)
    except requests.RequestException:
        raise RuntimeError("ANIMA Helper（:8190）が応答しません。1分ほど待って、もう一度押してください") from None
    if r.status_code == 409 and "切り替えの途中" in detail(r):
        st = requests.get(HELPER + "/comfyui/session", timeout=30).json()
        if st.get("switching") != "comfy":   # Gemma に戻している途中
            raise RuntimeError("Gemma に戻している途中です。終わってから、もう一度押してください")
    elif r.status_code != 200:
        raise RuntimeError(detail(r))
    say("ComfyUI に切り替えています（1〜2分）")
    until = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < until:
        try:
            st = requests.get(HELPER + "/comfyui/session", timeout=30).json()
        except (requests.RequestException, ValueError):
            st = {"switching": "?"}
        if not st.get("switching"):
            if st.get("active") and comfy_up():
                open_chrome()
                return
            if not st.get("active"):
                raise RuntimeError(st.get("error") or "ComfyUI に切り替えられませんでした")
        sleep(2)
    raise RuntimeError("15分待っても ComfyUI が使えるようになりませんでした")


def main() -> None:
    import tkinter as tk
    root = tk.Tk()
    root.title(NAME)
    root.geometry("460x150")
    root.attributes("-topmost", True)
    text = tk.StringVar(value="確認しています")
    tk.Label(root, textvariable=text, font=("Yu Gothic UI", 11), wraplength=420, justify="left").pack(expand=True, padx=16, pady=12)
    q: queue.Queue = queue.Queue()
    began = time.monotonic()
    now = {"say": "確認しています"}

    def work() -> None:
        try:
            start(lambda s: q.put(("say", s)))
            q.put(("done", ""))
        except Exception as ex:   # noqa: BLE001
            q.put(("error", str(ex) or repr(ex)))

    def poll() -> None:
        while not q.empty():
            kind, s = q.get()
            if kind == "done":
                root.destroy()
                return
            if kind == "error":
                text.set("起動できませんでした\n" + s)
                tk.Button(root, text="閉じる", command=root.destroy).pack(pady=(0, 12))
                return
            now["say"] = s
        text.set(f"{now['say']}… {int(time.monotonic() - began)}秒\n準備ができたら Chrome で開きます")
        root.after(500, poll)

    threading.Thread(target=work, daemon=True).start()
    poll()
    root.mainloop()


def install() -> None:
    # 日本語のパス（OneDrive のデスクトップ）は環境変数で渡す
    env = dict(os.environ, CB_NAME=NAME, CB_EXE=str(ROOT / ".venv/Scripts/pythonw.exe"),
               CB_ARG=f'"{Path(__file__).resolve()}"', CB_DIR=str(ROOT))
    ps = ("$p = Join-Path ([Environment]::GetFolderPath('Desktop')) ($env:CB_NAME + '.lnk'); "
          "if (Test-Path -LiteralPath $p) { 'already exists: replaced' }; "
          "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($p); $s.TargetPath = $env:CB_EXE; "
          "$s.Arguments = $env:CB_ARG; $s.WorkingDirectory = $env:CB_DIR; "
          "$s.IconLocation = \"$env:SystemRoot\\System32\\imageres.dll,67\"; $s.Save(); Test-Path -LiteralPath $p")
    subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], env=env, check=True)


if __name__ == "__main__":
    install() if "--install" in sys.argv else main()
