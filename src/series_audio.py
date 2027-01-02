"""週の連載: 自動の回（scripts/run_series.ps1）で台本ができたら、続けて NotebookLM の音声を作る（2026-11-23 本人が決定）。

`.local/series/last_run.json` が今回の起動のあとに書かれていて、status=ok・action=ep のときだけ、
`.claude/skills/series-script/scripts/nlm_episode.py <週のフォルダ> <n> --length long` を動かす（20〜30分）。
結果を last_run.json に足す（series_notify.py が Discord の知らせに載せる）:
  "audio": "ep4-nlm.mp3", "audio_minutes": 22.9   /  失敗したら "audio_error": "理由"
設定 config.yaml の series.audio（false で作らない）。音声の枠（1日5本、学習・ニュース・ギモン深堀りと共通）を1本使う。
できた音声は 10MB 以下に縮めて Discord（series.webhook_env）にも貼る（2026-11-25 本人。note の下書きの音声は公開するまで聴けないため）。
series.audio_discord: false で貼らない。貼れなかったら "audio_post_error" を足す。
音声ができたら、貼る前に Whisper で文字起こしして Claude が台本と照らし、指摘を音声のすぐ下に貼る（2026-12-24 本人。series_listen.py）。
指摘ごとに直し方（切る・記事の補足）の案を作り（2027-01-02 本人。series.audio_cut、series_cut.py）、切った試作の音声と一緒に貼る。本番の音声の差し替えは、本人が案を見てから。
切り取り・記事の補足では足りないとき（needs_remake）は、本人に聞かずに作り直し（series.audio_remake_max 回まで）、指摘の少ないほうを使う（2026-12-26 本人。series.audio_remake）。
ただし長さが大きく違うときは長いほうを使う（2027-01-02 本人。series.audio_remake_short_ratio。台本を多く落とした短い音声は、指摘も少なく見えるため）。

usage: python src/series_audio.py --started <ISO 日時>
"""
import argparse
import os
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import common  # noqa: E402
import podcast_nlm  # noqa: E402
import series_notify  # noqa: E402

SCRIPT = common.ROOT / ".claude" / "skills" / "series-script" / "scripts" / "nlm_episode.py"
REMAKE_UNTIL = dt.timedelta(minutes=100)   # 自動の回が始まってからこれを過ぎたら、次の作り直しを始めない
TIMEOUT = 2 * 3600   # 混んでいて30分待ってやり直すことがあるので長めに


def target(run: dict | None) -> tuple[Path, int] | None:
    """音声を作る回（週のフォルダ, 回）。作らないときは None。"""
    if not run or run.get("status") != "ok" or run.get("action") != "ep" or not run.get("week") or not run.get("episode"):
        return None
    d = common.ROOT / ".local" / "series" / str(run["week"])
    n = int(run["episode"])
    return (d, n) if (d / f"ep{n}-script.md").exists() else None


def parse(out: str) -> tuple[str, float] | None:
    """nlm_episode.py の出力の「saved: <パス> (22.9 分)」から、ファイル名と分。"""
    # 「分」は文字化けしても拾えるようにする（-I では PYTHONIOENCODING が効かず、cp932 で出ることがあった 2026-11-24）
    m = re.search(r"saved:\s*(.+?\.mp3)\s*\(([\d.]+)", out)
    return (Path(m.group(1).strip()).name, float(m.group(2))) if m else None


def post_audio(cfg: dict, mp3: Path, n: int, title: str = "") -> None:
    """音声を 9.5MB 以下に縮めて（<名前>-discord.mp3）、series.webhook_env の Discord に貼る。"""
    ff = shutil.which("ffmpeg") or "ffmpeg"
    small = mp3.with_name(mp3.stem + "-discord.mp3")
    secs = podcast_nlm.compress(mp3, small, 9.5, ff)
    msg = (f"🎧 週の連載 第{n}回{(' ' + title) if title else ''}（約{secs / 60:.0f}分・NotebookLM の音声）\n"
           "-# 読み間違いは「表記:音声の読み|正しい読み」と返信。事実・読み・出来栄えが全部よければ「OK」と返信"
           "（取り消しは「保留」）。OK の付いた回だけ公開します")
    import series_review
    series_review.say(cfg, msg, small)


