"""週の連載の記事を、決めた予定で1日1本ずつ note に公開する。

Windows のタスク「info-digest series publish」が毎日 series.publish.at に走らせる（scripts\\run_series_publish.ps1）。

決まり（2026-12-03 本人。それまでの「下書きを作って翌日公開」はやめた）:
- 連載は作り置きがたまっていく。作る（毎日 14:00、scripts/run_series.ps1）と出す（ここ）は別の予定で動く。
- **公開は2週に1シリーズ**。始めたら、そのシリーズが終わるまで1日1本ずつ続ける。
  シリーズの開始日は series.publish.start から every_weeks 週ごとの日のうち、前のシリーズの最後の公開日より後の最初の日。
  公開する順は state.json の週ID の順（first_week より前の週は対象にしない）。
- note の下書きは使わない（確かめるのは Discord のマガジンチェックのチャンネル）。公開の日に、PC の記事（ep<n>-article.md）と
  音声から note の形を作り直し（読み間違いの追記も入る）、その場で note に出して公開し、週のマガジンに追加する。
  以前に作った下書き（<週>/note/drafts.json）がある回だけは、その下書きを公開する（同じ記事を2本作らないため）。
- **OK の付いた回だけ公開する**（Discord の返信「OK」→ <週>/note/approved.json。src/series_review.py）。
  OK が無ければその日は出さず、知らせて次の日にまた見る（シリーズの途中でも止まる）。
- 記事か音声がそろっていない回も、その日は出さない。
- シリーズの開始の remind_days 日前から、扉絵（<週>/cover/series_cover.png）が無い・次のシリーズが無いときは知らせる
  （シリーズの初回は扉絵・マガジンを本人が Claude と相談して決める）。
- 結果は Discord（series.review_channel_env のチャンネル、無ければ series.webhook_env）に知らせる。

usage: python src/series_publish_daily.py [--date YYYY-MM-DD] [--dry-run]
  --dry-run: note を開かず、Discord にも出さず、今日は何をするかだけ表示する。
"""
import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402
import series_note  # noqa: E402
import series_publish  # noqa: E402
import series_review  # noqa: E402

SERIES = common.ROOT / ".local" / "series"
STATE = SERIES / "state.json"


def read_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def week_dir_of(wid: str, w: dict) -> Path:
    return Path(w.get("dir") or (SERIES / wid))


def published(week_dir: Path) -> dict:
    return read_json(week_dir / "note" / "published_eps.json")


def next_slot(anchor: dt.date, every_weeks: int, after: dt.date | None) -> dt.date:
    """anchor から every_weeks 週ごとの日のうち、after より後の最初の日（after が無ければ anchor）。"""
    if after is None or after < anchor:
        return anchor
    step = 7 * max(1, int(every_weeks))
    k = (after - anchor).days // step + 1
    return anchor + dt.timedelta(days=k * step)


def schedule(weeks: dict, pub: dict) -> tuple[str | None, dict, dt.date]:
    """いま公開している（または次に始める）シリーズ: (週ID, 週, 開始日)。出すシリーズが無ければ (None, {}, 次の開始日)。"""
    anchor = dt.date.fromisoformat(str(pub.get("start")))
    every = int(pub.get("every_weeks") or 2)
    first = str(pub.get("first_week") or "")
    last: dt.date | None = None
    for wid in sorted(weeks):
        if wid < first:
            continue
        w = weeks[wid]
        done = published(week_dir_of(wid, w))
        dates = sorted(dt.date.fromisoformat(v["date"]) for v in done.values() if v.get("date"))
        if len(done) >= int(w.get("episodes") or 6):
            last = dates[-1] if dates else last
            continue
        return wid, w, (dates[0] if dates else next_slot(anchor, every, last))
    return None, {}, next_slot(anchor, every, last)


def ready(week_dir: Path, n: int) -> str:
    """その回を出せるか。出せれば ""、出せなければ理由。"""
    if not (week_dir / f"ep{n}-article.md").exists():
        return f"第{n}回の記事（ep{n}-article.md）がまだありません"
    if not list((week_dir / "audio").glob(f"ep{n}-nlm*.mp3")):
        return f"第{n}回の音声（audio/ep{n}-nlm.mp3）がまだありません"
    return ""


