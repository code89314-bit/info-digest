"""ダイジェストの内容から NotebookLM で podcast（音声概要）を作り、Discord に添付する。

使うもの（自宅サーバーのみ。GitHub Actions では動かさない）:
  - notebooklm CLI（notebooklm-py）。ログイン済みであること（`notebooklm login`）
  - ffmpeg（Discord の添付上限 10MB に収まるよう圧縮する）
設定は config.yaml の <区画>.podcast。音声生成の1日上限は、E:\\onco_tekisei の適正使用ガイド用と
同じ台帳（audio_usage.json）で合算して守る（Google 側のアカウント単位の制限を超えないため）。

流れ: 認証確認 → ノート作成 → 資料（記事URL＋原題・原文冒頭の一覧）追加 →
（podcast.summarize: true なら ai_digest が ask で見出し・要約・動向まとめを書かせて投稿）→ 音声生成 →
完成待ち → mp3 ダウンロード → ノート削除 → 圧縮 → Discord に添付。
失敗したら理由を1行だけ Discord に投稿する（ダイジェスト本体の投稿には影響しない）。
"""
import datetime as dt
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

YOMI_FILE = Path(__file__).resolve().parent.parent / "style" / "nlm_yomi.yaml"


def readings_note(path: Path = YOMI_FILE, only_in: str | None = None) -> str:
    """style/nlm_yomi.yaml（表記: よみ）を、音声の指示に付ける1文にする。無ければ空。

    only_in を渡すと、その文章に出てくる言葉の読みだけにする（週の連載は台本が先にあるので、台本に無い言葉は渡さない。
    指示に入れた言葉に音声の中身が引っ張られることがあった 2026-11-24 本人）。"""
    try:
        import yaml
        d = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return ""
    pairs = [f"「{k}」は「{v}」" for k, v in d.items() if k and v and (only_in is None or str(k) in only_in)]
    # 読み方は発音に使うだけ。番組の中で「〜と読みます」と説明・補足させない（2026-11-21 本人）
    return ("\n（制作メモ。番組の中では触れないこと）次の言葉はこの読み方で発音する: " + "、".join(pairs) +
            "。読み方についての説明や補足は、音声の中で一切しない。") if pairs else ""

from common import ROOT, load_state, post_discord, post_discord_file, save_state

SOURCE_WAIT = 600        # 資料1件の取込待ち（秒）
ARTIFACT_WAIT = 2400     # 音声の完成待ち（秒）。15〜20分かかることがある


class PodcastError(Exception):
    pass


def _env(pod: dict) -> dict:
    # NOTEBOOKLM_HEADLESS_REAUTH: Cookie が切れても、保存したブラウザのログインが生きていれば画面なしで取り直す
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8", NOTEBOOKLM_HEADLESS_REAUTH="1")
    extra = os.path.expandvars(pod.get("cli_path_add") or "")
    if extra:
        env["PATH"] = env.get("PATH", "") + os.pathsep + extra
    return env


def _cli(pod: dict, args: list[str], *, parse_json: bool = True, check: bool = True, timeout: int = 900):
    cmd = [pod.get("cli") or "notebooklm", *args]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       stdin=subprocess.DEVNULL, env=_env(pod), timeout=timeout)
    out, err = (p.stdout or "").strip(), (p.stderr or "").strip()
    if p.returncode != 0:
        if check:
            raise PodcastError(f"notebooklm {args[0]} 失敗（{p.returncode}）: {(err or out)[:300]}")
        return None
    if not parse_json:
        return out
    try:
        data = json.loads(out) if out else None
    except json.JSONDecodeError:
        return out
    if isinstance(data, dict) and data.get("error"):
        if check:
            raise PodcastError(f"notebooklm {args[0]}: {data.get('message')}")
        return None
    return data


# ---- 1日上限の台帳（onco_tekisei と共通） ----
def _ledger_path(pod: dict) -> Path | None:
    p = pod.get("ledger")
    return Path(os.path.expandvars(p)) if p else None


