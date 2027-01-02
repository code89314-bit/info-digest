"""ネットワークなしで動作確認するテスト（DRY_RUN=1で投稿内容を表示）。

実行: DRY_RUN=1 python tests/test_offline.py
"""
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ["DRY_RUN"] = "1"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import common  # noqa: E402

TMP = Path(tempfile.mkdtemp())
common.STATE_DIR = TMP  # 本物のstateを汚さない


class Resp:
    def __init__(self, content=b"", data=None):
        self.content = content
        self._data = data

    def json(self):
        return self._data


# ---------- 地震 ----------
import earthquake  # noqa: E402

QUAKES = [
    {"id": "a1", "code": 551, "time": "2026/10/20 21:00:00.000",
     "issue": {"type": "DetailScale", "correct": "None"},
     "earthquake": {"time": "2026/10/20 20:58:00", "maxScale": 45, "domesticTsunami": "None",
                    "hypocenter": {"name": "千葉県北西部", "depth": 60, "magnitude": 5.4}},
     "points": [{"addr": "千葉市中央区", "scale": 45}, {"addr": "船橋市", "scale": 40},
                {"addr": "市川市", "scale": 40}, {"addr": "銚子市", "scale": 30}, {"addr": "館山市", "scale": 20}]},
    {"id": "a2", "code": 551, "time": "2026/10/20 21:05:00.000",
     "issue": {"type": "DetailScale"},
     "earthquake": {"time": "2026/10/20 21:03:00", "maxScale": 10, "domesticTsunami": "None",
                    "hypocenter": {"name": "茨城県南部", "depth": 50, "magnitude": 2.9}}, "points": []},
    {"id": "a3", "code": 552, "time": "2026/10/20 21:10:00.000", "cancelled": False,
     "areas": [{"grade": "Watch", "immediate": False, "name": "千葉県九十九里・外房"},
               {"grade": "Warning", "immediate": True, "name": "伊豆諸島"}]},
]
earthquake.http_get = lambda url, timeout=30: Resp(data=QUAKES[:1])
earthquake.main()  # 初回 → 既読化のみ
earthquake.http_get = lambda url, timeout=30: Resp(data=QUAKES)
earthquake.main()  # 2回目 → a2(震度1)は除外, a3津波は投稿
assert set(common.load_state("earthquake")["seen"]) == {"a1", "a2", "a3"}
print("✅ earthquake\n")

# ---------- 医薬品 ----------
import openpyxl  # noqa: E402
import drug_supply  # noqa: E402

wb = openpyxl.Workbook()
ws = wb.active
ws.append(["医療用医薬品供給状況（令和８年10月16日現在）"])
ws.append([])
ws.append(["No", "薬剤区分", "成分名", "規格単位", "品名", "製造販売業者名", "出荷対応の状況",
           "出荷量の状況", "限定出荷の解除見込み時期", "今回掲載時の\n更新有無"])
ws.append([1, "内用薬", "アモキシシリン水和物", "250mg1カプセル", "アモキシシリンカプセル250mg「A」", "A製薬",
           "④限定出荷（その他）", "B.出荷量減少", "2027年3月", "New"])
ws.append([2, "内用薬", "カルボシステイン", "500mg1錠", "カルボシステイン錠500mg「B」", "B薬品",
           "①通常出荷", "A.出荷量通常", "-", "New"])
ws.append([3, "注射薬", "セファゾリン", "1g1瓶", "セファゾリンNa注1g「C」", "C社",
           "⑤供給停止", "C.出荷停止", "未定", "New"])
ws.append([4, "外用薬", "ヘパリン類似物質", "0.3%1g", "ヘパリン類似物質油性クリーム", "D社",
           "②限定出荷（自社の事情）", "B.出荷量減少", "", ""])
buf = io.BytesIO()
wb.save(buf)

PAGE_HTML = ('<p><a href="/content/10800000/261016iyakuhinkyoukyu.xlsx">'
             '医療用医薬品供給状況（令和８年10月16日現在）</a></p>').encode()


def fake_get(url, timeout=30):
    return Resp(content=PAGE_HTML if url.endswith(".html") else buf.getvalue())


drug_supply.http_get = fake_get
drug_supply.load_config = lambda: {"drug_supply": {"watchlist": None}}
drug_supply.build_embeds(drug_supply.parse_xlsx(buf.getvalue()), "x", "u", {"watchlist": None})
drug_supply.load_config = lambda: {"drug_supply": {"watchlist": ["アモキシシリン"]}}
items = drug_supply.parse_xlsx(buf.getvalue())
assert len(items) == 3, items
assert items[0]["maker"] == "A製薬" and "限定出荷" in items[0]["ship"]
drug_supply.main()
drug_supply.main()  # 同じファイル → 更新なし
assert common.load_state("drug_supply")["last_url"].endswith("261016iyakuhinkyoukyu.xlsx")
print("✅ drug_supply\n")

# ---------- AI ----------
import time  # noqa: E402
import ai_digest  # noqa: E402

