"""音声の文字起こし。src/series_listen.py が .local/whisper/venv の python で呼ぶ。
ふだんは CPU。環境変数 WHISPER_DEVICE=cuda のときだけ GPU（2026-12-27 本人。使えるかどうかの判断と CPU への戻しは series_listen.py）。

usage: python whisper_cpu.py <16kHz モノラルの wav> <モデルのフォルダ> <出力 json> [<開始秒>-<終了秒> ...]
出力: [{"start": 秒, "end": 秒, "text": 文}, ...]。区間を渡すと、そこだけを丁寧に聞き直し、区間ごとに1行
"""
import json
import os
import sys
import wave

import numpy as np
from faster_whisper import WhisperModel


def main(wav: str, model: str, out: str, *spans: str) -> None:
    if sys.platform == "win32":   # ほかの作業の邪魔をしない（優先度: 通常以下）
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), 0x4000)
    with wave.open(wav) as w:   # PyAV を通さずに読む（版の違いで失敗したことがある 2026-12-22）
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    if os.environ.get("WHISPER_DEVICE") == "cuda":
        m = WhisperModel(model, device="cuda", compute_type="float16")
    else:
        m = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=8)
    # 薬の名前のヒントは渡さない（渡すと、音声の言い間違いまで正しい名前に直して書いてしまう）
    if spans:   # 切り出す位置と探し方（beam）が変わるので、1回目の聞き落としに気づける
        rows = []
        for sp in spans:
            a, b = (float(x) for x in sp.split("-"))
            segs, _ = m.transcribe(audio[int(a * 16000):int(b * 16000)], language="ja", beam_size=5, condition_on_previous_text=False)
            rows.append({"start": a, "end": b, "text": "".join(s.text for s in segs).strip()})
    else:
        segs, _ = m.transcribe(audio, language="ja", beam_size=2, condition_on_previous_text=False)
        rows = [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in segs]
    with open(out, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=0)


if __name__ == "__main__":
    main(*sys.argv[1:])