def _ledger_load(pod: dict) -> dict:
    p = _ledger_path(pod)
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p else {}
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def used_today(pod: dict) -> int:
    return int(_ledger_load(pod).get(dt.date.today().isoformat(), 0))


def record_use(pod: dict) -> None:
    p = _ledger_path(pod)
    if not p:
        return
    data = _ledger_load(pod)
    today = dt.date.today().isoformat()
    data[today] = int(data.get(today, 0)) + 1
    cutoff = (dt.date.today() - dt.timedelta(days=60)).isoformat()
    p.write_text(json.dumps({d: c for d, c in data.items() if d >= cutoff}, ensure_ascii=False, indent=2),
                 encoding="utf-8")
    _record_time()


# ---- 音声を作った時刻（info-digest の分だけ。Google の上限は約5時間で戻るので、次に作れる時刻の見積もりに使う） ----
TIMES_FILE = ROOT / ".local" / "audio_times.json"


def recent_times(now: dt.datetime | None = None, hours: float = 24) -> list[dt.datetime]:
    now = now or dt.datetime.now()
    try:
        raw = json.loads(TIMES_FILE.read_text(encoding="utf-8"))
        times = [dt.datetime.fromisoformat(t) for t in raw if isinstance(t, str)]
    except (OSError, ValueError):
        return []
    return sorted(t for t in times if now - dt.timedelta(hours=hours) <= t <= now)


def _record_time() -> None:
    now = dt.datetime.now()
    times = recent_times(now, hours=48) + [now]
    try:
        TIMES_FILE.parent.mkdir(parents=True, exist_ok=True)
        TIMES_FILE.write_text(json.dumps([t.isoformat(timespec="seconds") for t in times], indent=2), encoding="utf-8")
    except OSError:
        pass


# ---- NotebookLM ----
def ensure_auth(pod: dict) -> None:
    """使う直前に認証を取り直す。マスタートークン（`notebooklm login --master-token`）があれば
    `auth refresh` でブラウザなしに新しい Cookie を発行できる。"""
    if pod.get("refresh_before_use", True):
        _cli(pod, ["auth", "refresh"], parse_json=False, check=False, timeout=300)
    if _cli(pod, ["list", "--json"], check=False) is not None:
        return
    refresh = pod.get("auth_refresh") or []
    if refresh:
        print("NotebookLM の認証を自動更新します…")
        subprocess.run([os.path.expandvars(a) for a in refresh], env=_env(pod), stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=600)
        if _cli(pod, ["list", "--json"], check=False) is not None:
            return
    raise PodcastError("NotebookLM の認証が切れています（このPCで `notebooklm login --master-token --account <メール>` "
                       "を1回実行してください）")


def _id(data, *keys) -> str | None:
    if not isinstance(data, dict):
        return None
    for k in keys:
        v = data.get(k)
        if isinstance(v, dict) and v.get("id"):
            return v["id"]
        if isinstance(v, str) and v:
            return v
    return None


def source_text(picked: list[dict], title: str) -> str:
    """記事URLが読めなかったときの補助資料: 原題と原文の冒頭（LLMが書いた日本語は入れない）。"""
    lines = [f"# {title}：新着情報の一覧（原文）", ""]
    for p in picked:
        lines += [f"## {p['title']}", f"- 出典: {p['source']}", f"- URL: {p['link']}",
                  f"- 原文の冒頭: {p['summary'][:600]}", ""]
    return "\n".join(lines)


CITE = re.compile(r"\s*\[\d+(?:\s*[,，、-]\s*\d+)*\]")


def strip_citations(text: str) -> str:
    """NotebookLM の回答に付く [1] [2-3] などの引用番号を取り除く。"""
    return CITE.sub("", text or "")


