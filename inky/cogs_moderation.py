"""Trigger/tag, snipe, mute/clear/lock, log sự kiện."""
import random
from datetime import timedelta

import discord
from discord.ext import commands

from . import util
from .common import embed, find_channel, staff_only


class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._snipes: dict[int, dict] = {}  # channel_id -> tin vừa xóa

    def _triggers(self) -> dict:
        doc = self.store.get("config", "triggers") or {}
        return doc.get("map", {})

    async def _log(self, guild, title: str, description: str):
        channel = find_channel(guild, "log") if guild else None
        if channel:
            try:
                await channel.send(embed=embed(title, description))
            except discord.Forbidden:
                pass

    # -- trigger + tag ----------------------------------------------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if self.bot.user in message.mentions and \
                len(message.content.split()) <= 3:
            await message.reply(random.choice(util.YAN_TAG_REPLIES))
            return
        reply = util.match_trigger(message.content, self._triggers())
        if reply:
            await message.channel.send(reply)

    @commands.group(name="trigger", invoke_without_command=True)
    async def trigger(self, ctx):
        triggers = self._triggers()
        listing = "\n".join(f"• `{k}` → {v}" for k, v in triggers.items())
        await ctx.send(embed=embed("🔔 Trigger", listing or "Chưa có trigger nào."))

    @trigger.command(name="add")
    @staff_only()
    async def trigger_add(self, ctx, *, text: str):
        if "->" not in text:
            return await ctx.send("Dùng: `iy trigger add từ khóa -> câu trả lời`")
        key, reply = (p.strip() for p in text.split("->", 1))
        triggers = self._triggers()
        triggers[key.lower()] = reply
        self.store.put("config", "triggers", {"map": triggers})
        await ctx.send(f"Đã thêm trigger `{key}`.")

    @trigger.command(name="remove", aliases=["del", "xoa"])
    @staff_only()
    async def trigger_remove(self, ctx, *, key: str):
        triggers = self._triggers()
        triggers.pop(key.strip().lower(), None)
        self.store.put("config", "triggers", {"map": triggers})
        await ctx.send(f"Đã xóa trigger `{key}`.")

    @commands.command(name="tag")
    async def tag(self, ctx, member: discord.Member, *, text: str = ""):
        await ctx.send(f"{member.mention} {text}".strip())

    # -- snipe ------------------------------------------------------------
    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        self._snipes[message.channel.id] = {
            "author": str(message.author), "content": message.content}
        await self._log(message.guild, "🗑️ Tin nhắn bị xóa",
                        f"{message.author.mention} ở {message.channel.mention}:\n"
                        f"{message.content[:500]}")

    @commands.command(name="snipe")
    async def snipe(self, ctx):
        data = self._snipes.get(ctx.channel.id)
        if not data:
            return await ctx.send("Kênh này chưa có tin nào bị xóa để soi đâu.")
        await ctx.send(embed=embed("👀 Tin vừa bị xóa",
                                   f"**{data['author']}**: {data['content']}"))

    # -- mute / clear / lock ---------------------------------------------
    @commands.command(name="mute")
    @staff_only()
    async def mute(self, ctx, member: discord.Member, duration: str = "10m",
                   *, reason: str = ""):
        delta = util.parse_duration(duration) or timedelta(minutes=10)
        await member.timeout(delta, reason=reason or "Mute bởi Ban kỷ luật")
        await ctx.send(f"🔇 Đã mute {member.mention} trong {duration}. {reason}")
        await self._log(ctx.guild, "🔇 Mute",
                        f"{member.mention} bị mute {duration} bởi "
                        f"{ctx.author.mention}. {reason}")

    @commands.command(name="unmute")
    @staff_only()
    async def unmute(self, ctx, member: discord.Member):
        await member.timeout(None)
        await ctx.send(f"🔊 Đã gỡ mute {member.mention}.")

    @commands.command(name="clear", aliases=["purge"])
    @staff_only()
    async def clear(self, ctx, amount: int = 10):
        amount = max(1, min(amount, 200))
        deleted = await ctx.channel.purge(limit=amount + 1)
        await ctx.send(f"🧹 Đã dọn {len(deleted) - 1} tin nhắn.", delete_after=5)

    @commands.command(name="lock")
    @staff_only()
    async def lock(self, ctx, channel: discord.TextChannel | None = None):
        channel = channel or ctx.channel
        await channel.set_permissions(ctx.guild.default_role,
                                      send_messages=False)
        await ctx.send(f"🔒 Đã khóa {channel.mention}.")

    @commands.command(name="unlock")
    @staff_only()
    async def unlock(self, ctx, channel: discord.TextChannel | None = None):
        channel = channel or ctx.channel
        await channel.set_permissions(ctx.guild.default_role,
                                      send_messages=None)
        await ctx.send(f"🔓 Đã mở khóa {channel.mention}.")

    # -- log sự kiện ------------------------------------------------------
    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.author.bot or before.content == after.content:
            return
        await self._log(before.guild, "✏️ Tin nhắn đã sửa",
                        f"{before.author.mention} ở {before.channel.mention}:\n"
                        f"Trước: {before.content[:300]}\nSau: {after.content[:300]}")

    @commands.Cog.listener()
    async def on_member_join(self, member):
        await self._log(member.guild, "📥 Thành viên vào",
                        f"{member.mention} ({member})")

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        await self._log(member.guild, "📤 Thành viên rời",
                        f"{member} ({member.id})")

    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        await self._log(guild, "🔨 Ban", f"{user} ({user.id})")

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        await self._log(channel.guild, "➕ Tạo kênh", channel.mention)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        await self._log(channel.guild, "➖ Xóa kênh", f"#{channel.name}")
