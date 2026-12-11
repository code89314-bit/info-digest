"""PC が壊れたときのためのバックアップ（週1回。タスク「info-digest backup」→ scripts/run_backup.ps1）。

Git に入っていないもの（.env・.local・Strata の設定・E:\\onco_tekisei・Claude のメモなど。config.yaml の backup.include）を、
7-Zip の合言葉付きの .7z（AES-256、ファイル名も隠す）にまとめて、backup.targets の置き場所すべてに置く
（2026-12-12: 外付け SSD の F と、Google Drive の H。1つ目で作って確かめ、ほかへは写す）。
つながっていない置き場所（SSD を外した・Drive が出ていない）は飛ばし、1か所でも置ければ成功にする。
合言葉は .env の BACKUP_PASSWORD（本人が決めて、紙などにも控える。合言葉が無いと元に戻せない）。
置き場所ごとに、新しいものから keep 個を残し、古いものは消す（このプログラムが作った info-digest-YYYYMMDD.7z だけ）。
フォルダをそのまま同期しないのは、壊れた・消したファイルまで Drive に写ってしまうため。
音声などはもう縮まないので、圧縮は弱め（速さ優先）。

使い方: python src/backup.py             バックアップを作る
        python src/backup.py --list      入れるものと大きさを表示するだけ（作らない）
戻し方: README の「バックアップから戻す」
"""
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import ai_digest
from common import post_discord

SECTION = "backup"
NAME = re.compile(r"^info-digest-\d{8}\.7z$")


def expand(p: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(p)))


def excluded(path: Path, excludes: list[Path]) -> bool:
    return any(path == e or e in path.parents for e in excludes)


def collect(cfg: dict) -> tuple[list[Path], list[str], int]:
    """入れるファイルの一覧・見つからなかったもの・合計の大きさ。"""
    excludes = [expand(e) for e in cfg.get("exclude") or []]
    skip_names = set(cfg.get("exclude_names") or [])
    files, missing, total = [], [], 0
    for item in cfg.get("include") or []:
        root = expand(item)
        if not root.exists():
            missing.append(str(root))
            continue
        cands = [root] if root.is_file() else (p for p in root.rglob("*") if p.is_file())
        for p in cands:
            if excluded(p, excludes) or skip_names & set(p.parts):
                continue
            try:
                total += p.stat().st_size
            except OSError:
                continue
            files.append(p)
    return files, missing, total


def prune(dest: Path, keep: int) -> list[str]:
    """新しいものから keep 個を残して、古いバックアップを消す。消した名前を返す。"""
    olds = sorted((p for p in dest.iterdir() if NAME.match(p.name)), key=lambda p: p.name, reverse=True)[keep:]
    for p in olds:
        p.unlink()
    return [p.name for p in olds]


def targets(cfg: dict) -> list[tuple[Path, int]]:
    """置き場所と残す数。置き場所のドライブがつながっていないものは外す。"""
    out = []
    for t in cfg.get("targets") or []:
        d = expand(t["dest"])
        if Path(d.anchor).exists():
            out.append((d, int(t.get("keep", 2))))
    return out


