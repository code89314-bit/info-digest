#!/usr/bin/env python3
"""Discord の DM で「起こして」と送るとメインPCを起こす Bot(ラズパイで動かす)。

答えるのは、アプリの持ち主からの DM だけ。DM だけを読むので、特別な権限(Message Content)は要らない。
トークンは ~/.config/raspi-wake.env の DISCORD_WAKE_BOT_TOKEN(set_token.py で入れる)。
"""
import asyncio
import logging
import os

import discord

import wake_pc

log = logging.getLogger("wake_bot")
HELP = "「起こして」でPCを起こします。「状態」でPCが起きているか見ます。"


class WakeBot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents(guilds=True, dm_messages=True),
                         allowed_mentions=discord.AllowedMentions.none())
        self.owners = set()
        self.busy = asyncio.Lock()

    async def setup_hook(self):
        app = await self.application_info()
        self.owners = {m.id for m in app.team.members} if app.team else {app.owner.id}

    async def on_ready(self):
        log.info("ready: %s", self.user)

    async def on_message(self, msg):
        if msg.guild is not None or msg.author.id not in self.owners:
            return
        text = msg.content.strip()
        if "状態" in text:
            up = await asyncio.to_thread(wake_pc.alive)
            await msg.reply("PC は起きています。" if up else "PC は応答しません(スリープ中か、電源が切れています)。")
        elif "起こして" in text or "おこして" in text:
            await self.wake(msg)
        else:
            await msg.reply(HELP)

    async def wake(self, msg):
        if self.busy.locked():
            await msg.reply("いま起こしているところです。")
            return
        async with self.busy:
            if await asyncio.to_thread(wake_pc.alive):
                await msg.reply("PC はもう起きています。")
                return
            await msg.reply("起こす合図を送ります。")
            sec = await asyncio.to_thread(wake_pc.wake)
            log.info("wake: %s", sec)
            await msg.reply(f"PC が起きました({sec}秒)。" if sec is not None else
                            "2分待ちましたが起きません。電源が切れているか、固まっているかもしれません。")


if __name__ == "__main__":
    wake_pc.load_env()
    WakeBot().run(os.environ["DISCORD_WAKE_BOT_TOKEN"], root_logger=True)