class Notebook:
    """その日のニュース用のノート1冊。記事を読ませて、要約の質問にも音声づくりにも使う。"""

    def __init__(self, pod: dict, picked: list[dict]):
        """picked の記事URLを資料に入れたノートを作る。picked が空なら空のノート（research / add_text で足す）。"""
        self.pod, self.picked, self.nb, self.loaded = pod, picked, None, set()
        ensure_auth(pod)
        title = f"{pod.get('title') or 'ニュース'} {dt.date.today():%Y-%m-%d}"
        self.nb = _id(_cli(pod, ["create", title, "--json"]), "notebook", "id")
        if not self.nb:
            raise PodcastError("ノートを作れませんでした")
        if picked:
            self._add_items(picked, title)

    @classmethod
    def attach(cls, pod: dict, nb_id: str) -> "Notebook":
        """作ってあるノートをつかみ直す（音声をあとで作るとき。Bot を再起動したあとなど）。"""
        self = cls.__new__(cls)
        self.pod, self.picked, self.nb, self.loaded = pod, [], nb_id, set()
        ensure_auth(pod)
        return self

    def research(self, query: str, mode: str = "fast", timeout: int = 1800, fallback: str | None = None,
                 retries: int = 1, wait: float = 60) -> int:
        """NotebookLM のウェブ調査で資料を探して全部取り込む。取り込めた資料の数を返す。

        取り込み（IMPORT_RESEARCH）は Google 側の一時的なサーバーエラーで落ちることがあるので、間をおいてやり直す。
        それでも駄目なら、fallback の検索語でウェブ検索（discover）し、候補を1件ずつ資料に足す。
        """
        err = None
        for attempt in range(retries + 1):
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    q = Path(tmp) / "research.txt"
                    q.write_text(query, encoding="utf-8")
                    _cli(self.pod, ["source", "add-research", "--prompt-file", str(q), "-n", self.nb, "--mode", mode,
                                    "--import-all", "--timeout", str(timeout), "--json"], timeout=timeout * 2 + 120)
                err = None
                break
            except (PodcastError, subprocess.TimeoutExpired) as ex:
                err = ex
                print(f"ウェブ調査の取り込みに失敗（{attempt + 1}回目）: {str(ex)[:200]}")
                if attempt < retries:
                    time.sleep(wait)
        n = self._clean_and_count()
        if err and n < 2 and fallback:
            urls = [c["url"] for c in self.discover(fallback)][:8]
            loaded = self.add_urls(urls) if urls else []
            print(f"ウェブ検索で代わりに資料を足しました: {len(loaded)}/{len(urls)} 件")
            n = self._clean_and_count()
        if err and n == 0:
            raise err if isinstance(err, PodcastError) else PodcastError(f"ウェブ調査がタイムアウト: {err}")
        print(f"NotebookLM ウェブ調査: 資料 {n} 件")
        return n

    def _clean_and_count(self) -> int:
        _cli(self.pod, ["source", "clean", "-n", self.nb, "-y"], parse_json=False, check=False)   # 重複・取込失敗を除く
        srcs = (_cli(self.pod, ["source", "list", "-n", self.nb, "--json"], check=False) or {})
        return len(srcs.get("sources", [])) if isinstance(srcs, dict) else 0

    def add_text(self, title: str, text: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "note.md"
            md.write_text(text, encoding="utf-8")
            _cli(self.pod, ["source", "add", str(md), "-n", self.nb, "--title", title, "--json"], check=False)

    def _add_items(self, picked: list[dict], title: str) -> None:
        pod = self.pod
        srcs = {}
        for i, p in enumerate(picked[: int(pod.get("max_url_sources", 12))]):   # 記事本文を読ませる
            sid = _id(_cli(pod, ["source", "add", p["link"], "-n", self.nb, "--json"], check=False),
                      "source", "source_id", "id")
            if sid:
                srcs[sid] = i
        with tempfile.TemporaryDirectory() as tmp:   # 本文が取れない記事のための補助資料
            md = Path(tmp) / "originals.md"
            md.write_text(source_text(picked, title), encoding="utf-8")
            _cli(pod, ["source", "add", str(md), "-n", self.nb, "--title", f"{title}（原文の一覧）", "--json"],
                 check=False)
        for sid, i in srcs.items():
            if _cli(pod, ["source", "wait", sid, "-n", self.nb, "--timeout", str(SOURCE_WAIT)],
                    parse_json=False, check=False, timeout=SOURCE_WAIT + 60) is not None:
                self.loaded.add(i)
        print(f"NotebookLM: 記事 {len(self.loaded)}/{len(picked)} 件の本文を読み込みました")

    def discover(self, query: str) -> list[dict]:
        """NotebookLM のウェブ検索（1回8秒ほど）。候補の [{url, title, hint}] を返す（資料には入れない）。"""
        data = _cli(self.pod, ["research", "discover", query, "-n", self.nb, "--json"], check=False, timeout=300)
        srcs = data.get("sources", []) if isinstance(data, dict) else []
        return [s for s in srcs if isinstance(s, dict) and s.get("url")]

    def sources(self) -> list[dict]:
        """ノートの資料の [{title, url}]（ファイルやテキストの資料は url が空）。"""
        data = _cli(self.pod, ["source", "list", "-n", self.nb, "--json"], check=False)
        srcs = data.get("sources", []) if isinstance(data, dict) else []
        return [{"title": s.get("title") or "", "url": s.get("url") or ""} for s in srcs if isinstance(s, dict)]

    def add_urls(self, urls: list[str]) -> list[str]:
        """URL を資料に足す。読み込めた URL を返す。"""
        ids = {}
        for u in urls:
            sid = _id(_cli(self.pod, ["source", "add", u, "-n", self.nb, "--json"], check=False),
                      "source", "source_id", "id")
            if sid:
                ids[sid] = u
        return [u for sid, u in ids.items()
                if _cli(self.pod, ["source", "wait", sid, "-n", self.nb, "--timeout", str(SOURCE_WAIT)],
                        parse_json=False, check=False, timeout=SOURCE_WAIT + 60) is not None]

    def ask(self, question: str) -> str:
        with tempfile.TemporaryDirectory() as tmp:   # 長い質問はファイルで渡す（コマンドラインの長さ・文字化け対策）
            q = Path(tmp) / "q.txt"
            q.write_text(question, encoding="utf-8")
            data = _cli(self.pod, ["ask", "--prompt-file", str(q), "-n", self.nb, "--json"], timeout=600)
        answer = data.get("answer", "") if isinstance(data, dict) else str(data or "")
        return strip_citations(answer).strip()

    def audio(self, out_path: Path) -> None:
        pod = self.pod
        args = ["generate", "audio", ((pod.get("instructions") or "").strip() + readings_note(only_in=pod.get("yomi_scope"))).strip(), "-n", self.nb,
                "--format", pod.get("format", "deep-dive"), "--length", pod.get("length", "default"),
                "--language", pod.get("language", "ja"), "--retry", "2", "--json"]
        # 台帳では枠が残っていても、Google が「作りすぎ」（RateLimitError）と断ることがある。間をおいて作り直す
        waits = [int(m) for m in (pod.get("rate_limit_wait_minutes") or [])]
        for i in range(len(waits) + 1):
            try:
                _cli(pod, args, timeout=600)
                break
            except PodcastError as ex:
                if "RateLimit" not in str(ex) or i == len(waits):
                    raise
                print(f"NotebookLM が音声の作成を断りました（RateLimit）。{waits[i]}分後にやり直します")
                time.sleep(waits[i] * 60)
        record_use(pod)   # Google が受け付けた時点で1件消費
        arts = (_cli(pod, ["artifact", "list", "-n", self.nb, "--json"]) or {}).get("artifacts", [])
        audio = [a for a in arts if "audio" in str(a.get("type", "")).lower()]
        if not audio:
            raise PodcastError("音声が生成されませんでした")
        art = audio[-1]["id"]
        _cli(pod, ["artifact", "wait", art, "-n", self.nb, "--timeout", str(ARTIFACT_WAIT)],
             parse_json=False, timeout=ARTIFACT_WAIT + 120)
        # 同じ名前の mp3 が残っていると上書きされず、古い音声のまま「できた」ことになってしまう（2026-11-30）。
        # 先によけておき、ダウンロードできたら消す。できなければ戻す。
        prev = out_path.with_suffix(out_path.suffix + ".prev") if out_path.exists() else None
        if prev is not None:
            prev.unlink(missing_ok=True)
            out_path.replace(prev)
        # ダウンロードは Google 側の一時的な HTTP エラーで落ちることがある（2026-12-18 大腸がん第3回）。
        # 間をおいて取り直す。それでもだめなら、ノートを消さずに残す（消すと、できた音声も枠も無駄になる）。
        for i, wait in enumerate([0, 60, 180, 300]):
            if wait:
                print(f"音声のダウンロードに失敗しました。{wait // 60}分後に取り直します（{i}/3）", flush=True)
                time.sleep(wait)
            try:
                _cli(pod, ["download", "audio", str(out_path), "-a", art, "-n", self.nb], parse_json=False, timeout=900)
                break
            except PodcastError as ex:
                if i == 3:
                    self.keep = True
                    if prev is not None and not out_path.exists():
                        prev.replace(out_path)
                    raise PodcastError(f"{ex}（ノート {self.nb} は消さずに残しました。音声 {art}）") from ex
        if not out_path.exists():
            if prev is not None:
                prev.replace(out_path)
            raise PodcastError("mp3 をダウンロードできませんでした")
        if prev is not None:
            prev.unlink(missing_ok=True)

    def close(self) -> None:
        if getattr(self, "keep", False):   # 音声待ちの列（STOCK）に入れたノートは、あとで作るまで残す
            return
        if self.nb:
            _cli(self.pod, ["delete", "-n", self.nb, "-y"], parse_json=False, check=False)
            self.nb = None


# ---- 圧縮（Discord の添付上限に収める） ----
def duration_sec(path: Path, ffmpeg: str) -> float:
    p = subprocess.run([ffmpeg, "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", p.stderr or "")
    if not m:
        raise PodcastError("音声の長さを読めませんでした")
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


# 24kHz の MP3（MPEG-2）で使えるビットレート。これ以外を指定すると上の値に切り上げられて上限を超える
MP3_RATES = (16, 24, 32, 40, 48, 56, 64)


def bitrate_for(seconds: float, max_mb: float) -> int:
    """max_mb に収まるビットレート（kbps）。声なので 24〜64kbps のモノラルで十分。"""
    kbps = math.floor(max_mb * 8 * 1000 / max(seconds, 1) * 0.97)   # 3% はヘッダ等の余裕
    return max([r for r in MP3_RATES if r <= kbps and r >= 24] or [24])


def compress(src: Path, dst: Path, max_mb: float, ffmpeg: str) -> float:
    secs = duration_sec(src, ffmpeg)
    kbps = bitrate_for(secs, max_mb)
    for rate in [r for r in MP3_RATES if r <= kbps][::-1]:   # 収まらなければ1段ずつ下げる（16kbps まで）
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "24000",
                        "-b:a", f"{rate}k", str(dst)], check=True)
        if dst.stat().st_size <= max_mb * 1e6:
            break
    if dst.stat().st_size > max_mb * 1e6:
        raise PodcastError(f"圧縮しても {dst.stat().st_size / 1e6:.1f}MB で上限 {max_mb}MB を超えます"
                           f"（{secs / 60:.0f}分）。podcast.length を short にしてください")
    return secs


