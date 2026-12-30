# 引き継ぎメモ：Strata のモデルを Qwen4-35B-A3B（Balanced）に替える

作成 2026-12-24。前回の切り替え（Qwen3.8 → Qwen3.6）の記録は `HANDOFF.md`「Strata のモデルを Qwen3.6-35B-A3B に切り替え」。

## いまの状態

| 項目 | 状態 |
|---|---|
| モデルのダウンロード | **完了**（2026-12-24 12:24）。全ファイルのチェックサムも照合済み（OK） |
| Strata 本体 | 未更新（ターミナル 0.2.1、エンジン 0.1.46、Control 0.1.46.3） |
| 本番のモデル | Qwen3.6-35B-A3B UD-Q4_K_XL、プリセット「Qwen36 32K」のまま |
| スクリプト・config.yaml | モデル名・プリセット名は未変更。2026-12-24 に Strata を常駐させない運用へ変更（ふだんは止まっていて `comfy-mode.flag` が立っている） |

本人が決めたのは**ダウンロードを先に行うこと**まで。Strata の更新、比較、本番の切り替えは、始める前に本人に確認する。

## 選んだ理由

- このPC: RTX 4070 Ti SUPER 16GB、RAM 32GB（2026-12-24 11時ごろの空き 17.8GB）。
- Balanced は、元のモデルと次の単語が一致する率が 96.8%、Compact は 89.3%（配布元の測定。v2 の値で、今回の v3 の値は未確認）。
- Strata の実測（0.2.32）では、VRAM を 12GB に制限・RAM 32GB の構成で Balanced を使い、読み込み 5333・生成 123〜157 トークン/秒。別のPCの値。
- 日本語の性能を比べた資料は見つからなかった。このPCで比べて決める。
- 次点: GSQ-RCO-Q3_K_XXS（14.46GB＋単語表 21.76GB、一致率 94.2%、16GB カード向け、RAM+VRAM 36.2GB）。Balanced が重いときの候補は Compact v3（15.26GB）。

## ダウンロードしたもの