def copy_to(src: Path, dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / src.name
    part = out.with_name(out.name + ".part")
    shutil.copyfile(src, part)
    out.unlink(missing_ok=True)
    part.rename(out)
    return out


def run(cfg: dict, today: dt.date) -> str:
    password = os.environ.get("BACKUP_PASSWORD") or ""
    if len(password) < 8:
        raise RuntimeError(".env に BACKUP_PASSWORD（8文字以上）がありません")
    seven = expand(cfg.get("sevenzip") or r"C:\Program Files\7-Zip\7z.exe")
    if not seven.exists():
        raise RuntimeError(f"7-Zip が見つかりません: {seven}")
    files, missing, total = collect(cfg)
    places, skipped = [], [t["dest"] for t in cfg.get("targets") or []]
    for d, keep in targets(cfg):
        d.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(d).free >= total * 1.05:
            places.append((d, keep))
    skipped = [s for s in skipped if expand(s) not in [d for d, _ in places]]
    if not places:
        raise RuntimeError(f"置ける場所がありません（つながっていないか、空きが 約{total / 1e9:.1f}GB 無い）: {', '.join(skipped)}")
    dest = places[0][0]
    out = dest / f"info-digest-{today:%Y%m%d}.7z"
    part = out.with_name(out.name + ".part")
    part.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        lst = Path(tmp) / "files.txt"
        lst.write_text("\n".join(str(p) for p in files), encoding="utf-8")
        # -spf: 元の場所（ドライブ名つき）のまま入れる / -mhe: ファイル名も隠す / -ssw: 書き込み中のファイルも読む
        # -mx=1: 弱い圧縮（音声・画像はもう縮まない）/ 合言葉は標準入力でなく引数（7z の仕様）。ログには出さない
        cmd = [str(seven), "a", "-t7z", "-mx=1", "-mhe=on", "-ssw", "-spf", "-scsUTF-8", "-bd", "-bso0", "-bsp0",
               f"-p{password}", str(part), f"@{lst}"]
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode not in (0, 1):   # 1 = 警告（途中で消えたファイルなど）。中身はできている
        part.unlink(missing_ok=True)
        raise RuntimeError(f"7-Zip が失敗しました（{r.returncode}）: {(r.stderr or r.stdout).strip()[-400:]}")
    # 中身が壊れていないか、合言葉で開けるかを確かめる
    t = subprocess.run([str(seven), "t", f"-p{password}", "-bd", "-bso0", "-bsp0", str(part)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if t.returncode != 0:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"できたバックアップの確認で失敗しました: {(t.stderr or t.stdout).strip()[-300:]}")
    out.unlink(missing_ok=True)
    part.rename(out)
    put, gone = [str(dest)], prune(dest, places[0][1])
    for d, keep in places[1:]:
        try:
            copy_to(out, d)
            put.append(str(d))
            gone += prune(d, keep)
        except OSError as ex:
            skipped.append(f"{d}（{ex}）")
    msg = (f"バックアップを作りました: {out.name}（{out.stat().st_size / 1e9:.1f}GB、{len(files):,} ファイル）"
           f"。置き場所: {', '.join(put)}")
    if skipped:
        msg += f"。置けなかった場所: {', '.join(skipped)}"
    if gone:
        msg += f"。古いものを消しました: {', '.join(gone)}"
    if missing:
        msg += f"。見つからなかったもの: {', '.join(missing)}"
    if r.returncode == 1:
        msg += "。途中で読めなかったファイルがありました（使用中など）"
    return msg


def main(argv: list[str]) -> None:
    cfg = ai_digest.section_config(SECTION)
    if not cfg or not cfg.get("enabled", True):
        print("config.yaml の backup が無いか、enabled: false です")
        return
    if "--list" in argv:
        files, missing, total = collect(cfg)
        sizes: dict[str, int] = {}
        for p in files:
            top = next((str(expand(i)) for i in cfg["include"] if p == expand(i) or expand(i) in p.parents), "?")
            sizes[top] = sizes.get(top, 0) + p.stat().st_size
        for k, v in sizes.items():
            print(f"{v / 1e9:7.2f} GB  {k}")
        print(f"合計 {total / 1e9:.2f} GB・{len(files):,} ファイル。見つからない: {missing or 'なし'}")
        return
    webhook = cfg.get("webhook_env") or ""
    try:
        msg = run(cfg, dt.date.today())
        print(msg)
        if webhook and cfg.get("notify_success"):
            post_discord(webhook, content=f"💾 {msg}", username="バックアップ")
    except Exception as ex:   # noqa: BLE001
        print("バックアップできませんでした:", ex)
        if webhook:
            post_discord(webhook, content=f"💾 バックアップできませんでした: {str(ex)[:500]}", username="バックアップ")
        raise SystemExit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