def _out_paths(pod: dict) -> tuple[Path, Path]:
    out_dir = ROOT / (pod.get("out_dir") or ".local/podcasts")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M")
    prefix = pod.get("file_prefix", "podcast")
    return out_dir / f"{prefix}-{stamp}.mp3", out_dir / f"{prefix}-{stamp}-discord.mp3"


def _post_audio(pod: dict, raw: Path, small: Path, *, webhook: str, username: str, avatar_url: str | None,
                day: dt.date | None = None, note: str = "") -> float:
    ffmpeg = pod.get("ffmpeg") or shutil.which("ffmpeg") or "ffmpeg"
    secs = compress(raw, small, float(pod.get("max_mb", 9.5)), ffmpeg)
    post_discord_file(webhook, small, username=username, avatar_url=avatar_url,
                      content=f"🎧 **{pod.get('label') or '今日のニュース podcast'}**"
                              f"（{(day or dt.date.today()):%m/%d}・約{round(secs / 60)}分・NotebookLM）" + note)
    print(f"podcast を投稿しました: {small.name}")
    for old in sorted(raw.parent.glob("*.mp3"))[:-int(pod.get("keep_files", 20))]:   # 古いものは消す
        old.unlink(missing_ok=True)
    return secs


# ---- 音声待ちの列（定時の番組の分。Google に断られたら、Bot の qa_bot.try_stock が1時間おきにやり直す） ----
STOCK = "audio_stock"   # <state>/audio_stock.json の items