def plan(week_dir: Path, w: dict, start: dt.date, today: dt.date, remind_days: int = 3) -> tuple[str, int | None, str]:
    """今日やること: ("publish"|"hold"|"remind"|"none", 回, 理由)。hold・remind は Discord に知らせる。"""
    done = published(week_dir)
    if today < start:
        if (start - today).days <= remind_days and not (week_dir / "cover" / "series_cover.png").exists():
            return ("remind", 1, f"{start:%m/%d} から公開を始めますが、扉絵（cover/series_cover.png）がまだです。"
                                 "扉絵とマガジンを Claude と相談してください")
        return ("none", None, f"開始日 {start} より前です")
    if any(v.get("date") == today.isoformat() for v in done.values()):
        return ("none", None, "今日はもう1本公開しています")
    n = next(i for i in range(1, int(w.get("episodes") or 6) + 1) if str(i) not in done)
    if why := ready(week_dir, n):
        return ("hold", n, why)
    if str(n) not in series_review.approved(week_dir):
        return ("hold", n, f"第{n}回に OK がまだ付いていません（Discord の事実チェックか音声の投稿に「OK」と返信）")
    return ("publish", n, "")


def magazine_name(w: dict, title: str) -> str:
    """マガジンを探す名前。state.json の magazine にメモ（URL・作成日）が続いていても、URL より前だけを使う
    （2026-12-14: 「並べて読む: 【タキサン】 https://...（2026-12-04 作成・非公開）」で見つからず公開が止まった）。"""
    m = re.split(r"\s*https?://", str(w.get("magazine") or ""))[0].strip()
    return m or title


def publish(week_dir: Path, n: int, title: str) -> tuple[str, str, str]:
    """第n回を note に出して公開し、マガジンに追加する。戻り値は（記事のURL, マガジンの状態, 編集画面のURL）。"""
    import note_publish
    key = read_json(week_dir / "note" / "drafts.json").get(f"ep{n}")
    if key:   # 2026-12-03 より前に作った下書き
        edit = series_publish.edit_url(key)
    else:
        doc = series_note.episode(week_dir, n)
        series_note.write_local(week_dir, f"ep{n}", doc)
        edit, todo = note_publish.save_draft(doc["title"], doc["body_html"], audio=doc["audio"], cover=doc["cover_image"])
        series_note.remember_draft(week_dir, f"ep{n}", edit)
        if todo:
            raise RuntimeError("note に入れきれなかったので公開を止めました: " + " / ".join(todo)
                               + f"（編集画面: {edit}）")
    url, state = note_publish.publish_with_magazine(edit, title, [])
    return url, state, edit


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="", help="今日の日付を指定する（試し用）")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    common.load_dotenv()
    cfg = (common.load_config().get("series") or {})
    pub = cfg.get("publish") or {}
    if not pub.get("enabled"):
        print("series.publish.enabled: false → 何もしません")
        return
    today = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    remind = int(pub.get("remind_days", 3))
    weeks = read_json(STATE).get("weeks") or {}
    wid, w, start = schedule(weeks, pub)
    if wid is None:
        msg = f"⚠ 連載: {start:%m/%d} から公開する次のシリーズがありません（作り置きが尽きました）。題材を足してください"
        print(msg)
        if not a.dry_run and (start - today).days <= remind:
            series_review.say(cfg, msg)
        return
    week_dir = week_dir_of(wid, w)
    title = str(w.get("title") or wid)
    what, n, why = plan(week_dir, w, start, today, remind)
    print(f"{wid}（開始 {start}）第{n}回: {what} {why}".replace("第None回: ", ""), flush=True)
    if a.dry_run or what == "none":
        return
    if what in ("hold", "remind"):
        series_review.say(cfg, f"⏸ 連載（{title}）: {why}")
        return
    try:
        url, state, edit = publish(week_dir, n, magazine_name(w, title))   # 名前が題を含まないマガジンは magazine で指定
    except Exception as ex:   # noqa: BLE001
        series_review.say(cfg, f"❌ 連載（{title}）第{n}回を公開できませんでした（{str(ex)[:400]}）")
        raise
    log = week_dir / "note" / "published_eps.json"
    done = published(week_dir)
    done[str(n)] = {"url": url, "date": today.isoformat(), "state": state, "edit": edit}
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(json.dumps(done, ensure_ascii=False, indent=2), encoding="utf-8")
    left = [i for i in range(1, int(w.get("episodes") or 6) + 1) if str(i) not in done]
    series_review.say(cfg, f"📢 連載（{title}）**第{n}回**を公開しました（マガジン: {state}）\n{url}\n"
                           + (f"残り {len(left)} 本（第{left[0]}回から）" if left else "これで全回の公開が終わりました"))


if __name__ == "__main__":
    main()
