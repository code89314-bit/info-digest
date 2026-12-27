# 引き継ぎメモ：info-digest をローカルLLMサーバーで動かす

このファイルは、ローカルLLMサーバー上で作業する Claude Code 向けの引き継ぎ資料です。
これまでの経緯・現在の構成・次にやってほしい作業をまとめています。
リポジトリ: https://github.com/code89314-bit/info-digest （Public）

---

## 1. 背景（ユーザーの目的）

- Xを見ると、インプ稼ぎの定型投稿ばかりで時間を取られる。
- 本当に欲しい情報は次の3つだけ。それをDiscordの専用チャンネルで受け取りたい。
  1. 地震情報
  2. 医薬品の供給情報
  3. AI関連。ただし「VRAM 16GB以下で動く ComfyUI・ローカルLLM」に絞り、**日本語の記事だけ**
- X APIは従量課金（投稿1件の読み取りにつき$0.005）なので、一次情報源（気象庁・厚労省・Zenn/Qiita）から直接取得する方針にした。
- AI記事の選別・要約に使うLLMを、Claude API から**ユーザーが自前で立てたローカルLLMサーバー**に切り替えたい ← **今回の作業**

## 2. 現在の構成（稼働中）

GitHub Actions（無料・Public リポジトリ）で定期実行し、Discord Webhook に投稿している。
既読管理は `state/*.json` に保存し、Actions 自身がコミットしている（`state: xxx` というコミットはこれ）。

| ワークフロー | スクリプト | 情報源 | 実行タイミング（JST） | 状態 |
|---|---|---|---|---|
| 地震・津波情報 | `src/earthquake.py` | P2P地震情報 API v2 `https://api.p2pquake.net/v2/history?codes=551&codes=552` | 5分ごと | 稼働中 |
| 医薬品供給情報 | `src/drug_supply.py` | 厚労省「医療用医薬品供給状況報告」ページの最新Excel（`今回掲載時の更新有無`= New の行） | 平日 10:17 / 13:17 / 16:17 / 19:17 | 稼働中 |
| AI・LLMダイジェスト | `src/ai_digest.py` | Zenn・Qiita のタグ別RSS（11本、`config.yaml` 参照） | 毎日 5:30 | 稼働中 |

```
config.yaml                 全設定（ユーザーが直接編集する前提。日本語コメントあり）
src/common.py               設定・state の読み書き、Discord投稿（2000字・10embed制限の分割、429リトライ、DRY_RUN=1で標準出力のみ）
src/earthquake.py           震度3以上と津波予報を投稿。初回実行は既読化のみ
src/drug_supply.py          Excelのヘッダー行を自動検出。供給停止/限定出荷/通常出荷に分類。watchlist一致を⭐で別枠表示
src/ai_digest.py            RSS取得 → LLMで選別・日本語要約 → タグ別embedで投稿
tests/test_offline.py       ネットワークなしのテスト（`python tests/test_offline.py`）。変更したら必ず通すこと
.github/workflows/*.yml     定期実行の定義（cron はUTC表記）
```

GitHub Secrets（登録済みのもの）:
`DISCORD_WEBHOOK_EARTHQUAKE`, `DISCORD_WEBHOOK_DRUG`, `DISCORD_WEBHOOK_AI`。
`ANTHROPIC_API_KEY` は任意で、未登録の可能性が高い。未登録だと `fallback_keywords` によるキーワード一致になる。

### ai_digest.py の現在のLLM呼び出し

- `select_with_claude(items, cfg)`: Anthropic Messages API（`https://api.anthropic.com/v1/messages`）を `requests` で直接呼んでいる。SDKは使っていない。
- プロンプトは `PROMPT` 定数。`config.yaml` の `focus` / `exclude` / `interests` / `tags` / `max_items` を埋め込む。
- LLMには次の形式の **JSONだけ** を出力させ、正規表現 `\{.*\}` で抜き出して `json.loads` している。
  `{"items":[{"i":候補番号,"title_ja":"...","summary_ja":"...","tag":"..."}]}`
- 失敗時（キー無し・HTTPエラー・JSON解釈失敗）は `None` を返し、`select_by_keywords()` にフォールバックする。
- 候補は最大 `max_candidates`（既定120）件。1件あたり「タイトル＋本文冒頭300字」をプロンプトに入れる。

## 3. 今回やってほしい作業

### 3-1. LLM呼び出しをプロバイダー切り替え式にする

