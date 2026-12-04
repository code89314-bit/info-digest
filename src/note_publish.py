"""note に週刊号を「下書き保存」する（週刊号・疑問深堀りは公開しない。最終確認と公開はユーザーが手で行う。
保険の号は 2026-12-04 から自動で公開する: publish_draft）。

note には公式の投稿APIが無いので、Playwright で note 専用のブラウザ（プロファイル）を操作する。
ログインは最初に1回だけ手で行い（--login）、ログイン状態はこのプロファイル（.local/note_profile）に残す。
ふだん使いの Chrome のログイン情報・Cookie には触らない。save_draft が押すのは「下書き保存」だけ。
「公開に進む」「投稿する」を押すのは save_and_publish（毎日のニュース note_daily.py。2026-11-13 に本人が自動公開を決定）、
publish_with_magazine（週の連載）、publish_draft（保険の号。2026-12-04 本人が自動公開を決定）。

準備（1回だけ）:
    .venv\\Scripts\\python.exe -m playwright install chromium
    .venv\\Scripts\\python.exe src\\note_publish.py --login     ← 開いたブラウザで note にログイン
使い方:
    python src/note_publish.py --check                          ログインが生きているか
    python src/note_publish.py --draft .local/note_drafts/2026-W43.json   保存済みの号を下書き保存
    python src/note_publish.py --draft <同上> --finish <編集画面のURL>    保存済みの下書きに目次・音声だけ入れる
note のエディタは画面なし（headless）だと読み込みが終わらないため、ブラウザの画面を出して操作する。
（ふだんは note_weekly.py が下書きを作ったあとに自動で呼ぶ）
"""
import contextlib
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

from common import ROOT

PROFILE = ROOT / ".local" / "note_profile"
NEW_URL = "https://note.com/notes/new"
LOGIN_URL = "https://note.com/login"


class NeedLogin(Exception):
    pass


def _context(p, headless: bool):
    PROFILE.mkdir(parents=True, exist_ok=True)
    return p.chromium.launch_persistent_context(str(PROFILE), headless=headless, locale="ja-JP",
                                                viewport={"width": 1280, "height": 900})


def _shot(page, name: str) -> Path:
    """失敗したときの画面を残す（原因を調べるため）。"""
    out = ROOT / ".local" / "logs" / f"note_publish-{name}-{dt.datetime.now():%Y%m%d-%H%M%S}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        page.screenshot(path=str(out), full_page=True)
    except Exception:   # noqa: BLE001
        pass
    return out


def login(timeout_min: int = 15) -> None:
    """画面ありのブラウザで note のログイン画面を開き、ユーザーがログインするのを待つ。"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = _context(p, headless=False)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(LOGIN_URL)
        print(f"開いたブラウザで note にログインしてください（{timeout_min}分待ちます）…")
        end = time.time() + timeout_min * 60
        while time.time() < end:
            time.sleep(3)
            pages = [pg for pg in ctx.pages if not pg.is_closed()]
            if not pages:   # ユーザーがブラウザを閉じた
                break
            if any("note.com" in pg.url and "/login" not in pg.url for pg in pages):
                time.sleep(3)   # ログイン直後の Cookie の保存を待つ
                break
        try:
            ctx.close()
        except Exception:   # noqa: BLE001  閉じられていても構わない
            pass
    print("ログインできたか確認します…")
    print("ログインしました（.local/note_profile に保存）" if check() else
          "ログインを確認できませんでした。もう一度 --login を実行してください")


def check(headless: bool = True) -> bool:
    """ログインが生きているか（ログイン済みなら、ログイン画面を開いてもトップへ戻される）。"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = _context(p, headless)
        page = ctx.new_page()
        try:
            page.goto(LOGIN_URL, wait_until="domcontentloaded")
            page.wait_for_timeout(5000)
            return "/login" not in page.url
        finally:
            ctx.close()


# note のエディタ（ProseMirror）に HTML を「貼り付け」として渡す（見出し・太字・リンク・箇条書きが残る）
PASTE_JS = """(html) => {
  const el = document.querySelector('.ProseMirror[contenteditable="true"]');
  if (!el) return false;
  el.focus();
  const dt = new DataTransfer();
  dt.setData('text/html', html);
  dt.setData('text/plain', html.replace(/<[^>]+>/g, ''));
  el.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
  return true;
}"""


