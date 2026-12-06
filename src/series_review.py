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
       python src/series_review.py status <週のフォルダ>          全回の OK の状態を表示
OK・保留の返事には、その週の全回の状態（OK 済み・まだ・公開済み）を付ける（2026-12-06 本人）。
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


def ranges(nums: list[int]) -> str:
    """[1,2,3,5,7,8] → "1〜3・5・7〜8"。"""
    out, run = [], []
    for n in sorted(nums):
        if run and n == run[-1] + 1:
            run.append(n)
            continue
        if run:
            out.append(str(run[0]) if len(run) == 1 else f"{run[0]}〜{run[-1]}")
        run = [n]
    if run:
        out.append(str(run[0]) if len(run) == 1 else f"{run[0]}〜{run[-1]}")
    return "・".join(out)


def week_entry(d: Path) -> dict:
    """state.json の、この週の項目（無ければ {}）。"""
    st = Path(d).parent / "state.json"
    if st.exists():
        for wid, w in (json.loads(st.read_text(encoding="utf-8")).get("weeks") or {}).items():
            if Path(w.get("dir") or wid).name == Path(d).name:
                return w
    return {}


def episode_count(d: Path) -> int:
    """週の回数: state.json の episodes。無ければ台本・記事のある最大の回。"""
    if n := week_entry(d).get("episodes"):
        return int(n)
    nums = [int(m.group(1)) for p in Path(d).glob("ep*-*.md") if (m := re.match(r"ep(\d+)-(script|article)\.md$", p.name))]
    return max(nums, default=0)


def status_text(d: Path) -> str:
    """OK のたびに出す、週の全回の状態（2026-12-06 本人: どこまで OK で、どれがまだかを Discord で分かるように）。"""
    total = episode_count(d)
    ok = {int(k) for k in approved(d)}
    f = Path(d) / "note" / "published_eps.json"
    pub = {int(k) for k in json.loads(f.read_text(encoding="utf-8"))} if f.exists() else set()
    eps = range(1, total + 1)
    name = f"【{t}】" if (t := week_entry(d).get("title")) else Path(d).name
    lines = [f"📋 {name}（全{total}回）の OK: {len((ok | pub) & set(eps))}/{total}"]
    if done := [n for n in eps if n in ok]:
        lines.append(f"✅ OK 済み: 第{ranges(done)}回")
    if todo := [n for n in eps if n not in ok and n not in pub]:   # 公開済みは OK の仕組みの前に出した回もあるので「まだ」に数えない
        not_yet = [n for n in todo if not any((Path(d) / f"ep{n}-{k}.md").exists() for k in ("script", "article"))]
        need = [n for n in todo if n not in not_yet]
        if need:
            lines.append(f"⬜ OK まだ: 第{ranges(need)}回")
        if not_yet:
            lines.append(f"✏️ 台本まだ: 第{ranges(not_yet)}回")
    else:
        lines.append("🎉 全回 OK です")
    if pub:
        lines.append(f"📰 公開済み: 第{ranges(sorted(pub))}回")
    return "\n".join(lines)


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
        return f"✅ {d.name} 第{n}回に OK を付けました（公開の日に note へ出します）\n" + status_text(d)
    return f"⏸ {d.name} 第{n}回の OK を外しました（OK を付けるまで公開しません）\n" + status_text(d)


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
    elif len(argv) >= 2 and argv[0] == "status":
        print(status_text(Path(argv[1])))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
