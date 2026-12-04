---
name: series-script
description: がん薬物療法の「週の連載」（公開学習アーカイブ、全6回・各回約20分）の台本を、NotebookLM で一次資料を調べて Claude が書く。週のノートブックの準備（prep）、構成表、各回の台本（話者2人（解説・聞き手）・読みがな付き。NotebookLM の音声の下書き）、note 用の記事、事実チェック表を作る。「連載の台本」「週の連載」「series-script」「第n回の台本」と言われたら使う。
---

# 週の連載の台本づくり

設計の全体は `docs/SERIES_PLAN.md`。題材のリストは `config.yaml` の `series.weeks`。

## なぜ Claude が台本を書くのか
NotebookLM に資料から直接音声を作らせると、話の組み立てや数字がぶれる。そこで **事実は NotebookLM に出典つきで答えさせ**、
流れ・論点・数字を決めた台本は Claude が書く。音声は、**この台本と事実カードだけを入れたノートで NotebookLM の音声概要を作る**
（2026-11-23 本人が決定。第1・2回で試し「ほぼ台本どおりで、アドリブがあって面白い」。台本は2人用 → 話者が途中で入れ替わらない）。

## 守ること（必ず）
- **事実は NotebookLM の答え（出典つき）からだけ取る**。薬の名前・一般名・承認の年月・試験の名前・数値・推奨の強さは、
  NotebookLM の答えに書かれたとおりに使う。Claude の記憶で補わない。確かめられないことは台本に入れない。