def _press_save(page) -> None:
    """押すのは「下書き保存」だけ（公開・投稿のボタンには触らない）。"""
    save = page.get_by_role("button", name="下書き保存").first
    save.wait_for(timeout=30000)
    save.click()
    page.wait_for_timeout(5000)


TOC_MARK = "ここに note の目次を挿入"
AUDIO_MARK = "ここに音声ファイル"


def _empty_line_at(page, mark: str, after_heading: str | None = None) -> bool:
    """mark を含む段落の文字を消して空行にし、カーソルをそこに置く（「＋」メニューは空行にだけ出る）。

    mark が無ければ、after_heading を含む大見出しの後ろの空行を使う。
    """
    para = page.locator(".ProseMirror p", has_text=mark).first
    if para.count() == 0 and after_heading:
        para = page.locator(f"xpath=//div[contains(@class,'ProseMirror')]/h2[contains(., '{after_heading}')]"
                            "/following-sibling::p[normalize-space(.)=''][1]").first
        if para.count() == 0:
            return False
        para.scroll_into_view_if_needed()
        para.click()
        page.wait_for_timeout(800)
        return True
    if para.count() == 0:
        return False
    para = para.element_handle()   # 固定する（locator のままだと、文字を消したあと次の位置メモの段落を指してしまう）
    para.scroll_into_view_if_needed()
    para.click()
    # 段落の中身をまるごと選んで消す（End / Shift+Home だと折り返した1行分しか選べない）
    para.evaluate("""p => { const r = document.createRange(); r.selectNodeContents(p);
                         const s = window.getSelection(); s.removeAllRanges(); s.addRange(r); }""")
    page.wait_for_timeout(300)
    page.keyboard.press("Delete")
    page.wait_for_timeout(800)
    left = para.evaluate("p => p.isConnected ? p.innerText : ''").strip()   # エディタが段落を作り直したら消えている
    if mark in left:
        raise RuntimeError(f"位置メモを消しきれませんでした: {left[:30]}")
    return True


def _open_menu_item(page, label: str) -> None:
    """空行の「＋」（メニューを開く）から項目を選ぶ。

    サイドバーにも同じ名前のボタン（画像・音声など）があるので、**メニューの箱の中だけ**で探す。
    箱は「有料エリア指定」（メニューにしかない項目）を含むいちばん内側の div。
    2026-11-30 まで項目の class 名（styled-components の自動生成）で探しており、「目次」だけ取れずに
    毎回失敗していた。class 名に頼らない形に変えた。"""
    anchor = page.get_by_role("button", name="有料エリア指定", exact=True)
    for i in range(2):   # 新しい記事のあとは「AIと構成づくり」の吹き出しが出ていて、1回目が空振りすることがある
        page.keyboard.press("Escape")
        page.get_by_role("button", name="メニューを開く").first.click()
        page.wait_for_timeout(1200)
        try:
            anchor.last.wait_for(timeout=10000 if i == 0 else 20000)
            break
        except Exception:   # noqa: BLE001
            if i:
                raise
            page.wait_for_timeout(1500)
    menu = page.locator("div").filter(has=anchor).last
    item = menu.get_by_role("button", name=label, exact=True).last
    item.wait_for(timeout=20000)
    item.click()
    page.wait_for_timeout(1500)


EMPTY_QUOTES = """() => Array.from(document.querySelectorAll('.ProseMirror > figure'))
  .filter(f => f.querySelector('blockquote') && !f.innerText.trim()).length"""


def _remove_empty_quotes(page) -> int:
    """貼り付けで残った空の引用ブロックを消す（中の空行で Backspace を1回。2回押すと前の段落の文字が消える）。"""
    n = 0
    for _ in range(5):
        before = page.evaluate(EMPTY_QUOTES)
        if not before:
            break
        page.locator(".ProseMirror > figure:not(:has(img)) blockquote p").first.click()
        page.wait_for_timeout(500)
        page.keyboard.press("Backspace")
        page.wait_for_timeout(500)
        if page.evaluate(EMPTY_QUOTES) >= before:
            raise RuntimeError("空の引用ブロックが消えませんでした")
        n += 1
    return n