`config.yaml` の `ai_digest` に、次のような設定を追加する。

```yaml
  llm:
    provider: openai_compat        # openai_compat | anthropic | none
    base_url: http://localhost:11434/v1   # Ollama の例。LM Studio は :1234/v1、llama.cpp server は :8080/v1
    model: qwen3:14b               # サーバーで実際に動いているモデル名に合わせる
    api_key_env: LOCAL_LLM_API_KEY # 不要なら空でよい
    timeout: 600
    temperature: 0.2
```

- `openai_compat` は `POST {base_url}/chat/completions` を呼ぶ。Ollama / LM Studio / llama.cpp / vLLM で共通に使える。
- 既存の `anthropic` 経路は残す（ユーザーが品質比較のために戻せるように）。
- 失敗したらキーワード一致に落ちる、という現在の挙動は維持する。

### 3-2. ローカルLLM向けの堅牢化（16GB VRAMを想定）

- **JSON出力の安定化**: サーバーが対応していれば `response_format: {"type":"json_object"}` を付ける（Ollama は `format: "json"` でも可）。抜き出しに失敗したら1回だけ再試行する。
- **思考タグの除去**: Qwen系などが出力する `<think>...</think>` を、JSONを抜き出す前に削除する。
- **文脈長対策**: 候補が多いとVRAMを圧迫する。`batch_size`（例: 25件）ごとに選別し、最後に重複除去と件数上限をかける2段階方式にする。1件あたりの本文は200字程度に絞ってよい。
- 候補番号 `i` が範囲外・非整数のときは捨てる（既存コードは対応済み）。

### 3-3. 実行場所を分ける（重要）

GitHub Actions のランナーはクラウド上にあるため、自宅のLLMサーバーには届かない。
LLMサーバーを外部公開するのはセキュリティ上すすめない（ユーザーにも同じ説明をしている）。

- **地震・医薬品**: 今までどおり GitHub Actions（PCの電源状態に関係なく動く必要があるため）
- **AIダイジェスト**: LLMサーバー上で定期実行する（Linux なら cron または systemd timer、Windows ならタスクスケジューラ）
  - `.github/workflows/ai_digest.yml` の `schedule:` は削除するかコメントアウトする（二重投稿防止）。`workflow_dispatch` は残してよい。
  - Discord Webhook URL はサーバー側の `.env` などに置き、**リポジトリにコミットしない**（Public リポジトリのため）。`.gitignore` に `.env` を追加すること。
  - 既読管理 `state/ai_digest.json` の扱い: サーバー上のローカルファイルとして持つ方式を推奨（git push は不要になる）。その場合 `state/ai_digest.json` も `.gitignore` 対象にするか、サーバー専用の state ディレクトリを環境変数で指定できるようにする。
  - 実行時刻にサーバーが落ちていた場合に備え、`lookback_hours`（現在36）と既読管理で取りこぼしがないことを確認する。

### 3-4. 動作確認

1. `python tests/test_offline.py` が通ること（`openai_compat` 経路のモックテストを追加する）
2. `DRY_RUN=1 python src/ai_digest.py` で、実際のRSSとローカルLLMを使い、Discordに投稿せず出力を確認する
3. 問題なければ本番実行して、#ai-llm チャンネルに届くことをユーザーに確認してもらう

### 3-5. 実施結果（2026-10-21、LLMサーバー上の Claude Code）

