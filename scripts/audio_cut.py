"""音声の一部を切り取ってつなぐ。src/series_cut.py が .local/whisper/venv の python（numpy がある）で呼ぶ。

usage: python audio_cut.py <元の mp3> <出力 mp3> <切る所の json> <結果の json>
切る所: [[a0, a1, b0, b1], ...]（秒）。a0〜a1 と b0〜b1 の中のいちばん静かな所どうしをつなぐ（a1 が 0 なら頭から、b0 が音声の終わり以降なら最後まで切る）
結果: {"cuts": [[始め, 終わり], ...], "joins": [切った後のつなぎ目の秒, ...], "before": 秒, "after": 秒}
"""
import json
import shutil
import subprocess
import sys

import numpy as np

R = 44100
FADE = int(.012 * R)


def load(f: str, ff: str) -> np.ndarray:
    raw = subprocess.run([ff, "-v", "error", "-i", f, "-ac", "1", "-ar", str(R), "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768


def quiet(x: np.ndarray, a: float, b: float) -> float:
    """a〜b 秒の中で、いちばん静かな所（静かな所が続くなら、その真ん中）。"""
    b = min(b, len(x) / R)
    if b - a < .04:
        return (a + b) / 2
    w = int(.03 * R)
    cs = [(float((x[i:i + w] ** 2).mean()), i) for i in range(int(a * R), max(int(a * R) + 1, int(b * R) - w), 60)]
    lo = min(c[0] for c in cs)
    ok = [i for e, i in cs if e <= max(lo * 3, 1e-7)]
    return ok[len(ok) // 2] / R + .015


def main(src: str, out: str, spec: str, result: str) -> None:
    ff = shutil.which("ffmpeg") or "ffmpeg"
    x = load(src, ff)
    total = len(x) / R
    with open(spec, encoding="utf-8") as f:
        cuts = [(0.0 if a1 <= 0 else quiet(x, a0, a1), total if b0 >= total - .05 else quiet(x, b0, b1)) for a0, a1, b0, b1 in json.load(f)]
    fade = np.linspace(0, 1, FADE, dtype=np.float32)
    y, pos, joins = np.zeros(0, np.float32), 0.0, []
    for a, b in [*cuts, (total, total)]:
        z = x[int(pos * R):int(a * R)].copy()
        if len(z) > FADE:
            if len(y) > FADE:
                joins.append(round(len(y) / R, 1))
                y = np.concatenate([y[:-FADE], y[-FADE:] * (1 - fade) + z[:FADE] * fade, z[FADE:]])
            else:
                if pos > 0:
                    z[:FADE] *= fade
                y = z
        pos = b
    br = subprocess.run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries", "format=bit_rate", "-of", "csv=p=0", src],
                        capture_output=True, text=True).stdout.strip()
    kbps = max(96, min(160, int(br) // 1000 if br.isdigit() else 128))
    pcm = (np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes()
    subprocess.run([ff, "-v", "error", "-y", "-f", "s16le", "-ar", str(R), "-ac", "1", "-i", "-", "-c:a", "libmp3lame", "-b:a", f"{kbps}k", out],
                   input=pcm, check=True)
    with open(result, "w", encoding="utf-8") as f:
        json.dump({"cuts": [[round(a, 3), round(b, 3)] for a, b in cuts], "joins": joins, "before": total, "after": len(y) / R}, f)


if __name__ == "__main__":
    main(*sys.argv[1:])