def _retry_cfg() -> dict:
    try:
        from common import load_config
        return load_config().get("qa_bot") or {}
    except Exception:   # noqa: BLE001
        return {}


def stock_items() -> list[dict]:
    return load_state(STOCK).get("items") or []


def stock_add(notebook: Notebook, pod: dict, *, webhook: str, username: str, avatar_url: str | None,
              now: dt.datetime | None = None) -> dict:
    """断られた音声を列に入れる（ノートは残す）。入れた項目を返す。"""
    now = (now or dt.datetime.now()).replace(microsecond=0)
    cfg = _retry_cfg()
    notebook.keep = True
    item = {"id": f"{pod.get('file_prefix', 'podcast')}-{now:%Y%m%d-%H%M}", "nb": notebook.nb,
            "pod": {**pod, "rate_limit_wait_minutes": []}, "webhook": webhook, "username": username,
            "avatar_url": avatar_url, "day": now.date().isoformat(), "first_fail": now.isoformat(),
            "retry_at": (now + dt.timedelta(minutes=int(cfg.get("rate_limit_retry_minutes", 60)))).isoformat(),
            "give_up": (now + dt.timedelta(hours=float(cfg.get("rate_limit_give_up_hours", 6)))).isoformat()}
    state = load_state(STOCK)
    state["items"] = (state.get("items") or []) + [item]
    save_state(STOCK, state)
    return item