def set_cover(page, path: str) -> None:
    """記事のトップ画像（見出し画像）をアップロードする（タイトルの上の「画像を追加」→ 画像をアップロード → 保存）。"""
    page.get_by_role("button", name="画像を追加").first.click()
    page.wait_for_timeout(1000)
    with page.expect_file_chooser(timeout=15000) as fc:
        page.get_by_text("画像をアップロード").first.click()
    fc.value.set_files(path)
    page.wait_for_timeout(4000)   # 切り抜き画面に画像が読み込まれるのを待つ（早く押すと効かない）
    cancel = page.get_by_role("button", name="キャンセル", exact=True).last
    cancel.wait_for(timeout=60000)
    for _ in range(3):            # 切り抜き画面の「保存」。閉じなければ押し直す
        page.get_by_role("button", name="保存", exact=True).last.click()
        try:
            cancel.wait_for(state="hidden", timeout=30000)
            break
        except Exception:   # noqa: BLE001
            page.wait_for_timeout(2000)
    else:
        page.keyboard.press("Escape")   # 開いたままだと「下書き保存」が押せないので閉じる
        raise RuntimeError("トップ画像の切り抜き画面が閉じませんでした")
    page.wait_for_timeout(3000)


def finish(page, audio: dict | list[dict] | None, cover: str | None = None) -> list[str]:
    """本文を入れたあとの仕上げ: トップ画像・空の引用を消す・目次・音声。できなかったことを返す（下書きは残す）。

    audio を list で渡すと、本文の位置メモ（AUDIO_MARK）に上から順に1つずつ貼る（週の連載の「まとめて聴く」）。"""
    todo = []
    if cover:
        try:
            set_cover(page, cover)
        except Exception as ex:   # noqa: BLE001
            todo.append(f"トップ画像を入れられませんでした（手で: {cover}）（{str(ex)[:80]}）")
    try:
        _remove_empty_quotes(page)
    except Exception as ex:   # noqa: BLE001
        todo.append(f"空の引用ブロックを消せませんでした（{str(ex)[:80]}）")
    try:
        if _empty_line_at(page, TOC_MARK):
            _open_menu_item(page, "目次")
    except Exception as ex:   # noqa: BLE001
        todo.append(f"目次を入れられませんでした（{str(ex)[:80]}）")
    for audio in ([] if not audio else audio if isinstance(audio, list) else [audio]):   # 1つ、または複数（連載のまとめ）
        if not audio.get("path"):
            continue
        try:
            if not _empty_line_at(page, AUDIO_MARK, audio.get("heading") or "音声版"):
                raise RuntimeError("音声の位置メモが見つかりません")
            _open_menu_item(page, "音声")
            page.locator('input[type=file][accept*="audio"]').last.set_input_files(audio["path"])
            dialog = page.get_by_text("音声の投稿", exact=True)
            dialog.wait_for(timeout=120000)
            if audio.get("cover"):
                page.locator('input[type=file][accept*="image"]').last.set_input_files(audio["cover"])
                page.wait_for_timeout(3000)
            page.locator("label", has_text="タイトル").locator("xpath=following::input[1]").fill(audio.get("title", ""))
            page.locator("label", has_text="作者").locator("xpath=following::input[1]").fill(audio.get("author", ""))
            page.get_by_role("button", name="保存", exact=True).click()
            dialog.wait_for(state="detached", timeout=600000)   # アップロードが終わるとダイアログが閉じる
            page.wait_for_timeout(3000)
        except Exception as ex:   # noqa: BLE001
            todo.append(f"音声を埋め込めませんでした（手で貼ってください: {audio['path']}）（{str(ex)[:80]}）")
    return todo


def save_draft(title: str, body_html: str, *, audio: dict | None = None, cover: str | None = None,
               headless: bool = False, edit_url: str | None = None) -> tuple[str, list[str]]:
    """新しい記事にタイトルと本文を入れ、仕上げ（目次・音声）をして「下書き保存」する。公開はしない。

    edit_url を渡すと、その下書きを開いて仕上げだけ行う。戻り値は（編集画面のURL, できなかったこと）。
    """
    with _profile_lock():
        url, todo, _ = _save_draft(title, body_html, audio=audio, cover=cover, headless=headless, edit_url=edit_url)
        return url, todo


