# ラズパイからメインPCを起こす

つけっぱなしのラズパイ(Raspberry Pi OS Lite 64-bit)が、スリープ中のメインPCを Wake on LAN で起こす。
Discord の Bot「目覚まし」に DM で送る。答えるのは Bot を作った本人にだけ。

- `起こして` … PC を起こす(2分待っても起きなければ知らせる)
- `状態` … PC が起きているか見る

決まった時刻(`WAKE_SCHEDULE`)にも起こす。`WAKE_DRY_RUN=1` のあいだは記録だけ。眠らせる側の判断は PC の `src/pc_sleep.py`(いまは記録だけ)。

## 入れ直すとき(ラズパイで)

1. このフォルダの `wake_pc.py`・`wake_bot.py`・`set_token.py` を `~/wake/` に、`wake-bot.service` を `~/.config/systemd/user/` に置く。
2. `raspi-wake.env.example` を `~/.config/raspi-wake.env` として置き、PC の MAC・IP を書く。`chmod 600 ~/.config/raspi-wake.env`
3. `cd ~/wake && python3 -m venv .venv && .venv/bin/pip install "discord.py>=2.7" audioop-lts`
4. `loginctl enable-linger`(ログインしていなくても動かす)、`systemctl --user daemon-reload`
5. `.venv/bin/python set_token.py` でトークンを入れる(Bot が起動する)。

## 困ったとき

- Bot の記録: `systemctl --user status wake-bot`、再起動: `systemctl --user restart wake-bot`
- Bot を使わずに起こす: `cd ~/wake && python3 wake_pc.py`
- PC は ping に答えないので、リモートデスクトップのポート(3389)で起きているか見ている。リモートデスクトップを切ると「応答なし」になる。
- PC の側は、ネットワークカードの「ウェイク・オン・マジック・パケット」が有効で、スリープ(S3)であること。