def stock_update(item_id: str, **kw) -> None:
    state = load_state(STOCK)
    for it in state.get("items") or []:
        if it["id"] == item_id:
            it.update(kw)
    save_state(STOCK, state)


def stock_remove(item_id: str) -> None:
    state = load_state(STOCK)
    state["items"] = [it for it in state.get("items") or [] if it["id"] != item_id]
    save_state(STOCK, state)


def stock_make(item: dict) -> Path:
    """列の音声を作って Discord に貼り、ノートを消す。断られたら PodcastError（RateLimit）のまま上げる（ノートは残す）。"""
    pod = item["pod"]
    nb = Notebook.attach(pod, item["nb"])
    raw, small = _out_paths(pod)
    nb.audio(raw)
    nb.close()
    _post_audio(pod, raw, small, webhook=item["webhook"], username=item["username"], avatar_url=item.get("avatar_url"),
                day=dt.date.fromisoformat(item["day"]),
                note=f"\n-# {item['first_fail'][11:16]} に NotebookLM に断られたので、{dt.datetime.now():%H:%M} に作り直しました")
    return raw


def stock_give_up(item: dict, why: str) -> None:
    try:
        Notebook.attach(item["pod"], item["nb"]).close()
    except Exception:   # noqa: BLE001
        pass
    post_discord(item["webhook"], username=item["username"], avatar_url=item.get("avatar_url"),
                 content=f"🎧 {item['day'][5:].replace('-', '/')} の podcast は作れませんでした: {why}")