def tell(cfg: dict, text: str) -> None:
    """音声の結果を Discord に知らせる（2026-12-03 から、知らせは台本ができた時点で先に出すため、音声の失敗はここで言う）。"""
    try:
        import series_review
        series_review.say(cfg, text)
    except Exception as ex:   # noqa: BLE001
        print("Discord に知らせられませんでした:", series_notify.mask(str(ex))[:200])


def stock(d: Path, n: int, run: dict) -> None:
    """note に出す手前まで（記事＋音声の html・json）を <週>/note/ep<n>.* に作り置く（2026-12-03 本人「PC に溜めておく」）。
    公開の日には、読み間違いの追記なども入れて作り直してから出す（series_publish_daily.py）。
    series.stock_note が true のときだけ（2026-12-27 本人「note の記事はスケジュールが来るまで作らない」）。"""
    if not (common.load_config().get("series") or {}).get("stock_note"):
        return
    try:
        import series_note
        doc = series_note.episode(d, n)
        series_note.write_local(d, f"ep{n}", doc)
        run["stocked"] = True
        import series_review
        series_review.post_stock(common.load_config().get("series") or {}, d, n, run.get("audio_minutes"))
    except Exception as ex:   # noqa: BLE001  作り置きができなくても、公開の日に作る
        run["stock_error"] = str(ex)[:300]


def listen(cfg: dict, d: Path, n: int, mp3: Path, run: dict) -> tuple | None:
    """音声を Whisper で文字起こしし、Claude が台本・事実カードと照らす（2026-12-24 本人。src/series_listen.py）。"""
    if not cfg.get("audio_check", True):
        return None
    try:
        import series_listen
        got = series_listen.check(d, n, mp3)
        run["audio_check"] = {k: sum(f["level"] == k for f in got[1]["findings"]) for k in series_listen.LEVELS}
        print(f"文字起こしの確かめ: {run['audio_check']}", flush=True)
        return got
    except Exception as ex:   # noqa: BLE001  確かめられなくても、音声は貼って知らせる
        run["audio_check_error"] = series_notify.mask(str(ex))[:300]
        print("文字起こしの確かめに失敗:", run["audio_check_error"], flush=True)
        return None


def draft(cfg: dict, d: Path, n: int, mp3: Path, checked: tuple | None, run: dict) -> tuple | None:
    """指摘の直し方（切る所・記事の補足・作り直さないと直らない所）を決める（2027-01-02 本人。src/series_cut.py）。
    戻り値は（案, 文字起こしの行）。できなければ None（指摘の数で作り直しを決める）。"""
    run.pop("audio_cut_error", None)
    if not checked or not cfg.get("audio_cut", True):
        return None
    try:
        import series_cut
        rows = json.loads((d / "audio" / f"ep{n}-transcript.json").read_text(encoding="utf-8"))
        p = series_cut.plan(d, n, mp3, checked[1], rows)
        print(f"直し方の案: 切る所 {len(p['cuts'])}・補足 {len(p['notes'])}・作り直しが要る {len(p['remake'])}", flush=True)
        return p, rows
    except Exception as ex:   # noqa: BLE001  案が作れなくても、音声と指摘は貼る
        run["audio_cut_error"] = series_notify.mask(str(ex))[:300]
        print("直し方の案に失敗:", run["audio_cut_error"], flush=True)
        return None


