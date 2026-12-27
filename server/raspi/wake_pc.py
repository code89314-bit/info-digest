#!/usr/bin/env python3
"""メインPCを Wake on LAN で起こす(ラズパイで動かす)。

使い方: python3 wake_pc.py [何秒待ってから送るか]
PC の MAC・IP は ~/.config/raspi-wake.env(Git に入れない)の PC_MAC・PC_IP・PC_BROADCAST。
"""
import os
import socket
import sys
import time
from pathlib import Path

ENV_FILE = Path.home() / ".config" / "raspi-wake.env"


def load_env():
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip())


def alive():
    # PC は ping に答えない設定なので、リモートデスクトップのポートで見る
    try:
        socket.create_connection((os.environ["PC_IP"], 3389), timeout=1.5).close()
        return True
    except OSError:
        return False


def send():
    packet = b"\xff" * 6 + bytes.fromhex(os.environ["PC_MAC"].replace(":", "")) * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for _ in range(3):
            s.sendto(packet, (os.environ["PC_BROADCAST"], 9))
            time.sleep(0.3)


def wake(limit=120):
    """合図を送って応答を待つ。起きるまでの秒数を返す(limit 秒で起きなければ None)。"""
    start = time.monotonic()
    while time.monotonic() - start < limit:
        send()
        for _ in range(10):
            if alive():
                return round(time.monotonic() - start)
            time.sleep(1)
    return None


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


if __name__ == "__main__":
    load_env()
    time.sleep(float(sys.argv[1]) if len(sys.argv) > 1 else 0)
    log("送る前のPC: " + ("応答あり" if alive() else "応答なし"))
    sec = wake()
    log("起きなかった" if sec is None else f"PC が応答した({sec}秒)")
    sys.exit(sec is None)