def run(picked: list[dict], pod: dict, *, webhook: str, username: str, notebook: Notebook | None = None,
        avatar_url: str | None = None, before_post=None) -> Path | None:
    """podcast を作って添付する。notebook を渡せば要約に使ったノートをそのまま使う（最後に削除）。

    どこで失敗してもダイジェスト本体には影響させない。作れたら圧縮前の mp3 のパスを返す（note に貼る用）。
    before_post: Discord に最初に書き込む直前に1回だけ呼ぶ（投稿の時刻まで待つ・先に要点を出す など）。
    """
    try:
        return _run(picked, pod, webhook=webhook, username=username, notebook=notebook, avatar_url=avatar_url,
                    before_post=before_post)
    finally:
        if notebook:
            notebook.close()


def _run(picked: list[dict], pod: dict, *, webhook: str, username: str, notebook: Notebook | None,
         avatar_url: str | None = None, before_post=None) -> Path | None:
    pending = [before_post] if before_post else []

    def ready() -> None:   # 最初の投稿の前に1回だけ
        while pending:
            pending.pop()()

    if os.environ.get("DRY_RUN") == "1":
        print(f"---- DRY_RUN (podcast) ---- {len(picked)}件から NotebookLM で音声を作る予定（実行はしない）")
        return
    limit = int(pod.get("daily_limit", 3))
    if used_today(pod) >= limit:
        ready()
        post_discord(webhook, username=username, avatar_url=avatar_url,
                     content=f"🎧 今日の podcast は作りませんでした（NotebookLM の音声は1日{limit}本まで。上限に達しています）")
        return
    raw, small = _out_paths(pod)
    # 断られたらその場では待たず、音声待ちの列（STOCK）に入れて Bot が1時間おきにやり直す（2026-11-28 本人）
    stock = bool(pod.get("rate_limit_stock", True))
    try:
        print("podcast を作成中（NotebookLM、15〜20分かかることがあります）…")
        own = notebook is None
        if own:
            notebook = Notebook(pod, picked)
        try:
            if stock:
                notebook.pod = {**notebook.pod, "rate_limit_wait_minutes": []}
            try:
                notebook.audio(raw)
            except PodcastError as ex:
                if not (stock and "RateLimit" in str(ex)):
                    raise
                item = stock_add(notebook, pod, webhook=webhook, username=username, avatar_url=avatar_url)
                ready()
                post_discord(webhook, username=username, avatar_url=avatar_url,
                             content=f"🎧 NotebookLM に音声の作成を断られました（Google 側の回数制限）。"
                                     f"{item['retry_at'][11:16]} から1時間おきにやり直して、できたらここに貼ります"
                                     f"（{item['give_up'][11:16]} まで）")
                print(f"NotebookLM が音声の作成を断りました（RateLimit）。音声待ちの列に入れました: {item['id']}")
                return None
        finally:
            if own:
                notebook.close()
        ready()
        _post_audio(pod, raw, small, webhook=webhook, username=username, avatar_url=avatar_url)
        return raw
    except Exception as ex:   # noqa: BLE001  音声は「おまけ」。失敗理由だけ伝える
        print("podcast 失敗:", ex)
        why = str(ex)[:300]
        if "RateLimit" in why:
            waits = pod.get("rate_limit_wait_minutes") or []
            why = ("NotebookLM が音声の作成を断りました（Google 側の回数制限）"
                   + (f"。{'・'.join(f'{m}分' for m in waits)}待ってやり直しても駄目でした" if waits else ""))
        ready()
        post_discord(webhook, username=username, avatar_url=avatar_url, content=f"🎧 今日の podcast は作れませんでした: {why}")
