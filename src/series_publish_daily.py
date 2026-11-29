"""週の連載の記事を、決めた日から1日1本ずつ順に note で公開する（2026-11-29 本人）。

Windows のタスク「info-digest series publish」が毎日 series.publish.at に走らせる（scripts\\run_series_publish.ps1）。
1回の起動で公開するのは1本だけ。公開した回は <週>\\note\\published_eps.json に記録し、次の日はその次の回に進む。

決まり（2026-11-29 本人と決めた形）:
- **本人が下書きを確かめてから公開する**ので、このスクリプトは「すでにある下書き」しか公開しない。
  その回の下書きがまだ無ければ、下書きだけ作って（note に下書き保存）知らせ、公開はしない（次の日に公開される）。
- 記事（ep<n>-article.md）と音声（audio/ep<n>-nlm.mp3）がそろっていない回は、その日は何もしない（回は進めない）。
- 公開するときは series_publish.py と同じで、週のマガジン（state.json の title を名前に含むもの）に追加する。
- 結果は Discord（series.webhook_env）に知らせる。

usage: python src/series_publish_daily.py [--week <週ID>] [--date YYYY-MM-DD] [--dry-run]
  --dry-run: note を開かず、今日は何をするかだけ表示する。
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402
import series_note  # noqa: E402
import series_publish  # noqa: E402

SERIES = common.ROOT / ".local" / "series"
STATE = SERIES / "state.json"


def week_of(cfg: dict) -> tuple[str, dict]:
    """config の series.publish.week、無ければ state.json でいちばん新しい（週IDの大きい）週。"""
    weeks = (json.loads(STATE.read_text(encoding="utf-8")).get("weeks") or {})
    if not weeks:
        raise SystemExit("state.json に週がありません")
    name = cfg.get("week") or sorted(weeks)[-1]
    if name not in weeks:
        raise SystemExit(f"state.json に週 {name} がありません")
    return name, weeks[name]


def read_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def next_episode(week_dir: Path, episodes: int) -> int | None:
    """まだ公開していない、いちばん小さい回。全部公開ずみなら None。"""
    done = read_json(week_dir / "note" / "published_eps.json")
    for n in range(1, int(episodes) + 1):
        if str(n) not in done:
            return n
    return None


def ready(week_dir: Path, n: int) -> str:
    """その回を出せるか。出せれば ""、出せなければ理由。"""
    if not (week_dir / f"ep{n}-article.md").exists():
        return f"第{n}回の記事（ep{n}-article.md）がまだありません"
    if not list((week_dir / "audio").glob(f"ep{n}-nlm*.mp3")):
        return f"第{n}回の音声（audio/ep{n}-nlm.mp3）がまだありません"
    return ""


def plan(week_dir: Path, w: dict, cfg: dict, today: dt.date) -> tuple[str, int | None, str]:
    """今日やること: ("publish"|"draft"|"none", 回, 理由)。"""
    start = dt.date.fromisoformat(str(cfg.get("start")))
    if today < start:
        return ("none", None, f"開始日 {start} より前です")
    done = read_json(week_dir / "note" / "published_eps.json")
    if any(v.get("date") == today.isoformat() for v in done.values()):
        return ("none", None, "今日はもう1本公開しています")
    n = next_episode(week_dir, w.get("episodes") or 6)
    if n is None:
        return ("none", None, "この週は全部公開ずみです")
    if why := ready(week_dir, n):
        return ("none", n, why)
    key = read_json(week_dir / "note" / "drafts.json").get(f"ep{n}")
    if not key:
        return ("draft", n, f"第{n}回の下書きがまだ無いので、下書きだけ作ります（公開は確かめてから次の日）")
    return ("publish", n, "")


def make_draft(week_dir: Path, n: int) -> tuple[str, list[str]]:
    """ep<n>-article.md から note の下書きを作り、<週>/note/drafts.json に記録する。"""
    import note_publish
    doc = series_note.episode(week_dir, n)
    url, todo = note_publish.save_draft(doc["title"], doc["body_html"], audio=doc["audio"], cover=doc["cover_image"])
    series_note.remember_draft(week_dir, f"ep{n}", url)
    return url, todo


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--week", default="")
    ap.add_argument("--date", default="", help="今日の日付を指定する（試し用）")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    cfg = (common.load_config().get("series") or {})
    pub = cfg.get("publish") or {}
    if not pub.get("enabled"):
        print("series.publish.enabled: false → 何もしません")
        return
    if a.week:
        pub = {**pub, "week": a.week}
    week, w = week_of(pub)
    week_dir = Path(w.get("dir") or (SERIES / week))
    today = dt.date.fromisoformat(a.date) if a.date else dt.date.today()
    what, n, why = plan(week_dir, w, pub, today)
    print(f"{week} 第{n}回: {what} {why}".replace("第None回: ", ""), flush=True)
    if a.dry_run or what == "none":
        return

    hook = cfg.get("webhook_env") or "DISCORD_WEBHOOK_NOTE"
    title = str(w.get("title") or week)
    if what == "draft":
        try:
            url, todo = make_draft(week_dir, n)
        except Exception as ex:   # noqa: BLE001
            common.post_discord(hook, f"❌ 連載（{title}）第{n}回の下書きを作れませんでした（{str(ex)[:300]}）")
            raise
        common.post_discord(hook, f"📝 連載（{title}）第{n}回の下書きを作りました: {url}\n"
                                  f"確かめてよければ、次の回の時刻に公開します。直すときは note で直してください。"
                            + ("".join(f"\n⚠ {t}" for t in todo) if todo else ""))
        return

    key = read_json(week_dir / "note" / "drafts.json")[f"ep{n}"]
    edit = series_publish.edit_url(key)
    try:
        import note_publish
        url, state = note_publish.publish_with_magazine(edit, title, [])
    except Exception as ex:   # noqa: BLE001
        common.post_discord(hook, f"❌ 連載（{title}）第{n}回を公開できませんでした（{str(ex)[:300]}）\n下書き: {edit}")
        raise
    log = week_dir / "note" / "published_eps.json"
    done = read_json(log)
    done[str(n)] = {"url": url, "date": today.isoformat(), "state": state, "edit": edit}
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(json.dumps(done, ensure_ascii=False, indent=2), encoding="utf-8")
    left = [i for i in range(1, int(w.get("episodes") or 6) + 1) if str(i) not in done]
    common.post_discord(hook, f"📢 連載（{title}）**第{n}回**を公開しました（{state}）\n{url}\n"
                              + (f"残り {len(left)} 本（第{left[0]}回から）" if left else "これで全回の公開が終わりました"))


if __name__ == "__main__":
    main()
