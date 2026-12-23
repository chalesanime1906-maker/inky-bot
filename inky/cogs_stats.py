"""Thống kê kênh + top tuần, YouTube stats, nối từ."""
import os
import re
import xml.etree.ElementTree as ET

import aiohttp
import discord
from discord.ext import commands

from . import config, noi_tu, xp as xpmod
from .common import embed, staff_only


class Stats(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._games: dict[int, dict] = {}  # channel_id -> {waiting, used, last}

    # -- thống kê kênh ----------------------------------------------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        day = xpmod.today_key()
        doc = self.store.get("channel_stats", day) or {"counts": {}}
        key = str(message.channel.id)
        doc["counts"][key] = doc["counts"].get(key, 0) + 1
        self.store.put("channel_stats", day, doc)
        await self._noitu_on_message(message)

    @commands.command(name="stats", aliases=["thongke"])
    async def stats(self, ctx):
        day = xpmod.today_key()
        counts = (self.store.get("channel_stats", day) or {}).get("counts", {})
        rows = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
        lines = []
        for channel_id, count in rows:
            channel = ctx.guild.get_channel(int(channel_id))
            name = channel.mention if channel else f"#{channel_id}"
            lines.append(f"{name} — {count:,} tin hôm nay")
        users = self.store.list_all("users")
        total_chat = sum(u.get("chat_count", 0) for u in users)
        total_voice = sum(u.get("voice_minutes", 0) for u in users)
        await ctx.send(embed=embed(
            "📊 Thống kê Động Yan",
            f"Thành viên: {ctx.guild.member_count}\n"
            f"Tổng chat: {total_chat:,} tin • Tổng voice: {total_voice:,} phút\n\n"
            "**Kênh sôi nổi hôm nay**\n" + ("\n".join(lines) or "Chưa có dữ liệu.")))

    @commands.command(name="topweek", aliases=["toptuan"])
    async def topweek(self, ctx):
        week = xpmod.week_key()
        rows = []
        for user in self.store.list_all("users"):
            data = (user.get("weekly") or {}).get(week) or {}
            if data.get("xp"):
                rows.append((data["xp"], user["_id"], data))
        rows.sort(reverse=True)
        lines = []
        for i, (xp_value, user_id, data) in enumerate(rows[:10], 1):
            member = ctx.guild.get_member(int(user_id))
            name = member.display_name if member else f"ID {user_id}"
            lines.append(f"**{i}.** {name} — {xp_value:,} XP "
                         f"(chat {data.get('chat', 0)}, "
                         f"voice {data.get('voice', 0)} phút)")
        # Kênh tuần: cộng 7 ngày gần nhất
        totals: dict[str, int] = {}
        for doc in self.store.list_all("channel_stats")[-7:]:
            for cid, count in (doc.get("counts") or {}).items():
                totals[cid] = totals.get(cid, 0) + count
        best = max(totals.items(), key=lambda kv: kv[1], default=None)
        footer = ""
        if best:
            channel = ctx.guild.get_channel(int(best[0]))
            if channel:
                footer = f"\n\n🏆 Kênh tuần: {channel.mention} ({best[1]:,} tin)"
        await ctx.send(embed=embed(f"📅 Top tuần {week}",
                                   ("\n".join(lines) or "Chưa có dữ liệu.")
                                   + footer))

    # -- YouTube ----------------------------------------------------------
    @commands.command(name="yt", aliases=["youtube"])
    async def yt(self, ctx):
        channel_id = (self.store.get("config", "youtube") or {}).get(
            "channel_id", config.YOUTUBE_CHANNEL_ID)
        api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
        async with aiohttp.ClientSession() as session:
            if api_key:
                url = ("https://www.googleapis.com/youtube/v3/channels"
                       f"?part=snippet,statistics&id={channel_id}&key={api_key}")
                async with session.get(url) as resp:
                    data = await resp.json()
                items = data.get("items") or []
                if items:
                    sn, st = items[0]["snippet"], items[0]["statistics"]
                    return await ctx.send(embed=embed(
                        f"▶️ {sn['title']}",
                        f"Người đăng ký: {int(st.get('subscriberCount', 0)):,}\n"
                        f"Video: {int(st.get('videoCount', 0)):,}\n"
                        f"Lượt xem: {int(st.get('viewCount', 0)):,}\n"
                        f"https://youtube.com/channel/{channel_id}"))
            # Không có API key: RSS công khai cho video mới nhất.
            feed = (f"https://www.youtube.com/feeds/videos.xml"
                    f"?channel_id={channel_id}")
            async with session.get(feed) as resp:
                text = await resp.text()
        ns = {"a": "http://www.w3.org/2005/Atom",
              "yt": "http://www.youtube.com/xml/schemas/2015"}
        try:
            root = ET.fromstring(text)
            title = root.findtext("a:title", "YouTube", ns)
            videos = []
            for entry in root.findall("a:entry", ns)[:5]:
                vid = entry.findtext("yt:videoId", "", ns)
                videos.append(f"• [{entry.findtext('a:title', '', ns)}]"
                              f"(https://youtu.be/{vid})")
            await ctx.send(embed=embed(
                f"▶️ {title} — video mới nhất",
                "\n".join(videos) or "Chưa có video."))
        except ET.ParseError:
            await ctx.send("Không đọc được dữ liệu YouTube lúc này.")

    @commands.command(name="ytset")
    @staff_only()
    async def ytset(self, ctx, channel_id: str):
        if not re.fullmatch(r"UC[\w-]{22}", channel_id):
            return await ctx.send("Channel ID dạng UC… (24 ký tự).")
        self.store.put("config", "youtube", {"channel_id": channel_id})
        await ctx.send(f"Đã đặt kênh YouTube `{channel_id}`.")

    # -- nối từ -----------------------------------------------------------
    @commands.group(name="noitu", invoke_without_command=True)
    async def noitu(self, ctx):
        await ctx.send("`iy noitu start` bắt đầu ván, `iy noitu stop` dừng, "
                       "`iy goiy <âm>` xin gợi ý từ bẫy.")

    @noitu.command(name="start")
    async def noitu_start(self, ctx):
        opening = noi_tu.random_opening()
        self._games[ctx.channel.id] = {
            "waiting": opening.split()[1], "used": {opening}, "last": None}
        await ctx.send(f"🔤 Ván nối từ bắt đầu: **{opening}**\n"
                       f"Nối tiếp âm **{opening.split()[1]}** đi nào.")

    @noitu.command(name="stop")
    async def noitu_stop(self, ctx):
        self._games.pop(ctx.channel.id, None)
        await ctx.send("Đã dừng ván nối từ.")

    @commands.command(name="goiy")
    async def goiy(self, ctx, syllable: str):
        word = noi_tu.suggest(syllable)
        await ctx.send(f"💡 Âm **{syllable}**: **{word}**" if word
                       else f"Âm **{syllable}** cụt đường rồi.")

    async def _noitu_on_message(self, message: discord.Message):
        game = self._games.get(message.channel.id)
        if not game or message.author.id == game["last"]:
            return
        word = noi_tu.normalize(message.content)
        if len(word.split()) != 2 or not noi_tu.follows(word, game["waiting"]):
            return
        if word in game["used"] or not noi_tu.is_valid(word):
            await message.add_reaction("❌")
            return
        await message.add_reaction("✅")
        game["used"].add(word)
        reply = noi_tu.suggest(word.split()[1], game["used"])
        if not reply:
            await message.channel.send(
                f"🏆 {message.author.mention} thắng ván nối từ với "
                f"**{word}**! Âm **{word.split()[1]}** cụt đường rồi.")
            self._games.pop(message.channel.id, None)
            return
        game["used"].add(reply)
        game["waiting"] = reply.split()[1]
        game["last"] = None  # bot vừa nối, ai cũng nối tiếp được
        await message.channel.send(
            f"**{reply}** — nối âm **{game['waiting']}** đi.")