- LLMサーバー = このリポジトリを置いたWindows PC（`D:\info-digest`）。LLM は同じPCの **Strata**（2026-10-30 から Qwen3.6-35B-A3B。それまでは Qwen3.8-Flash-Next Q2_0。`http://127.0.0.1:8080/v1`、APIキー必須）。
- `ai_digest.llm`（`config.yaml`）で `openai_compat` / `anthropic` / `none` を切り替え。`extra_body` はサーバー独自の項目をそのまま渡す（Strata は `reasoning_budget_tokens`）。
- バッチ選別（既定25件）→ 重複除去 → `score` 順に `max_items` 件。`<think>` 除去・JSON解釈失敗時1回再試行・`response_format` 非対応なら外して再送。
- 秘密情報は `.env`（`common.load_dotenv()` が読む）。既読管理は `INFO_DIGEST_STATE_DIR=D:\info-digest\.local\state`（`state/ai_digest.json` の内容で初期化済み）。`.env` `.venv/` `.local/` は `.gitignore` 済み。
- 定期実行: タスクスケジューラ「info-digest AI」が毎日 5:30 に `scripts/run_ai_digest.ps1` を実行（PC停止中に過ぎた分は起動後に実行）。LLMサーバーが応答しなければ最大180分待ち（ComfyUI使用中など）、それでもだめならキーワード一致で投稿。ログは `.local/logs/`。
- `.github/workflows/ai_digest.yml` の `schedule:` はコメントアウト（`workflow_dispatch` は残した）。
- 追加: **海外の話題** `ai_global`（`config.yaml` の別区画）。Reddit（r/LocalLLaMA・r/comfyui・r/StableDiffusion の日間上位）・Hacker News・HFトレンド・ComfyUI/Ollama のリリースを、LLMが日本語で要約して**別チャンネル**（`DISCORD_WEBHOOK_AI_GLOBAL`）に投稿。`python src/ai_digest.py ai_global` で実行、既読管理は `state/ai_global.json`、`llm:` を省略すると `ai_digest` の設定を使う。タスク「info-digest AI global」が毎日 5:35（2026-10-28 に 12:00 から変更。休日の日中にルナ・ComfyUI と重ならないよう朝にまとめた）。候補110件で約10分。#ai-llm の「日本語記事のみ」の方針はそのまま。

- 追加: **がん薬物療法** `onco`（`config.yaml` の別区画、`DISCORD_WEBHOOK_ONCO`）。国内（PMDA 承認審査・安全対策、厚労省 報道発表、Minds）＋海外（ESMO・NCI・OncLive・Targeted Oncology・CancerNetwork。FDA公式はこのPCから403/404のため報道で代替）。
  - 投稿の先頭に LLM が書く「📋 今日の動向まとめ」（`overview`、がん種別）。冒頭に注意書き（`notice`）。
  - `llm.dedupe: true` で、出典違いの同じ出来事を最後にLLMで1件にまとめる（全区画共通）。
  - `podcast.summarize: true`: 選別だけ Strata。選んだ記事のURLを NotebookLM に読ませ、見出し・要約（`ask` 1回＋途中で切れた分の聞き直し1回）と動向まとめ（`ask` 1回）を NotebookLM が書く。同じノートで音声も作る。NotebookLM が使えなければ Strata の要約で投稿。
  - **podcast**（`src/podcast_nlm.py`）: NotebookLM（`E:\onco_tekisei` と同じ notebooklm-py・認証・1日上限台帳 `audio_usage.json`）で音声概要を作り、ffmpeg で10MB以下に圧縮して Discord に添付。失敗時は理由を1行投稿。
  - タスク「info-digest onco」毎日 6:00（2026-11-19 に 6:30 から。学習 4:00 の後。NotebookLM の認証延命は 5:30）。
  - 既知の限界: Strata の Q2_0 量子化モデルは、要約に中国語の字体や英語が混ざることがある。
  - **2026-10-21 週単位・曜日テーマに変更**（`src/onco_news.py`、タスクは `-Module onco_news`）: 毎日 Strata が選別・分類して `state/onco_archive.json` にためる（投稿なし。安全性情報で score≥4 だけ即日テキスト）。`onco.schedule` で 月 新薬 / 火 治療ストラテジー / 水 ガイドライン / 木 治験 / 金 安全性・行政 / 土 週間まとめ / 日 休み。その曜日は直近7日のアーカイブを NotebookLM に読ませて、トピック抽出まとめ＋要約＋podcast。テーマの記事が `episode.min_items` 未満の週は作らない。国内ソースに薬事日報・AnswersNews・QLifePro を追加（国内RSSはがん関連が少なく、国内の拡充は②学習番組のクロールと合わせて行う）。
  - ②**学習番組** 実装済み（`src/learn.py`、`config.yaml` の `learn`、タスク「info-digest learn」毎日 4:00。2026-11-19 に 6:00 から変更し、Discord への投稿は `learn.post_at` の 5:50 まで待つ）。Strata が categories×seeds から学習テーマ（title / core / research）を作って `state/learn.json` に蓄え、毎日1つ選んで NotebookLM のウェブ調査（`source add-research --mode fast --import-all`）で一次資料を集め、要点を投稿＋podcast。PMDA 検索・DuckDuckGo・Bing のスクレイピングは使えなかったので、資料探しは NotebookLM に任せた。`ai_digest.ja_fix()` で Strata 出力の簡体字を日本語に置換。
  - **NotebookLM の認証**: notebooklm-py を 0.8.5 に更新（NotebookLM が notebook.google.com に移り 0.3.4 は動かない）。ブラウザログインの Cookie は数時間で切れるため、`notebooklm login --master-token --account <email>` で長期のマスタートークンを作成済み（`~/.notebooklm/profiles/default/master_token.json`、パスワード相当の機密）。`podcast_nlm.ensure_auth()` は使う直前に毎回 `notebooklm auth refresh` で Cookie を発行し直す。Chrome の Cookie 読み取り（`--browser-cookies chrome`）は app-bound 暗号化のため管理者権限が必要で不採用。
  - （当初の計画メモ）②**学習番組**。Strata が公開情報（PMDA の RMP・適正使用ガイド資材、国内学会の治療ガイドライン、治療の変遷）を巡回してテーマ候補を作り、毎日ランダムに1つ選んで「情報の核」と一次資料（論文・メーカー資料・ガイドライン）のリンクを集め、NotebookLM で掘り下げ podcast を作る。扱ったテーマは記録して繰り返さない。音声はニュース1＋学習1で1日2本（上限3本）。PMDA の RMP 一覧は JS 描画で単純取得できないので要調査。