def needs_remake(checked: tuple | None, drafted: tuple | None = None) -> bool:
    """切り取り・補足では足りないか。直し方の案があれば、それで決める（切る・補足で直るなら、指摘が多くても作り直さない）。
    案が無ければ: 「音声を作り直す」の指摘（参考を除く）があるか、直したい・確かめたいが6件以上。"""
    if checked and drafted:
        import series_cut
        return not series_cut.enough(*drafted)
    fs = [f for f in checked[1]["findings"] if f["level"] != "low"] if checked else []
    return len(fs) >= 6 or any(f["fix"] == "音声を作り直す" for f in fs)


def badness(checked: tuple, drafted: tuple | None = None) -> int:
    """指摘の重さ。切り取り・補足で直らない所は重く数える。"""
    return (sum({"high": 3, "mid": 1}.get(f["level"], 0) for f in checked[1]["findings"])
            + 10 * (len(drafted[0]["remake"]) if drafted else 0))


def pick(first: tuple[float, int], second: tuple[float, int], ratio: float) -> tuple[int, str]:
    """2本のどちらを使うか。first・second は（分, 指摘の重さ）。戻り値は（1 か 2, 理由 "length" / "findings"）。
    短いほうが長いほうの (1 - ratio) 倍に届かなければ長いほう。それ以外は指摘の少ないほう（同じなら2本目）。ratio が 0 なら長さを見ない。"""
    a, b = first[0], second[0]
    if ratio > 0 and min(a, b) < max(a, b) * (1 - ratio):
        return (1 if a > b else 2), "length"
    return (2 if second[1] <= first[1] else 1), "findings"


def remade_text(n: int, run: dict) -> str:
    """作り直したことの知らせ。どれを、なぜ使ったか。"""
    ms, use = run.get("audio_remake_minutes") or [], run.get("audio_take", 1)
    head = f"🔁 週の連載 第{n}回は、切り取りと記事の補足では足りなかったので、音声を{max(1, len(ms) - 1)}回作り直しました"
    if len(ms) < 2:
        return head + "が、できなかったので1本目を使います"
    others = "・".join(f"{i}本目 約{m:.0f}分" for i, m in enumerate(ms, 1) if i != use)
    why = "。ほかより長く、台本が落ちていないとみたため" if run.get("audio_pick") == "length" else "。直らない指摘がいちばん少ないため"
    return head + f"（{use}本目の約{ms[use - 1]:.0f}分を使います{why}。ほかは {others}）"


def fix_note(checked: tuple) -> str:
    """作り直しの音声への注文（nlm_episode.py が ep<n>-audio-fix.txt から読む）。間違えた文そのものは渡さない（引っ張られるため）。"""
    out = ["- 【前に作った音声で崩れた所】次の内容は、条件を省かず、強めず、このとおりの意味で話す:"]
    out += [f"  - {f['source'][:200]}" for f in checked[1]["findings"]
            if f["level"] != "low" and f["source"].strip("（）() 。") != "なし"]
    return "\n".join(out) + "\n" if len(out) > 1 else ""


