"""Thống kê kênh, YouTube stats. (Nối từ ở cogs_neko.)"""
import os
import re
import xml.etree.ElementTree as ET

import aiohttp
import discord
from discord.ext import commands

from . import config, util
from .common import embed, staff_only


class Stats(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store

    # -- thống kê kênh ----------------------------------------------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        day = util.today_key()
        doc = self.store.get("channel_stats", day) or {"counts": {}}
        key = str(message.channel.id)
        doc["counts"][key] = doc["counts"].get(key, 0) + 1
        self.store.put("channel_stats", day, doc)

    @commands.hybrid_command(name="stats", description="Thống kê kênh hôm nay", aliases=["thongke"])
    async def stats(self, ctx):
        day = util.today_key()
        counts = (self.store.get("channel_stats", day) or {}).get("counts", {})
        rows = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
        lines = []
        for channel_id, count in rows:
            channel = ctx.guild.get_channel(int(channel_id))
            name = channel.mention if channel else f"#{channel_id}"
            lines.append(f"{name} — {count:,} tin hôm nay")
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
        await ctx.send(embed=embed(
            "📊 Thống kê Động Yan", "",
            fields=[("👥 Thành viên", f"{ctx.guild.member_count:,}", True),
                    ("💬 Kênh sôi nổi hôm nay",
                     "\n".join(lines) or "Chưa có dữ liệu.", False)]
            + ([("🏆 Kênh tuần", footer.strip().removeprefix("🏆 Kênh tuần: "), False)]
               if footer else [])))

    # -- YouTube ----------------------------------------------------------
    @commands.hybrid_command(name="yt", description="Xem kênh YouTube của Inky", aliases=["youtube"])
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

    @commands.hybrid_command(name="ytset", description="Đặt kênh YouTube")
    @staff_only()
    async def ytset(self, ctx, channel_id: str):
        if not re.fullmatch(r"UC[\w-]{22}", channel_id):
            return await ctx.send("Channel ID dạng UC… (24 ký tự).")
        self.store.put("config", "youtube", {"channel_id": channel_id})
        await ctx.send(f"Đã đặt kênh YouTube `{channel_id}`.")