def save_and_publish(title: str, body_html: str, *, audio: dict | None = None, cover: str | None = None,
                     headless: bool = False, publish_tags: list[str] | None = None) -> tuple[str, list[str], bool]:
    """下書き保存までは save_draft と同じ。publish_tags を渡すと、仕上げがすべてできたときだけ公開する
    （毎日のニュース note_daily.py だけが使う）。戻り値は（URL, できなかったこと, 公開したか）。"""
    with _profile_lock():
        return _save_draft(title, body_html, audio=audio, cover=cover, headless=headless, edit_url=None,
                           publish_tags=publish_tags)


def _open_publish(page) -> None:
    """編集画面の「公開に進む」→ 公開設定の画面。headless では画面が移らない（2026-11-25）ので、ブラウザを表示して使う。"""
    page.keyboard.press("Escape")   # 「AIと構成づくり…」の吹き出しを閉じる
    page.get_by_role("button", name="公開に進む").first.click()
    page.wait_for_url("**/publish/**", timeout=60000)
    page.wait_for_timeout(4000)


def _add_tags(page, tags: list[str]) -> None:
    box = page.get_by_placeholder("ハッシュタグを追加する").first
    box.wait_for(timeout=30000)
    for t in tags:
        box.click()
        box.fill(str(t).lstrip("#"))
        page.wait_for_timeout(700)
        box.press("Enter")
        page.wait_for_timeout(1000)


def add_to_magazine(page, magazine: str) -> str:
    """公開設定の画面の「記事の追加 → マガジン」で、名前に magazine を含むマガジンの「追加」を押す（2026-11-25 本人）。
    "added"（今回追加）/ "already"（追加済）を返す。見つからなければ RuntimeError。"""
    tab = page.get_by_role("checkbox", name="マガジン", exact=True).first
    if tab.count() and tab.get_attribute("aria-checked") != "true":
        tab.click()
        page.wait_for_timeout(1500)
    btn = page.locator("div", has_text=magazine).filter(has=page.get_by_role("button", name=re.compile(r"^追加")))         .last.get_by_role("button", name=re.compile(r"^追加")).first
    try:
        btn.wait_for(timeout=15000)
    except Exception as ex:   # noqa: BLE001
        raise RuntimeError(f"マガジン「{magazine}」が公開設定の画面に見つかりません") from ex
    if btn.inner_text().strip() == "追加済":
        return "already"
    btn.click()
    for _ in range(10):
        page.wait_for_timeout(1000)
        if btn.inner_text().strip() == "追加済":
            return "added"
    raise RuntimeError(f"マガジン「{magazine}」の「追加」が「追加済」になりませんでした")


def _press_post(page) -> str:
    """公開設定の画面で「投稿する」（下書き）か「更新する」（公開済み）を押し、公開後のURLを返す。"""
    post = page.get_by_role("button", name=re.compile(r"^(投稿する|更新する)$")).first
    post.click()
    end = time.time() + 120
    while time.time() < end and "/publish/" in page.url:   # 投稿が終わると記事のページへ移る
        # 「5日連続投稿！」などのお祝いの画面が出ると、公開できていても記事のページへ移らない（2026-11-20）
        if page.get_by_text("記事が公開されました").count():
            _shot(page, "published")
            return published_url(page.url)
        page.wait_for_timeout(2000)
    if "/publish/" in page.url:
        raise RuntimeError("「投稿する」のあと画面が変わりませんでした（公開されたか note で確認してください）")
    page.wait_for_timeout(3000)
    return page.url


def _press_publish(page, tags: list[str]) -> str:
    """「公開に進む」→ ハッシュタグを入れる → 「投稿する」。記事タイプ（無料）などの設定は触らない。公開後のURLを返す。"""
    _open_publish(page)
    _add_tags(page, tags)
    _shot(page, "publish-settings")
    return _press_post(page)