def remake(cfg: dict, d: Path, n: int, got: tuple[str, float], checked: tuple | None, run: dict,
           drafted: tuple | None = None, started: dt.datetime | None = None) -> tuple:
    """切り取り・補足で足りるまで作り直して確かめる（series.audio_remake_max 回まで）。pick で選んだ1本を残す。
    戻り値は（(ファイル名, 分), 確かめの結果, 直し方の案）。どの1本も audio/_old に take<番号>- で残す。"""
    top = int(cfg.get("audio_remake_max") or 1)
    if not cfg.get("audio_remake", True) or not needs_remake(checked, drafted):
        return got, checked, drafted
    old = d / "audio" / "_old"
    old.mkdir(exist_ok=True)

    def files(name: str) -> list[Path]:
        return [d / "audio" / name, d / f"ep{n}-audio-check.md", d / f"ep{n}-transcript.txt", d / "audio" / f"ep{n}-transcript.json"]

    def keep(k: int, name: str) -> None:
        for f in files(name):
            (old / f"take{k}-{f.name}").unlink(missing_ok=True)   # 前に作った同じ番号のものと混ぜない
            if f.exists():
                shutil.copy2(f, old / f"take{k}-{f.name}")

    def back(k: int, name: str) -> None:
        for f in files(name):
            if (old / f"take{k}-{f.name}").exists():
                shutil.copy2(old / f"take{k}-{f.name}", f)

    keep(1, got[0])
    best, use, minutes = (got, checked, drafted), 1, [got[1]]
    ratio = cfg.get("audio_remake_short_ratio")
    fix = d / f"ep{n}-audio-fix.txt"
    for k in range(2, top + 2):
        if not needs_remake(best[1], best[2]):
            break
        if started and dt.datetime.now() - started.replace(tzinfo=None) > REMAKE_UNTIL:   # タスクは3時間で切られる
            run["audio_remake_error"] = "時間が足りないので、これ以上は作り直さない"
            break
        print(f"切り取りと補足では足りないので、音声を作り直す（{k - 1}回目・多くて{top}回）", flush=True)
        new = again = None
        try:
            fix.write_text(fix_note(best[1]), encoding="utf-8")
            new, out = make(d, n)
            if new:
                again = listen(cfg, d, n, d / "audio" / new[0], run)
            else:
                run["audio_remake_error"] = series_notify.mask((out.strip().splitlines() or ["?"])[-1])[:300]
        except (OSError, subprocess.SubprocessError) as ex:   # 作り直せなくても、これまでの1本を使う
            run["audio_remake_error"] = series_notify.mask(str(ex))[:300]
        finally:
            fix.unlink(missing_ok=True)
        if not (new and again):   # 作り直せない・確かめられない → これまでの1本に戻して終わる
            back(use, best[0][0])
            break
        keep(k, new[0])
        minutes.append(new[1])
        cand = (new, again, draft(cfg, d, n, d / "audio" / new[0], again, run))
        won, why = pick((best[0][1], badness(*best[1:])), (new[1], badness(*cand[1:])), 0.2 if ratio is None else float(ratio))
        run["audio_pick"] = why
        if won == 2:
            best, use = cand, k
        else:
            back(use, best[0][0])
    if len(minutes) > 1 or run.get("audio_remake_error"):
        run["audio_remade"], run["audio_take"], run["audio_remake_minutes"] = use > 1, use, minutes
    run.pop("audio_check_error", None)
    run["audio_check"] = {lv: sum(f["level"] == lv for f in best[1][1]["findings"]) for lv in ("high", "mid", "low")}
    return best


def tell_draft(cfg: dict, d: Path, n: int, mp3: Path, drafted: tuple | None, run: dict) -> None:
    """直し方の案から試作を作り、案の一覧と試作の音声を Discord に貼る。本番の音声は変えない（差し替えは本人が案を見てから）。"""
    if drafted:
        try:
            import series_cut
            import series_review
            doc = series_cut.build(d, n, mp3, *drafted)
            run["audio_cut"] = {"cuts": len(doc["cuts"]), "notes": len(doc["notes"]), "remake": len(doc["remake"])}
            if not (doc["cuts"] or doc["notes"] or doc["remake"] or doc["unknown"]):
                return
            series_review.say(cfg, series_cut.message(n, doc), d / f"ep{n}-fix-draft.md")
            if doc["cuts"] and cfg.get("audio_discord", True):
                edit = d / "audio" / "_splice" / f"ep{n}-edit.mp3"
                small = edit.with_name(f"ep{n}-edit-discord.mp3")
                podcast_nlm.compress(edit, small, 9.5, shutil.which("ffmpeg") or "ffmpeg")
                series_review.say(cfg, f"✂️ 連載 第{n}回 切った後の試作の音声（まだ差し替えていません）", small)
            return
        except Exception as ex:   # noqa: BLE001
            run["audio_cut_error"] = series_notify.mask(str(ex))[:300]
    if run.get("audio_cut_error"):
        tell(cfg, f"⚠ 連載 第{n}回は、直し方の案を自動で作れませんでした（{run['audio_cut_error']}）")