### 3-6. 次の作業：note 週刊マガジン「週刊がん薬物療法ニュース」の下書き生成（2026-10-21 依頼）

**目的**: がん薬物療法の1週間分を、ユーザーの note「じぶんの薬局」（https://note.com/code89314）の文体で、週1本の記事の**下書き**にする。
公開はユーザーが手で行う（note に公式の投稿APIは無く、ブラウザ自動操作はアカウント停止のリスクがあるため、自動投稿はしない）。

**文体・編集設定**: `style/jibun_yakkyoku.yaml`（2026-10-21 改訂。**最優先は `editorial_policy`**）
- 方針: 診療の合間に素早くキャッチアップするための「見出し集」。**解釈は入れずファクトのみ**、各トピックは「結論 → これまで → これから」、**1文40字以内**。掘り下げは一次資料で、という前提。
- `prompt_digest` を NotebookLM への質問の先頭に付ける。`issue`（全体構成）・`topic_block`（ラベル付きの行：結論／これまで／これから／データ／出典）・`rules`・`fixed_footer`・`hashtags` を使う。
- **過去記事を NotebookLM の資料に入れない**（ニュースの事実に昔の記事の内容が混ざるため）。資料は今週の記事だけ、書き方は指示として渡す。

**作るもの**: `src/note_weekly.py`（`config.yaml` に `note_weekly:` 区画を追加。`style_file: style/jibun_yakkyoku.yaml`、`webhook_env`、`enabled` など）
1. 土曜の週間まとめ（`onco_news.py` の sat）の後に実行。素材は直近7日の `onco_archive.json`（全タグ）。学習番組（learn）は今号では使わない。
2. NotebookLM のノート（`podcast_nlm.Notebook`）に今週の記事URLを資料として入れる。sat の回で作ったノートを使い回せるなら使い回す（チャット回数の節約）。
3. 質問は分けて行う（長い回答は途中で切れるため）。各トピックは JSON（`heading`, `conclusion`, `before`, `next`, `data`, `source`）で受け取り、組み立てはコード側で行う（型を崩さないため）:
   - ① テーマごとのトピック（`issue.sections.themes.order` の順。1回で1〜2テーマ）
   - ② タイトル用の重要トピック2つ（各15字以内）と「今週の3行」（各30字以内）。①の結果を渡して選ばせる
   - NotebookLM のチャットにも1日の回数制限があるので、合計4〜5回以内に収める
4. 組み立て: `issue.title` → あいさつ1文 → 今週の3行 → 目次の位置メモ（「※ここに note の目次を挿入」）→ テーマ別（記事の無いテーマは省く。値が空の行は出さない）→ 一次資料リンク（まとめ）→ 編集後記（任意の空欄）→ `fixed_footer` → ハッシュタグ。
5. 機械チェック（下書きの末尾に「確認メモ」として付ける。公開時にユーザーが消す）:
   - 40字を超える文、`voice.forbidden_phrases` の語、「だ。」「である。」、絵文字・「→」・感嘆符
   - 出典の無いトピック、「海外」表記の無い FDA/EMA の承認、数値を含むのに出典の無いトピック
   - `ja_fix()` で簡体字の置換
   - 違反は自動で直さず列挙する（どこを直すかはユーザーが決める）。ただし40字超の文だけは、LLMに「意味を変えずに分割」させた案を併記してよい