now = time.strftime("%a, %d %b %Y %H:%M:%S +0000", time.gmtime())
old = "Mon, 01 Jan 2024 00:00:00 +0000"
RSS = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>
<item><title>Introducing a new reasoning model</title><link>https://ex.com/a</link><guid>a</guid>
<pubDate>{now}</pubDate><description>&lt;p&gt;We release a new LLM with better agent skills.&lt;/p&gt;</description></item>
<item><title>Our holiday party recap</title><link>https://ex.com/b</link><guid>b</guid><pubDate>{now}</pubDate></item>
<item><title>Old LLM post</title><link>https://ex.com/c</link><guid>c</guid><pubDate>{old}</pubDate></item>
</channel></rss>""".encode()
PAPERS = [{"paper": {"id": "2610.00001", "title": "Scaling Agents", "summary": "agents", "upvotes": 80}},
          {"paper": {"id": "2610.00002", "title": "Minor tweak", "summary": "x", "upvotes": 3}}]


MODELS = [{"id": "Qwen/Qwen4-14B-GGUF", "pipeline_tag": "text-generation", "likes": 900, "downloads": 5000,
           "tags": ["gguf", "license:apache-2.0"]},
          {"id": "some/asr-model", "pipeline_tag": "automatic-speech-recognition", "likes": 50}]


def ai_get(url, timeout=30):
    if "daily_papers" in url:
        return Resp(data=PAPERS)
    if "api/models" in url:
        return Resp(data=MODELS)
    return Resp(content=RSS)


ai_digest.http_get = ai_get
os.environ.pop("ANTHROPIC_API_KEY", None)
cfg = {"ai_digest": {"sources": [{"name": "Blog", "url": "https://ex.com/rss"},
                                 {"name": "HF Papers", "type": "hf_papers", "min_upvotes": 30},
                                 {"name": "HF Models", "type": "hf_models", "pipeline_tags": ["text-generation"]}],
                     "focus": "VRAM16GB以下のローカルAI", "tags": ["ローカルLLM", "その他"],
                     "fallback_keywords": ["llm", "agent"], "lookback_hours": 36}}
ai_digest.load_config = lambda: cfg
got = ai_digest.collect(cfg["ai_digest"], set())
assert [g["id"] for g in got] == ["a", "b", "hfpaper:2610.00001", "hfmodel:Qwen/Qwen4-14B-GGUF"], got
ai_digest.main()
seen = common.load_state("ai_digest")["seen"]
assert "a" in seen and "b" in seen

# Claude選定の経路をモックで確認
class FakePost:
    status_code = 200
    def json(self):
        return {"content": [{"type": "text", "text":
            '{"items":[{"i":0,"title_ja":"新しい推論モデルを発表","summary_ja":"エージェント性能が向上。","tag":"ローカルLLM"}]}'}]}

SENT = {}
def fake_post(*a, **k):
    SENT.update(k["json"])
    return FakePost()
ai_digest.requests.post = fake_post
os.environ["ANTHROPIC_API_KEY"] = "dummy"
picked = ai_digest.select_with_claude(got, cfg["ai_digest"])
assert "VRAM16GB以下のローカルAI" in SENT["messages"][0]["content"] and "ローカルLLM／その他" in SENT["messages"][0]["content"]
assert picked[0]["tag"] == "ローカルLLM"
assert picked[0]["title_ja"] == "新しい推論モデルを発表" and picked[0]["link"] == "https://ex.com/a"
for e in ai_digest.build_embeds(picked, ai_digest.get_tags(cfg["ai_digest"])):
    print(e["title"], "|", e["description"])
print("✅ ai_digest")

# ---------- ローカルLLM（openai_compat）経路 ----------
import json  # noqa: E402


class FakeChat:
    def __init__(self, content, status=200):
        self.status_code = status
        self._content = content
        self.text = content if status >= 400 else ""

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


def chat_reply(items):
    return json.dumps({"items": items}, ensure_ascii=False)


CANDS = [{"id": f"x{n}", "title": f"記事{n}", "link": f"https://ex.com/{n}", "summary": "本" * 500,
          "source": "Zenn"} for n in range(5)]
LCFG = {"tags": ["ローカルLLM", "その他"], "max_items": 3,
        "llm": {"provider": "openai_compat", "base_url": "http://llm.local/v1/", "model": "m",
                "api_key_env": "LOCAL_LLM_API_KEY", "batch_size": 2, "summary_chars": 200,
                "extra_body": {"reasoning_budget_tokens": 1024}}}
os.environ["LOCAL_LLM_API_KEY"] = "local-key"
CALLS = []
REPLIES = [
    # バッチ1（候補0,1）: <think>付き＋範囲外の番号＋非整数の番号
    FakeChat("<think>考え中 {\"items\": []}</think>" + chat_reply(
        [{"i": 1, "title_ja": "記事1の見出し", "summary_ja": "要約1", "tag": "ローカルLLM", "score": 2},
         {"i": 9, "title_ja": "範囲外"}, {"i": "x", "title_ja": "非整数"}])),
    # バッチ2（候補2,3）: 1回目は解釈不能 → 再試行で成功。同じ見出しの重複あり
    FakeChat("すみません、JSONが書けませんでした"),
    FakeChat(chat_reply([{"i": 0, "title_ja": "記事2の見出し", "summary_ja": "要約2", "tag": "未知のタグ", "score": 5},
                         {"i": 1, "title_ja": "記事1の見出し", "summary_ja": "重複", "tag": "ローカルLLM", "score": 4}])),
    # バッチ3（候補4）: response_format 非対応のサーバー → 外して再送
    FakeChat("response_format is not supported", status=400),
    FakeChat(chat_reply([{"i": 0, "title_ja": "記事4の見出し", "summary_ja": "要約4", "tag": "ローカルLLM", "score": 3}])),
]


def fake_chat_post(url, headers=None, json=None, timeout=None):
    CALLS.append({"url": url, "headers": headers, "body": dict(json)})
    return REPLIES[len(CALLS) - 1]


ai_digest.requests.post = fake_chat_post
picked = ai_digest.select_with_llm(CANDS, LCFG)
assert CALLS[0]["url"] == "http://llm.local/v1/chat/completions", CALLS[0]["url"]
assert CALLS[0]["headers"]["Authorization"] == "Bearer local-key"
assert CALLS[0]["body"]["model"] == "m" and CALLS[0]["body"]["response_format"] == {"type": "json_object"}
assert CALLS[0]["body"]["reasoning_budget_tokens"] == 1024
prompt0 = CALLS[0]["body"]["messages"][0]["content"]
assert "[0] (Zenn) 記事0" in prompt0 and "[1] (Zenn) 記事1" in prompt0 and "記事2" not in prompt0  # 2件ずつ
assert "本" * 200 in prompt0 and "本" * 201 not in prompt0  # 本文は200字まで
assert "response_format" in CALLS[3]["body"] and "response_format" not in CALLS[4]["body"]  # 400 → 外して再送
assert len(CALLS) == 5  # バッチ1:1回 + バッチ2:再試行で2回 + バッチ3:再送で2回
# スコア順（5,4,3）、同じ見出しはスコアの高い方だけ残す（候補1は落ちる）、未知のタグは「その他」
assert [p["link"] for p in picked] == ["https://ex.com/2", "https://ex.com/3", "https://ex.com/4"], picked
assert picked[0]["tag"] == "その他" and picked[1]["summary_ja"] == "重複"
LCFG["max_items"] = 2
CALLS.clear()
assert len(ai_digest.select_with_llm(CANDS, LCFG)) == 2  # 件数上限
LCFG["max_items"] = 3
CALLS.clear()
got = ai_digest.select_with_llm(CANDS, {**LCFG, "max_per_source": 1})   # 全部 Zenn → 1件まで（スコア最高）
assert [p["link"] for p in got] == ["https://ex.com/2"], got


# サーバーが落ちている → None（main() はキーワード一致に落ちる）
def down(*a, **k):
    raise ai_digest.requests.ConnectionError("refused")


ai_digest.requests.post = down
assert ai_digest.select_with_llm(CANDS, LCFG) is None
# 全バッチで解釈できない → None
ai_digest.requests.post = lambda *a, **k: FakeChat("JSONではない返事")
assert ai_digest.select_with_llm(CANDS, LCFG) is None
# provider: none → LLMを使わない
assert ai_digest.select_with_llm(CANDS, {**LCFG, "llm": {"provider": "none"}}) is None
assert ai_digest.strip_think("<think>a</think>{\"items\":[]}") == "{\"items\":[]}"
assert ai_digest.strip_think("途中で切れた思考</think>{}") == "{}"
print("✅ ai_digest (openai_compat)")

# .env の読み込み（既存の環境変数は上書きしない）
envf = TMP / ".env"
envf.write_text("# コメント\nINFO_DIGEST_TEST_A=1\nINFO_DIGEST_TEST_B=\"two\"\nLOCAL_LLM_API_KEY=from-file\n",
                encoding="utf-8")
common.load_dotenv(envf)
assert os.environ["INFO_DIGEST_TEST_A"] == "1" and os.environ["INFO_DIGEST_TEST_B"] == "two"
assert os.environ["LOCAL_LLM_API_KEY"] == "local-key"
print("✅ dotenv")

# ---------- 区画（ai_global）：投稿先・既読管理は別、llm は ai_digest のものを使う ----------
GCFG = {"ai_digest": {"llm": {"provider": "openai_compat", "model": "shared-model", "base_url": "http://llm.local/v1"}},
        "ai_global": {"title": "海外AI", "webhook_env": "DISCORD_WEBHOOK_AI_GLOBAL",
                      "sources": [{"name": "Reddit", "url": "https://ex.com/rss"}], "tags": ["ローカルLLM", "その他"]}}
ai_digest.load_config = lambda: GCFG
assert ai_digest.section_config("ai_global")["llm"]["model"] == "shared-model"
POSTED = []
ai_digest.post_discord = lambda env, **k: POSTED.append((env, k["username"]))
ai_digest.requests.post = lambda *a, **k: FakeChat(chat_reply(
    [{"i": 0, "title_ja": "新しい推論モデル", "summary_ja": "要約", "tag": "ローカルLLM", "score": 4}]))
ai_digest.main("ai_global")
assert POSTED == [("DISCORD_WEBHOOK_AI_GLOBAL", "海外AI")], POSTED
assert "a" in common.load_state("ai_global")["seen"]
print("✅ ai_global")

# ---------- 429（レート制限）は待ってやり直す ----------
class R429:
    def __init__(self, code):
        self.status_code = code
        self.headers = {"Retry-After": "1"}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


SEQ, SLEPT = [429, 429, 200], []
common.requests.get = lambda *a, **k: R429(SEQ.pop(0))
common.time.sleep = lambda s: SLEPT.append(s)
assert common.http_get("https://www.reddit.com/r/x/.rss").status_code == 200
assert SLEPT == [15, 30], SLEPT
print("✅ http 429 retry")

# ---------- onco：CDATA見出し・既読化だけ（--seed）・動向まとめ・podcast の部品 ----------
assert ai_digest.clean("<![CDATA[HER2+ Maintenance Approvals]]>") == "HER2+ Maintenance Approvals"
OCFG = {"ai_digest": GCFG["ai_digest"],
        "onco": {"title": "がん", "icon": "💊", "webhook_env": "DISCORD_WEBHOOK_ONCO", "notice": "原文で確認",
                 "sources": [{"name": "PMDA", "url": "https://ex.com/rss"}], "tags": ["新薬・承認", "その他"],
                 "adopt": "承認・ガイドライン改訂", "summary_len": 150,
                 "overview": {"enabled": True, "audience": "薬剤師", "group_by": "がん種", "rules": ["海外と日本を区別"]},
                 "podcast": {"enabled": True, "min_items": 1}}}
ai_digest.load_config = lambda: OCFG
POSTED.clear()
ai_digest.post_discord = lambda env, **k: POSTED.append((env, k))
ai_digest.main("onco", seed=True)   # 既読にするだけ
assert POSTED == [] and {"a", "b"} <= set(common.load_state("onco")["seen"])

common.save_state("onco", {})
PROMPTS = []


def onco_post(url, headers=None, json=None, timeout=None):
    PROMPTS.append(json)
    if json.get("response_format"):   # 選別（JSON）
        return FakeChat(chat_reply([{"i": 0, "title_ja": "新薬Xが承認", "summary_ja": "肺がんに適応", "tag": "新薬・承認",
                                     "score": 5}]))
    return FakeChat("**肺がん**\n- 新薬Xが承認（海外）")   # 動向まとめ（文章）


ai_digest.requests.post = onco_post
PODS = []
sys.modules["podcast_nlm"] = type(sys)("podcast_nlm")
sys.modules["podcast_nlm"].run = lambda picked, pod, **k: PODS.append((len(picked), k["webhook"], k["notebook"]))
ai_digest.main("onco")
env, k = POSTED[0]
assert env == "DISCORD_WEBHOOK_ONCO" and k["content"].startswith("💊 **がん**") and "原文で確認" in k["content"]
assert k["embeds"][0]["title"] == "📋 今日の動向まとめ" and "新薬X" in k["embeds"][0]["description"]
assert "承認・ガイドライン改訂" in PROMPTS[0]["messages"][0]["content"] and "150字以内" in PROMPTS[0]["messages"][0]["content"]
assert "response_format" not in PROMPTS[1] and "海外と日本を区別" in PROMPTS[1]["messages"][0]["content"]
assert PODS == [(1, "DISCORD_WEBHOOK_ONCO", None)], PODS


# podcast.summarize: 要約と動向まとめは NotebookLM（ノートに ask）が書き、同じノートで音声を作る
class FakeNotebook:
    def __init__(self, pod, picked):
        self.asked, self.closed = [], False

    def ask(self, q):
        self.asked.append(q)
        if len(self.asked) == 1:
            return '{"items": [{"i": 0, "title_ja": "NLMの見出し", "summary_ja": "NLMの要約"}, {"i": 5, "title_ja": "x"}]}'
        return "**肺がん**\n- NLMのまとめ"

    def close(self):
        self.closed = True


NBS = []
sys.modules["podcast_nlm"].Notebook = lambda pod, picked: NBS.append(FakeNotebook(pod, picked)) or NBS[-1]
OCFG["onco"]["podcast"]["summarize"] = True
common.save_state("onco", {})
POSTED.clear()
PODS.clear()
os.environ.pop("DRY_RUN")
ai_digest.main("onco")
os.environ["DRY_RUN"] = "1"
k = POSTED[0][1]
assert "NLMのまとめ" in k["embeds"][0]["description"] and "NLMの見出し" in k["embeds"][1]["description"]
assert "NLMの要約" in k["embeds"][1]["description"]
assert "https://ex.com/a" in NBS[0].asked[0] and "海外と日本を区別" in NBS[0].asked[1]
assert PODS[0][2] is NBS[0] and len(PROMPTS) == 3   # Strata は選別だけ（動向まとめは書かない）
OCFG["onco"]["podcast"]["summarize"] = False
del sys.modules["podcast_nlm"]
print("✅ onco digest")

import podcast_nlm  # noqa: E402

assert podcast_nlm.bitrate_for(20 * 60, 9.5) == 56      # 20分なら 61kbps 相当 → MP3 で使える 56kbps
assert podcast_nlm.bitrate_for(5 * 60, 9.5) == 64       # 短ければ上限64kbps
assert podcast_nlm.bitrate_for(90 * 60, 9.5) == 24      # 長いときは24kbpsから（収まらなければ compress が16kbpsまで下げる）
ledger = TMP / "audio_usage.json"
podcast_nlm.TIMES_FILE = TMP / "audio_times.json"   # 本物の .local に書かない
pod = {"ledger": str(ledger)}
assert podcast_nlm.used_today(pod) == 0
podcast_nlm.record_use(pod)
podcast_nlm.record_use(pod)
assert podcast_nlm.used_today(pod) == 2
assert len(podcast_nlm.recent_times(hours=1)) == 2   # 作った時刻も残る
assert podcast_nlm.recent_times(podcast_nlm.dt.datetime.now() + podcast_nlm.dt.timedelta(hours=6), hours=5) == []
# 投稿の時刻まで待つ（学習は 4:00 に作り 5:50 に投稿）
import common  # noqa: E402
_n = podcast_nlm.dt.datetime(2026, 11, 20, 4, 30)
assert common.seconds_until("05:50", _n) == 80 * 60
assert common.seconds_until("05:50", _n.replace(hour=6)) == 0 and common.seconds_until(None, _n) == 0
# before_post は最初の投稿の前に1回だけ（上限で作らない日も、要点を先に出してから知らせる）
CALLS = []
orig_post = podcast_nlm.post_discord
podcast_nlm.post_discord = lambda *a, **k: CALLS.append("post")
full = TMP / "full_ledger.json"
full.write_text('{"%s": 3}' % podcast_nlm.dt.date.today().isoformat(), encoding="utf-8")
_dry = os.environ.pop("DRY_RUN", None)
podcast_nlm._run([], {"ledger": str(full), "daily_limit": 3}, webhook="X", username="u", notebook=None,
                 before_post=lambda: CALLS.append("summary"))
if _dry is not None:
    os.environ["DRY_RUN"] = _dry
podcast_nlm.post_discord = orig_post
assert CALLS == ["summary", "post"], CALLS
txt = podcast_nlm.source_text([{"title_ja": "新薬X", "tag": "新薬・承認", "source": "PMDA", "link": "https://ex.com/x",
                                 "summary_ja": "要約", "title": "X approved", "summary": "body"}], "がん 2026")
assert "https://ex.com/x" in txt and "X approved" in txt and "新薬X" not in txt   # LLMの日本語は入れない
assert podcast_nlm.strip_citations("承認された [1]。適応は肺がん [2, 3]、[4-6]。") == "承認された。適応は肺がん、。"
assert podcast_nlm._id({"notebook": {"id": "nb1"}}, "notebook", "id") == "nb1"
assert podcast_nlm._id({"source_id": "s1"}, "source", "source_id", "id") == "s1"

# Google が RateLimit で断ったら、待ってやり直す（待ち時間は config の rate_limit_wait_minutes）
GEN, SLEPT = [], []
def rl_cli(pod_, args, **k):
    if args[0] == "generate":
        GEN.append(1)
        if len(GEN) < 3:
            raise podcast_nlm.PodcastError("notebooklm generate 失敗（1）: RPC CREATE_ARTIFACT failed: RateLimitError")
        return {}
    if args[0] == "artifact" and args[1] == "list":
        return {"artifacts": [{"id": "a1", "type": "audio"}]}
    if args[0] == "download":
        Path(args[2]).write_bytes(b"mp3")
    return ""
orig_cli, orig_sleep = podcast_nlm._cli, podcast_nlm.time.sleep
podcast_nlm._cli, podcast_nlm.time.sleep = rl_cli, SLEPT.append
nb = podcast_nlm.Notebook.__new__(podcast_nlm.Notebook)
nb.pod, nb.nb = {"ledger": str(ledger), "rate_limit_wait_minutes": [30, 60]}, "nb1"
nb.audio(TMP / "rl.mp3")
assert len(GEN) == 3 and SLEPT == [1800, 3600] and podcast_nlm.used_today(pod) == 3   # 受け付けられた1回だけ数える
GEN.clear(); SLEPT.clear()
nb.pod = {"ledger": str(ledger), "rate_limit_wait_minutes": [30]}
try:
    nb.audio(TMP / "rl2.mp3")
    raise AssertionError("諦めるはず")
except podcast_nlm.PodcastError as ex:
    assert "RateLimit" in str(ex) and len(GEN) == 2 and SLEPT == [1800]
# 定時の番組（run）は、断られたらその場で待たずに音声待ちの列へ（Bot が1時間おきにやり直す。2026-11-28 本人）
GEN.clear(); SLEPT.clear(); CALLS.clear()
podcast_nlm.post_discord = lambda *a, **k: CALLS.append(k.get("content", ""))
podcast_nlm._retry_cfg = lambda: {}
nb = podcast_nlm.Notebook.__new__(podcast_nlm.Notebook)
nb.pod, nb.nb = {"ledger": str(ledger), "rate_limit_wait_minutes": [30, 60]}, "nb2"
_dry = os.environ.pop("DRY_RUN", None)
assert podcast_nlm._run([], {"ledger": str(ledger), "daily_limit": 9, "file_prefix": "onco", "out_dir": str(TMP)},
                        webhook="W", username="u", notebook=nb) is None
if _dry is not None:
    os.environ["DRY_RUN"] = _dry
assert SLEPT == [] and nb.keep and len(CALLS) == 1 and "1時間おき" in CALLS[0], (SLEPT, CALLS)
_it = podcast_nlm.stock_items()[-1]
assert _it["nb"] == "nb2" and _it["pod"]["rate_limit_wait_minutes"] == [] and _it["webhook"] == "W"
nb.close()
assert nb.nb == "nb2"   # 列に入れたノートは消さない
podcast_nlm.stock_update(_it["id"], retry_at="x")
assert podcast_nlm.stock_items()[-1]["retry_at"] == "x"
podcast_nlm.stock_remove(_it["id"])
assert podcast_nlm.stock_items() == []
podcast_nlm.post_discord = orig_post
podcast_nlm._cli, podcast_nlm.time.sleep = orig_cli, orig_sleep
print("✅ podcast parts")

# ---------- 出典違いの同じ出来事を LLM でまとめる（llm.dedupe） ----------
DCFG = {**LCFG, "max_items": 5, "llm": {**LCFG["llm"], "batch_size": 10, "dedupe": True}}
DEDUPE_SENT = []


def dedupe_post(url, headers=None, json=None, timeout=None):
    content = json["messages"][0]["content"]
    if "同じ出来事" in content:
        DEDUPE_SENT.append(content)
        return FakeChat('{"drop": [1, 7]}')   # 7 は範囲外 → 無視
    return FakeChat(chat_reply([{"i": n, "title_ja": f"見出し{n}", "summary_ja": "s", "tag": "その他", "score": 5 - n}
                                for n in range(3)]))


ai_digest.requests.post = dedupe_post
got = ai_digest.select_with_llm(CANDS, DCFG)
assert [p["title_ja"] for p in got] == ["見出し0", "見出し2"], got
assert "[1] 見出し1" in DEDUPE_SENT[0]
ai_digest.requests.post = lambda *a, **k: FakeChat(chat_reply([{"i": 0, "title_ja": "a", "summary_ja": "s"},
                                                               {"i": 1, "title_ja": "b", "summary_ja": "s"}]))
assert len(ai_digest.select_with_llm(CANDS, DCFG)) == 2   # 重複チェックが解釈できなければそのまま
print("✅ llm dedupe")

# ---------- Discord: 1メッセージの embed 合計6000字・10個までに分ける ----------
SENT_PAYLOADS = []
common._send = lambda url, p, wait=False: SENT_PAYLOADS.append(p)
os.environ.pop("DRY_RUN")
os.environ["DISCORD_TEST"] = "https://example.invalid/hook"
big = [{"title": f"t{n}", "description": "あ" * 2500} for n in range(5)] + [{"title": "s", "description": "x"}] * 12
common.post_discord("DISCORD_TEST", content="見出し", embeds=big)
os.environ["DRY_RUN"] = "1"
assert all(len(p["embeds"]) <= 10 for p in SENT_PAYLOADS)
assert all(sum(len(e["title"]) + len(e["description"]) for e in p["embeds"]) <= 5800 for p in SENT_PAYLOADS)
assert sum(len(p["embeds"]) for p in SENT_PAYLOADS) == 17 and SENT_PAYLOADS[0]["content"] == "見出し"
print("✅ discord embed chunks")

# ---------- Discord: 413（大きすぎる）なら1つずつに分け、それでも大きければ縮めて送り直す ----------
import requests  # noqa: E402
SENT_PAYLOADS = []


def send_413(url, p, wait=False):
    size = len(p.get("content") or "") + sum(len(e.get("description", "")) for e in p.get("embeds") or [])
    if size > 3000:
        resp = requests.Response()
        resp.status_code = 413
        raise requests.HTTPError("413", response=resp)
    SENT_PAYLOADS.append(p)
    return f"id{len(SENT_PAYLOADS)}"


common._send = send_413
os.environ.pop("DRY_RUN")
got_ids = []
common.post_discord("DISCORD_TEST", content="見出し",
                    embeds=[{"title": "a", "description": "あ" * 1500}, {"title": "b", "description": "う" * 1500},
                            {"title": "c", "description": ("い" * 99 + "\n") * 40}],
                    ids=got_ids)
os.environ["DRY_RUN"] = "1"
assert SENT_PAYLOADS[0] == {**SENT_PAYLOADS[0], "content": "見出し", "embeds": []}   # 見出し・a・b を1つずつに
assert [e["title"] for p in SENT_PAYLOADS for e in p["embeds"]] == ["a", "b", "c"]
assert SENT_PAYLOADS[-1]["embeds"][0]["description"].endswith("…（長いため省略）")   # 4000字の欄は縮めた
assert got_ids == ["id1", "id2", "id3", "id4"]
print("✅ discord 413 retry")

# ---------- NotebookLM の回答が途中で切れても読める分を使い、残りだけ聞き直す ----------
cut = '{"items": [{"i": 0, "title_ja": "見0", "summary_ja": "要0"}, {"i": 1, "title_ja": "見1", "summary_ja": "要1"}, {"i": 2, "titl'
assert [g["i"] for g in ai_digest.parse_item_objects(cut)] == [0, 1]


class CutNotebook:
    def __init__(self):
        self.asked = []

    def ask(self, q):
        self.asked.append(q)
        return cut if len(self.asked) == 1 else '{"items": [{"i": 2, "title_ja": "見2", "summary_ja": "要2"}]}'


cn = CutNotebook()
three = [{"title": f"T{n}", "link": f"https://ex.com/{n}", "source": "S", "tag": "その他", "title_ja": "s", "summary_ja": "s"}
         for n in range(3)]
res, _ = ai_digest.summarize_with_notebooklm(cn, three, {"overview": {"enabled": False}})
assert [r["title_ja"] for r in res] == ["見0", "見1", "見2"]
assert "[0] T0" in cn.asked[0] and "[0] T0" not in cn.asked[1] and "[2] T2" in cn.asked[1]   # 2回目は残りだけ
print("✅ notebooklm partial answer")

# ---------- onco_news：毎日アーカイブにためる・急ぎの安全性情報だけ即日・曜日テーマの回 ----------
import datetime as dt  # noqa: E402

import onco_news  # noqa: E402

NCFG = {"ai_digest": GCFG["ai_digest"],
        "onco": {"title": "がん", "webhook_env": "DISCORD_WEBHOOK_ONCO", "notice": "原文で確認",
                 "sources": [{"name": "PMDA", "url": "https://ex.com/rss"}],
                 "tags": ["新薬・承認", "治療ストラテジー", "安全性情報", "その他"],
                 "urgent": {"enabled": True, "tags": ["安全性情報"], "min_score": 4, "color": "#D50000"},
                 "avatar_url": "https://raw.githubusercontent.com/x/y/main/assets/onco.png",
                 "tag_style": {"新薬・承認": {"emoji": "💊", "color": "#43A047"}},
                 "schedule": {"mon": {"theme": "新薬", "tags": ["新薬・承認"], "emoji": "💊", "color": "#43A047"},
                              "tue": {"theme": "治療ストラテジー", "tags": ["治療ストラテジー"]},
                              "sat": {"theme": "週間まとめ", "tags": []}},
                 "episode": {"min_items": 2}, "overview": {"enabled": True, "audience": "薬剤師"}}}
ai_digest.load_config = lambda: NCFG
NPOST = []
onco_news.post_discord = lambda env, **k: NPOST.append((env, k))
ai_digest.requests.post = lambda *a, **k: FakeChat(chat_reply(
    [{"i": 0, "title_ja": "新薬Aが承認", "summary_ja": "s", "tag": "新薬・承認", "score": 3},
     {"i": 1, "title_ja": "重大な副作用の追記", "summary_ja": "s", "tag": "安全性情報", "score": 5}]))
common.save_state("onco", {})
common.save_state("onco_archive", {"items": [
    {"id": "old", "title": "Old", "link": "https://ex.com/old", "source": "S", "summary": "", "tag": "新薬・承認",
     "score": 4, "title_ja": "新薬Bが承認", "summary_ja": "s", "date": (onco_news.now_jst().date()
                                                                   - dt.timedelta(days=3)).isoformat()},
    {"id": "stale", "title": "Stale", "link": "https://ex.com/st", "source": "S", "summary": "", "tag": "新薬・承認",
     "score": 5, "title_ja": "古すぎる", "summary_ja": "s", "date": "2000-01-01"}]})
onco_news.collect_into_archive(onco_news.ai_digest.section_config("onco"), "DISCORD_WEBHOOK_ONCO", "がん")
arch = common.load_state("onco_archive")["items"]
assert {a["id"] for a in arch} == {"old", "a", "b"}, arch          # 21日より古いものは消える
assert len(NPOST) == 1 and "安全性情報（速報）" in NPOST[0][1]["content"]   # score 5 の安全性情報だけ即日
assert NPOST[0][1]["embeds"][0]["color"] == 0xD50000   # 速報は赤
assert "重大な副作用" in NPOST[0][1]["embeds"][0]["description"] and "新薬A" not in NPOST[0][1]["embeds"][0]["description"]
ep, its = onco_news.episode_items(onco_news.ai_digest.section_config("onco"), "mon")
assert ep["theme"] == "新薬" and [i["id"] for i in its] == ["old", "a"]   # スコア順、テーマの分類だけ
NPOST.clear()
ai_digest.requests.post = lambda *a, **k: FakeChat("**肺がん**\n- 今週の新薬")
onco_news.make_episode(onco_news.ai_digest.section_config("onco"), "mon", "DISCORD_WEBHOOK_ONCO", "がん")
k = NPOST[0][1]
assert "💊 **がん｜月曜：新薬**" in k["content"] and k["embeds"][0]["title"] == "💊 今週の「新薬」トピックス"
assert k["embeds"][0]["color"] == 0x43A047 and "要約: Strata" in k["embeds"][0]["footer"]["text"]
assert k["embeds"][1]["title"] == "💊 新薬・承認" and k["avatar_url"].endswith("/assets/onco.png")   # 分類の絵文字とアイコン
NPOST.clear()
onco_news.make_episode(onco_news.ai_digest.section_config("onco"), "tue", "DISCORD_WEBHOOK_ONCO", "がん")
onco_news.make_episode(onco_news.ai_digest.section_config("onco"), "sun", "DISCORD_WEBHOOK_ONCO", "がん")
assert NPOST == []   # 火曜は0件で作らない、日曜は休み
print("✅ onco_news")

# ---------- note_daily：6:30 の回をそのまま note の記事に（チェックに通らない日は下書きで止める） ----------
import note_daily  # noqa: E402

NCFG["note_daily"] = {"enabled": True, "publish": True, "skip_days": ["土"], "out_dir": str(TMP / "nd"),
                      "intro": "病院薬剤師の先生方へ。\npodcast 形式でもお伝えします。",
                      "hashtags": ["がん薬物療法"], "cover_image": False}
mon = dt.date(2026, 11, 9)
orig_now = onco_news.now_jst
onco_news.now_jst = lambda: dt.datetime(2026, 11, 9, 6, 40)
common.save_state("onco_archive", {"items": [
    {"id": "a", "title": "A", "link": "https://ex.com/a", "source": "PMDA", "summary": "", "tag": "新薬・承認", "score": 4,
     "title_ja": "新薬Aが承認", "summary_ja": "肺がんに適応", "date": "2026-11-08"},
    {"id": "b", "title": "B", "link": "https://ex.com/b", "source": "FDA", "summary": "", "tag": "新薬・承認", "score": 3,
     "title_ja": "新薬Bが承認", "summary_ja": "乳がんに適応", "date": "2026-11-07"}]})
NPOST.clear()
onco_news.make_episode(onco_news.ai_digest.section_config("onco"), "mon", "DISCORD_WEBHOOK_ONCO", "がん")
ep = json.loads((TMP / "nd" / "2026-11-09-episode.json").read_text(encoding="utf-8"))
assert ep["theme"] == "新薬" and ep["by"] == "Strata" and [i["link"] for i in ep["items"]] == ["https://ex.com/a", "https://ex.com/b"]
assert "今週の新薬" in ep["overview"] and ep["audio"] is None
r = note_daily.make(note_daily.ai_digest.section_config("note_daily"), mon)
assert not r["publish"] and any("NotebookLM" in p for p in r["problems"])   # Strata の要約の日は公開しない
assert r["doc"]["title"] == "11/9（月）がん薬物療法ニュース｜新薬"
ep["by"] = "NotebookLM"
note_daily.save_episode(NCFG["note_daily"], mon, ep)
r = note_daily.make(note_daily.ai_digest.section_config("note_daily"), mon)
assert r["publish"] and r["problems"] == []
assert not note_daily.make(note_daily.ai_digest.section_config("note_daily"), mon, draft_only=True)["publish"]
body = note_daily.body_html(r["doc"])
assert body.startswith("<p>病院薬剤師の先生方へ。<br>podcast 形式でもお伝えします。</p>\n<blockquote>")
assert "編集後記" not in body
assert "筆者の確認を経ずに公開" in body and "<h2>今日のトピックス</h2>" in body and "<h3>肺がん</h3>" in body
assert '<a href="https://ex.com/a">PMDA</a>' in body and "<h3>💊 新薬Aが承認</h3>" in body   # 分類の絵文字を見出しに
assert "ここに音声ファイル" not in body                                              # 音声が無い日は音声の節を出さない
r["doc"]["audio"] = "x.mp3"
assert "ここに音声ファイル「x.mp3」" in note_daily.body_html(r["doc"])                    # note_publish が探す位置メモ
ep["items"][1]["link"] = ""
note_daily.save_episode(NCFG["note_daily"], mon, ep)
assert any("出典のURL" in p for p in note_daily.make(NCFG["note_daily"], mon)["problems"])
assert note_daily.md_to_html("**肺がん**\n- 新薬[A](https://ex.com/a)が<承認>\n本文") == \
    '<h3>肺がん</h3>\n<ul><li>新薬<a href="https://ex.com/a">A</a>が&lt;承認&gt;</li></ul>\n<p>本文</p>'
# 土曜は作らない（週刊号に任せる）
SAT = []
orig_make = note_daily.make
note_daily.make = lambda cfg, day, **k: SAT.append(day)
note_daily.run_for_episode(dt.date(2026, 11, 14))
note_daily.run_for_episode(mon)
assert SAT == [mon]
note_daily.make = orig_make
del NCFG["note_daily"]
onco_news.now_jst = orig_now

# note_publish：既存の save_draft は（URL, 未完了）のまま。公開は save_and_publish だけ、仕上げに失敗したら公開しない
import contextlib  # noqa: E402

import note_publish  # noqa: E402

# お祝いの画面で止まったとき: 編集画面のURLから記事のURLを聞く（聞けなければ編集画面のURLのまま）
import requests as _rq  # noqa: E402
_rq_get = _rq.get
_rq.get = lambda url, timeout=30: type("R", (), {"json": lambda self: {"data": {"note_url": "https://note.com/u/n/nabc123"}}})()
assert note_publish.published_url("https://editor.note.com/notes/nabc123/publish/") == "https://note.com/u/n/nabc123"
_rq.get = lambda url, timeout=30: (_ for _ in ()).throw(OSError("offline"))
assert note_publish.published_url("https://editor.note.com/notes/nabc123/publish/") == "https://editor.note.com/notes/nabc123/publish/"
_rq.get = _rq_get

CALLS = []
note_publish._profile_lock = contextlib.nullcontext
note_publish._save_draft = lambda *a, **k: CALLS.append(k.get("publish_tags")) or ("https://n/x", [], False)
assert note_publish.save_draft("t", "b") == ("https://n/x", []) and CALLS == [None]
assert note_publish.save_and_publish("t", "b", publish_tags=["a"]) == ("https://n/x", [], False) and CALLS[-1] == ["a"]
print("✅ note_daily")

# ---------- learn：テーマ帳の補充・重みつき選択・扱ったテーマは繰り返さない ----------
import random  # noqa: E402

import learn  # noqa: E402

LCFG2 = {"audience": "薬剤師", "min_pending": 2, "topics_per_seed": 2, "max_refill_calls": 3,
         "categories": [{"name": "適正使用ガイド", "weight": 1, "seeds": ["薬A", "薬B"]},
                        {"name": "治療の変遷", "weight": 0, "seeds": ["がんB"]},
                        {"name": "種なし", "weight": 5, "seeds": []}],
         "llm": {"provider": "openai_compat", "model": "m", "base_url": "http://llm.local/v1"}}
TOPIC_PROMPTS = []


def topic_post(url, headers=None, json=None, timeout=None):
    TOPIC_PROMPTS.append(json["messages"][0]["content"])
    n = len(TOPIC_PROMPTS)
    return FakeChat(chat_reply.__globals__["json"].dumps({"topics": [
        {"title": f"テーマ{n}-1", "core": "核心", "research": "PMDAの適正使用ガイド"},
        {"title": f"テーマ{n}-2", "core": "核心", "research": "添付文書"},
        {"title": "researchなし"}]}, ensure_ascii=False))


ai_digest.requests.post = topic_post
st = {"catalog": [], "done": []}
added = learn.refill(LCFG2, st, random.Random(1))
assert added == 4 and len(TOPIC_PROMPTS) == 2, (added, TOPIC_PROMPTS)       # 2件ずつ×2種で min_pending（2種）に届く
assert all("既にあるテーマ" in p for p in TOPIC_PROMPTS)                     # 重み0・種なしのカテゴリは使わない
assert {"薬A" in p for p in TOPIC_PROMPTS} == {True, False}                   # 2回目は別の種から（同じ薬から続けて作らない）
assert learn.refill(LCFG2, st, random.Random(1)) == 0 and len(TOPIC_PROMPTS) == 2   # 足りていれば作らない
LCFG2["min_pending"] = 5
assert learn.refill(LCFG2, st, random.Random(1)) == 0 and len(TOPIC_PROMPTS) == 2   # 足せる種が無ければ打ち切る
LCFG2["min_pending"] = 2
st["done"] = [t["id"] for t in st["catalog"][:3]]
assert learn.choose(LCFG2, st, random.Random(2))["title"] == st["catalog"][3]["title"]
st["done"].append(st["catalog"][3]["id"])
assert learn.choose(LCFG2, st, random.Random(2)) is None
LPOST = []
learn.post_discord = lambda env, **k: LPOST.append(k)
learn.episode({"podcast": {"enabled": True}}, st["catalog"][0], "DISCORD_WEBHOOK_ONCO", "学習")   # DRY_RUN: 表示だけ
assert LPOST == []

# 種（薬の名前）は config のまま見出しに入れる。言い換え・取り違えをしないよう伝える
assert all(t["title"].startswith(t["seed"] + "｜") for t in st["catalog"]) and "言い換えない" in TOPIC_PROMPTS[0]
assert learn.named({"title": "レジメン選択", "seed": "肺癌診療ガイドライン（日本肺癌学会）"})["title"] == "肺癌診療ガイドライン｜レジメン選択"
assert learn.named({"title": "ベージニオの下痢", "seed": "ベージニオ"})["title"] == "ベージニオの下痢"
# 前の回と同じ種は避ける（ほかに無ければ同じでも選ぶ）
SEEDS = {"catalog": [{"id": "a", "category": "c", "seed": "X", "title": "t1"},
                     {"id": "b", "category": "c", "seed": "Y", "title": "t2"}], "done": [], "last_seed": "X"}
assert all(learn.choose({}, SEEDS, random.Random(n))["seed"] == "Y" for n in range(5))
SEEDS["done"] = ["b"]
assert learn.choose({}, SEEDS, random.Random(0))["seed"] == "X"
# 同じ種は seed_cooldown_days 日あける（パドセブが12/4・12/7・12/12 と続いた 2026-12）。全部が途中なら、いちばん前に扱った種から
CD = {"catalog": [{"id": f"{s}{n}", "category": "c", "seed": s, "title": f"{s}{n}"} for s in "PQR" for n in (1, 2)],
      "done": ["P1", "Q1"], "history": [{"id": "P1", "date": "2026-12-04"}, {"id": "Q1", "date": "2026-11-01"}], "last_seed": "P"}
CDC = {"seed_cooldown_days": 30}
D12 = dt.date(2026, 12, 12)
assert learn.cooling_seeds(CDC, CD, D12) == {"P"} and learn.cooling_seeds({}, CD, D12) == set()
assert {learn.choose(CDC, CD, random.Random(n), D12)["seed"] for n in range(20)} == {"Q", "R"}
CD["done"] += ["R1", "R2"]
CD["history"].append({"id": "R1", "date": "2026-12-10"})
CD["last_seed"] = "R"
assert {learn.choose(CDC, CD, random.Random(n), D12)["seed"] for n in range(10)} == {"Q"}   # Q は30日を過ぎた
CD["history"][1]["date"] = "2026-11-20"
assert {learn.choose(CDC, CD, random.Random(n), D12)["seed"] for n in range(10)} == {"Q"}   # 全部途中: いちばん前の Q
# 補充も、間をあけている種には作らない
CDR = {**CDC, "min_pending": 2, "topics_per_seed": 1, "max_refill_calls": 4, "llm": LCFG2["llm"],
       "categories": [{"name": "c", "weight": 1, "seeds": ["P", "Q", "S"]}]}
TOPIC_PROMPTS.clear()
CD2 = {"catalog": [{"id": "P1", "category": "c", "seed": "P", "title": "P1"}, {"id": "P2", "category": "c", "seed": "P", "title": "P2"}],
       "done": ["P1"], "history": [{"id": "P1", "date": "2026-12-04"}]}
assert learn.refill(CDR, CD2, random.Random(0), D12) == 4 and len(TOPIC_PROMPTS) == 2   # P は使わず Q と S
assert not any("「P」" in p for p in TOPIC_PROMPTS) and {t["seed"] for t in CD2["catalog"][2:]} == {"Q", "S"}
# 切り口（angles）は順に回して1つずつ指定する。一巡したらまた最初から。無ければ指定しない
AG = {"name": "c", "angles": ["仕組み", "試験", "相互作用"]}
AGS = {}
first = [learn.pick_angle(AG, AGS, random.Random(n)) for n in range(3)]
assert sorted(first) == sorted(AG["angles"]) and learn.pick_angle(AG, AGS, random.Random(0)) in AG["angles"]
assert AGS["angles_used"]["c"] and len(AGS["angles_used"]["c"]) == 1 and learn.pick_angle({"name": "x"}, AGS, random.Random(0)) == ""
TOPIC_PROMPTS.clear()
CDR["categories"][0]["angles"] = ["承認の根拠になった試験"]
CD3 = {"catalog": [], "done": []}
learn.refill({**CDR, "min_pending": 1}, CD3, random.Random(0), D12)
assert "休薬・減量・再開・中断の基準を主題にしない" in learn.angle_line("試験") and "主題にしない" not in learn.angle_line("休薬・減量・再開の基準")
assert "切り口: 「承認の根拠になった試験」" in TOPIC_PROMPTS[0] and "主題にしない" in TOPIC_PROMPTS[0] and CD3["catalog"][0]["angle"] == "承認の根拠になった試験"
assert "切り口" not in learn.TOPIC_PROMPT.format(audience="a", category="c", seed="s", n=1, category_hint="h", angle_line="", existing="")


# 資料とテーマが合うかを NotebookLM に確かめる。合わなければ Mismatch、答えが読めなければそのまま
class CheckNb:
    def __init__(self, ans):
        self.ans = ans

    def ask(self, q):
        assert "ベージニオ" in q
        return self.ans


BAD = {"seed": "ベージニオ", "title": "ベージニオ｜角膜障害", "core": "眼毒性"}
try:
    learn.check_topic(CheckNb('{"ok": false, "reason": "眼毒性はベランタマブの特徴"}'), BAD)
    raise AssertionError("Mismatch にならない")
except learn.Mismatch:
    pass
learn.check_topic(CheckNb('{"ok": true, "reason": "添付文書に記載"}'), BAD)
learn.check_topic(CheckNb("よく分かりません"), BAD)

# 復習の回: 7〜14日前のテーマから。復習済み・捨てたものは除く。曜日は review.weekday
TODAY = dt.date(2026, 11, 22)   # 日曜
RV = {"catalog": [{"id": i, "category": "c", "seed": "S", "title": f"t{i}", "core": "k"} for i in "abcde"],
      "done": list("abcde"), "discarded": ["b"], "reviewed": ["c"],
      "history": [{"id": "a", "date": "2026-11-01"}, {"id": "b", "date": "2026-11-12"}, {"id": "c", "date": "2026-11-13"},
                  {"id": "d", "date": "2026-11-14"}, {"id": "e", "date": "2026-11-20"}]}
RCFG = {"review": {"enabled": True, "weekday": "日", "min_days": 7, "max_days": 14}}
r = learn.choose_review(RCFG, RV, random.Random(0), TODAY)
assert r["id"] == "d" and r["review"] and r["title"] == "復習｜S｜td"
RV["reviewed"].append("d")
assert learn.choose_review(RCFG, RV, random.Random(0), TODAY)["id"] == "a"    # 範囲に無ければもっと前から
assert learn.is_review_day(RCFG, TODAY) and not learn.is_review_day(RCFG, TODAY - dt.timedelta(days=1))
assert not learn.is_review_day({"review": {"enabled": False, "weekday": "日"}}, TODAY)

# 取り違えたテーマは捨てて、別のテーマでやり直す
os.environ.pop("DRY_RUN")
MST = {"catalog": [{"id": "m1", "category": "適正使用ガイド", "seed": "薬A", "title": "薬A｜x", "core": "k", "research": "r"},
                   {"id": "m2", "category": "適正使用ガイド", "seed": "薬B", "title": "薬B｜y", "core": "k", "research": "r"}],
       "done": []}
EPIS = []


def fake_episode(cfg, topic, webhook, title):
    EPIS.append(topic["id"])
    if len(EPIS) == 1:
        raise learn.Mismatch("合わない")


orig_ep, orig_load, orig_save, orig_refill = learn.episode, learn.load_state, learn.save_state, learn.refill
learn.episode, learn.load_state, learn.refill = fake_episode, lambda s: MST, lambda *a: 0
learn.save_state = lambda s, d: None
orig_cfg = learn.ai_digest.section_config
learn.ai_digest.section_config = lambda s: {"min_pending": 0, "max_tries": 3}
learn.main([])
os.environ["DRY_RUN"] = "1"
learn.episode, learn.load_state, learn.save_state, learn.refill = orig_ep, orig_load, orig_save, orig_refill
learn.ai_digest.section_config = orig_cfg
assert len(EPIS) == 2 and set(EPIS) == {"m1", "m2"} and MST["discarded"] == [EPIS[0]]
assert set(MST["done"]) == {"m1", "m2"} and MST["history"][0]["id"] == EPIS[1] and MST["last_seed"] in ("薬A", "薬B")
print("✅ learn")

assert ai_digest.ja_fix("转移性胰腺癌の随访と监测、推奨等级、患者分层") == "転移性膵癌のフォローアップとモニタリング、推奨等級、患者層別化"
assert ai_digest.ja_fix("据え置き・複数の薬剤") == "据え置き・複数の薬剤"   # 日本語の字はそのまま
print("✅ ja_fix")

# ---------- 欄ごとの投稿と画像（news.split_posts / images） ----------
import embed_images  # noqa: E402
assert embed_images.emoji_image("🏛️ 政治・制度").endswith("/1f3db.png")      # FE0F は付けない
assert embed_images.emoji_image("📍 横浜線沿線｜⏰ もうすぐ").endswith("/23f0.png")   # 分類の絵文字を優先
assert embed_images.emoji_image("見出しだけ") is None
SEC = [{"title": "📋 今日の動向まとめ", "description": "まとめ"},
       {"title": "📈 株式", "description": "[a](https://news.google.com/rss/articles/x)"},
       {"title": "🌏 国際（1）", "description": "**[記事](https://news.web.nhk/a)**"},
       {"title": "🌏 国際（2）", "description": "**[記事](https://news.web.nhk/b)**"},
       {"title": "🏙️ 社会", "description": "**[記事](https://news.web.nhk/c)**"}]
assert [len(g) for g in ai_digest.group_sections(SEC)] == [1, 1, 2, 1]
OGS = []
orig_og = embed_images.og_image
embed_images.og_image = lambda u, timeout=15: OGS.append(u) or ("https://img/a.jpg" if u.endswith("/a") else None)
SENT_SEC = []
orig_post = ai_digest.post_discord
ai_digest.post_discord = lambda w, **k: SENT_SEC.append(k)
os.environ.pop("DRY_RUN", None)
ai_digest.post_sections("W", "朝のニュース", {"images": "thumbnail"}, "📰 見出し", [dict(e) for e in SEC])
assert SENT_SEC[0]["content"] == "📰 見出し" and len(SENT_SEC) == 5          # 見出し＋4つの欄
assert "news.google.com/rss/articles/x" not in "".join(OGS)                  # Google ニュースは読まない
assert SENT_SEC[1]["embeds"][0]["thumbnail"]["url"].endswith("/1f4cb.png")   # 記事の無い欄は絵文字
assert SENT_SEC[2]["embeds"][0]["thumbnail"]["url"].endswith("/1f4c8.png")
assert SENT_SEC[3]["embeds"][0]["thumbnail"]["url"] == "https://img/a.jpg"    # 最初の記事の写真
assert "thumbnail" not in SENT_SEC[3]["embeds"][1]                            # 続きの欄には付けない
assert SENT_SEC[4]["embeds"][0]["thumbnail"]["url"].endswith("/1f3d9.png")   # 写真が無ければ絵文字
# header（既定）: 見出し・日付・画像の欄を本文の上に置き、本文には画像を付けない（幅が狭くならない）
SENT_SEC.clear()
ai_digest.post_sections("W", "朝のニュース", {}, "📰 見出し", [dict(e) for e in SEC])
kokusai = SENT_SEC[3]["embeds"]
assert len(kokusai) == 3 and kokusai[0]["title"].startswith("🌏 国際　") and "（1）" not in kokusai[0]["title"]
assert kokusai[0]["image"]["url"] == "https://img/a.jpg" and "title" not in kokusai[1]
assert not any(k in kokusai[1] for k in ("image", "thumbnail")) and "timestamp" in kokusai[2]
assert SENT_SEC[2]["embeds"][0]["image"]["url"].endswith("/1f4c8.png") and "timestamp" in SENT_SEC[2]["embeds"][1]
embed_images.og_image, ai_digest.post_discord = orig_og, orig_post
os.environ["DRY_RUN"] = "1"
print("✅ split posts / images")

# ---------- 古い投稿を消す（news.keep_days） ----------
import datetime as _dt  # noqa: E402
DELETED = []
orig_del = ai_digest.delete_discord
ai_digest.delete_discord = lambda w, mid: DELETED.append(mid) or mid != "fail"
st_del = {"posted": [{"id": "old", "date": "2026-10-23"}, {"id": "fail", "date": "2026-10-20"},
                     {"id": "keep", "date": "2026-10-24"}]}
ai_digest.delete_old_posts("W", st_del, 7, ["new1", "new2"], today=_dt.date(2026, 10, 31))
assert sorted(DELETED) == ["fail", "old"]                                    # 8日以上前だけ消す
assert [p["id"] for p in st_del["posted"]] == ["fail", "keep", "new1", "new2"]   # 消せなかったものは次回また
ai_digest.delete_discord = orig_del
import common  # noqa: E402
assert common._webhook_url("https://d/api/webhooks/1/t", query="wait=true") == "https://d/api/webhooks/1/t?wait=true"
assert common._webhook_url("https://d/api/webhooks/1/t?thread_id=5", "/messages/9") == \
    "https://d/api/webhooks/1/t/messages/9?thread_id=5"
print("✅ delete old posts")

# ---------- 区画ごとの要約・分類・動向まとめの書き方（summary_rule / tag_guide / overview.layout） ----------
one = [{"source": "s", "title": "t", "summary": "x"}]
p = ai_digest.build_prompt(one, {"summary_rule": "事実だけを1文", "tag_guide": "海外は国際", "title_rule": "助詞を省かない"}, 200)
assert "summary_ja: 事実だけを1文（120字以内）" in p and "のいずれか（海外は国際）" in p
assert "title_ja: 助詞を省かない（40字以内）" in p
p = ai_digest.build_prompt(one, {}, 200)   # 書かなければ今までどおり
assert "何が新しく、なぜ重要かを1〜2文" in p and "のいずれか\n" in p and "title_ja: 内容が分かる簡潔な見出し（40字以内）" in p
assert ai_digest.overview_layout({"layout": "箇条書きだけ"}) == "箇条書きだけ"
assert ai_digest.overview_layout({"group_by": "がん種"}).startswith("がん種ごとに **太字の見出し**")
print("✅ summary_rule / tag_guide / layout")

# ---------- 朝のニュースの株式の欄（news.market） ----------
import market  # noqa: E402


class FakeQuote:
    def __init__(self, closes):
        self.closes = closes

    def raise_for_status(self):
        pass

    def json(self):
        return {"chart": {"result": [{"meta": {"gmtoffset": -14400}, "timestamp": [1793131200, 1793217600, 1793304000],
                                      "indicators": {"quote": [{"close": self.closes}]}}]}}


QUOTES = {"^GSPC": [7700.0, 7743.6, 7720.39], "GOOGL": [320.0, 324.8, 283.82], "AAPL": [340.0, 343.8, None]}
market.requests.get = lambda url, **k: FakeQuote(QUOTES[market.urllib.parse.unquote(url.split("/chart/")[1].split("?")[0])])
market.fetch_rss = lambda src, since: [
    {"title": "アルファベット決算に失望、株価急落 - Reuters", "link": "https://ex.com/a"},
    {"title": "エヌビディア【NVDA】：株価・株式情報 - Yahoo!ファイナンス", "link": "https://ex.com/y"},
    {"title": "アルファベット決算に失望、株価急落 - Reuters", "link": "https://ex.com/a2"}]
MPROMPTS = []
ai_digest.requests.post = lambda url, headers=None, json=None, timeout=None: (
    MPROMPTS.append(json["messages"][0]["content"]) or FakeChat(market.json.dumps(
        {"sp500": "S&P500は小幅に下落しました。", "sp500_refs": [0],
         "movers": [{"name": "アルファベット", "text": "決算に失望し急落しました。", "refs": [0, 9]}],
         "releases": []}, ensure_ascii=False)))
MCFG = {**LCFG, "market": {"quotes": [{"symbol": "^GSPC", "name": "S&P500"}, {"symbol": "GOOGL", "name": "アルファベット"},
                                      {"symbol": "AAPL", "name": "アップル"}],
                           "skip_titles": ["株価・株式情報"], "sources": [{"name": "G", "url": "u"}]}}
emb = market.build_embed(MCFG)
assert emb["title"] == "📈 株式（10/29 終値）", emb["title"]
d = emb["description"]
assert d.startswith("**S&P500 7,720.39（-0.30%）**") and "アルファベット -12.6%｜アップル +1.1%" in d, d
assert "[Reuters](https://ex.com/a)" in d and "業績に影響しそうな発表" not in d   # 空の欄は出さない
assert "株価・株式情報" not in MPROMPTS[0] and MPROMPTS[0].count("アルファベット決算に失望") == 1   # 除外・重複除去
ai_digest.requests.post = lambda *a, **k: (_ for _ in ()).throw(ai_digest.requests.ConnectionError("down"))
assert "解説はLLMが使えなかった" in market.build_embed(MCFG)["description"]   # LLMが落ちても株価は出す
QS = [{"symbol": "^GSPC", "date": "10/29"}, {"symbol": "4661.T", "date": "10/30"}, {"symbol": "9202.T", "date": "10/30"}]
assert market.close_dates(QS) == "米国 10/29・日本 10/30" and market.close_dates(QS[1:]) == "10/30"   # 日米で取引日が違う
assert market.short_names({"name": "ANAホールディングス", "aliases": ["全日空"]}) == ["ANAホールディングス", "ANA", "全日空"]
market.fetch_rss = lambda src, since: [{"title": f"{src['name']}{i}", "link": "u"} for i in range(5)]
heads = market.collect_headlines({"sources": [{"name": "米"}, {"name": "日"}], "max_headlines": 4})
assert [h["title"] for h in heads] == ["米0", "日0", "米1", "日1"]   # 後ろの情報源も上限で切られない
ai_digest.requests.post = lambda url, headers=None, json=None, timeout=None: FakeChat(market.json.dumps(
    {"sp500": "", "movers": [], "releases": [{"text": "インテルが見通しを発表"}, {"text": "グーグルが新型AIを発表", "refs": []}]},
    ensure_ascii=False))
MCFG["market"]["quotes"][1]["aliases"] = ["グーグル"]
d = market.build_embed(MCFG)["description"]
assert "グーグルが新型AI" in d and "インテル" not in d   # 対象外の企業の発表は載せない
print("✅ market")

# ---------- 朝のニュースの PC の見守りの欄（news.pc_health） ----------
import pc_health  # noqa: E402

ASUS = {"Result": {"Obj": [
    {"Name": "BIOS", "Files": [
        {"Version": "1840", "ReleaseDate": "2026/09/23", "Description": "Improve memory", "DownloadUrl": {"Global": "https://x/1840.zip?model=a"}},
        {"Version": "1846", "ReleaseDate": "2026/11/17", "Description": "1. Improve stability<br/>2. Security fix CVE-1&amp;2", "DownloadUrl": {"Global": "https://x/1846.zip?model=a"}},
        {"Version": "Beta", "ReleaseDate": "", "Description": ""}]},
    {"Name": "Intel ME", "Files": [{"Version": "9999", "Description": "ME"}]}]}}
bl = pc_health.parse_bios(ASUS)
assert [f["version"] for f in bl] == ["1846", "1840"], bl   # BIOS の組だけ・新しい順（ME は入れない）
assert bl[0]["desc"] == "1. Improve stability / 2. Security fix CVE-1&2" and bl[0]["url"] == "https://x/1846.zip"
HC = {"pc_health": {"enabled": True, "power_limit_w": 200, "news_sources": [{"name": "n", "url": "u"}],
                    "news_must": ["microcode"]}}
pc_health.read_bios_microcode = lambda: {"bios": "1846", "microcode": 0x12F}
pc_health.whea_count = lambda hours: 0
pc_health.gpu_status = lambda: {"name": "NVIDIA GeForce RTX 4070 Ti SUPER", "attached": "Yes", "power": 200.0, "gen": "4"}
pc_health.latest_bios = lambda model: bl
pc_health.fetch_rss = lambda src, since: []
e = pc_health.build_embed(HC)
d = e["description"]
assert "1846（最新）" in d and "0x12F（対策済み）" in d and "RTX 4070 Ti SUPER｜ダミープラグ あり｜電力の上限 200 W" in d, d
assert "0 件" in d and "⚠️" not in d and e["color"] == pc_health.OK
assert pc_health.build_embed({"pc_health": {**HC["pc_health"], "only_when_alert": True}}) is None   # 知らせることが無い日は出さない
# 古い BIOS・古いマイクロコード・電力の上限が戻った・ダミープラグが外れた・WHEA・ニュース（2回目は出さない）
pc_health.read_bios_microcode = lambda: {"bios": "1601", "microcode": 0x11F}
pc_health.whea_count = lambda hours: 3
pc_health.gpu_status = lambda: {"name": "RTX", "attached": "No", "power": 285.0, "gen": "4"}
pc_health.fetch_rss = lambda src, since: [{"title": "Intel ships microcode 0x130", "link": "https://n/1"},
                                          {"title": "Intel earnings", "link": "https://n/2"}]
e = pc_health.build_embed(HC)
d = e["description"]
assert e["color"] == pc_health.WARN and "新しい版 **1846**" in d and "大事な更新" in d and "ほかに 1840" in d, d
assert "0x11F" in d and "nvidia-smi -pl 200" in d and "ダミープラグが認識されていません" in d and "**3 件**" in d, d
assert "[Intel ships microcode 0x130](https://n/1)" in d and "earnings" not in d, d   # news_must で関係の無いものを外す
assert "microcode 0x130" not in pc_health.build_embed(HC)["description"]   # 一度出した見出しは出さない
pc_health.gpu_status = lambda: None
assert "GPU が見えません" in pc_health.build_embed(HC)["description"]
pc_health.latest_bios = lambda model: (_ for _ in ()).throw(OSError("down"))
pc_health.read_bios_microcode = lambda: {"bios": "1846", "microcode": 0x12F}
assert "1846（ASUS に確かめられませんでした）" in pc_health.build_embed(HC)["description"]   # ASUS が落ちても欄は出す
print("✅ pc_health")

# ---------- 朝のニュースの沿線の欄（news.local） ----------
import local_events  # noqa: E402

T = dt.date(2026, 10, 31)
assert local_events.to_date("11-07", T) == dt.date(2026, 11, 7)
assert local_events.to_date("01-05", dt.date(2026, 12, 20)) == dt.date(2027, 1, 5)   # 年をまたぐ
assert local_events.to_date("", T) is None and local_events.to_date("13-40", T) is None
assert local_events.same_as_any("スターバックス福袋2027抽選販売", ["スターバックス福袋2027"])
assert not local_events.same_as_any("ゴンチャ ルミネ町田店", ["まちだイイモノ〇ごと祭2026"])
local_events.fetch_rss = lambda src, since: [
    {"title": "宇宙交差天 11/7・8開催、JAXA特別公開は要申込 - タウンニュース", "link": "https://ex.com/j"},
    {"title": "スタバ福袋2027、11月4日から抽選受付 - Yahoo!ニュース", "link": "https://ex.com/s"},
    {"title": "座間市民を無料招待、10月25日まで申込 - タウンニュース", "link": "https://ex.com/z"},
    {"title": "ゴンチャ ルミネ町田店オープン", "link": "https://ex.com/g", "source": "号外NET 町田市"}]
LPROMPTS = []
ai_digest.requests.post = lambda url, headers=None, json=None, timeout=None: (
    LPROMPTS.append(json["messages"][0]["content"]) or FakeChat(market.json.dumps({"items": [
        {"kind": "entry", "name": "JAXA相模原キャンパス特別公開", "place": "相模原", "date": "11-07", "date_end": "11-08",
         "deadline": "", "entry_start": "", "note": "要申込", "ref": 0},
        {"kind": "entry", "name": "スターバックス福袋2027", "date": "", "deadline": "", "entry_start": "11-04", "note": "抽選", "ref": 1},
        {"kind": "entry", "name": "スターバックス福袋2027抽選販売", "entry_start": "11-04", "ref": 1},      # 同じもの
        {"kind": "entry", "name": "座間市ホームタウンデー", "deadline": "10-25", "ref": 2},                  # 締切が過ぎた
        {"kind": "opening", "name": "クレーン横丁", "note": "抽選の可能性あり（詳細不明）", "ref": 3},       # 推測
        {"kind": "opening", "name": "ゴンチャ ルミネ町田店", "date": "10-30", "ref": 3}]}, ensure_ascii=False)))
LOC = {**LCFG, "local": {"title": "📍 沿線", "area": "町田〜橋本", "sources": [{"name": "G", "url": "u"}], "remind_days": 7}}
embs = local_events.build_embeds(LOC, today=T)
assert [e["title"] for e in embs] == ["📍 沿線｜✍️ 申込・エントリーが必要", "📍 沿線｜🍽️ 新しいお店・施設"], embs
d = embs[0]["description"]
assert d.index("受付 11/4(水)〜") < d.index("【11/7(土)〜11/8(日)】**JAXA") and d.count("スターバックス") == 1   # 日付の近い順・重複なし
assert "座間" not in d and "クレーン" not in embs[1]["description"]
assert "[号外NET 町田市](https://ex.com/g)" in embs[1]["description"]
# 翌朝: 同じ見出しは読ませない。覚えているものは、近づいたら「⏰ もうすぐ」に出る
LPROMPTS.clear()
embs = local_events.build_embeds(LOC, today=dt.date(2026, 11, 3))
assert LPROMPTS == [] and embs[0]["title"] == "📍 沿線｜⏰ もうすぐ"
assert "11/4(水) 受付開始：**スターバックス福袋2027**" in embs[0]["description"]
assert "11/7(土) 開催：**JAXA相模原キャンパス特別公開**" in embs[0]["description"]
# 必ず見るサイト: page は本文が変わったときだけ読む、titles は初回は覚えるだけ・増えたものを知らせる
PAGES = {"https://jaxa/ev": "<p>2026年11月7日 JAXA相模原キャンパス特別公開（事前申込制）</p>",
         "https://movie/": '<a href="/t/schedule/#cnm1" title="映画A">A</a><a href="/t/schedule/#cnm2" title="映画B">B</a>'}
local_events.fetch_html = lambda url: PAGES[url]
local_events.fetch_rss = lambda src, since: []
PAGE_ASKS = []
ai_digest.requests.post = lambda url, headers=None, json=None, timeout=None: (
    PAGE_ASKS.append(json["messages"][0]["content"]) or FakeChat(market.json.dumps({"items": [
        {"kind": "entry", "name": "相模原キャンパス特別公開2026", "date": "11-07", "note": "事前申込制"}]}, ensure_ascii=False)))
WCFG = {**LCFG, "local": {"title": "📍 沿線", "sources": [], "watch": [
    {"name": "JAXA", "type": "page", "url": "https://jaxa/ev"},
    {"name": "MOVIX", "type": "titles", "title": "🎬 新作", "url": "https://movie/", "pattern": r'schedule/#cnm\d+" title="([^"]+)"'}]}}
common.STATE_DIR = TMP / "w"
embs = local_events.build_embeds(WCFG, today=T)
assert len(PAGE_ASKS) == 1 and "特別公開（事前申込制）" in PAGE_ASKS[0]
assert embs[0]["title"] == "📍 沿線｜✍️ 申込・エントリーが必要" and "• 📌【11/7(土)】**相模原キャンパス特別公開2026**" in embs[0]["description"]
assert "[JAXA](https://jaxa/ev)" in embs[0]["description"] and not any("新作" in e["title"] for e in embs)   # 映画は初回は覚えるだけ
PAGES["https://movie/"] += '<a href="/t/schedule/#cnm3" title="映画C &amp; D">C</a>'
embs = local_events.build_embeds(WCFG, today=T)
assert len(PAGE_ASKS) == 1                                              # 本文が同じページは読み直さない
assert embs[-1]["title"] == "🎬 新作" and embs[-1]["description"].startswith("• 映画C & D\n") and "映画A" not in embs[-1]["description"]
common.STATE_DIR = TMP
print("✅ local events")

# ---------- 受付中・開催中のまとめ（news.local.summary） ----------
D = dt.date(2026, 11, 4)   # 水曜
REC = lambda **k: {"kind": "event", "name": k.get("name", "x"), "place": "", "note": "", "link": "https://l/",
                   "site": "s", "date": "", "date_end": "", "deadline": "", "entry_start": "", "found": "2026-11-01", **k}
SUM_ITEMS = [REC(kind="entry", name="締切後", deadline="2026-11-03"), REC(kind="entry", name="締切前", deadline="2026-11-10"),
             REC(kind="entry", name="締切不明"), REC(name="終わった", date="2026-11-01"),
             REC(name="開催中", date="2026-11-01", date_end="2026-11-08"), REC(name="土曜", date="2026-11-07"),
             REC(name="来週", date="2026-11-14"), REC(name="日付なし"), REC(kind="opening", name="お店")]
secs = dict(local_events.summary_sections(SUM_ITEMS, D))
names = {k.split()[0]: [r["name"] for r in v] for k, v in secs.items()}
assert names["✍️"] == ["締切前", "締切不明"] and names["🎪"] == ["開催中"] and names["🗓️"] == ["土曜", "来週"]
assert names["❔"] == ["日付なし"]                                           # 終わったもの・お店は入れない
# 日付の分からないものは、見つけて7日以内・新しい順に最大件数まで（たまって多すぎた 2026-11-22）
OLD = [REC(name=f"古い{i}", found="2026-10-20") for i in range(3)] + [REC(name=f"新{i}", found=f"2026-11-0{i + 1}") for i in range(3)]
assert [r["name"] for r in dict(local_events.summary_sections(OLD, D, 7, 2))["❔ 日付の分からないイベント"]] == ["新2", "新1"]
# 出どころの名前がアドレスだと Discord がリンクにしない → 文字は「記事」、アドレスは後ろに
assert local_events.link_md(REC(site="https://kawariyuku-machida.com/")) == "[記事](https://l/)（kawariyuku-machida.com）"
assert local_events.link_md(REC(site="kakaku.com")) == "[記事](https://l/)（kakaku.com）"
assert local_events.link_md(REC(site="ウォーカープラス")) == "[ウォーカープラス](https://l/)"
# 終わる日だけ分かるイベント（「〜11/30まで」）は開催中に（date が無くて止まった 2026-11-20）
UNTIL = REC(name="月末まで展示", date_end="2026-11-30")
assert [r["name"] for r in dict(local_events.summary_sections([UNTIL], D))["🎪 開催中（終わる日の近い順）"]] == ["月末まで展示"]
assert "  - 開催 〜11/30(月)" in local_events.summary_line(UNTIL, D)
CAMPS = [REC(kind="campaign", name="終了", date_end="2026-11-03"), REC(kind="campaign", name="月末まで", date_end="2026-11-30"),
         REC(kind="campaign", name="来週から", date="2026-11-10", date_end="2026-11-20"), REC(kind="campaign", name="期間不明")]
camp = dict(local_events.summary_sections(CAMPS, D))["💰 キャッシュレスの還元・キャンペーン（終わる日の近い順）"]
assert [r["name"] for r in camp] == ["来週から", "月末まで", "期間不明"]
assert "  - 期間 〜11/30(月)" in local_events.summary_line(CAMPS[1], D) and "【〜11/30(月)】" in local_events.line(CAMPS[1])
assert [lab for _, lab, r in local_events.soon(CAMPS[1:3], D, 7)] == ["開始"]   # 始まりが近い（月末の終わりはまだ先）
assert [lab for _, lab, r in local_events.soon(CAMPS[2:3], dt.date(2026, 11, 15), 7)] == ["終了"]
assert local_events.weekend_mark(SUM_ITEMS[5], D) == "⭐" and local_events.weekend_mark(SUM_ITEMS[6], D) == ""
assert local_events.weekend_mark(SUM_ITEMS[4], D) == "⭐"                     # 期間中に土日を含む
SUMMARY_DEL, SUMMARY_POST = [], []
orig = (local_events.delete_channel_message, local_events.post_channel)
local_events.delete_channel_message = lambda w, mid: SUMMARY_DEL.append(mid) or True
local_events.post_channel = lambda w, **k: SUMMARY_POST.append(k) or k["ids"].extend(["m3", "m4"])
common.STATE_DIR = TMP / "sum"
common.save_state(local_events.STATE, {"items": SUM_ITEMS, "summary_ids": ["m1", "m2"]})
os.environ.pop("DRY_RUN", None)
os.environ["DISCORD_LOCAL_CHANNEL_ID"] = "123"
local_events.post_summary({"local": {"summary": {"enabled": True}}}, today=D)
assert SUMMARY_DEL == ["m1", "m2"] and common.load_state(local_events.STATE)["summary_ids"] == ["m3", "m4"]   # 前の回は消す
desc = "".join(e["description"] for e in SUMMARY_POST[0]["embeds"])
assert "- ⭐**土曜**\n  - 開催 11/7(土)\n  - [s](https://l/)" in desc    # 名前の下に字下げして内容
assert "- **締切前**\n  - 受付 11/10(火) 締切" in desc
os.environ["DRY_RUN"] = "1"
os.environ.pop("DISCORD_LOCAL_CHANNEL_ID")
local_events.delete_channel_message, local_events.post_channel = orig
common.STATE_DIR = TMP
print("✅ local summary")

# ---------- note_weekly：テーマ別トピック・組み立て・機械チェック ----------
import note_weekly  # noqa: E402

common.save_state("onco_archive", {"items": [
    {"id": "n1", "title": "x", "title_ja": "FDAが新薬Xを承認", "link": "https://ex.com/1", "source": "S", "tag": "新薬・承認",
     "score": 5, "date": "2026-10-20"},
    {"id": "n2", "title": "y", "title_ja": "添付文書改訂", "link": "https://ex.com/2", "source": "PMDA", "tag": "安全性情報",
     "score": 4, "date": "2026-10-19"},
    {"id": "n3", "title": "z", "title_ja": "GL改訂", "link": "https://ex.com/3", "source": "学会", "tag": "ガイドライン",
     "score": 3, "date": "2026-10-18"},
    {"id": "old", "title": "o", "title_ja": "古い", "link": "https://ex.com/o", "source": "S", "tag": "新薬・承認",
     "score": 5, "date": "2026-10-01"}]})
ASKS = []


class FakeNB:
    def ask(self, q):
        ASKS.append(q)
        if "headline_1" in q:
            return json.dumps({"headline_1": "新薬X", "headline_2": "GL改訂", "three_lines": ["一。", "二。", "三。"],
                               "hashtags": ["#新薬X", "乳がん"]}, ensure_ascii=False)
        return ('{"topics": [{"i": 0, "theme": "新薬・承認", "heading": "新薬Xを承認", "conclusion": "FDAが新薬Xを承認しました。", "date": "2026-08-26",'
                ' "before": "記載なし", "next": "", "data": "OS中央値 12.3カ月", "source": "", "url": ""},'
                ' {"i": 2, "theme": "ガイドライン", "heading": "GL改訂", "conclusion": "' + "あ" * 45 + '。画期的です！",'
                ' "before": "", "next": "", "data": "", "source": "学会", "url": "https://ex.com/gl"}]}')

    def close(self):
        ASKS.append("closed")


NWCFG = {"style_file": "style/jibun_yakkyoku.yaml", "split_long_sentences": False, "themes_per_ask": 2,
         "out_dir": str(TMP / "drafts")}
note_weekly.find_audio = lambda *a: None   # 本物の podcast フォルダを見ない
r = note_weekly.make(NWCFG, dt.date(2026, 10, 24), dry_run=True, nb_factory=FakeNB)
assert len(ASKS) == 4 and ASKS[-1] == "closed"                       # テーマ3つ→2回＋見出し1回、最後にノート削除
assert "新薬・承認」「ガイドライン" in ASKS[0] and "古い" not in ASKS[0]   # style の順に2テーマずつ、7日より前は使わない
md = r["md"].read_text(encoding="utf-8")
assert r["md"].name == "2026-W43.md" and md.startswith("# 【週刊がん薬物療法】10/18〜10/24｜新薬X、GL改訂 ほか")
assert md.index("## 新薬・承認") < md.index("## ガイドライン") and "これまで" not in md   # 「記載なし」の行は出さない
assert "[S](https://ex.com/1)" in md                                  # 出典・URLが空なら記事のものを使う
assert md.index("この記事について") < md.index("今週（10/18〜10/24）") and "実験の場" in md   # 冒頭の注意書き
assert "<blockquote>" in r["html"].read_text(encoding="utf-8")
assert "#新薬X" in md and "##新薬X" not in md and "AIは書かない" not in md
memo = "\n".join(r["memo"])
assert "「海外」の表記がありません" in memo and "【海外】がありません" in memo
assert "今週より前の出来事（8/26）" in memo and "出典が報道（ex.com）" in memo
assert "音声版" not in md and "音声" not in r["html"].read_text(encoding="utf-8")   # podcast が無ければ節ごと省く
d2 = note_weekly.build(note_weekly.load_style(NWCFG), {"headline_1": "a", "headline_2": "b", "three_lines": [], "hashtags": []},
                       [], dt.date(2026, 10, 18), dt.date(2026, 10, 24), "2026-W43.mp3")
md2 = note_weekly.to_markdown(d2, [])
assert "「2026-W43.mp3」を埋め込み" in md2 and md2.index("音声版") < md2.index("目次を挿入")   # 音声は3行のすぐ下
assert "使わない語「画期的」" in memo and "感嘆符" in memo and "40字超" in memo
assert "<h2>ガイドライン</h2>" in r["html"].read_text(encoding="utf-8")
print("✅ note_weekly")

# 裏どり: Strata の検索語 → discover → 一次情報（当局ドメイン＋Strata が公式発表と判定したもの）をノートへ → 出典を差し替え
class VerifyNB(FakeNB):
    added = []

    def discover(self, q):
        return [{"url": "https://ex.com/news", "title": "報道"}, {"url": "https://www.fda.gov/x", "title": "FDA approves X"},
                {"url": "https://maker.example/pr.pdf", "title": "新薬X 承認取得のお知らせ"}]

    def add_urls(self, urls):
        VerifyNB.added += urls
        return urls


def fake_strata(prompt, cfg):
    if "検索語" in prompt:
        return [{"i": 0, "query": "FDA approves X"}]
    return [{"i": 0, "primary": True}]   # 記事と同じサイト（ex.com）は除くので、残りは maker.example だけ


note_weekly.strata_json = fake_strata
ASKS.clear()
r = note_weekly.make({**NWCFG, "verify": {"max_items": 1, "per_item": 2}}, dt.date(2026, 10, 24), dry_run=True,
                     nb_factory=VerifyNB)
assert VerifyNB.added == ["https://www.fda.gov/x", "https://maker.example/pr.pdf"], VerifyNB.added
assert "一次情報: https://www.fda.gov/x" in ASKS[0]                  # NotebookLM への一覧に一次情報を添える
t0 = r["doc"]["topics"][0]
assert t0["url"] == "https://www.fda.gov/x" and t0["source"] == "FDA" and t0["verified"]   # 報道URLを一次情報に差し替え
memo = "\n".join(r["memo"])
assert "「新薬Xを承認」：出典が報道" not in memo and "裏どり「FDAが新薬Xを承認」：https://www.fda.gov/x" in memo
print("✅ note_weekly verify")

# ---------- note_hoken（水曜号）：資料選び・テーマ・Q&A・チェック ----------
import note_hoken  # noqa: E402

assert note_hoken.reiwa_date("疑義解釈資料の送付について（その１３）（令和８年９月25日保険局医療課事務連絡）") == dt.date(2026, 9, 25)
assert note_hoken.reiwa_date("令和元年5月1日") == dt.date(2019, 5, 1) and note_hoken.reiwa_date("お知らせ") is None
HK_DOCS = [{"title": "疑義解釈資料の送付について（その13）", "link": "https://www.mhlw.go.jp/q13.pdf", "date": "2026-09-25",
            "source": "厚労省"},
           {"title": "第8回検討会の開催について", "link": "https://www.mhlw.go.jp/kaigi.html", "date": "2026-10-21",
            "source": "厚労省"}]
note_hoken.collect_docs = lambda cfg, today: HK_DOCS
STRATA = []


def hk_strata(prompt, cfg):
    STRATA.append(prompt)
    if "最大3件選んで" in prompt:
        return {"docs": [0, 9]}                                        # 範囲外の番号は捨てる
    return {"theme": "外来化学療法の加算", "items": [0], "questions": ["同じ月に2回算定できる？"],
            "research": "外来化学療法の通知", "query": "外来化学療法 通知"}


note_hoken.strata_obj = hk_strata
HK_ASKS = []


class HokenNB:
    def __init__(self, items):
        self.items, self.pod = items, {}

    def ask(self, q):
        HK_ASKS.append(q)
        if "問・項目を" in q:
            return '{"items": [{"doc": "その13", "no": "問1", "point": "外来腫瘍化学療法診療料の算定"}]}'
        return json.dumps({"three_lines": ["月1回に限り算定します。"], "hashtags": ["外来腫瘍化学療法診療料"], "qa": [
            {"q": "同じ月に2回算定できる？", "answer": "算定できる。", "basis": "その13 問1", "cond": "",
             "source": "厚労省", "url": "https://www.mhlw.go.jp/q13.pdf"},
            {"q": "Q. 公費は？", "answer": "対象です。", "basis": "", "cond": "記載なし", "source": "ブログ",
             "url": "https://blog.example/x"},
            {"q": "Q. 言い換え", "answer": "月1回です。", "basis": "その13 問1", "source": "厚労省",
             "url": "https://www.mhlw.go.jp/q13.pdf"},
            {"q": "Q. 答えなし", "answer": ""}]}, ensure_ascii=False)

    def research(self, query, mode="fast", fallback=None):
        HK_ASKS.append("research:" + fallback)
        return 3

    def sources(self):
        return [{"title": "その13", "url": "https://www.mhlw.go.jp/q13.pdf"}, {"title": "メモ", "url": ""}]

    def close(self):
        HK_ASKS.append("closed")


HKCFG = {"style_file": "style/hoken_kouhi.yaml", "split_long_sentences": False, "out_dir": str(TMP / "drafts")}
note_hoken.make_cover_image = lambda *a: None
r = note_hoken.make(HKCFG, dt.date(2026, 10, 28), dry_run=True, with_audio=False, nb_factory=HokenNB)
assert r["doc"]["title"] == "【保険と公費のギモン】外来化学療法の加算"
assert "[0] 2026-09-25 疑義解釈資料の送付について（その13）" in STRATA[0]
assert "[0] その13｜問1｜外来腫瘍化学療法診療料の算定" in STRATA[1]            # 資料の問からテーマを決める
assert HK_ASKS[1] == "research:外来化学療法 通知" and HK_ASKS[-1] == "closed"
assert "その13 — https://www.mhlw.go.jp/q13.pdf" in HK_ASKS[2] and "メモ —" not in HK_ASKS[2]
qa = r["doc"]["qa"]
assert [q["q"] for q in qa] == ["Q. 同じ月に2回算定できる？", "Q. 公費は？", "Q. 言い換え"] and qa[1]["cond"] == ""
memo = "\n".join(r["memo"])
assert "答え：だ・である調" in memo and "「Q. 公費は？」：根拠" in memo and "行政資料ではありません（blog.example）" in memo
assert "「Q. 言い換え」：「Q. 同じ月に2回算定できる？」と根拠が同じ" in memo
md = r["md"].read_text(encoding="utf-8")
assert md.index("今回の3行") < md.index("ここに note の目次") < md.index("## よくある疑問") < md.index("## 根拠資料")
assert "審査支払機関" in md and "- 第8回検討会" not in md
assert not common.load_state("note_hoken")                           # dry-run は使った資料を記録しない
assert "病院・薬局の薬剤師の業務（調剤" in STRATA[0] and "今週のテーマ" in STRATA[1]   # 水曜号の言い回しは前のまま

# 月曜号・金曜号（editions）: 曜日で号を選び、言い回し・題・決まりを上書きする
HKE = {**HKCFG, "editions": {"fri": {"weekday": 4, "title": "note 下書き（金曜・薬）", "issue_title": "【病院の算定・薬】{theme}",
                                     "magazine": "医科の保険・診療報酬マガジン",
                                     "focus": "病院薬剤師が関わる医科の診療報酬", "issue_name": "今回の金曜号",
                                     "shuffle": True, "extra_rules": ["DPC と出来高を分けて書く。"]},
                             "mon": {"weekday": 0}}}
assert note_hoken.edition_of(HKE, dt.date(2026, 12, 4), []) == "fri"            # 金曜
# 保険の号の音声の投稿: note の URL が入り、読み間違いの返信がその記事に向かう（2026-12-04 本人）
import yomi_errata  # noqa: E402
_am = note_hoken.audio_message({"title": "note 下書き（金曜・薬）"}, "【病院の算定・薬】テスト",
                               "https://editor.note.com/notes/n99b4782dacc5/edit/", 21.6)
assert "約22分" in _am and "表記:音声の読み|正しい読み" in _am
assert yomi_errata.find_target(_am, dt.datetime(2026, 12, 4, 9, tzinfo=yomi_errata.JST), "note 下書き（金曜・薬）") == ("note", "n99b4782dacc5")
assert "記事:" not in note_hoken.audio_message({}, "t", "", 3)
assert note_hoken.edition_of(HKE, dt.date(2026, 12, 7), []) == "mon"            # 月曜
assert note_hoken.edition_of(HKE, dt.date(2026, 12, 2), []) == ""               # 水曜 = 水曜号
assert note_hoken.edition_of(HKE, dt.date(2026, 12, 2), ["--edition", "fri"]) == "fri"
# 2026-12-27: メンバーシップは使わない → 本番の設定の月・金の号も、プラン限定・試し読みなしで公開する
_real = common.load_config()
for _e in ("mon", "fri"):
    _pub = note_hoken.edition_config(_real["note_hoken"], _e)["auto_publish"]
    assert _pub["enabled"] and note_hoken.publish_args(_pub, {"greeting": "x"}) == {"magazine": "医科の保険・診療報酬マガジン", "plan": ""}
assert not _real["series"].get("stock_note")   # 連載の note の形は公開の日まで作らない
ecfg = note_hoken.edition_config(HKE, "fri")
assert ecfg["edition"] == "fri" and "editions" not in ecfg and ecfg["style_file"] == HKCFG["style_file"]
STRATA.clear()
HK_ASKS.clear()
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    r = note_hoken.make(ecfg, dt.date(2026, 12, 4), dry_run=True, with_audio=False, nb_factory=HokenNB)
assert r["doc"]["title"] == "【病院の算定・薬】外来化学療法の加算"
assert "note 下書き（金曜・薬）：【病院の算定・薬】" in buf.getvalue() and "公開するときのマガジン: 医科の保険・診療報酬マガジン" in buf.getvalue()
assert "病院薬剤師が関わる医科の診療報酬に関わる" in STRATA[0] and "今回の金曜号のテーマ" in STRATA[1]
assert "- DPC と出来高を分けて書く。" in HK_ASKS[2]                                # Q&A の決まりに足す
assert r["md"].name == "hoken-fri-20261204.md"
# shuffle: 使っていない資料を先に、使い切ったら使った資料も候補に戻す
seen = []
note_hoken.strata_obj = lambda p, c: seen.append(p) or {"docs": [0, 1]}
got = note_hoken.pick_docs({"shuffle": True, "max_docs": 2}, HK_DOCS, {HK_DOCS[1]["link"]}, note_hoken.random.Random(1))
assert {d["link"] for d in got} == {d["link"] for d in HK_DOCS} and seen[0].index("疑義解釈") < seen[0].index("検討会")
note_hoken.strata_obj = hk_strata
# 作り置きの見出し画像: 名前順に、週ごとに1枚ずつ順番に
pool = TMP / "pool"
pool.mkdir(exist_ok=True)
for nm in ("2-b.png", "1-a.png"):
    (pool / nm).write_bytes(nm.encode())
mon = dt.date(2026, 12, 7)
picks = [note_hoken.pool_image({"cover_pool": str(pool)}, mon + dt.timedelta(weeks=k)).name for k in range(3)]
assert sorted(picks[:2]) == ["1-a.png", "2-b.png"] and picks[2] == picks[0]
assert note_hoken.pool_image({"cover_pool": str(pool)}, mon) == note_hoken.pool_image({"cover_pool": str(pool)}, mon + dt.timedelta(days=4)) \
    or (mon.toordinal() // 7) != ((mon + dt.timedelta(days=4)).toordinal() // 7)
assert note_hoken.pool_image({}, mon) is None and note_hoken.pool_image({"cover_pool": str(TMP / "none")}, mon) is None
# 自動で公開したあとも、テーマと資料を記録して Discord に知らせる（2026-12-23: 公開の結果で state を上書きして落ちていた）
_hk = (note_publish.save_draft, note_publish.publish_draft, note_hoken.post_discord_file)
_posts = []
note_publish.save_draft = lambda *a, **k: ("https://n/x", [])
note_publish.publish_draft = lambda *a, **k: ("https://n/pub", "無料で公開")
note_hoken.post_discord_file = lambda *a, **k: _posts.append(k.get("content"))
note_hoken.make({**HKCFG, "note_post": {"enabled": True}, "auto_publish": {"enabled": True}}, dt.date(2026, 10, 28),
                dry_run=False, with_audio=False, nb_factory=HokenNB)
assert common.load_state("note_hoken")["history"][-1]["date"] == "2026-10-28"
assert len(_posts) == 2 and "note に公開しました（無料で公開）: https://n/pub" in _posts[0]
note_publish.save_draft, note_publish.publish_draft, note_hoken.post_discord_file = _hk
common.save_state("note_hoken", {})
print("✅ note_hoken")

# ---------- qa_deep（疑問深堀り）：患者情報の確認・解釈・資料・まとめ・音声の枠 ----------
import qa_deep  # noqa: E402

QA_STRATA = []


def qa_strata(prompt, cfg):
    QA_STRATA.append(prompt)
    if "送ってよいか" in prompt:
        if "山田" in prompt:
            return {"ok": False, "reasons": ["患者の氏名"], "rewrite": "70代の患者で…"}
        return {"ok": "true"}
    return {"title": "腎機能低下時のカペシタビン", "interpretation": "減量基準を知りたい。",
            "points": ["CrCl 30未満は？", "30〜50は？"], "queries": ["カペシタビン 腎機能 添付文書", "capecitabine renal"],
            "research": "カペシタビンの添付文書と腎機能別の用量"}


qa_deep.strata_obj = qa_strata
r = qa_deep.answer("山田さんのカペシタビン", {}, qid="t0", publish=False)
assert r["status"] == "blocked" and r["privacy"]["rewrite"] == "70代の患者で…" and len(QA_STRATA) == 1   # 外部には何も送らない


def broken(prompt, cfg):
    raise RuntimeError("down")


qa_deep.strata_obj = broken
assert qa_deep.privacy_check("x", {})["ok"] is False                 # Strata が答えないときは止める側
qa_deep.strata_obj = qa_strata
QA_LOG = []


class QANB:
    def __init__(self):
        self.pod, self.nb, self.srcs = {}, "nb1", [{"title": "添付文書", "url": "https://www.pmda.go.jp/pi.pdf"}]

    def research(self, query, mode="fast", fallback=None):
        QA_LOG.append("research")
        return 1

    def sources(self):
        return self.srcs

    def discover(self, q):
        return [{"url": "https://www.pmda.go.jp/pi.pdf"}, {"url": "https://blog.example/a"},
                {"url": "https://pubmed.ncbi.nlm.nih.gov/123/"}]

    def add_urls(self, urls):
        QA_LOG.append(urls)
        self.srcs += [{"title": "論文", "url": u} for u in urls]
        return urls

    def ask(self, q):
        QA_LOG.append(q)
        return json.dumps({"lead": "腎機能が落ちた患者で用量に迷う場面があります。", "three_lines": ["CrCl 30未満は禁忌です。"],
                           "unknown": "透析時のデータはありません。", "hashtags": ["カペシタビン"],
                           "sections": [
                               {"heading": "CrCl 30未満", "paragraphs": ["添付文書では禁忌です。", "減量の目安が示されている。"],
                                "bullets": ["30〜50は75%量"], "sources": [{"title": "添付文書", "url": "https://www.pmda.go.jp/pi.pdf"}]},
                               {"heading": "ブログ", "paragraphs": ["減量します。"],
                                "sources": [{"url": "https://blog.example/a"}]},
                               {"heading": "空", "paragraphs": []}],
                           "wrapup": {"heading": "結局、減量は必要か", "paragraphs": ["CrCl 30未満では使いません。"]}},
                          ensure_ascii=False)

    def close(self):
        QA_LOG.append("closed")


qa_deep.make_cover_image = lambda *a: None
r = qa_deep.answer("70代の腎機能低下患者のカペシタビン", {"out_dir": str(TMP / "qa")}, qid="t1", nb_factory=QANB, publish=False)
assert r["status"] == "done" and r["doc"]["title"] == "【ギモン深堀り】腎機能低下時のカペシタビン"
assert QA_LOG[1] == ["https://pubmed.ncbi.nlm.nih.gov/123/"]           # 一次資料のサイトだけ・既にある資料は足さない
assert "https://pubmed.ncbi.nlm.nih.gov/123/" in QA_LOG[2] and "closed" not in QA_LOG   # ノートは音声まで残す
memo = "\n".join(r["memo"])
assert "「CrCl 30未満」：だ・である調" in memo and "一次資料のサイトではない出典があります（blog.example）" in memo
assert "参考の資料が 2 件だけです" in memo and len(r["doc"]["sections"]) == 2      # 段落の無い節は落とす
md = r["md"].read_text(encoding="utf-8")
assert md.index("今回のギモン") < md.index("腎機能が落ちた") < md.index("この記事のポイント") <     md.index("ここに音声ファイル「t1.mp3」") < md.index("## CrCl 30未満") < md.index("## 結局、減量は必要か") < md.index("## 参考")
assert "※出典：[添付文書](https://www.pmda.go.jp/pi.pdf)" in md and "- 30〜50は75%量" in md
assert "## 資料で分からなかったこと" in md and "個別の患者さんへの判断を示すものではありません" in md
assert "<h2>CrCl 30未満</h2>" in qa_deep.body_html(r["doc"])
import qa_bot  # noqa: E402
assert qa_bot.summary_embeds(r)[1].title == "参考（2件）"
# 音声の枠: 1日3本、朝7:30までは2本、水曜23:00までは1本を空けておく
QCFG = {"audio_reserve": [{"until": "07:30", "n": 2}, {"weekday": 2, "until": "23:00", "n": 1}]}
assert qa_deep.audio_slots({"daily_limit": 3}, QCFG, dt.datetime(2026, 10, 23, 6, 0), used=0) == 1
assert qa_deep.audio_slots({"daily_limit": 3}, QCFG, dt.datetime(2026, 10, 23, 9, 0), used=2) == 1
assert qa_deep.audio_slots({"daily_limit": 3}, QCFG, dt.datetime(2026, 10, 28, 9, 0), used=2) == 0   # 水曜は水曜号の分
assert qa_deep.audio_slots({"daily_limit": 3}, QCFG, dt.datetime(2026, 10, 28, 23, 30), used=2) == 1
# Google に断られたら: 1時間おきにやり直し、最初に断られてから6時間で諦める（2026-11-28 本人）
D = lambda h, m: dt.datetime(2026, 11, 19, h, m)   # noqa: E731
assert qa_deep.rate_limit_retry_at({}, D(6, 15), D(6, 15)) == D(7, 15)
assert qa_deep.rate_limit_retry_at({}, D(6, 15), D(11, 20)) == D(12, 20)   # 6回目（20分ごとに見るので少し遅れてもよい）
assert qa_deep.rate_limit_retry_at({}, D(6, 15), D(12, 20)) is None        # 6時間たった
assert qa_deep.rate_limit_retry_at({"rate_limit_retry_minutes": 30, "rate_limit_give_up_hours": 2},
                                   D(22, 0), D(23, 15)) == D(23, 45)
assert qa_deep.rate_limit_retry_at({}, D(22, 0), D(23, 30)) == dt.datetime(2026, 11, 20, 0, 30)   # 日をまたいでも6時間までは
assert qa_deep.notebook_settings({}, {}, "x")["rate_limit_wait_minutes"] == []   # その場では待たない
# 執筆のスレッドの名前: 持ち込んだ会話の最後の行（話した人の名前は外す）
tn = qa_bot.QABot.thread_name("ルナ: どんな話？\nあなた: 夜の学校で二人きりの話を書いて")
assert tn.startswith("✍️ ") and tn.endswith(" 夜の学校で二人きりの話を書いて")
assert qa_bot.QABot.thread_name("").endswith(" 執筆") and len(qa_bot.QABot.thread_name("あ" * 200)) < 60
print("✅ qa_deep")

# ---------- 薬の名前を言い換えさせない（ギモン深堀りの検索語・しらべの NotebookLM） ----------
import strata_chat  # noqa: E402

assert strata_chat.kana_names("ソルデムとハンプの配合変化をガイドラインで") == ["ソルデム", "ハンプ"]
assert strata_chat.search_queries("ミルリノン 配合変化", "ソルデムとハンプの配合変化")[0] == "ソルデム ハンプ 配合変化"

# しらべが [[検索: …]] を書かずに「調べてみます。」だけで終えたときも調べる（長い答えの中の「確認してみてください」は除く）
assert strata_chat.promised_search("調べてみます。") and strata_chat.promised_search("少し確認してみるね🔎")
assert not strata_chat.promised_search("こんにちは。何を調べたいですか？" * 3)
assert not strata_chat.promised_search("おはよう！")

# ルナの小説: 本文の末尾の「次はどうする？」の提案は切る。本文中の「次はどうしよう」は残す
assert strata_chat.cut_next("本文の終わり。\n\n💡 **次はどうする？**\n**1.** 案A\n**2.** 案B") == "本文の終わり。"
assert strata_chat.cut_next("本文\n---\n次の展開の提案\n1. 案A") == "本文"
_t = "本文\n次はどうしようか、と彼女は考えた。\n続き"
assert strata_chat.cut_next(_t) == _t
# 本文と同じ回で書かせた【次の展開】を、本文と提案4つに分ける（「自由に指定」は数えない、「1. 1.」の重なりも外す）
assert strata_chat.split_next("本文。\n\n【次の展開】\n1. 案A\n2. 2. 案B\n**3.** 案C\n4. 案D\n5. 案E") == \
    ("本文。", ["案A", "案B", "案C", "案D"])
assert strata_chat.split_next("本文。\n\n💡 **次はどうする？**\n**1.** 案A\n**2.** 自分で自由に指定する") == ("本文。", ["案A"])
assert strata_chat.split_next("本文だけ。") == ("本文だけ。", [])


def swap_strata(prompt, cfg):   # Strata が商品名を別の薬の一般名に言い換えた
    return {"title": "ミルリノンの配合変化", "points": ["配合変化は？"], "queries": ["ミルリノン 配合変化"],
            "research": "ミルリノンの添付文書"}


qa_deep.strata_obj = swap_strata
plan = qa_deep.interpret("ハンプとソルデム3Aは混ぜてよい？", {})
assert plan["queries"][0] == "ハンプ ソルデム 添付文書" and "ミルリノン 配合変化" in plan["queries"]
assert "ハンプ、ソルデム" in plan["research"]
NLM_LOG = []


class NLMNB:
    def research(self, query, mode="fast", fallback=None):
        NLM_LOG.append(("research", query, mode))
        return 2

    def ask(self, q):
        NLM_LOG.append(("ask", q))
        return "PMDA の添付文書では、カルペリチド（ハンプ）は…\n\n💡 ほかの輸液も確認されますか？"

    def sources(self):
        return [{"title": "ハンプ 添付文書", "url": "https://www.pmda.go.jp/h.pdf"}, {"title": "メモ", "url": ""}]

    def close(self):
        NLM_LOG.append("closed")


import nlm_notebooks  # noqa: E402

qa_deep.strata_obj = qa_strata
nlm_notebooks.route = lambda q, cfg: None   # 専門ノートに当てはまらない質問（その場のウェブ調査）
hist = [{"role": "user", "content": "点滴の話です"}, {"role": "assistant", "content": "どうぞ"},
        {"role": "user", "content": "ハンプとソルデム3Aは混ぜてよい？"}, {"role": "assistant", "content": "少し調べてみます"}]
r = strata_chat.research_nlm(hist, "ハンプとソルデム3Aは混ぜてよい？", {"notebooklm": {"research_mode": "fast"}}, nb_factory=NLMNB)
assert r["text"] == "PMDA の添付文書では、カルペリチド（ハンプ）は…" and r["sources"] == [("ハンプ 添付文書", "https://www.pmda.go.jp/h.pdf")]
assert "「ハンプ」「ソルデム」の名前のまま" in NLM_LOG[0][1] and NLM_LOG[-1] == "closed"
ask = NLM_LOG[1][1]
assert "相手: 点滴の話です" in ask and ask.count("ハンプとソルデム3Aは混ぜてよい？") == 1 and "少し調べてみます" not in ask
NLM_LOG.clear()
try:
    strata_chat.research_nlm([{"role": "user", "content": "山田さんのハンプ"}], "山田さんのハンプ", {}, nb_factory=NLMNB)
    raise AssertionError("止まらなかった")
except strata_chat.PrivacyBlocked as ex:
    assert ex.privacy["rewrite"] == "70代の患者で…" and NLM_LOG == []   # NotebookLM には何も送らない
# 専門ノートに合えば、そこに聞く。資料に答えが無ければ（【資料なし】）その場のウェブ調査へ
NLM_LOG.clear()
nlm_notebooks.route = lambda q, cfg: "hoken"
nlm_notebooks.ask = lambda key, q, ctx="": {"text": "B008 薬剤管理指導料は…\n\n💡 次は？", "sources": [("通知", "https://www.mhlw.go.jp/a.pdf")],
                                           "name": "しらべ：保険点数"}
r = strata_chat.research_nlm([{"role": "user", "content": "薬剤管理指導料の算定要件は？"}], "薬剤管理指導料の算定要件は？", {},
                             nb_factory=NLMNB)
assert r == {"text": "B008 薬剤管理指導料は…", "sources": [("通知", "https://www.mhlw.go.jp/a.pdf")], "via": "しらべ：保険点数"}
assert NLM_LOG == []                                                   # その場のノートは作らない
nlm_notebooks.ask = lambda key, q, ctx="": None
r = strata_chat.research_nlm([{"role": "user", "content": "薬剤管理指導料の算定要件は？"}], "薬剤管理指導料の算定要件は？", {},
                             nb_factory=NLMNB)
assert r["via"] == "" and NLM_LOG[-1] == "closed"
# 振り分け: 作ってあるノートだけから選ぶ。知らないキーは選ばない
import importlib  # noqa: E402

nlm_notebooks = importlib.reload(nlm_notebooks)
nlm_notebooks.ids = lambda: {"hoken": "nb-h"}
qa_deep.strata_obj = lambda prompt, cfg: {"notebook": "onco" if "がん" in prompt.split("ノート:")[0] else "hoken"}
assert nlm_notebooks.route("外来化学療法の加算は？", {}) == "hoken"
assert nlm_notebooks.route("がんのレジメンは？", {}) is None           # onco は未作成
assert "しらべ：保険点数" == nlm_notebooks.notebooks()["hoken"]["name"]
qa_deep.strata_obj = qa_strata
print("✅ drug names / notebooklm (shirabe)")

# ---------- 朝のニュースの作り置き（3:00 prepare）→ 株式の欄を足して投稿（6:40 post） ----------
import types  # noqa: E402
_orig_post, _orig_market = ai_digest.post_discord, sys.modules.get("market")
SENT_P = []
ai_digest.post_discord = lambda w, **k: SENT_P.append(k)
sys.modules["market"] = types.SimpleNamespace(build_embed=lambda cfg: {"title": "📈 株式", "description": "S&P500"})
PCFG = {"title": "朝のニュース", "webhook_env": "W", "market": {"enabled": True}}
assert ai_digest.post_prepared("newsp", PCFG) is False                      # 作り置きが無い → いつもどおり作る
common.save_state("newsp_prepared", {"made": (dt.datetime.now() - dt.timedelta(hours=13)).isoformat(),
                                     "content": "x", "embeds": []})
assert ai_digest.post_prepared("newsp", PCFG) is False and not SENT_P      # 古すぎる作り置きは使わない
common.save_state("newsp_prepared", {"made": dt.datetime.now().isoformat(), "content": "📰 見出し",
                                     "embeds": [{"title": "📋 今日の動向まとめ"}, {"title": "📍 沿線"},
                                                {"title": "🏛️ 政治・制度"}]})
assert ai_digest.post_prepared("newsp", PCFG) is True
assert [e["title"] for e in SENT_P[0]["embeds"]] == ["📋 今日の動向まとめ", "📈 株式", "📍 沿線", "🏛️ 政治・制度"]
assert SENT_P[0]["content"] == "📰 見出し"
assert ai_digest.post_prepared("newsp", PCFG) is False                      # 1回投稿したら使い終わり
ai_digest.post_discord = _orig_post
if _orig_market is not None:
    sys.modules["market"] = _orig_market
else:
    sys.modules.pop("market")
print("✅ news prepare / post")

# ---------- 週の連載: 自動の回の知らせ（src/series_notify.py） ----------
import series_notify  # noqa: E402
SN = TMP / "last_run.json"
t0 = dt.datetime.now() - dt.timedelta(minutes=1)
assert series_notify.read_last(t0, SN) is None                              # まだ書かれていない
SN.write_text(json.dumps({"status": "ok", "action": "ep", "episode": 3, "title": "周術期", "chars": 7000,
                          "notes": ["読みの要確認: ADAURA"]}, ensure_ascii=False), encoding="utf-8")
run = series_notify.read_last(t0, SN)
e = series_notify.embed(run)
assert e["title"] == "📻 週の連載: 第3回ができました" and "約7,000字（約23分）" in e["description"] and "ADAURA" in e["description"]
assert series_notify.read_last(dt.datetime.now() + dt.timedelta(minutes=5), SN) is None   # 起動より古いものは使わない
e = series_notify.embed(None, "x https://discord.com/api/webhooks/123/abc y")
assert "止まりました" in e["title"] and "abc" not in e["description"] and "webhooks/***" in e["description"]
assert series_notify.embed({"status": "skip", "action": "none"})["title"].endswith("作るものがありません")
assert "🎧 音声: ep3-nlm.mp3（約23分）" in series_notify.embed({**run, "audio": "ep3-nlm.mp3", "audio_minutes": 22.9})["description"]
assert "作れませんでした: 枠" in series_notify.embed({**run, "audio_error": "枠"})["description"]
print("✅ series notify")

# ---------- 週の連載: 台本ができたら NotebookLM の音声（src/series_audio.py） ----------
import series_audio  # noqa: E402
assert series_audio.parse("音声の台帳: 今日 2/5\nsaved: .local\\series\\w\\audio\\ep4-nlm.mp3 (22.9 分)\n") == ("ep4-nlm.mp3", 22.9)
assert series_audio.parse("今日の音声の枠を使い切っています") is None
assert series_audio.target(None) is None
import series_publish  # noqa: E402
assert series_publish.edit_url("n02f6955ae9d5") == "https://editor.note.com/notes/n02f6955ae9d5/edit/"
assert series_publish.edit_url("https://note.com/code/n/n02f6955ae9d5") == "https://editor.note.com/notes/n02f6955ae9d5/edit/"
assert series_audio.target({"status": "ok", "action": "prep", "week": "w"}) is None          # 準備の日は作らない
assert series_audio.target({"status": "error", "action": "ep", "week": "w", "episode": 4}) is None
assert series_audio.target({"status": "ok", "action": "ep", "week": "no-such-week", "episode": 4}) is None   # 台本が無い
print("✅ series audio")

# ---------- 週の連載: 音声の文字起こしと台本の照合（src/series_listen.py。2026-12-24 本人） ----------
import series_listen  # noqa: E402
_lr = [{"start": 5.0, "end": 9.0, "text": "5年生存率は39.2%です"}, {"start": 65.2, "end": 70.0, "text": "差は、ありませんでした。"},
       {"start": 130.0, "end": 133.0, "text": "差はありませんでした"}]
assert series_listen.transcript_text(_lr).splitlines()[1] == "1:05 差は、ありませんでした。"
_lf = {"kind": "事実の違い", "source": "s", "why": "w", "fix": "耳で確かめる"}
_lv = series_listen.verify([{**_lf, "level": "mid", "time": "2:09", "heard": "差はありませんでした。"},
                            {**_lf, "level": "low", "time": "0:01", "heard": "文字起こしに無い文"},
                            {**_lf, "level": "high", "time": "0:59", "heard": "生存率は39.2%"}], _lr)
assert [f["time"] for f in _lv] == ["0:05", "2:10", "0:01"]                      # 重い順。時刻は実際の位置（2回あれば近いほう）
assert _lv[2].get("unverified") and not _lv[0].get("unverified")
_lm = series_listen.message(4, "題", 16.2, {"summary": "要約", "findings": _lv})
import yomi_errata as _ye  # noqa: E402
assert _ye.SERIES_POST.search(_lm).groups() == ("4", "題")                       # この投稿への「OK」・読みの返信も、どの回か分かる
assert "文字起こしに無い文" not in _lm and "🔴 直したい 1件" in _lm                 # 参考（low）は添付だけ
_lm = series_listen.message(4, "題" * 30, 16.2, {"summary": "要" * 900, "findings": [{**_lv[0], "why": "理" * 300, "heard": "聞" * 200}] * 12})
assert len(_lm) < 2000 and "件は添付に" in _lm
assert "✅ 指摘なし" in series_listen.message(1, "", 10, {"summary": "", "findings": []})
_ls = TMP / "listen"
_ls.mkdir(exist_ok=True)
for _x in ("ep2-script.md", "ep2-script-2p.md", "ep3-script.md", "ep3-script-audio.md", "ep2-nlm.mp3", "ep2-nlm-2p.mp3", "ep3-nlm.mp3"):
    (_ls / _x).write_text("x", encoding="utf-8")
    os.utime(_ls / _x, (1000 if _x.endswith(".md") else 2000,) * 2)
assert series_listen.script_for(_ls, 2, _ls / "ep2-nlm-2p.mp3") == "ep2-script-2p.md"     # 2人用の音声は2人用の台本と
assert series_listen.script_for(_ls, 2, _ls / "ep2-nlm.mp3") == "ep2-script.md"
assert series_listen.script_for(_ls, 3, _ls / "ep3-nlm.mp3") == "ep3-script-audio.md"
os.utime(_ls / "ep3-script-audio.md", (3000, 3000))
assert series_listen.script_for(_ls, 3, _ls / "ep3-nlm.mp3") == "ep3-script.md"           # 音声より後に直した台本は使わない
_lk = (series_listen.transcribe, series_listen.ask_claude)
_seen = []
series_listen.transcribe = lambda audio, spans=None: (_seen.append(spans), [{"start": a, "end": b, "text": "聞き直した文"} for a, b in spans])[1]
series_listen.ask_claude = lambda p: (_seen.append(p), {"summary": "後", "findings": []})[1]
assert series_listen.recheck("P", {"summary": "前", "findings": _lv}, TMP / "x.mp3")["summary"] == "後"
assert _seen[0] == [(1, 19), (126, 144)] and "聞き直した文" in _seen[1]             # 参考（low）は聞き直さない
assert series_listen.recheck("P", {"summary": "前", "findings": [_lv[2]]}, TMP / "x.mp3")["summary"] == "前"
series_listen.transcribe, series_listen.ask_claude = _lk
_lo = (series_listen.check, series_audio.tell)
_said, _run = [], {}
series_audio.tell = lambda cfg, t: _said.append(t)


def _boom(*a, **k):
    raise RuntimeError("だめ https://discord.com/api/webhooks/1/abc")


series_listen.check = _boom
assert series_audio.listen({}, TMP, 4, TMP / "x.mp3", _run) is None               # 失敗しても止まらない（音声は貼る）
series_audio.tell_check({}, TMP, 4, None, _run)
assert "確かめができていません" in _said[0] and "abc" not in _said[0]
_run = {}
assert series_audio.listen({"audio_check": False}, TMP, 4, TMP / "x.mp3", _run) is None and not _run
series_audio.tell_check({}, TMP, 4, None, _run)
assert len(_said) == 1                                                           # 切ってあるときは何も言わない
series_listen.check, series_audio.tell = _lo
# 切り取り・補足で足りなければ作り直す（2026-12-26 本人。2回までは 2027-01-02 本人）
_mk = lambda lv, fix="切り取る": {"level": lv, "fix": fix, "source": "条件つきの文", "heard": "崩れた文", "time": "0:01", "kind": "抜け", "why": "w"}
_ck = lambda *fs: (TMP / "c.md", {"summary": "", "findings": list(fs)}, 12.0)
assert not series_audio.needs_remake(None) and not series_audio.needs_remake(_ck(_mk("high"), _mk("low", "音声を作り直す")))
assert series_audio.needs_remake(_ck(_mk("mid", "音声を作り直す"))) and series_audio.needs_remake(_ck(*[_mk("mid")] * 6))
assert "条件つきの文" in series_audio.fix_note(_ck(_mk("mid"))) and "崩れた文" not in series_audio.fix_note(_ck(_mk("mid")))
_rd = TMP / "remake"
(_rd / "audio").mkdir(parents=True, exist_ok=True)
_rm = (series_audio.make, series_audio.listen)
_nc = {"audio_cut": False}                                                      # まず、直し方の案なし（指摘の数で決める）・1回だけ
for _after, _want in ((_ck(), "2"), (_ck(*[_mk("high")] * 7), "1"), (None, "1")):      # 良くなれば2本目、だめなら1本目に戻す
    (_rd / "audio" / "ep4-nlm.mp3").write_text("1", encoding="utf-8")
    series_audio.make = lambda d, n: ((d / "audio" / "ep4-nlm.mp3").write_text("2", encoding="utf-8"), (("ep4-nlm.mp3", 20.0), "ok"))[1]   # 長さは近い（18分と20分）→ 指摘で選ぶ
    series_audio.listen = lambda *a, **k: _after
    _run = {}
    _g, _c, _p = series_audio.remake(_nc, _rd, 4, ("ep4-nlm.mp3", 18.0), _ck(*[_mk("mid")] * 6), _run)
    assert (_rd / "audio" / "ep4-nlm.mp3").read_text(encoding="utf-8") == _want and _run.get("audio_remade", False) is (_want == "2")
    assert _g[1] == (20.0 if _want == "2" else 18.0) and not (_rd / "ep4-audio-fix.txt").exists()
assert series_audio.remake({"audio_remake": False}, _rd, 4, ("x", 1), _ck(*[_mk("mid")] * 6), {})[0] == ("x", 1)
# 長さが2割より大きく違えば、指摘の数にかかわらず長いほう（2027-01-02 本人。ペムブロリズマブ第2回: 17.4分と12.1分）
assert series_audio.pick((17.4, 12), (12.1, 9), 0.2) == (1, "length") and series_audio.pick((12.1, 9), (17.4, 12), 0.2) == (2, "length")
assert series_audio.pick((16.4, 12), (14.0, 9), 0.2) == (2, "findings") and series_audio.pick((17.4, 12), (12.1, 9), 0) == (2, "findings")
assert series_audio.pick((20.0, 1), (16.0, 1), 0.2) == (2, "findings")                       # ちょうど2割は長さで選ばない
series_audio.listen = lambda *a, **k: _ck()
(_rd / "audio" / "ep4-nlm.mp3").write_text("1", encoding="utf-8")
_run = {}
_g, _c, _p = series_audio.remake(_nc, _rd, 4, ("ep4-nlm.mp3", 30.0), _ck(*[_mk("mid")] * 6), _run)   # 2本目（20分）は指摘なしでも、1本目（30分）
assert _g[1] == 30.0 and (_rd / "audio" / "ep4-nlm.mp3").read_text(encoding="utf-8") == "1" and _run["audio_check"]["mid"] == 6
assert "1本目の約30分" in series_audio.remade_text(4, _run) and "2本目 約20分" in series_audio.remade_text(4, _run)
assert "1本目を使います" in series_audio.remade_text(4, {"audio_remade": False})
# 2回まで: 3本目で直れば3本目。枠が無くなれば、そこまででいちばん良い1本
import series_cut  # noqa: E402
import series_note  # noqa: E402
_takes = iter([("2", _ck(*[_mk("mid")] * 7)), ("3", _ck(_mk("mid")))])


def _mk2(d, n):
    global _cur
    _cur = next(_takes, None)
    if not _cur:
        return None, "今日の音声の枠を使い切っています"
    (d / "audio" / "ep4-nlm.mp3").write_text(_cur[0], encoding="utf-8")
    return ("ep4-nlm.mp3", 20.0), "ok"


series_audio.make, series_audio.listen = _mk2, (lambda *a, **k: _cur[1])
(_rd / "audio" / "ep4-nlm.mp3").write_text("1", encoding="utf-8")
_run = {}
series_audio.remake({**_nc, "audio_remake_max": 2}, _rd, 4, ("ep4-nlm.mp3", 20.0), _ck(*[_mk("mid")] * 6), _run)
assert (_rd / "audio" / "ep4-nlm.mp3").read_text(encoding="utf-8") == "3" and _run["audio_take"] == 3
assert [(_rd / "audio" / "_old" / f"take{k}-ep4-nlm.mp3").read_text(encoding="utf-8") for k in (1, 2, 3)] == ["1", "2", "3"]
assert "2回作り直しました（3本目" in series_audio.remade_text(4, _run)
_takes = iter([("2", _ck(*[_mk("mid")] * 7))])
(_rd / "audio" / "ep4-nlm.mp3").write_text("1", encoding="utf-8")
_run = {}
series_audio.remake({**_nc, "audio_remake_max": 2}, _rd, 4, ("ep4-nlm.mp3", 20.0), _ck(*[_mk("mid")] * 6), _run)
assert (_rd / "audio" / "ep4-nlm.mp3").read_text(encoding="utf-8") == "1" and _run["audio_take"] == 1 and "枠" in _run["audio_remake_error"]
_late = dt.datetime.now() - dt.timedelta(hours=2)
assert series_audio.remake(_nc, _rd, 4, ("ep4-nlm.mp3", 20.0), _ck(*[_mk("mid")] * 6), {}, None, _late)[0][1] == 20.0   # 遅くなったら始めない
# 直し方の案（src/series_cut.py）
_cr = [{"start": i * 10.0, "end": i * 10.0 + 10, "text": f"文{i}"} for i in range(20)]
_cp = series_cut.clean({"cuts": [{"from_row": 3, "to_row": 3, "why": "b"}, {"from_row": 2, "to_row": 2, "why": "a"}, {"from_row": 9, "to_row": 99, "why": "x"}],
                        "notes": [{"row": 2, "text": "消えた行"}, {"row": 5, "text": "正しくは 7 → 8 です"}], "remake": [" "]}, _cr)
assert [(c["from_row"], c["to_row"]) for c in _cp["cuts"]] == [(2, 3)] and _cp["notes"] == [{"row": 5, "text": "正しくは 7、8 です"}] and not _cp["remake"]
assert series_cut.windows(_cp, _cr) == [[19.75, 20.25, 39.75, 40.25]]
assert series_cut.note_lines(_cp, _cr, [[20.0, 40.0]]) == ["補足（30秒ごろ）：正しくは 7、8 です"] and series_cut.jtime(125) == "2分5秒ごろ"
assert not series_note.YOMI_LINE.match(series_cut.note_lines(_cp, _cr, [])[0])                 # 読み間違いの行と取り違えられない
assert series_cut.enough(_cp, _cr) and not series_cut.enough({**_cp, "remake": ["x"]}, _cr)
assert not series_cut.enough({"cuts": [{"from_row": 0, "to_row": 5, "why": ""}], "notes": [], "remake": []}, _cr)   # 3割も切るなら作り直す
assert not series_audio.needs_remake(_ck(*[_mk("high")] * 9), (_cp, _cr))                      # 切る・補足で直るなら、多くても作り直さない
assert series_cut.UNKNOWN.search("今回の資料にはありませんので") and series_cut.UNKNOWN.search("まだ分かっていない") and not series_cut.UNKNOWN.search("資料によると差がありました")
_cd = TMP / "cut"
(_cd / "audio").mkdir(parents=True, exist_ok=True)
(_cd / "audio" / "ep4-nlm.mp3").write_bytes(b"old")
_doc = series_cut.build(_cd, 4, _cd / "audio" / "ep4-nlm.mp3", {"cuts": [], "notes": _cp["notes"], "remake": []}, [*_cr, {"start": 200.0, "end": 203.0, "text": "理由は不明です"}])
assert _doc["unknown"] == ["3:20 理由は不明です"] and "裏どり" in (_cd / "ep4-fix-draft.md").read_text(encoding="utf-8")
assert not yomi_errata.SERIES_POST.search(series_cut.message(4, _doc))                         # 案の投稿への「OK」で公開の対象にしない
import podcast_nlm as _pn  # noqa: E402
_pc, _pn.compress = _pn.compress, lambda a, b, *k: 62.0
assert "補足 1個" in series_cut.apply(_cd, 4) and "補足（50秒ごろ）" in (_cd / "ep4-yomi.txt").read_text(encoding="utf-8")
(_cd / "audio" / "ep4-nlm.mp3").write_bytes(b"new")
try:
    series_cut.apply(_cd, 4)
    raise SystemExit("音声が変わっているのに差し替えた")
except RuntimeError:
    pass
_pn.compress = _pc
series_audio.make, series_audio.listen = _rm
print("✅ series listen")

# ---------- 週の連載: note の下書き（src/series_note.py） ----------
import series_note  # noqa: E402
h = series_note.md_to_html("# 題\n## 年表\n| 年月 | 出来事 |\n|---|---|\n| 2002年7月 | **承認** |\n\n- 箇条\n本文 [出典](https://example.org)")
assert "<h2>年表</h2>" in h and "<li><strong>2002年7月</strong>：<strong>承認</strong></li>" in h and "題" not in h
assert "年月" not in h and '<a href="https://example.org">出典</a>' in h and "<li>箇条</li>" in h
_yd = TMP / "yomi"
_yd.mkdir(parents=True, exist_ok=True)
assert series_note.yomi_html(_yd, 1) == ""
(_yd / "ep1-yomi.txt").write_text("# メモ\nHER2：ヘアツー → ハーツー\n自由な一行\n", encoding="utf-8")
assert series_note.yomi_html(_yd, 1) == "<p>【今日の読み間違え】<br>HER2：音声では「ヘアツー」→ 正しくは「ハーツー」<br>自由な一行</p>"
print("✅ series note")

# ---------- 週の連載: 2週に1シリーズ・OK の付いた回だけ公開（src/series_publish_daily.py。2026-12-03 本人） ----------
import series_publish_daily as spd  # noqa: E402
import series_review  # noqa: E402
import yomi_errata  # noqa: E402
_anc = dt.date(2026, 11, 30)
assert spd.next_slot(_anc, 2, None) == _anc
assert spd.next_slot(_anc, 2, dt.date(2026, 12, 7)) == dt.date(2026, 12, 14)     # 前のシリーズが 12/7 に終わる → 12/14
assert spd.next_slot(_anc, 2, dt.date(2026, 12, 14)) == dt.date(2026, 12, 28)    # 起点の日に終わったら次の起点
_sd = TMP / "series"
_wa, _wb = _sd / "20261125-a", _sd / "20261206-b"
for _d in (_wa, _wb):
    (_d / "note").mkdir(parents=True, exist_ok=True)
    (_d / "audio").mkdir(parents=True, exist_ok=True)
_weeks = {"20261120-old": {"title": "古い", "episodes": 7, "dir": str(_sd / "old")},
          "20261125-a": {"title": "A", "episodes": 2, "dir": str(_wa)},
          "20261206-b": {"title": "B", "episodes": 2, "dir": str(_wb)}}
_pub = {"start": "2026-11-30", "every_weeks": 2, "first_week": "20261125-a"}
assert spd.schedule(_weeks, _pub)[:1] == ("20261125-a",)                          # first_week より前の週は出さない
assert spd.schedule(_weeks, _pub)[2] == _anc
# マガジンの名前にメモ（URL・作成日）が続いていても、URL より前だけで探す（2026-12-14）
assert spd.magazine_name({"magazine": "並べて読む: 【タキサン】 https://note.com/x/m/abc（2026-12-04 作成・非公開）"}, "タキサン") == "並べて読む: 【タキサン】"
assert spd.magazine_name({"magazine": "【タキサン】"}, "タキサン") == "【タキサン】"
assert spd.magazine_name({}, "タキサン") == "タキサン"
_wd, _w = _wa, _weeks["20261125-a"]
assert spd.plan(_wd, _w, _anc, dt.date(2026, 11, 27))[0] == "remind"             # 3日前から: 扉絵がまだ
assert spd.plan(_wd, _w, _anc, dt.date(2026, 11, 20))[0] == "none"               # まだ先
(_wd / "cover").mkdir()
(_wd / "cover" / "series_cover.png").write_bytes(b"x")
assert spd.plan(_wd, _w, _anc, dt.date(2026, 11, 27))[0] == "none"               # 扉絵があれば知らせない
assert spd.plan(_wd, _w, _anc, _anc)[:2] == ("hold", 1)                          # 記事・音声がまだ
for n in (1, 2):
    (_wd / f"ep{n}-article.md").write_text("x", encoding="utf-8")
    (_wd / "audio" / f"ep{n}-nlm.mp3").write_bytes(b"x")
_r = spd.plan(_wd, _w, _anc, _anc)
assert _r[:2] == ("hold", 1) and "OK" in _r[2]                                    # OK がまだ → 出さない
assert series_review.parse_review("OK") == "ok" and series_review.parse_review("ｏｋ！") == "ok"
assert series_review.parse_review("保留") == "hold" and series_review.parse_review("OKです、でも") is None
series_review.set_approved(_wd, 1, True, _anc)
assert spd.plan(_wd, _w, _anc, _anc)[:2] == ("publish", 1)
(_wd / "note" / "published_eps.json").write_text(json.dumps({"1": {"url": "u", "date": "2026-11-30"}}), encoding="utf-8")
assert spd.plan(_wd, _w, _anc, _anc)[0] == "none"                                 # 1日1本
assert spd.plan(_wd, _w, _anc, dt.date(2026, 12, 1))[:2] == ("hold", 2)           # 第2回は OK 待ち（途中でも止まる）
series_review.set_approved(_wd, 2, True)
series_review.set_approved(_wd, 2, False)
assert "2" not in series_review.approved(_wd)                                     # 「保留」で外れる
_st = series_review.status_text(_wd)                                              # OK のたびに出す全回の状態（2026-12-06 本人）
assert "OK: 1/2" in _st and "OK 済み: 第1回" in _st and "OK まだ: 第2回" in _st, _st
assert series_review.ranges([1, 2, 3, 5, 7, 8]) == "1〜3・5・7〜8"
(_wd / "note" / "published_eps.json").write_text(
    json.dumps({"1": {"date": "2026-11-30"}, "2": {"date": "2026-12-01"}}), encoding="utf-8")
assert spd.schedule(_weeks, _pub)[0] == "20261206-b"
assert spd.schedule(_weeks, _pub)[2] == dt.date(2026, 12, 14)                     # A が 12/1 に終わる → 次の起点 12/14
(_wb / "note" / "published_eps.json").write_text(
    json.dumps({"1": {"date": "2026-12-14"}, "2": {"date": "2026-12-15"}}), encoding="utf-8")
assert spd.schedule(_weeks, _pub) == (None, {}, dt.date(2026, 12, 28))            # 作り置きが尽きた → 次の起点を知らせる
assert "（約" in series_review.factcheck_text(_wd, 3)                              # 返信先の回を読めるように
assert yomi_errata.SERIES_POST.search(series_review.factcheck_text(_wd, 3, 22.0))
print("✅ series publish (2週に1シリーズ・OK)")

# ---------- 読み間違いの返信（src/yomi_errata.py） ----------
import yomi_errata  # noqa: E402
assert yomi_errata.parse("HER2:ヘルツー|ハーツー") == ("HER2", "ヘルツー", "ハーツー")
assert yomi_errata.parse("HER2：ヘルツー｜ハーツー") == ("HER2", "ヘルツー", "ハーツー")
assert yomi_errata.parse("ありがとう") is None and yomi_errata.parse("a:b|c\nd") is None
assert yomi_errata.errata_line("HER2", "ヘルツー", "ハーツー") == "HER2：音声では「ヘルツー」→ 正しくは「ハーツー」"
_yf = TMP / "yomi.yaml"
_yf.write_text("HER2: ハーツー\n", encoding="utf-8")
assert "もう" in yomi_errata.add_dict("HER2", "ヘルツー", "ハーツー", _yf)
assert "足しました" in yomi_errata.add_dict("irAE", "イラエ", "アイアールエーイー", _yf, dt.date(2026, 11, 26))
import yaml as _yaml  # noqa: E402
assert _yaml.safe_load(_yf.read_text(encoding="utf-8")) == {"HER2": "ハーツー", "irAE": "アイアールエーイー"}
assert "足しました" in yomi_errata.add_series(_yd, 2, "制吐剤", "せいはつざい", "せいとざい")
assert "もう" in yomi_errata.add_series(_yd, 2, "制吐剤", "せいはつざい", "せいとざい")
assert "制吐剤：音声では「せいはつざい」" in series_note.yomi_html(_yd, 2)
assert yomi_errata.find_target("📰 公開\nhttps://note.com/code89314/n/n4985751b4455", dt.datetime.now())[1] == "n4985751b4455"
assert yomi_errata.parse_undo("取り消し:IMiDs") == "IMiDs" and yomi_errata.parse_undo("削除：HER2") == "HER2"
assert yomi_errata.parse_undo("取り消しました") is None and yomi_errata.parse("取り消し:IMiDs") is None
assert "消しました" in yomi_errata.remove_dict("irAE", _yf)
assert _yf.read_text(encoding="utf-8") == "HER2: ハーツー\n"   # 「# 「イラエ」と読んだ」の行も消える
assert "ありません" in yomi_errata.remove_dict("irAE", _yf)
assert "消しました" in yomi_errata.remove_series(_yd, 2, "制吐剤") and "制吐剤" not in series_note.yomi_html(_yd, 2)
print("✅ yomi errata")

# ---------- Strata が止まっている理由（gpu_mode.llm_down_reason） ----------
import gpu_mode  # noqa: E402
_up0, _act0, _bot0 = gpu_mode._up, gpu_mode.comfy_activity, gpu_mode.held_by_bot
gpu_mode.held_by_bot = lambda: False
_ld0 = gpu_mode.llm_loading
gpu_mode.llm_loading = lambda: False
_own0 = gpu_mode.comfy_owner
gpu_mode.comfy_owner = lambda: "手で"
gpu_mode.comfy_activity = lambda: (False, "")
gpu_mode._up = lambda url, headers=None: ":8080" in url
assert gpu_mode.llm_down_reason() == ""
gpu_mode._up = lambda url, headers=None: ":8188" in url
assert gpu_mode.llm_down_reason().startswith("ComfyUI が起動していますが、生成はしていません")
gpu_mode.comfy_activity = lambda: (True, "x")
assert "生成中" in gpu_mode.llm_down_reason()
gpu_mode._up = lambda url, headers=None: False
gpu_mode.llm_loading = lambda: True
assert gpu_mode.llm_down_reason() == gpu_mode.LOADING
gpu_mode.llm_loading = lambda: False
assert gpu_mode.llm_down_reason().startswith("Strata が止まっています")
gpu_mode.llm_loading = _ld0
gpu_mode._up, gpu_mode.comfy_activity, gpu_mode.held_by_bot, gpu_mode.comfy_owner = _up0, _act0, _bot0, _own0
print("✅ llm down reason")

# Discordの分割ロジック
chunks = common._split_text("あ" * 50 + "\n" + "い" * 4500, 1900)
assert all(len(c) <= 1900 for c in chunks) and "".join(chunks) == "あ" * 50 + "\n" + "い" * 4500
print("✅ split")
shutil.rmtree(TMP)

# ---------- backup：入れるもの・外すもの、古いものは keep 個だけ残す（7-Zip は使わない） ----------
import backup  # noqa: E402

with tempfile.TemporaryDirectory() as td:
    B = Path(td)
    (B / "src" / "sub").mkdir(parents=True)
    (B / "src" / "logs").mkdir()
    (B / "src" / "__pycache__").mkdir()
    for f in ("src/.env", "src/sub/a.txt", "src/logs/b.log", "src/__pycache__/c.pyc"):
        (B / f).write_text("x", encoding="utf-8")
    BCFG = {"include": [str(B / "src"), str(B / "nothing")], "exclude": [str(B / "src" / "logs")], "exclude_names": ["__pycache__"]}
    files, missing, total = backup.collect(BCFG)
    assert sorted(p.name for p in files) == [".env", "a.txt"] and missing == [str(B / "nothing")] and total == 2
    (B / "out").mkdir()
    for n in ("info-digest-20261101.7z", "info-digest-20261108.7z", "info-digest-20261115.7z", "other.7z"):
        (B / "out" / n).write_text("", encoding="utf-8")
    assert backup.prune(B / "out", 2) == ["info-digest-20261101.7z"]
    assert sorted(p.name for p in (B / "out").iterdir()) == ["info-digest-20261108.7z", "info-digest-20261115.7z", "other.7z"]
    os.environ.pop("BACKUP_PASSWORD", None)
    try:
        backup.run({"targets": [{"dest": str(B / "out")}], "include": []}, dt.date(2026, 12, 12))
        raise AssertionError("合言葉なしで作れてしまう")
    except RuntimeError as ex:
        assert "BACKUP_PASSWORD" in str(ex)
    # つながっていないドライブの置き場所は外す。写すときは .part を経て同じ名前に
    assert backup.targets({"targets": [{"dest": str(B / "t1"), "keep": 8}, {"dest": "Q:\\nothing"}]}) == [(B / "t1", 8)]
    assert backup.copy_to(B / "out" / "info-digest-20261115.7z", B / "t2").name == "info-digest-20261115.7z"
    assert [p.name for p in (B / "t2").iterdir()] == ["info-digest-20261115.7z"]
print("✅ backup")

# ---------- pc_sleep：眠らせてよいかの判断（記録だけ） ----------
import pc_sleep  # noqa: E402

PSC = {"idle_minutes": 30, "next_job_minutes": 60, "keep_awake": [{"from": "21:00", "to": "25:00"}]}
PSI = {"idle": 45, "kept_awake": False, "gpu": 0, "bot_children": [], "bot_log": 50, "claude": 90, "locks": [], "audio_wait": 0,
       "tasks": [{"name": "info-digest qa bot", "running": True, "next": None},
                 {"name": "info-digest pc sleep", "running": True, "next": "2026-12-27T10:10:00"},
                 {"name": "info-digest series publish", "running": False, "next": "2026-12-27T12:00:00"}]}
PSN = dt.datetime(2026, 12, 27, 10, 0)
assert pc_sleep.reasons(PSI, PSC, PSN) == []
assert "GPU が見えない" in pc_sleep.reasons({**PSI, "gpu": None}, PSC, PSN)[0]
assert "もうすぐ" in pc_sleep.reasons(PSI, PSC, dt.datetime(2026, 12, 27, 11, 5))[0]
for k, v in {"idle": 3, "kept_awake": True, "gpu": 80, "bot_children": ["claude.exe"], "bot_log": 1, "claude": 2,
             "locks": ["llm_busy.onco.lock"], "audio_wait": 1,
             "tasks": [{"name": "info-digest series", "running": True, "next": None}]}.items():
    assert len(pc_sleep.reasons({**PSI, k: v}, PSC, PSN)) == 1, k
for h, m, want in ((20, 59, False), (21, 0, True), (0, 59, True), (1, 0, False), (3, 0, False)):
    assert pc_sleep.in_window(dt.datetime(2026, 12, 27, h, m), "21:00", "25:00") is want, (h, m)
PSP = [{"pid": 1, "ppid": 0, "name": "python.exe", "cmd": "python src\\qa_bot.py --log"},
       {"pid": 2, "ppid": 1, "name": "python.exe", "cmd": "python src\\qa_bot.py --log"},
       {"pid": 3, "ppid": 2, "name": "conhost.exe", "cmd": ""}, {"pid": 9, "ppid": 8, "name": "claude.exe", "cmd": ""}]
assert pc_sleep.bot_children(PSP) == []
assert pc_sleep.bot_children(PSP + [{"pid": 4, "ppid": 2, "name": "cmd.exe", "cmd": ""}, {"pid": 5, "ppid": 4, "name": "claude.exe", "cmd": ""}]) == ["claude.exe", "cmd.exe"]
assert pc_sleep.summary([{"at": "2026-12-27T10:00:00", "sleep": False, "why": ["x"]}, {"at": "2026-12-27T10:10:00", "sleep": True, "why": []},
                         {"at": "2026-12-27T10:20:00", "sleep": True, "why": []}]) == ["12/27 10:00 起きたまま: x", "12/27 10:10 眠らせるところ"]
print("✅ pc sleep")

# ---------- gpu_watch：GPU が外れたら、空いたときに再起動 ----------
import gpu_watch  # noqa: E402

GWN = dt.datetime(2026, 12, 27, 14, 20)
GWB = dt.datetime(2026, 12, 27, 8, 7)
GWC = {"max_per_day": 3}
assert gpu_watch.decide({}, True, [], GWN, GWB, GWC)[0] == "none"
# 使用中は知らせるだけ（1回だけ）→ 空いたら再起動
act, text, gws = gpu_watch.decide({}, False, ["0分前に操作"], GWN, GWB, GWC)
assert act == "notify" and "0分前に操作" in text and "再起動" in text
assert gpu_watch.decide(gws, False, ["0分前に操作"], GWN, GWB, GWC)[0] == "none"
act, text, gws = gpu_watch.decide(gws, False, [], GWN, GWB, GWC)
assert act == "restart" and gws["restarted_at"] and len(gws["history"]) == 1
# 予告のあいだは待つ。戻れば知らせて、回数だけ残す
assert gpu_watch.decide(gws, False, [], GWN + dt.timedelta(minutes=5), GWB, GWC)[0] == "none"
act, text, back = gpu_watch.decide(gws, True, [], GWN + dt.timedelta(minutes=5), GWN + dt.timedelta(minutes=3), GWC)
assert act == "notify" and "戻りました" in text and back == {"history": gws["history"]}
assert gpu_watch.decide(gws, True, [], GWN, GWB, {"recovered_note": "記録を始め直す"})[1].endswith("\n記録を始め直す")
# 再起動しても戻らない・取り消された → 1回知らせて、もう再起動しない
for boot, word in ((GWN + dt.timedelta(minutes=3), "戻りません"), (GWB, "取り消された")):
    act, text, gave = gpu_watch.decide(gws, False, [], GWN + dt.timedelta(minutes=20), boot, GWC)
    assert act == "notify" and word in text
    assert gpu_watch.decide(gave, False, [], GWN + dt.timedelta(hours=9), boot, GWC)[0] == "none"
# 24時間の上限。古い回は数えない
hist = [(GWN - dt.timedelta(hours=h)).isoformat(timespec="seconds") for h in (30, 20, 10, 2)]
assert gpu_watch.decide({"history": hist}, False, [], GWN, GWB, GWC)[0] == "notify"
assert gpu_watch.decide({"history": hist[:3]}, False, [], GWN, GWB, GWC)[0] == "restart"
# 電圧の記録（HWiNFO）が止まったら1回だけ知らせる
import tempfile as _gwt  # noqa: E402
with _gwt.TemporaryDirectory() as _d:
    _p = gpu_watch.Path(_d)
    assert gpu_watch.last_record(_p) is None
    (_p / "gpu-1.csv").write_bytes(b"Date,Time,+12V [V]\r\n28.12.2026,23:30:2.226,12.096\r\nDate,Time,+12V [V]\r\n")
    (_p / "gpu-2.csv").write_bytes(b"Date,Time,+12V [V]\r\n27.12.2026,9:05:1.000,12.096\r\n")
    assert gpu_watch.last_record(_p) == dt.datetime(2026, 12, 28, 23, 30, 2)
RN, RB, RC = dt.datetime(2026, 12, 30, 12, 0), dt.datetime(2026, 12, 30, 8, 0), {"stale_minutes": 10, "how_to": "押す"}
old = RN - dt.timedelta(hours=2)
assert gpu_watch.decide_recording({"told": True}, RN - dt.timedelta(minutes=1), RN, RB, RC) == ("", {})   # 動いている
assert gpu_watch.decide_recording({}, old, RN, RN - dt.timedelta(minutes=5), RC) == ("", {})   # 起動した直後は待つ
text, rs = gpu_watch.decide_recording({}, old, RN, RB, RC)
assert not text and rs["since"]
text, rs = gpu_watch.decide_recording(rs, old, RN + dt.timedelta(minutes=5), RB, RC)
assert "12-30 10:00" in text and text.endswith("押す") and rs["told"]
assert gpu_watch.decide_recording(rs, old, RN + dt.timedelta(hours=1), RB, RC)[0] == ""   # くり返さない
# つけっぱなしの待ち受け・見張りは「仕事中」に数えない
assert pc_sleep.reasons({**PSI, "tasks": [{"name": f"info-digest {n}", "running": True, "next": "2026-12-27T10:05:00"}
                                          for n in ("claude remote", "gpu watch")]}, PSC, PSN) == []
print("✅ gpu watch")