- ローカルのモデル（Qwen3.6 など）は使わない（薬の名前を取り違える。CLAUDE.md）。
- 別々の試験の数値を並べて優劣を言わない（試験間比較）。並べるのは適応・用法・副作用の傾向・試験のデザインまで。
- 物語を面白くするための作り話（逸話・人物の発言・場面の描写）を入れない。
- 個別の患者への判断はしない。ガイドラインの図表は写さない（要約と出典の記載にする）。
- 秘密（Webhook・APIキー・メールアドレス）を出力ファイルに書かない。出力は `.local\series\`（Git に入らない）。
- 公開はしない。台本と記事を作るところまで（公開は `src/series_publish_daily.py` が、本人が Discord で「OK」を付けた回だけ2週に1シリーズの予定で行う。OK を代わりに付けない）。

## NotebookLM のチャットの回数制限（2026-11-20 に上限に当たった）
- `ask`（チャット）には1日の上限がある。しらべの Bot・学習・ニュースの要約と**共通**。パイロット版では
  prep と第1・2回で約30問聞いたところで「Chat request was rate limited or rejected」が続いた。
- そこで **日曜に prep（資料の追加と全体の構成）、月〜土に1日1話**（本人が決めた）。1話で聞くのは 6〜8問まで。
- **チャットを使わずに済むものは `source fulltext` で読む**（回数に数えられない）:
  `notebooklm source fulltext <資料ID> -n <ノートブックID> --json` → content を `research\fulltext\<ID>.txt` に保存して読む。
  統計・手引き・審査報告書のように、数字や経緯を拾う用途ならこちらで足りる。事実カードの出典には資料名を書く。
- 上限に当たったら、その日はそれ以上聞かない（やり直しても断られる）。fulltext で進められるところまで進め、残りは翌日。
- **回数は約5時間で戻る**（本人の判断 2026-11-21。音声の上限と同じ）。朝の定時（4:00 学習・6:00 ニュースの要約）もチャットを使うので、
  その5時間前（23:00ごろ）以降に連載のために大量に聞かない。聞く時間帯は本人と決める。

## 使い方
- `/series-script prep` … 次の週の準備: ノートブックを作って資料を入れ、構成表（plan.md）を書く。
- `/series-script ep <n>` … 第n回の台本・記事・事実チェック表を書く（prep が済んでいること）。
- `/series-script all` … prep がまだなら prep をしてから、第1〜6回を順に書く。
- `/series-script auto` … **自動の回**（タスク「info-digest series」毎日 14:00、`scripts/run_series.ps1`）。下の「auto（自動の回）」の決まりで動く。
- 週を指定するとき: `/series-script prep EGFR阻害薬`（`series.weeks` の title の一部）。指定が無ければ、
  `.local\series\state.json` でまだ終わっていない、`series.weeks` のいちばん上の週。

## auto（自動の回。人がいないときに動く。2026-11-22 本人が決定: 月〜土に1話・日曜に準備、Discord に知らせる。時刻は 2:00 → 14:00 に変更）
- **何をするか**（今日の曜日で決める）:
  - 月〜土: `state.json` で、準備が済んでいて終わっていない週のうち、いちばん古い週の**次の回**（done の最大＋1）を書く（ep の手順どおり）。
    その週が全部終わっていれば（episodes の回まで done）、何もしない（skip）。準備の済んだ週が無ければ何もしない（準備は日曜）。
  - 日曜: `config.yaml` の `series.weeks` で、state.json にまだ無い、いちばん上の週の **prep**。今の週が終わっていなくても、次の週の準備はしてよい。
    全部の週が state.json にあれば skip。
  - 1回の起動で書くのは1話（または prep 1つ）だけ。
  - **音声は作らない**: 台本ができたら、`scripts/run_series.ps1` が続けて `src/series_audio.py` で NotebookLM の音声を作る（2026-11-23 本人が決定）。
    だから台本は `ep<n>-script.md` に、2人（堀田・横井）で書く。
- **人に聞かない**: AskUserQuestion は使わない。本人の判断が要ることは、決めずに `notes` に書いて残す（例: 読みの要確認、資料が薄い回、事実の矛盾）。
- **触ってよいもの**: `.local\series\` の中と、`style/series_yomi.yaml`（読みの追加だけ）。コードやスキルのファイル・config.yaml は直さない。
  コミット・プッシュ・公開・削除（NotebookLM の資料の削除は prep の手順の範囲だけ）はしない。秘密を出力に書かない。
- **NotebookLM のチャット**: 14:00 には朝 4:00・6:00 に使った分が戻っていて、ここで使った分も 19:00 には戻る（夜のしらべの Bot に響かない）。
  それでも回数は Bot・学習・ニュースと共通なので、聞くのは**1話で8問まで**、
  `source fulltext` で読めるものはそちらで読む。断られたら（rate limited）その日はそれ以上聞かず、fulltext で書けるところまで書き、書けなければ error で止める。
- **最後に必ず** `.local\series\last_run.json` を書く（`src/series_notify.py` が Discord に知らせる）:
  `{"date": "YYYY-MM-DD", "status": "ok|skip|error", "action": "ep|prep|none", "week": "<週ID>", "episode": n, "title": "<回の題>",
  "chars": <読み上げの字数>, "minutes": <分>, "notes": ["気になる点", ...], "message": "<一言。error なら理由>"}`
  途中で失敗しても、書ける範囲で status "error" と理由を書いてから終える。
- 終わったら、いつもどおりバックアップの zip を作り、state.json を更新する。

## 事実の確かめ方（2026-11-29 本人と決めた。第5回で基準を取り違えたのがきっかけ）
きっかけ: ベバシズマブ第5回で、**別々の試験の休薬・中止基準を1つの表に混ぜた**。
原因は、**NotebookLM のチャットの答え（出典つきでも二次資料）を一次資料のように扱った**こと。次の4つで防ぐ。

1. **「休薬・中止・禁忌・日数・頻度」は、必ず `source fulltext` で原文を読んでから書く**。
   チャットの答えだけで書かない（答えは複数の資料を合成することがある）。
   `notebooklm source fulltext <資料ID> -n <ノートブックID> --json` は**チャットの回数を使わない**。
   取った原文は `research/fulltext/<資料ID>.txt` に残し、カードには**原文の短い引用（30〜80字）**と**位置（Q番号・表の脚注・章）**を書く。
2. **事実カードの数値の行には、出どころ〔資料名〕と「規定の種別」のタグを必ず付ける**:
   `[添文]`（電子添文が決めていること）／`[添文（海外）]`／`[試験]`（臨床試験のプロトコールの規定）／
   `[Q&A]`（適正使用ガイドの Q&A が紹介しているもの）／`[総説]`／`[審査]`。
   **同じ「中止」でも、添文の中止と「試験を中止（＝脱落）」は別物**。タグが無い数値は台本に出さない。
   `scripts/check_script.py` が、タグや出どころの無い行と、**同じ数値に別のタグが付いている行（合成の疑い）**を出す。
3. **カードができた時点で本人にレビューしてもらう**（音声・note の下書きを作る前）。
   Discord（`series.webhook_env`）に「事実カードの要点」と**運用の線の一覧（数値・出どころ・種別タグ）**を投げ、OK が出てから音声に進む。
   第5回の3つの取り違えは、すべてカードの段階で気づけたもの。音声と下書きは作り直しが高い（下書きは本文を上書きできない）。
4. **カードに「現場とのズレ」欄を作る**。本人が実務で引っかかる点（外来で24時間蓄尿は組めない、回復したら再開するのが普通 など）を書き、
   **横井の実務の問い**として台本に出す。資料がどう書いているかを示すだけにして、どちらが正しいとは言わない（個別の判断はしない）。

## 遡って直さない（2026-11-29 本人）
前の回の記事・音声を、あとの回の内容に合わせて**書き換えたり消したりしない**。
本人の言葉: 「本文では7回のつもりだったのだから、それでいい。遡って訂正すると、どこまでもやることになる。**これこそが変化の歴史**」。
- 回数が増えても、前の回の「全○回」はそのまま残す（1行ナビは `state.json` の `episodes` から自動で出るので、新しい回は正しい数字になる）。
- ガイドラインが新しくなっても、前の回は作り直さない。**あとの回でまとめ直す**。
- 代わりに、**おことわり**で橋をかける（`src/series_note.py` の `NOTICE`。「各回は書いた時点で確かめられた資料に基づく」「前の回は書き換えずに残す」
  「臨床試験の休薬・中止基準はその試験のプロトコールの規定」）。マガジンの説明にも同じ趣旨を入れる。
- 回数が増えたことは**台本の中で正直に言う**（堀田が白状し、横井が「……またですか」と受けるお約束。2026-11-29 本人）。

## 準備（毎回最初に）
PowerShell で:
```powershell
$env:Path += ";$env:APPDATA\Python\Python310\Scripts"
notebooklm auth refresh        # Cookie を取り直す（失敗したら本人に `notebooklm login` を頼む）
notebooklm list --json         # 認証の確認
```
- 専門ノートのID: `.local\nlm_notebooks.json`（キー: lung, colorectal, onco, onco_support, hoken, hoken_history）。
- 週の状態: `.local\series\state.json`（無ければ作る）:
  `{"weeks": {"<週ID>": {"title": ..., "type": ..., "notebook_id": ..., "done": [1,2], "dir": ..., "series_no": 2, "episodes": 7}}}`
  `series_no` は週（シリーズ）ごとに1から通しの番号（1=EGFR、2=ベバシズマブ）。prep で次の番号を振る。
  **番号の決まりは `reference/script-format.md`「番号と次回予告の言い方」**（題には通し番号を付けない。1行ナビ＋マガジン＋内部 ID `S02E04`）。
  週ID は `YYYYMMDD-<slugの英数字>`（準備した日付）。出力フォルダは `.local\series\<週ID>\`。
- NotebookLM への質問は必ずノートブックを明示する: `notebooklm ask "<質問>" --notebook <ID> --json`。
  `--json` の `references`（`cited_text` と `source_id`）を保存する。資料の名前は `notebooklm source list --notebook <ID> --json`。
- 質問はまとめてファイルに書き（1問ずつ `---` の行で区切る）、`scripts/nlm_ask.py` で順に聞いて JSON に保存する:
  `.venv\Scripts\python.exe -I .claude\skills\series-script\scripts\nlm_ask.py <ノートブックID> <質問.txt> <出力.json>`
  （途中で止まっても、出力にある質問は飛ばして続きから聞く）。答えは長いので、読むときは JSON から answer だけ取り出す。
- **バックアップ**: prep・各回が終わるたびに、週のフォルダと state.json を `.local\series\_backup\<週ID>-<日時>.zip` に固める
  （`.local` は Git に入らないため）。スキル自体を直したときは、本人に断ってブランチにコミット・プッシュする。

## prep（週の準備）
1. `config.yaml` の `series` を読み、週（title・type・notebook・drugs・scope・brief）を決める。type は
   `structure`（構造系）/ `class`（クラス追跡）/ `drug`（ドキュメンタリー）。流れは `reference/arcs.md`。
   **`brief` があれば `.local\series\briefs\<brief>` を最初に読む**（本人の構成の注文。2026-11-30〜）。arcs.md の型より brief を優先し、構成表（plan.md）は brief の柱と回の組み立てに沿って書く。
   brief が資料の置き場所（例 `.local\series\pdf\<slug>\SOURCES.md`）を指していれば、そこにある PDF・URL を必ず入れる。
   **扉絵が先にできていれば**（`.local\series\_covers\<slug>\series_cover.png`。例 タキサン = `_covers\taxane`）、週のフォルダの `cover\series_cover.png` に写す。
2. ノートブックを作る: `notebooklm create "連載：<title>" --json`。
3. 資料を入れる（type ごと。`reference/arcs.md` の「資料」）:
   - ウェブ調査（deep を1回）: `notebooklm source add-research "<調査の指示>" --mode deep --import-all --notebook <ID>`
     （30分ほどかかることがある。タイムアウトしたら `notebooklm research wait -n <ID> --import-all`）。
     調査の指示には、題材の名前を config のまま入れ、日本の一次資料（PMDA の添付文書・インタビューフォーム・
     審査報告書・適正使用ガイド・RMP、学会の診療ガイドライン、根拠の試験の論文）を優先と書く。
   - 第1回の疫学のため、統計の資料を足す（fast の調査:「<がん種> 罹患数 死亡数 5年生存率 国立がん研究センター がん統計」、
     対象の頻度は「<対象> 頻度 日本人」）。
   - `drugs` があれば、薬ごとに fast の調査を足す（「<薬> 審査報告書 インタビューフォーム 適正使用ガイド PMDA」）。
   - 本人が置いた PDF（`.local\series\pdf\<slug>\` または `.local\guidelines\<notebook>\`）があれば `source add` で入れる。
   - deep の調査は「this write could not be confirmed（IMPORT_RESEARCH のタイムアウト）」と出ても、実際には入っていることが多い
     （2026-11-20 のパイロット版では24件入っていた）。やり直す前に必ず `source list` で確かめる（やり直すと重複する）。
4. 資料を確かめる: `source list --json` で題名を見て、題材と関係ない資料（別の薬・別のがん種・個人ブログ・広告・患者向けの一般記事・
   出版社の販売ページ）は `source delete <ID> -n <ノートブックID> -y` で消す。deep の調査が作る**まとめのレポート**
   （調査の指示と同じような題の資料。AI が書いた要約で一次資料ではない）も消す。残りが 10件未満なら、調査を足すか、本人に知らせて止める。1冊の資料は100件まで（2026-11-30 本人が課金。それまでは50件）。
5. **構成表** `plan.md` を書く（形は `reference/arcs.md` の最後）。各回の範囲・聞くこと・冒頭の振り返りの問い・次回への橋渡し。
   構成表を作るための質問（全体像・年表・主な試験・ガイドラインの版）も NotebookLM に聞き、答えは `research\plan.json` に保存。
   `structure` で `notebook` があれば、その専門ノートにも聞く（ガイドラインの PDF が入っている）。保険の話は `hoken` に聞く。
   **割れた意見の宝庫**: ガイドラインの解説にある「投票の内訳」（例: 強く推奨52%／弱く推奨48%）と、前の版から変わった点。
   構成表を作るときに必ず聞き、横井の見せ場として各回に割り当てる。
6. `state.json` に週を記録する。本人への報告: 資料の数と主な資料、構成表の要約、気になった点（資料が薄い回など）。

## ep <n>（第n回）
0. **書く前に読む**（別のセッションで始めても流れをつなぐため）:
   - `.local\series\state.json`（いまの週・done・ノートブックID）と、週のフォルダの `plan.md`。
   - 週に `brief` があれば `.local\series\briefs\<brief>`（本人の注文。回の芯・やらないこと・話し方の決まりを守る）。
     第n回の「範囲・聞くこと・冒頭の振り返りの問い・橋渡し」と、**前の回の「使った仕掛け」**（続けて使わない）、前の回から回された話。
   - 前の回の `ep<n-1>-script.md` の「次回予告」（予告した問い・約束した話を、この回で必ず回収する）と、`ep<n-1>-facts.md`（年表・数値を矛盾させない）。
   - `reference/persona.md` と `reference/script-format.md`（とくに「仕掛けの引き出し」: 条件がそろったものだけ、数は決めない、同じものを続けない）。
   - `research\ep<n>_q.txt` があれば、それが聞く質問（前のセッションで用意したもの）。保険の質問は `ep<n>_hoken_q.txt`（保険ノート hoken に聞く）。
   - NotebookLM に聞くのは、朝の定時（4:00・6:00）の後〜夕方。23:00ごろ以降は聞かない。
1. `plan.md` の第n回の「聞くこと」を、NotebookLM（週のノートブック。必要なら専門ノート・hoken）に1問ずつ聞く。
   答えと references を `research\ep<n>.json` に保存する。答えが「資料では確認できない」なら、その論点は台本から外す。
   サブ（別の視点・割れた意見）の材料として、回ごとに次も聞く:
   「この回の範囲で、見解が分かれている点・ガイドライン間（日本と海外など）で違う点・推奨が弱い/エビデンスが乏しいとされる点は？
   それぞれ資料のどこに書かれているか」。資料に無ければ、サブは同意や問い返しで緩急をつける。
2. **事実カード** `ep<n>-facts.md` を作る: 台本で使う事実を1行ずつ、出典（資料の題名）と NotebookLM の答えの該当部分つきで。
   薬の名前（一般名と商品名）・承認の年月・試験の名前・数値・推奨の強さは、必ずここを通す。
3. **台本** `ep<n>-script.md` を書く。先に `reference/persona.md`（話者とリスナーのレベル）を読む。
   形・掛け合い・読みがなは `reference/script-format.md`。約6,000字（約20分）。
   リスナーは基礎の固い薬剤師。腎機能の計算式や相互作用の基本などの説明は挟まない。
4. **記事** `ep<n>-article.md`（note 用。長さは決めない。第1・2回は記号込みで約9,000〜11,000字で、本人が「このままでいい」 2026-11-22）: 台本と同じ事実だけで、小見出し・箇条書き・最後に出典の一覧。
   読みがなの記号は入れない（記事は普通の表記）。
   書いたら `scripts/check_script.py <週のフォルダ> <n>` で測る（読み上げの字数≒分数、話す量の割合、同じ人の連続、
   200字を超えるせりふ、ラベルの無い行、カードに無い数字）。パイロット版の第1回は、最初の版で約4,400字だった。
   足りない分は、横井の問い（隣の領域からの切り口、確かめ、耐性菌・感受性などのたとえ）をきっかけに、
   **堀田の説明を厚くして**増やす（リスナーは堀田の説明を聞きに来ている）。
5. **事実チェック** `ep<n>-check.md`: 台本と記事にある 薬の名前・数値・年月・試験の名前・推奨 を全部拾い、
   1つずつ事実カードにあるか確かめる。無いものは直すか消す。最後に「カードに無い事実: 0件」になるまで繰り返す。
   読みがなを付けた語は `style/series_yomi.yaml` に足す（まだ無いものだけ。読みは資料ではなく一般的な読み。迷う語は「要確認」と書く）。
6. `state.json` の done に n を足す。本人への報告: 台本の字数（≒分数）、使った資料の数、外した論点、要確認の読み。

## 音声にする（2026-11-23 本人が **NotebookLM の音声概要** に決定）
- `.venv\Scripts\python.exe .claude\skills\series-script\scripts\nlm_episode.py .local\series\<週ID> <n> --length long`
  → `.local\series\<週ID>\audio\ep<n>-nlm.mp3`（約20〜24分、作成20〜30分）。台本（読みがなと演出を外した平文）と事実カードだけのノートを作り、
  音声をダウンロードしたらノートを消す。指示: 台本の順・資料の数字だけ・「台本」と言わない・名乗らない・前回の振り返りと宿題の答え・2人の役を入れ替えない。
- 音声の枠（1日5本、学習・ニュース・ギモン深堀りと共通。`audio_usage.json`）を1本使う。混んでいると断られたら30分後に自動でやり直す。
- 読み方は `style/nlm_yomi.yaml`（全部の音声に共通。例: 空咳=からぜき）。読み違いを本人が見つけたらここに足す。
  ただし、指示に入れた言葉に音声の内容が引っ張られることがある（苦肉=くにく は 2026-11-24 に外した）。致命的な読み違いだけにする。
- タイトルコール・おことわりは付けない（本人 2026-11-23: 無理に付けなくてよい）。おことわりは記事に書く。
- 第1〜3回は3人の台本（司あり）。第2回は2人用に直した `ep2-script-2p.md` で作った（`--script` で台本を選べる）。

## note に載せる・見出し画像（2026-11-23 試作。公開は本人が確かめてから）
- 下書き: `.venv\Scripts\python.exe src\series_note.py .local\series\<週ID> --eps 1,2,3 --summary`（各回の記事＋音声、週の「まとめて聴く」=全回の音声を1ページに）。
  `--dry-run` で `<週>\note\` に html だけ。`series_cover.png` があれば見出し画像に入る（先に扉絵を作る）。
- 公開とマガジンへの追加: 本人が「公開して」と言ったときだけ `src\series_publish.py <週ID> <記事のキー n…>`（先に `--dry-run`）。

## 扉絵（シリーズの見出し画像）とマガジン（2026-11-28 本人「いつでも作れるように」）
シリーズに1枚（`<週>\cover\series_cover.png`）。記事の見出しとマガジンの画像に同じ絵を使う。**毎回本人がディレクションする**（作風も本人が決める）。
- これまで: EGFR = モンドリアン風（エクソン18〜21の柱。19=黒い欠け、20=細い黄、21=赤、18=青＋「EGFR」）、
  ベバシズマブ = 印象派風（夕暮れの川の支流が赤く光る湖に集まる＝血管が腫瘍に呼ばれる＋「Bevacizumab」）、
  タキサン = 浮世絵の花鳥画・花札風（イチイの枝に赤い実3つ＝PTX・nab-PTX・DTX、離れた金の実1つ＝適応の違うカバジタキセル、
  金の実を向くメジロ＋札「Taxane」。2026-12-04、週を作る前に `_covers\taxane` で作った。見本 `ukiyoe-taxane-*.json`）。
- 決まり: スマホで幅200px ほどに縮んでも読める（大きな形・強い対比・焦点は1つ）。文字は最小（薬・遺伝子の名前だけ。長い題は記事のタイトルに任せる）。
  絵の中身はその週の芯の意味のある抽象（ありきたりな DNA のらせんなどは×）。人・顔・解剖図・注射器は入れない。
- 構図（2026-12-04 本人）: **日の丸構図**（モチーフを真ん中）＝大きく訴求し、安定感を出す。**三分割構図**（縦横3つずつの線の交点に中心を寄せる）＝意味・余韻・ストーリー・動きを出す。
  空ける側にも意味がある: **右が空く＝未来へ**、**左が空く＝過去へ**。シリーズの性格で選び、案ごとに「どの構図か・どちらを空けたか・その意味」を一言添える
  （タキサン＝交点に寄せて右下を空けた）。
- 手順:
  1. **GPU を ComfyUI に**（21:00〜25:00 は本人のコアタイムなので避ける。定時の前には戻す）:
     `powershell -NoProfile -ExecutionPolicy Bypass -File D:\Strata\scripts\comfy-mode.ps1`
     （Strata を止め、Docker Desktop を起こし、comfyui だけ動かす。直後は :8188 がまだ答えないことがあるので `/system_stats` が返るまで待つ）。
  2. **案を作る**: レイアウトの JSON を案ごとに書き（`<週>\cover\<記号>-<名前>.json`）、
     `.venv\Scripts\python.exe -X utf8 .claude\skills\series-script\scripts\cover_moss.py <a.json> <b.json> ... --out .local\series\<週ID>\cover`。
     見本は `reference/covers/`（モンドリアン = `mondrian-egfr-exonmap.json`、印象派 = `impressionist-bev-delta.json`・`impressionist-bev-ytree.json`）。
     JSON の要点: `caption` に作風と絵の意味（NegPip の `(photo:-2)` などで避けたいものを弱める）、`boxes` は背景→前景の順で、
     焦点の物の位置と色（`palette`）、文字は `type: "text"` の箱に正確な綴り。1280×672、1案に seed 1〜2個（1枚 約1分）。
     1回目は3案×2枚、本人が「ほかも見たい」と言えば趣向の違う案を足す（ベバシズマブは9案から選んだ）。
  3. **比べる一覧**: `scripts/cover_sheet.py <png...> --out <週>\cover\sheet.png [--first D]`（各案の右上にスマホ大の縮小つき）→
     SendUserFile で本人に送り、記号と一言の説明・縮んだときの見え方・おすすめを添えて選んでもらう。直しの指示があれば JSON を直して作り直す。
     - MOSS は「小さく」の指示（箱を小さくする・SMALL と書く）をあまり聞かない。物を小さく見せたいときは「引きで（wide view）」「枝が画面を横切る」と書く。
     - **気に入った絵の構図を動かす**（タキサンで本人が「枠を右下に寄せて」「品よく余白を」）: 寄せるのは右下を切り取って拡大する（札は元の位置に戻す）。
       余白を足すのは `scripts/cover_outpaint.py <元.png> <layout.json> <出力先> <縮める率> <seed>...`（縮めて左上に置き、余白と葉先をモデルに描き足させる。
       layout に `old_label` = 元の絵の札の箱）→ 空の色むら・継ぎ目は `scripts/cover_clean_margin.py <元.png> <描き足した.png> <率> <出力.png>` で消す
       （余白の空と和紙を元の絵の右端の色と質感で作り直し、葉先と札だけ重ねる）。本人は「大きさ・バランス」で 70% を選んだ。等倍で継ぎ目を確かめてから見せる。
  4. 決まったら `series_cover.png` に写す。**Strata に戻す**: `docker stop comfyui` →
     `D:\Strata\terminal\current\bin\strata.cmd launch --preset 'Qwen36 32K' --no-tui --yes`（別窓で）→ `D:\Strata\comfy-mode.flag` を消す →
     `http://127.0.0.1:8080/health` が返るまで確かめる（llm-mode.ps1 は Docker を丸ごと止めるので使わない）。
