#!/usr/bin/env python3
"""起こす Bot のトークンを入れて、Bot を起動する(ラズパイで本人が実行。入力は画面に出ない)。"""
import getpass
import os
import subprocess

from wake_pc import ENV_FILE

KEY = "DISCORD_WAKE_BOT_TOKEN="
token = getpass.getpass("トークンを貼り付けて Enter(画面には出ません): ").strip()
if token.count(".") != 2:
    raise SystemExit("トークンの形ではないようです。もう一度コピーしてやり直してください。")
lines = [x for x in ENV_FILE.read_text(encoding="utf-8").splitlines() if not x.startswith(KEY)]
ENV_FILE.write_text("\n".join(lines + [KEY + token]) + "\n", encoding="utf-8")
os.chmod(ENV_FILE, 0o600)
subprocess.run(["systemctl", "--user", "enable", "wake-bot"], check=True)
subprocess.run(["systemctl", "--user", "restart", "wake-bot"], check=True)
print("入れました。Bot を起動しました。")