6. 出力:
   - `.local/note_drafts/{年}-W{週}.md`（Markdown）と `.html`（note に貼っても見出し・太字・リンクが崩れないよう、ブラウザで開いて全選択コピー → note に貼り付け、で使える簡素なHTML。大見出し=h2、小見出し=h3）
   - Discord の下書き用チャンネル（新しい Webhook `DISCORD_WEBHOOK_NOTE`。ユーザーに作成してもらう）に、「今週の3行」と、md・html のファイル添付で通知
7. まず `python src/note_weekly.py --dry-run` で今週分の「第0号」を作り、ユーザーに確認してもらう。指摘は `style/jibun_yakkyoku.yaml` に反映する（コードに文体を書き込まない）。

**実施結果（2026-10-21）**: `src/note_weekly.py` を作成。第0号（2026-W43）を作り、Discord の下書きチャンネルに通知済み。
- タスク「info-digest note」毎週土曜 22:00（onco の週間まとめの後）。`scripts/run_ai_digest.ps1 -Module note_weekly -Section note_weekly`
- 第0号での指摘を style に反映: 文末の ×/○ 例（だ・である調が多発したため）、今週より前の出来事は結論に日付、一般論の「これまで」は省く、冒頭の「この記事について」（AI作成・キャッチアップ目的・一次資料確認・自動化の実験場）
- 確認メモに追加: 過去の出来事なのに日付が無い、出典が報道だけ（一次情報のドメインは `PRIMARY` / config の `primary_domains`）
- その週の onco の podcast（圧縮前の mp3、土曜の回を優先）を下書きの横にコピーし、末尾に「今週の音声版（AI音声）」の節。note の音声埋め込み（MP3、100MBまで）で貼る

- 2026-10-21 追加: note への**下書き保存（非公開）を自動化**（ユーザー了承済み）。`src/note_publish.py`（Playwright）。
  note 専用のブラウザプロファイル `.local/note_profile` に、ユーザーが1回だけ手でログイン（`--login`）。ふだんの Chrome の Cookie には触らない。
  押すのは「下書き保存」だけ。保存した編集画面の URL を Discord に通知。headless だとエディタが読み込まれないため画面ありで動かす。
  ログイン切れは Discord に通知 → `python src/note_publish.py --login`。確認メモは note 本文に入れず、添付の md・html にだけ残す。

- 2026-10-21 追加: トップ画像を号ごとに自動作成（`scripts/make_cover.py`。過去の投稿のテイスト＝くすんだパステル無地＋手描き風の線、新聞・点滴バッグ・カプセル、背景色は週替わり）して note に設定。
  音声版は「今週の3行」の直下に置く。新しい記事はいったん下書き保存して開き直してから仕上げる（保存前はトップ画像のボタンが使えないため）。

**公開前の運用（ユーザー側）**: 数値・日付・承認状況を一次情報と照合 → 必要なら編集後記 → 確認メモを削除 → note に貼り付け、目次を挿入して公開（日曜夜か月曜朝）。

## 4. 将来の拡張案（ユーザーと相談済み・未着手）

### 4-1. 英語の話題記事の「音声ダイジェスト」（NotebookLM風）

- ユーザーの発案は「英語のホットな記事をNotebookLMに読ませて、要約と音声を作り、Discordに流す」。
- 個人向けNotebookLMには公式APIが無い。Enterprise向けAPIはプレビュー段階で、音声のダウンロードもAPIでは不可。そのため**自前で同等のものを作る**方針を提案済み。
  1. 英語圏の話題記事を収集（Hacker News の高得点記事 `https://hnrss.org/newest?q=...&points=100`、Hugging Face のトレンドモデル `https://huggingface.co/api/models?sort=trendingScore` など。`fetch_hf_models()` は実装済み）
  2. ローカルLLMで記事ごとに日本語要約 → 2人の掛け合い台本を生成（16GBなら2段階方式にする）
  3. VOICEVOX（同じサーバーで動かせる。HTTP API `:50021`）で音声化し、mp3にまとめる
  4. Discord Webhook にファイルとして添付（multipart。Webhookの添付上限に注意。5分程度の音声なら128kbps以下で収まる）
- 頻度は1日1本、注目3〜5本で5分程度が目安。
- ※ 現在の #ai-llm は「日本語記事のみ」の方針なので、英語記事はこの音声機能でだけ扱う想定。