- **マガジン**（週ごとに1つ、無料・**非公開**で作る。名前は本人に聞く。例「がん種: 【EGFR遺伝子変異陽性 非小細胞肺がん】」「薬: 【ベバシズマブ】」、同じ種類の薬を比べるシリーズは「並べて読む: 【タキサン】」（2026-12-04 本人。HER2 のような臓器横断は別の頭にする）。
  `series_publish.py` は週の題（state.json の title）を含む名前で探すので、題を名前に入れる）:
  `.venv\Scripts\python.exe -X utf8 .claude\skills\series-script\scripts\note_magazine.py --title "<名前>" --desc "<説明>" --cover <週>\cover\series_cover.png --out <週>\cover`
  → まず `--go` なしで `magazine-form.png` を見て（無料・非公開・画像・題・説明）、よければ `--go`。できたマガジンの URL を本人に知らせる。
  説明文: 対象（がん薬物療法に関わる薬剤師向けの学習）・切り口と回数・一次資料に基づくこと・記事と AI 音声（NotebookLM）・個別の判断は原文で。

## 読み上げソフトを比べたころのメモ（2026-11-20〜23。いまは使わない）
- **Gemini**: `scripts/tts_gemini.py <週のフォルダ> <n> --model gemini-3.8-flash-tts`（`--lines N`・`--start K` で一部だけ）。
  1行ずつ（1回に1人の声）作り、（演出）は全部消し（Gemini は指示を読み上げてしまう）、行末に Gemini が足す
  「ザザッ」というノイズ（短く・ギザギザで・音が割れている）を切ってから、間（0.35秒、場面の変わり目 0.9秒）でつなぐ。
  声: 堀田=Charon、横井=Sulafat、司=Puck。無料枠は1日10回（17:00 に戻る）で、1話は約100〜120回 → 課金の設定が要る（本人が決める）。
