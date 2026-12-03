"""週の連載: Discord での確かめ（事実チェック・読み間違い・出来栄え）と「OK」の記録（2026-12-03 本人）。

流れ（本人が決めた形）:
- 台本ができたら、すぐ Discord に「事実チェックのお願い」として事実カード（ep<n>-facts.md）を貼る（post_factcheck）。
- 音声ができたら、すぐ Discord に音声を貼る（src/series_audio.py）。読み間違いは「表記:音声の読み|正しい読み」と返信。
- 確かめ終わったら、その回の投稿（事実チェック・音声のどちらでもよい）に「OK」と返信 → <週>/note/approved.json に記録。
  「保留」と返信すると OK を取り消す。公開（src/series_publish_daily.py）は OK の付いた回だけ。
返信は Discord Bot（src/qa_bot.py）が受ける。どの回かは、返信先の投稿の「週の連載 第n回 <題>（約」から読む
（yomi_errata.SERIES_POST と同じ形。事実チェックの投稿もこの形にしている）。

usage: python src/series_review.py factcheck <週のフォルダ> <n>   事実チェックのお願いを Discord に貼る
       python src/series_review.py approve <週のフォルダ> <n>...  手で OK を付ける（Discord を使わないとき）
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402
import yomi_errata  # noqa: E402

OK_RE = re.compile(r"^\s*(ok|ｏｋ|オーケー|確認ok|公開ok)\s*[!！。]?\s*$", re.I)
HOLD_RE = re.compile(r"^\s*(保留|待って|ストップ|stop)\s*[!！。]?\s*$", re.I)


def say(cfg: dict, text: str = "", file: Path | None = None, embeds: list | None = None) -> None:
    """連載の知らせを Discord に出す。series.review_channel_env（マガジンチェックのチャンネル。2026-12-03 本人）の
    チャンネルIDが .env にあれば Bot でそこへ、無ければこれまでどおり series.webhook_env の Webhook へ。"""
    import os
    ch = cfg.get("review_channel_env")
    if ch and os.environ.get(ch):
        if file:
            common.post_channel_file(ch, Path(file), text)
        else:
            common.post_channel(ch, text, embeds=embeds)
        return
    hook = cfg.get("webhook_env") or "DISCORD_WEBHOOK_NOTE"
    if file:
        common.post_discord_file(hook, Path(file), text)
    else:
        common.post_discord(hook, text, embeds=embeds)


def parse_review(text: str) -> str | None:
    """返信の文字 → "ok" / "hold" / None。"""
    t = (text or "").strip()
    if OK_RE.match(t):
        return "ok"
    if HOLD_RE.match(t):
        return "hold"
    return None


def approved(week_dir: Path) -> dict:
    f = Path(week_dir) / "note" / "approved.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def set_approved(week_dir: Path, n: int, ok: bool, today: dt.date | None = None) -> None:
    f = Path(week_dir) / "note" / "approved.json"
    have = approved(week_dir)
    if ok:
        have[str(n)] = {"date": (today or dt.date.today()).isoformat()}
    else:
        have.pop(str(n), None)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(have, ensure_ascii=False, indent=2), encoding="utf-8")


def apply(ref_text: str, what: str) -> str:
    """返信先の投稿の文字と "ok"/"hold" → 記録して、返事の文。"""
    m = yomi_errata.SERIES_POST.search(ref_text or "")
    if not m:
        return "どの回か分かりませんでした（連載の「事実チェック」か「音声」の投稿に返信してください）"
    n = int(m.group(1))
    d = yomi_errata.series_target(n, m.group(2))
    if not d:
        return f"週の連載 第{n}回の台本が見つかりません"
    set_approved(d, n, what == "ok")
    if what == "ok":
        return f"✅ {d.name} 第{n}回に OK を付けました（公開の日に note へ出します）"
    return f"⏸ {d.name} 第{n}回の OK を外しました（OK を付けるまで公開しません）"


def script_title(d: Path, n: int) -> str:
    f = Path(d) / f"ep{n}-script.md"
    m = re.search(r"^title:\s*(.+)$", f.read_text(encoding="utf-8"), re.M) if f.exists() else None
    return m.group(1).strip() if m else ""


def factcheck_text(d: Path, n: int, minutes: float | None = None) -> str:
    title = script_title(d, n)
    size = f"約{minutes:.0f}分の台本" if minutes else "約"   # 「（約」が無いと返信先の回が読めない
    return (f"📋 週の連載 第{n}回{(' ' + title) if title else ''}（{size}）事実チェックのお願い\n"
            "添付の事実カードを確かめてください。直すところは返信で書いてください。\n"
            "-# 音声はこのあと20〜30分で貼ります。全部よければ、この投稿か音声の投稿に「OK」と返信（取り消しは「保留」）。"
            "OK の付いた回だけ公開します")


def post_factcheck(cfg: dict, d: Path, n: int, minutes: float | None = None) -> None:
    card = Path(d) / f"ep{n}-facts.md"
    if card.exists():
        say(cfg, factcheck_text(d, n, minutes), card)
    else:
        say(cfg, factcheck_text(d, n, minutes) + f"\n⚠ 事実カード（{card.name}）が見つかりません")


def post_stock(cfg: dict, d: Path, n: int, minutes: float | None = None) -> None:
    """作り置いた note の形（<週>/note/ep<n>.html）を貼る。出来栄えを見るため（note の下書きは使わない。2026-12-03 本人）。"""
    f = Path(d) / "note" / f"ep{n}.html"
    if f.exists():
        title = script_title(d, n)
        size = f"約{minutes:.0f}分の音声つき" if minutes else "約"
        say(cfg, f"📰 週の連載 第{n}回{(' ' + title) if title else ''}（{size}）note に出す形\n"
                 "-# ブラウザで開くと記事の見た目を確かめられます（音声は note に出すときに入ります）", f)


def main(argv: list[str]) -> None:
    common.load_dotenv()
    cfg = common.load_config().get("series") or {}
    if len(argv) >= 3 and argv[0] == "factcheck":
        post_factcheck(cfg, Path(argv[1]), int(argv[2]))
    elif len(argv) >= 3 and argv[0] == "approve":
        for n in argv[2:]:
            set_approved(Path(argv[1]), int(n), True)
            print(f"{Path(argv[1]).name} 第{n}回: OK")
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