### 4-2. 特定のXアカウント（@jun1228904）の投稿を追う

- ユーザーが有用だと感じているアカウント。
- 案: X API の pay-per-use でユーザータイムラインを `since_id` 付きで取得する。1日10〜30投稿なら月$1.5〜4.5程度。開発者登録とクレジット購入が必要で、**ユーザーの判断待ち**。
- 取得した投稿は ai_digest と同じ方法でLLMに選別させる（RT・定型文・宣伝を除外）。

## 5. 守ってほしいこと

- `config.yaml` はユーザーが手で編集する。日本語コメントと構造を保ち、設定項目を追加するときは説明コメントを付ける。
- 設定のリストが空（YAMLで `None` になる）でも落ちないこと。過去に `watchlist:` が空で落ちたため、`cfg.get("x") or []` の形にしてある。
- 秘密情報（Webhook URL・APIキー）をコードやコミットに含めない。
- ユーザーは非エンジニア寄り。説明は日本語で、手順は具体的に書くこと。

## 朝のニュース（広告なしの自分専用ニュース）2026-10-29

- 目的: Yahoo!ニュースのリンク先が広告だらけで、欲しくない情報も多い。関心に合うものだけを Discord で読みたい。
- コードの追加なし。`config.yaml` の区画 `news` を `src/ai_digest.py news` で動かす（`ai_global` と同じ仕組み）。
- 情報源は NHK の RSS（主要・政治・経済・国際・科学医療・社会。広告なし・RSSに約100字の要約あり）と ITmedia NEWS。
  Yahoo・時事・朝日の RSS は見出しだけで要約の材料が無いので入れていない（Yahoo のリンク先も広告ページ）。
- 関心は `focus` / `exclude` / `interests`。地震・医薬品供給は別チャンネルにあるので除外。先頭に3〜5行の「今日の動向まとめ」（`overview`）。
- 投稿先 `DISCORD_WEBHOOK_NEWS`（.env）。既読管理 `state/news.json`。タスクは2つ（2026-11-22 から）: 「info-digest news prepare」3:00 で作り置き（`run_ai_digest.ps1 -Section news -Phase prepare`、`state/news_prepared.json`）→ 「info-digest news」6:40 で株式の欄を足して投稿（`-Phase post`）。
- 2026-10-30 追加: 「📈 米国株」の欄（`src/market.py`、設定 `news.market`）。動向まとめの次に1つ。
  - 株価（S&P500・FANG+ の代表銘柄の終値と前日比）は Yahoo Finance のチャートAPI（キー不要）から取る。数字はLLMに作らせない。
  - 2026-10-30 変更: 欄の名前を「📈 株式」にし、銘柄を S&P500・エヌビディア・アルファベット・メタと日本株
    （オリエンタルランド 4661.T・楽天グループ 4755.T・タカラトミー 7867.T・ANAホールディングス 9202.T）に。
    朝の時点で米国株と日本株は取引日が違うので、見出しに「米国 10/29・日本 10/30」のように市場ごとの日付を出す（記号の末尾 .T が日本）。
  - 原因・発表は Googleニュース検索RSS（日英）の**見出しだけ**を Strata に読ませて書かせる（Googleニュースの RSS には本文が無い）。
    見出しに原因が無い銘柄は「原因を伝える記事は見当たりません」と書かせる（相場全体の話でごまかさせない）。
  - LLM が落ちても株価だけは出す。株価が1つも取れなければ欄ごと省く。既読管理はしない（毎朝 直近24時間の見出しを使う）。
- 2026-10-30: 見出しの書き方 `title_rule`（助詞を省かない・値上がり/円高の向きは原文どおり）。

## Strata のモデルを Qwen3.6-35B-A3B に切り替え（2026-10-30）

- 旧: Qwen3.8-Flash-Next Q2_0（プリセット「Q2_0 32K」）。重み約35.5GBが RAM 32GB に収まらず、毎回 SSD から読み直していた
  （1リクエストで約200GB読み込み・GPU 10〜70W・ニュース25件の選別 240秒）。
- 新: Qwen3.6-35B-A3B UD-Q4_K_XL（22.9GB、プリセット「Qwen36 32K」、access tailscale・APIキーは同じ、画像は CPU で読む）。
  同じ25件で 30秒、生成 69 tok/s、SSD 読み込みなし。モデル名は何を送っても受け付ける（持参薬アプリの既定値のままでよい）。
