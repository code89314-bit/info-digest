#!/usr/bin/env python3
"""Discord の DM で「起こして」と送るとメインPCを起こす Bot(ラズパイで動かす)。

答えるのは、アプリの持ち主からの DM だけ。DM だけを読むので、特別な権限(Message Content)は要らない。
決まった時刻に PC を起こす(WAKE_SCHEDULE)。WAKE_DRY_RUN=1 のあいだは記録だけで、合図は送らない。
トークンは ~/.config/raspi-wake.env の DISCORD_WAKE_BOT_TOKEN(set_token.py で入れる)。
"""
import asyncio
import datetime as dt
import logging
import os

import discord
from discord.ext import tasks

import wake_pc

log = logging.getLogger("wake_bot")
HELP = "「起こして」でPCを起こします。「状態」でPCが起きているか見ます。"


def parse_schedule(text):
    """"* 02:50; 0,2,4 07:50" → [(曜日の集まり, "02:50"), ...]。曜日は 0=月 … 6=日、* は毎日。"""
    out = []
    for item in filter(None, (x.strip() for x in text.split(";"))):
        days, hhmm = item.split()
        dt.datetime.strptime(hhmm, "%H:%M")
        out.append((set(range(7)) if days == "*" else {int(d) for d in days.split(",")}, hhmm))
    return out


def is_due(schedule, now):
    return any(now.weekday() in days and f"{now:%H:%M}" == hhmm for days, hhmm in schedule)


class WakeBot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents(guilds=True, dm_messages=True),
                         allowed_mentions=discord.AllowedMentions.none())
        self.owners = set()
        self.busy = asyncio.Lock()
        self.schedule = parse_schedule(os.environ.get("WAKE_SCHEDULE", ""))
        self.dry_run = os.environ.get("WAKE_DRY_RUN", "1") != "0"
        self.last_minute = ""

    async def setup_hook(self):
        app = await self.application_info()
        self.owners = {m.id for m in app.team.members} if app.team else {app.owner.id}
        if self.schedule:
            self.clock.start()

    async def on_ready(self):
        log.info("ready: %s", self.user)

    @tasks.loop(seconds=20)
    async def clock(self):
        now = dt.datetime.now()
        minute = f"{now:%Y-%m-%d %H:%M}"
        if minute == self.last_minute or not is_due(self.schedule, now):
            return
        self.last_minute = minute
        try:
            await self.scheduled_wake()
        except Exception:   # 1回の失敗で時計を止めない
            log.exception("scheduled wake failed")

    async def scheduled_wake(self):
        if await asyncio.to_thread(wake_pc.alive):
            log.info("schedule: PC は起きている")
            return
        if self.dry_run:
            log.info("schedule: PC は応答なし。本番なら起こすところ(記録だけ)")
            return
        async with self.busy:
            sec = await asyncio.to_thread(wake_pc.wake)
        log.info("schedule: wake %s", sec)
        if sec is None:
            for uid in self.owners:
                await (await self.fetch_user(uid)).send("定時の前に起こそうとしましたが、PC が起きません。電源が切れているか、固まっているかもしれません。")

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