def tell_check(cfg: dict, d: Path, n: int, checked: tuple | None, run: dict) -> None:
    """確かめの結果を Discord に貼る。できなかったときも、黙らずに知らせる。"""
    if checked:
        try:
            import series_listen
            series_listen.post(cfg, d, n, *checked)
            return
        except Exception as ex:   # noqa: BLE001
            run["audio_check_error"] = "Discord に貼れない: " + series_notify.mask(str(ex))[:250]
    if run.get("audio_check_error"):
        tell(cfg, f"⚠ 週の連載 第{n}回は、文字起こしの確かめができていません（{run['audio_check_error']}）。音声は耳で確かめてください")


def make(d: Path, n: int) -> tuple[tuple[str, float] | None, str]:
    """nlm_episode.py で音声を1本作る。戻り値は（(ファイル名, 分) か None, 出力）。"""
    p = subprocess.run([sys.executable, "-I", "-X", "utf8", str(SCRIPT), str(d), str(n), "--length", "long"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=TIMEOUT, cwd=str(common.ROOT), env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    out = (p.stdout or "") + (p.stderr or "")
    print(out[-3000:], flush=True)
    return parse(out), out or f"exit {p.returncode}"


def script_title(d: Path, n: int) -> str:
    m = re.search(r"^title:\s*(.+)$", (d / f"ep{n}-script.md").read_text(encoding="utf-8"), re.M)
    return m.group(1).strip() if m else ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--started", required=True)
    a = ap.parse_args()
    cfg = common.load_config().get("series") or {}
    if not cfg.get("audio", True):
        print("series.audio: false → 音声は作らない")
        return
    run = series_notify.read_last(dt.datetime.fromisoformat(a.started))
    t = target(run)
    if t is None:
        print("音声を作る回がない（台本ができていない・準備の日・作るものがない）")
        return
    d, n = t
    print(f"音声を作る: {d.name} 第{n}回", flush=True)
    try:
        got, out = make(d, n)
        if got:
            checked = listen(cfg, d, n, d / "audio" / got[0], run)   # 文字起こしと照合（8分くらい）。失敗しても音声は貼る
            drafted = draft(cfg, d, n, d / "audio" / got[0], checked, run)   # 直し方の案（切る・補足）
            got, checked, drafted = remake(cfg, d, n, got, checked, run, drafted, dt.datetime.fromisoformat(a.started))   # 足りなければ作り直す
            run["audio"], run["audio_minutes"] = got
            if "audio_remade" in run:
                tell(cfg, remade_text(n, run))
            if cfg.get("audio_discord", True):
                try:
                    post_audio(cfg, d / "audio" / got[0], n, script_title(d, n))
                    run["audio_posted"] = True
                except Exception as ex:   # noqa: BLE001  貼れなくても音声はできている
                    run["audio_post_error"] = series_notify.mask(str(ex))[:300]
                    tell(cfg, f"🎧 週の連載 第{n}回の音声はできましたが、Discord に貼れませんでした（{run['audio_post_error']}）")
            tell_check(cfg, d, n, checked, run)
            tell_draft(cfg, d, n, d / "audio" / got[0], drafted, run)
            stock(d, n, run)
        else:
            tail = [ln for ln in out.strip().splitlines() if ln.strip()][-1:] or ["?"]
            run["audio_error"] = tail[0][:300]
    except subprocess.TimeoutExpired:
        run["audio_error"] = f"{TIMEOUT // 60}分で終わらなかった"
    if run.get("audio_error"):
        tell(cfg, f"❌ 週の連載 第{n}回の音声を作れませんでした（{series_notify.mask(run['audio_error'])}）")
    series_notify.LAST.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