- 比べたもの（2026-11-22〜23、1倍・2倍で聞き比べ）: AivisSpeech（予備。`tts_aivis_breath.py` で句ごと・間だけ。声は series_voices.yaml）、
  MOSS-TTSD（16GB では8bit で遅く、質が悪い）、Irodori v4（`tts_irodori4.py`。句ごとに作ると息つぎが入るが、Gemini には及ばない）。
- 以下は試していたころのメモ。
- 候補: **AivisSpeech**（ローカル・無料、:10101）と **VOICEVOX**（ローカル・無料、:50021）。同じ API なので `scripts/tts_render.py` で両方使える。
  まず両方で第1回の冒頭を作って本人が聞き比べる（2026-11-20 本人が了承）。満足できなければ Azure の読み上げも比べる。
- 声の割り当ては `style/series_voices.yaml`（engine → 堀田・横井・司 の style id）。id は `tts_render.py --engine aivis --list`。
- 試し: `.venv\Scripts\python.exe -I .claude\skills\series-script\scripts\tts_render.py .local\series\<週ID> 1 --engine aivis --lines 20`
  → `.local\series\<週ID>\audio\ep1-aivis-20lines.mp3`。台本の「よみ」を読ませる（漢字・略語の読み間違いを防ぐ）。
- **Irodori-TTS v3**（D:\Docker\irodori、MIT。演出に強い: キャプションと絵文字 🤭⏸👌）: `scripts/tts_irodori.py <週のフォルダ> <n> [--lines 30]`。
  GPU を使うので先に Strata を止める: `Set-Content D:\Strata\comfy-mode.flag ...` → `strata.cmd launch --stop --preset 'Qwen36 32K'`。
  終わったら `strata.cmd launch --preset 'Qwen36 32K' --no-tui --yes` → flag を消す（llm-mode.ps1 は Docker を丸ごと止めるので使わない）。
  3人の声は `.local\series\voices\irodori\{teru,shirabe,wata}.wav`（初回にキャプションから作る。作り直すときはこの wav を消す）。
  パイロット版: 冒頭30行で約6分15秒、作成は数分。**本人の評価: 音質が悪く、雰囲気も寒い → 採用しない**（2026-11-21）。
  次は Gemini の読み上げ（`scripts/tts_gemini.py`）を試す。