def publish_with_magazine(edit_url: str, magazine: str, tags: list[str] | None = None,
                          dry_run: bool = False) -> tuple[str, str]:
    """下書き（または公開済み）の記事を公開し、マガジンに追加する（週の連載。本人が確かめてから使う）。
    公開済みの記事なら「更新する」でマガジンへの追加だけになる。dry_run なら押さずに状態だけ返す。
    戻り値は（記事のURL, マガジンの状態 "added"/"already"/"dry-run: …"）。"""
    from playwright.sync_api import sync_playwright
    with _profile_lock(), sync_playwright() as p:
        ctx = _context(p, False)
        page = ctx.new_page()
        try:
            page.goto(edit_url, wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
            if "/login" in page.url:
                raise NeedLogin("note のログインが切れています（このPCで `python src/note_publish.py --login`）")
            _open_publish(page)
            if tags:
                _add_tags(page, tags)
            if dry_run:
                btn = page.locator("div", has_text=magazine).filter(
                    has=page.get_by_role("button", name=re.compile(r"^追加"))).last.get_by_role(
                    "button", name=re.compile(r"^追加")).first
                state = btn.inner_text().strip() if btn.count() else "マガジンが見つからない"
                post = page.get_by_role("button", name=re.compile(r"^(投稿する|更新する)$")).first.inner_text()
                return edit_url, f"dry-run: マガジン={state}・ボタン={post}"
            state = add_to_magazine(page, magazine)
            _shot(page, "publish-magazine")
            return _press_post(page), state
        except NeedLogin:
            raise
        except Exception as ex:
            raise RuntimeError(f"{ex}（画面: {_shot(page, 'publish-magazine-error')}）") from ex
        finally:
            ctx.close()


def _choose_free_line(page, free_before: str) -> None:
    """試し読みエリアの画面で、free_before の文字を含む段落の直前の「ラインをこの場所に変更」を押す
    （そこより上が誰でも読める部分、下がメンバーだけ）。"""
    mark = page.get_by_text(free_before, exact=False).first
    mark.wait_for(timeout=30000)
    my = mark.bounding_box()["y"]
    btns = page.get_by_role("button", name="ラインをこの場所に変更")
    best = None
    for i in range(btns.count()):
        box = btns.nth(i).bounding_box()
        if box and box["y"] < my:
            best = btns.nth(i)
    if best is None:
        raise RuntimeError(f"試し読みのラインを引く場所が見つかりません（「{free_before}」の前）")
    best.scroll_into_view_if_needed()
    best.click()
    page.wait_for_timeout(2000)


def publish_draft(edit_url: str, *, magazine: str = "", plan: str = "", free_before: str = "",
                  tags: list[str] | None = None, dry_run: bool = False) -> tuple[str, str]:
    """下書きを公開する（保険の号の自動公開。2026-12-04 本人が決定）。
    magazine: 名前にこれを含むマガジンに追加。plan: メンバーシップの「プラン限定公開」でこのプランに追加し、
    free_before の文字を含む段落の前に試し読みのラインを引く（ラインより上だけ誰でも読める）。
    記事タイプ（無料/有料）は触らない。戻り値は（記事のURL, 状態のメモ）。dry_run なら投稿の直前で止める。"""
    from playwright.sync_api import sync_playwright
    with _profile_lock(), sync_playwright() as p:
        ctx = _context(p, False)
        page = ctx.new_page()
        try:
            page.goto(edit_url, wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
            if "/login" in page.url:
                raise NeedLogin("note のログインが切れています（このPCで `python src/note_publish.py --login`）")
            _open_publish(page)
            if tags:
                _add_tags(page, tags)
            notes = []
            if magazine:
                notes.append("マガジン=" + add_to_magazine(page, magazine))
            if plan:
                tab = page.get_by_role("checkbox", name="メンバーシップ", exact=True).first
                if tab.get_attribute("aria-checked") != "true":
                    tab.click()
                    page.wait_for_timeout(1500)
                row = page.locator("div", has_text=plan).filter(has=page.get_by_role("button", name=re.compile(r"^追加"))).last
                btn = row.get_by_role("button", name=re.compile(r"^追加")).first
                btn.wait_for(timeout=15000)
                if btn.inner_text().strip() != "追加済":
                    btn.click()
                    page.wait_for_timeout(2000)
                if btn.inner_text().strip() != "追加済":
                    raise RuntimeError(f"メンバーシップの「{plan}」に追加できませんでした")
                notes.append(f"{plan}限定")
                area = page.get_by_role("button", name="試し読みエリアを設定")
                if area.count() and area.first.is_visible():
                    area.first.click()
                    page.wait_for_timeout(5000)
                    if not free_before:
                        raise RuntimeError("試し読みのラインの場所（free_before）がありません")
                    _choose_free_line(page, free_before)
                    notes.append(f"試し読み=「{free_before}」の前まで")
            _shot(page, "publish-draft")
            if dry_run:
                return edit_url, "dry-run: " + "・".join(notes)
            return _press_post(page), "・".join(notes) or "無料で公開"
        except NeedLogin:
            raise
        except Exception as ex:
            raise RuntimeError(f"{ex}（画面: {_shot(page, 'publish-draft-error')}）") from ex
        finally:
            ctx.close()


YOMI_HEAD = "【今日の読み間違え】"
CARET_END = """e => { e.focus && e.focus(); const r = document.createRange(); r.selectNodeContents(e); r.collapse(false);
                   const s = window.getSelection(); s.removeAllRanges(); s.addRange(r); }"""


def _yomi_spot(page):
    """読み間違いの欄を書く場所:（要素, 欄の見出しも書くか, 新しい段落を作るか）。
    欄があればその段落の終わり。無ければ「音声」の大見出しの次の段落（毎日のニュースのおことわり）の終わり、
    見出しのすぐ後ろが音声なら見出しの終わりに新しい段落。"""
    head = page.locator(".ProseMirror p", has_text=YOMI_HEAD).first
    if head.count():
        return head, False, False
    h2 = page.locator(".ProseMirror h2", has_text="音声").first
    if not h2.count():
        raise RuntimeError("「音声」の見出しが本文に見つかりません")
    nxt = h2.locator("xpath=following-sibling::*[1]")
    if nxt.count() and nxt.evaluate("e => e.tagName") == "P" and nxt.inner_text().strip():
        return nxt, True, False
    return h2, True, True


def add_yomi_errata(edit_url: str, line: str, word: str, dry_run: bool = False) -> str:
    """記事の「【今日の読み間違え】」の欄に line を1行足す（欄が無ければ作る。2026-11-26 本人）。
    公開済みの記事は「公開に進む」→「更新する」、下書きは「下書き保存」。
    戻り値: "updated" / "saved" / "already"（word がもう欄にある）/ dry_run なら "dry-run: …"（何も押さない・書かない）。"""
    import requests
    from playwright.sync_api import sync_playwright
    key = re.search(r"/notes/(n[0-9a-z]+)", edit_url).group(1)
    status = ((requests.get(f"https://note.com/api/v3/notes/{key}", timeout=30).json().get("data") or {})
              .get("status"))
    with _profile_lock(), sync_playwright() as p:
        ctx = _context(p, False)   # 公開の画面は headless では移らない
        page = ctx.new_page()
        try:
            page.goto(edit_url, wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
            if "/login" in page.url:
                raise NeedLogin("note のログインが切れています（このPCで `python src/note_publish.py --login`）")
            page.locator('.ProseMirror[contenteditable="true"]').first.wait_for(timeout=60000)
            page.keyboard.press("Escape")
            el, with_head, new_para = _yomi_spot(page)
            if not with_head and re.search(rf"(^|\n){re.escape(word)}\s*[:：]", el.inner_text()):
                return "already"
            if dry_run:
                return (f"dry-run: 状態={status}・書く場所={el.evaluate('e => e.tagName')}「{el.inner_text()[:30]}」"
                        f"・見出しも={with_head}・新しい段落={new_para}")
            el = el.element_handle()
            el.scroll_into_view_if_needed()
            el.click()
            el.evaluate(CARET_END)
            page.wait_for_timeout(300)
            texts = ([YOMI_HEAD] if with_head else []) + [line]
            for i, t in enumerate(texts):
                page.keyboard.press("Enter" if new_para and i == 0 else "Shift+Enter")
                page.wait_for_timeout(300)
                page.keyboard.insert_text(t)
                page.wait_for_timeout(300)
            page.wait_for_timeout(1000)
            if not page.locator(".ProseMirror", has_text=line).count():
                raise RuntimeError("本文に書けませんでした")
            _shot(page, "yomi-errata")
            if status == "published":
                _open_publish(page)
                _press_post(page)
                return "updated"
            _press_save(page)
            return "saved"
        except NeedLogin:
            raise
        except Exception as ex:
            raise RuntimeError(f"{ex}（画面: {_shot(page, 'yomi-errata-error')}）") from ex
        finally:
            ctx.close()


def published_url(edit_url: str) -> str:
    """編集画面のURL（editor.note.com/notes/<記事のキー>/…）から、公開した記事のURLを note に聞く。
    聞けなければ編集画面のURLのまま。"""
    m = re.search(r"/notes/(n[0-9a-z]+)", edit_url)
    if not m:
        return edit_url
    try:
        import requests
        r = requests.get(f"https://note.com/api/v3/notes/{m.group(1)}", timeout=30)
        return (r.json().get("data") or {}).get("note_url") or edit_url
    except Exception:   # noqa: BLE001
        return edit_url


@contextlib.contextmanager
def _profile_lock(wait: int = 3600):
    """note 専用のブラウザのプロフィールは同時に1つしか開けない（水曜・土曜の下書きと疑問深堀り Bot が重なったとき）。"""
    lock = PROFILE.parent / "note_profile.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    start = time.time()
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 3600:   # 落ちたまま残ったロック
                    lock.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.time() - start > wait:
                raise RuntimeError("note のブラウザが別の処理で使われたままです")
            time.sleep(10)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def _save_draft(title: str, body_html: str, *, audio: dict | None, cover: str | None, headless: bool,
                edit_url: str | None, publish_tags: list[str] | None = None) -> tuple[str, list[str], bool]:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = _context(p, headless)
        page = ctx.new_page()
        try:
            page.goto(edit_url or NEW_URL, wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
            if "/login" in page.url:
                raise NeedLogin("note のログインが切れています（このPCで `python src/note_publish.py --login`）")
            body = page.locator('.ProseMirror[contenteditable="true"]').first
            body.wait_for(timeout=60000)
            if not edit_url:
                title_box = page.locator('textarea[placeholder*="タイトル"]').first
                title_box.wait_for(timeout=60000)
                title_box.fill(title)
                body.click()
                if not page.evaluate(PASTE_JS, body_html):
                    raise RuntimeError("本文の入力欄が見つかりません（note の画面が変わった可能性）")
                page.wait_for_timeout(3000)
                if len(body.inner_text().strip()) < 50:
                    raise RuntimeError("本文を貼り付けられませんでした（note の画面が変わった可能性）")
                # いったん下書き保存して開き直す（新しい記事は保存するまでトップ画像のボタンが使えない）
                _press_save(page)
                edit_url = page.url
                page.goto(edit_url, wait_until="domcontentloaded")
                page.wait_for_timeout(8000)
                page.locator('.ProseMirror[contenteditable="true"]').first.wait_for(timeout=60000)
            todo = finish(page, audio, cover)
            _press_save(page)
            _shot(page, "saved")
            url = page.url
            print("note に下書き保存しました:", url, *(f"\n  未完了: {t}" for t in todo))
            if publish_tags is None or todo:   # 仕上げに失敗した記事は公開しない（位置メモが残っているため）
                return url, todo, False
            try:
                url = _press_publish(page, publish_tags)
            except Exception as ex:   # noqa: BLE001  公開できなくても下書きは残っている
                return url, todo + [f"公開できませんでした（{str(ex)[:120]}・画面: {_shot(page, 'publish-error')}）"], False
            print("note に公開しました:", url)
            return url, todo, True
        except NeedLogin:
            raise
        except Exception as ex:
            raise RuntimeError(f"{ex}（画面: {_shot(page, 'error')}）") from ex
        finally:
            ctx.close()


def main(argv: list[str]) -> None:
    if "--login" in argv:
        login()
    elif "--check" in argv:
        print("ログイン中" if check() else "ログインが必要です（--login）")
    elif "--draft" in argv:
        doc = json.loads(Path(argv[argv.index("--draft") + 1]).read_text(encoding="utf-8"))
        edit = argv[argv.index("--finish") + 1] if "--finish" in argv else None
        save_draft(doc["title"], doc["body_html"], audio=doc.get("audio"), cover=doc.get("cover_image"),
                   headless="--headless" in argv, edit_url=edit)
    else:
        print(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