置き場所: `D:\Strata\Strata-data\models\qwen4-Balanced-v3\`
配布元: https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata （Apache 2.0）

| ファイル | 大きさ（バイト） | 役割 |
|---|---:|---|
| `Qwen4-35B-A3B-Balanced-v3.strata` | 24,869,666,816 | 本体 |
| `Qwen4-35B-A3B-PLE-Q4.gguf` | 11,520,226,288 | 単語表（必須。VRAM は使わない） |
| `Qwen4-35B-A3B-Vision.strata` | 893,190,144 | 画像の読み取り |
| `Qwen4-35B-A3B-MTP.strata` | 375,226,368 | 生成を速くする下書き層 |
| `Qwen4-35B-A3B-MTP-ptq-e45bb9529f2e.strata` | 375,226,368 | 下書き層の別版。v3 がどちらを使うかは未確認なので両方取った |
| `tokenizer\` 一式、`SHA256SUMS.txt`、`README.md` | 小 | |

単語表には、より精密な Q8_0 版（21.76GB）もある。RAM に余裕があるPCでは Strata がそちらを選ぶと書かれているので、
設定のときに追加のダウンロードを求められるかもしれない。

## 続きの手順

### 0. 始める前に

- 作業中は、定時の配信・しらべ・持参薬鑑別アプリの LLM が止まる。始める時間は本人に確認する。
  向いているのは平日 8:30〜12:00 か、14:00 の連載が終わったあと〜19:00。21:00〜25:00 は避ける。
- `series_listen.py` など、動いている処理が終わっているか見る（2026-12-24 11時ごろは動いていた）。
- RAM の空きを見る。足りないと `no host memory for the experts` で起動に失敗することがある。

### 1. ファイルの確認

`*.part` が残っていれば未完了。Git Bash で:

```sh
cd /d/Strata/Strata-data/models/qwen4-Balanced-v3
ls -l
sha256sum --ignore-missing -c SHA256SUMS.txt
sha256sum -c SHA256SUMS-v3.txt
```

配布元の `SHA256SUMS.txt` には v3 の本体と下書き層の別版が載っていない。その2つは Hugging Face に登録された値を
`SHA256SUMS-v3.txt` に控えた。全部 `OK` ならよい。

### 2. 控えを取る

次を別のフォルダにコピーする（API キーが入っているので、Git に入るところには置かない）。

- `%APPDATA%\Strata\`
- `%LOCALAPPDATA%\Strata\install\` と `%LOCALAPPDATA%\Strata\launch\`
- `D:\Strata\scripts\`

`D:\Strata\terminal\current` は `D:\Strata\terminal\0.1.46.3` へのジャンクション。この古いフォルダは消さない。

### 3. Strata を止めて更新する

1. `D:\Strata\comfy-mode.flag` を作る。無いと keepalive が60秒以内に Strata を起動し直す。
2. 動いていれば止める: `D:\Strata\terminal\current\bin\strata.cmd launch --stop --preset 'Qwen36 32K'`
3. 更新: `strata.cmd update`（`--check` で確認済み: エンジン 0.1.46 → 0.1.93、523MiB。Control も 0.1.93）
4. **まず Qwen3.6 が今までどおり動くか確かめる。** 動かなければ、ここで止めて戻す。

Qwen4 に必要なのは Strata 0.2.26 以降。最新は 0.2.41（2026-12-23）。

### 4. Qwen4 を別のプリセットで起動する

正確な指定は未確認。更新後に `--plan`（何も変えずに予定だけ表示）で確かめてから起動する。

```powershell
$S = 'D:\Strata\terminal\current\bin\strata.cmd'
& $S launch --model-path 'D:\Strata\Strata-data\models\qwen4-Balanced-v3\Qwen4-35B-A3B-Balanced-v3.strata' --context 32k --vision cpu --plan
```

- 見るところ: ダウンロード済みのファイルを使うか、追加のダウンロードがあるか、VRAM と RAM の見積もり。
- 本番のプリセットに合わせる設定: 32K、画像は CPU、access tailscale、ポート 8080、API キーは同じ（`--api-key-env LOCAL_LLM_API_KEY`）。
- プリセット名の案: `Qwen4 32K`。「Qwen36 32K」は上書きしない。

### 5. Qwen3.6 と比べる

同じ入力で比べる。前回の記録（HANDOFF.md）に Qwen3.6 の結果がある。

| 項目 | Qwen3.6 の記録 |
|---|---|
| ニュース25件の選別 | 30秒、生成 69 トークン/秒 |
| お薬手帳 OCR の薬品名 | 3/6（読めない字を実在の別の薬で埋めることがある） |
| 商品名 → 一般名 30問 | 正解 8 |
| がん薬物療法の質問 8問 | 拒否 0 |

前回の試験用スクリプトは scratchpad にあったので、残っていない可能性が高い。ほかに見るところ:

- JSON だけを返せるか（`json_mode`）。Qwen4 は考える過程（thinking）が初期設定でオン。`config.yaml` の `extra_body` が Qwen4 でも効くか。
- しらべの雑談の日本語。`src/strata_chat.py` には Qwen3.6 の癖に合わせた処理がある（310行・341行・364行あたり）。
- RAM の空きと、SSD からの読み直しが続いていないか。

良い結果でも「正確さが要る調べもの＝NotebookLM」の役割分担は変えない（変えるなら本人が決める）。

### 6. 本番を切り替える（本人の OK のあと）

| 直すところ | 内容 |
|---|---|
| `D:\Strata\scripts\strata-autostart.ps1` | `$preset` |
| `D:\Strata\scripts\comfy-mode.ps1`・`llm-mode.ps1`・`luna-mode.ps1`・`idle-mode.ps1` | `'Qwen36 32K'` |
| `server\strata\` の同じ5本 | リポジトリの控え。`luna-mode.ps1` は `D:\Strata\scripts` と中身が違うので、**上書きコピーせず**プリセット名だけ直す |
| `config.yaml` | `ai_digest.llm.model` |
| `%LOCALAPPDATA%\Strata\install\` の Qwen4 用の設定ファイル | `"cors_origins": ["https://code89314-bit.github.io"]` を足す。前回はこれが漏れて持参薬鑑別アプリだけつながらなくなった |
| `.claude\skills\series-script\SKILL.md` | 「読み上げソフトを比べたころのメモ」のコマンド |
| `CLAUDE.md`・`README.md`・`docs\HANDOFF.md` | モデル名・プリセット名・手順 |

- `.ps1` は ASCII だけで書く。
- 終わったらタスク「Strata AutoStart」を再起動し（起動時にスクリプトを読むため）、`idle-mode.ps1` で止めておく。
- 確かめる: AI ダイジェスト（`DRY_RUN=1`）、しらべ、持参薬鑑別アプリ、ComfyUI・ルナへの切り替えと戻し、`tests\test_offline.py`。

## 戻すとき

- 本番を切り替えたあと: スクリプトのプリセット名を「Qwen36 32K」に、`config.yaml` の model を `qwen3.6-35b-a3b-ud-q4_k_xl` に戻し、タスク「Strata AutoStart」を再起動。
- Qwen3.6 のファイル（`D:\Strata\Strata-data\models\qwen36-UD-Q4_K_XL`）は、Qwen4 で問題ないと本人が判断するまで消さない。
- Strata の更新そのものを戻す手順は未確認。だから手順2の控えを必ず取る。

## 参考

- Strata: https://github.com/Niko1221/Strata ／ リリース: https://github.com/Niko1221/Strata/releases
- 起動の説明: https://github.com/Niko1221/Strata/blob/HEAD/docs/TERMINAL_LAUNCH.md