- 公開に使う声は、モデルごとの利用規約（商用・公開・クレジット表記）を確かめて series_voices.yaml の license に書く。
- RAM がほぼ満杯なので、読み上げソフトは使うときだけ起動する。

## 回数は6〜7回（堀田が時間を押すので）
堀田は時間を押しがちで、誰も止めない（persona.md）。各回を書き終えたら、話しきれずに回した論点を plan.md の
次の回の頭に移す。積み残しが1回分ほどになったら、回を1つ増やして**全7回**にする（まとめは最終回）。
state.json の週に `episodes`（6 または 7）を記録する。

## 最終回（まとめ。第6回または第7回）
第1〜5回の事実カードと台本を読み、年表・選び方のフロー（または比較表）・各回のポイント・
「何月何日時点の最新の動向」（NotebookLM に新しい順で聞く）・目次（各回の題）をまとめる。新しい事実を足すときは事実カードを通す。

## うまくいかないとき
- 認証エラー: `notebooklm auth refresh` → だめなら本人に `notebooklm login --master-token --account <本人のアカウント>` を頼む（メールアドレスを書かない）。
- 「No result found for RPC ID」・混んでいる: 5〜10分おいて1回だけやり直す。だめなら報告して止める。
- 台本づくり（prep・ep）では音声を作らない。音声は「音声にする」の手順で、本人が頼んだときか自動の回の後に作る。

## Gemini の読み上げのメモ（2026-11-21）
- 使えるモデル: gemini-3.8-flash-tts（無料枠 1日10回）、gemini-2.5-flash-preview-tts（無料枠わずか）、gemini-2.5-pro-preview-tts（無料枠なし）。
- 3.x のモデルは全体への指示文（systemInstruction）を受け付けず、台詞ごとに speechMetadata.speaker が要る。演出は台詞の中のタグ（[laughs] など）に置き換える（効くかは要確認）。
- 1話（約100行）は話者2人ずつに区切って約40回の呼び出し。無料枠では足りず、従量課金の設定が要る（本人が決める）。
- 声: 堀田=Charon、横井=Sulafat（2026-11-23 に Gacrux から変更）、司=Puck（2026-11-21 本人が聞き比べて決定）（本人: 司は低すぎない普通の高さ、丁寧だがノリが良い）。