- 変更: `D:\Strata\scripts\` の autostart / llm-mode / comfy-mode / luna-mode のプリセット名（元は `*.bak-q2_0`）、`config.yaml` の `ai_digest.llm.model`。
  keepalive（タスク「Strata AutoStart」）は起動時にスクリプトを読むので、プリセットを変えたらタスクを再起動すること。
- 比較テスト（同じ入力。スクリプトは試験用に scratchpad で作成）:
  - お薬手帳 OCR の薬品名: Q2_0 1/6、Qwen3.6 3/6（読めない字を「ロキソニン」など実在の別の薬で埋めることがある）、Gemma 4 heretic 5/6
  - がん薬物療法の際どい質問8問: Qwen3.6・Gemma とも拒否0。正確さは Qwen3.6 が上（Gemma は 5-FU の用量を逆、デクスラゾキサンを皮下注などの誤り）
  - Strata の拒否抑制（experimental speed projection＝拒否方向の射影ベクトル）は Flash-Next 専用で Qwen3.6 には使えない。必要になったら llama.cpp で heretic 版を動かす案がある
- 戻すとき: スクリプトを `*.bak-q2_0` に戻し、`config.yaml` の model を戻して、タスク「Strata AutoStart」を再起動。
- 切り替え漏れ（2026-10-30 朝に発覚）: CORS 許可 `cors_origins` はプリセットではなくモデルごとの設定ファイル
  `%LOCALAPPDATA%\Strata\install\strata-<model>.json` にある。Q2_0 の分には書いてあったが Qwen3.6 の分に無く、
  持参薬鑑別アプリ（GitHub Pages）だけが「サーバにつながりません」になった（preflight は 204 だが Allow-Origin ヘッダーが無い）。
  `"cors_origins": ["https://code89314-bit.github.io"]` を足して `strata launch --stop --preset "Qwen36 32K"` → 再起動で解決（元は `.bak-cors`）。

## 疑問深堀り（Discord の疑問深堀チャンネル → note の下書き）2026-10-22

- `src/qa_bot.py`（Discord Bot、常駐）と `src/qa_deep.py`（処理の中身）、書き方は `style/gimon.yaml`、設定は `config.yaml` の `qa_bot`。
- 流れ: チャンネルに疑問を書く → スレッドを作って返信 → Strata が患者情報を確認（疑わしければ外部に送らず、言い換え案を返して止める）
  → Strata が解釈・論点・検索語 → NotebookLM のウェブ調査＋検索（一次資料のドメインだけ）→ NotebookLM が論点ごとに「結論→根拠→注意→出典」
  → 確認メモ → note に下書き保存（トップ画像は `make_cover.make_cover_gimon`）→ スレッドに要約・md/html・note のURL。
- 音声: NotebookLM の1日の枠（台帳で5本。2026-11-19 に3本から）に空きがあるときだけ（`audio_reserve` で学習・ニュース・水曜号の分を空けておく）。Google に断られたら、直近5時間でいちばん古い生成＋5時間にやり直す（`rate_limit_*`）。
  無ければノートを残して待ち（`.local/state/qa_bot.json` の pending）、20分おきに確認して、作ったらスレッドに貼り note の下書きにも埋め込む。
- 受け付けるのは Bot の持ち主（開発者ポータルの Owner）の書き込みだけ。
- 必要: `.env` に `DISCORD_BOT_TOKEN` と `DISCORD_QA_CHANNEL_ID`、開発者ポータルで Message Content Intent を ON、`pip install discord.py`。
- 起動: タスク「info-digest qa bot」（ログオン時、`scripts/run_qa_bot.ps1`。落ちたら60秒後に再起動）。ログは `.local/logs/qa_bot-YYYYMMDD.log`。
- note のブラウザ（プロフィール）は同時に1つしか開けないので、`note_publish.save_draft` はロック（`.local/note_profile.lock`）を取ってから動く。

## しらべの調べもの（NotebookLM）と専門ノート 2026-10-30

- 理由: 商品名→一般名の30問で、ローカルのモデルは取り違えが多かった（Qwen3.6 正解8、Gemma 16、Flash-Next Q2_0 5、Coder 0。Flash-Next は削除）。
  役割: ルナ＝Gemma、定時のタスク＝Qwen3.6、正確さが要る調べもの＝NotebookLM。
- しらべ（`style/personas/shirabe.yaml` の `research_with: notebooklm`）: Strata が患者情報を確認 → 分野を選ぶ（`nlm_notebooks.route`。
  薬の名前は扱わせず、分野を選ぶだけ）→ 合う専門ノートに聞く。資料に答えが無ければ（1行目「【資料なし】」）その場のノートでウェブ調査。
  答えは Strata で書き直さずに出す。NotebookLM が使えなければ SearXNG 検索。
- 専門ノート（`style/nlm_notebooks.yaml`、IDは `.local/nlm_notebooks.json`。作る・足す: `python src\nlm_notebooks.py build <キー> [調査の番号…]`）:
  - 保険点数（いまの告示・通知・施設基準・疑義解釈）と、保険点数の経緯（令和2〜6年度の個別改定項目・疑義解釈・中医協資料）。
    保険の質問は2冊に同時に聞き、「いまのルール」と「📜 経緯」を並べる（使う人が調べる順: ①最新の行政文書 ②疑義解釈 ③いつから・なぜ）。
  - がん薬物療法（がん種ごとに、周術期と再発・切除不能で治療ライン・レジメン・コンパニオン診断がどう変わるか。量・中止基準などの詳細は
    適正使用ガイドへ。あとでがん種ごとのノートに分ける予定）と、がん支持療法（制吐・G-CSF・irAE・HBV 再活性化など）。
  - 1冊の資料は50件まで（このアカウント）。ウェブ調査で集めた資料は一次資料（`qa_deep.is_primary`）だけ残す。
  - NotebookLM の `ask` は既定で前の会話を続けるので、`--new` で毎回新しく聞く。
- ギモン深堀り: 疑問のカタカナの薬名が Strata の検索語・調査指示から消えていたら足し直す（`strata_chat.kana_names`）。
## 朝のニュースの沿線の欄（2026-10-30）
- `src/local_events.py`、設定 `news.local`。JR横浜線 町田〜橋本の「申込・エントリーが必要／イベント／新しいお店」と、全国ではスタバ福袋の抽選。
- 号外NET 町田市の RSS と Googleニュース検索（直近7日）の見出しを、50件ずつ Strata に読ませて選ばせる（一度に200件以上渡すと先頭からしか選ばなかった）。
- 日付・締切は見出しに書いてあるものだけ（Googleニュースのリンクは本文を取れない）。見出しに日付が無いものは日付なしで載る。
- 覚えたものは `.local/state/local_events.json`。締切・受付開始・開催日の `remind_days` 日前から「⏰ もうすぐ」に出す。終わったものは消える。- 必ず見るサイト（`news.local.watch`）: 博物館（RSS）、プラネタリウムの投影スケジュール・JAXA のイベント一覧（ページの本文が変わったら Strata が予定を抜き出す）、
  相模原住宅公園（公式にイベントの本文が無いのでニュース検索）、MOVIX橋本（映画の時間・ジョルダンの作品一覧を前日と比べ、増えた作品を知らせる。初回は覚えるだけ）。
  ここから拾ったものは件数の枠に関係なく 📌 付きで載せる。

## Strata を常駐させない運用に変更（2026-12-24）

- 理由（本人）: 朝のまとめ以外ではほとんど使わず、Gemma のほうをよく使う。常に読み込んで GPU をふさぐ利点が無い。Bot は常駐のまま。
- 定時の配信: `run_ai_digest.ps1` が `comfy-mode.flag` を見て `llm-mode.ps1` で起動 → 終わったら新しい `idle-mode.ps1` で停止。次の配信まで60分以内なら残す。
- Bot: しらべに話しかけると、GPU が空いていれば起動して答える。ギモン深堀りはこれまでどおり「はい／いいえ」で聞く。20分使わなければ止める。ルナの Gemma も、20分話さなければ Strata に戻さず止める。
- ログオン時: `strata-autostart.ps1` が `comfy-mode.flag` を立てて待つだけ。Strata は読み込まない。
- 同時に切り替えないよう、`llm-mode.ps1` と `idle-mode.ps1` は `D:\Strata\switch.lock` を取ってから動く。
- 手で `llm-mode.ps1` を実行すると、次の定時の配信が終わるまで動いたまま（持参薬鑑別アプリを使うとき）。
- 戻すとき: `D:\Strata\scripts\*.bak-20261224` を戻し、`run_ai_digest.ps1`・`src/gpu_mode.py`・`src/qa_bot.py` の変更を取り消す。
