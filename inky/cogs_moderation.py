"""Trigger/tag, snipe, mute/clear/lock, log sự kiện."""
import random
from collections import deque
from datetime import timedelta

import discord
from discord.ext import commands

from . import util
from . import config
from .common import (embed, find_channel,
                     resolve_prefix_command, staff_only)
from .yandere_lines import pick_yandere_line


def explicit_tag(content: str, bot_id: int) -> bool:
    """Tag thật = markup mention gõ thẳng trong nội dung tin.

    Reply vào tin của bot kèm ping không có markup này trong
    content nên không bị xem là tag.
    """
    return (f"<@{bot_id}>" in (content or "")
            or f"<@!{bot_id}>" in (content or ""))


def strip_bot_tag(content: str, bot_id: int) -> str:
    text = content or ""
    for mention in (f"<@{bot_id}>", f"<@!{bot_id}>"):
        text = text.replace(mention, " ")
    return " ".join(text.split())


class Moderation(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._snipes: dict[int, dict] = {}  # channel_id -> tin vừa xóa
        # Câu yandere vừa dùng theo (kênh, người) để không lặp gần.
        self._yan_recent: dict[tuple[int, int], deque] = {}

    def _triggers(self) -> dict:
        doc = self.store.get("config", "triggers") or {}
        return doc.get("map", {})

    async def _log(self, guild, title: str, description: str):
        channel = find_channel(guild, "log") if guild else None
        if channel:
            try:
                await channel.send(embed=embed(title, description, dark=True))
            except discord.Forbidden:
                pass

    # -- trigger + tag ----------------------------------------------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        # Chỉ tag thật (markup mention trong content) mới ra câu
        # yandere. Reply vào tin Inky kèm ping không phải tag.
        if explicit_tag(message.content, self.bot.user.id):
            stripped = strip_bot_tag(message.content,
                                     self.bot.user.id)
            # Tag trống/gọi chơi ngắn: câu yandere. Tag kèm câu
            # hỏi thật hoặc nội dung dài: giữ đường cũ (trigger).
            if len(stripped.split()) <= 6 and "?" not in stripped:
                # Tag kèm lệnh iy/ly khớp lệnh thật thì để lệnh
                # chạy, không chen câu banter tag.
                if resolve_prefix_command(
                        stripped, self.bot.all_commands,
                        prefixes=config.PREFIXES,
                        canonical=config.PREFIX) is None:
                    key = (message.channel.id, message.author.id)
                    recent = self._yan_recent.setdefault(
                        key, deque(maxlen=40))
                    _, line = pick_yandere_line(
                        random, recent,
                        getattr(message.author, "display_name", ""))
                    await message.reply(line)
                return
        reply = util.match_trigger(message.content, self._triggers())
        if reply:
            await message.channel.send(reply)

    @commands.hybrid_group(name="trigger", description="Xem trigger tự trả lời", invoke_without_command=True)
    async def trigger(self, ctx):
        triggers = self._triggers()
        listing = "\n".join(f"• `{k}` → {v}" for k, v in triggers.items())
        await ctx.send(embed=embed("Trigger", listing or "Chưa có trigger nào."))

    @trigger.command(name="add", description="Thêm trigger")
    @staff_only()
    async def trigger_add(self, ctx, *, text: str):
        if "->" not in text:
            return await ctx.send("Dùng: `/trigger add từ khóa -> câu trả lời`")
        key, reply = (p.strip() for p in text.split("->", 1))
        triggers = self._triggers()
        triggers[key.lower()] = reply
        self.store.put("config", "triggers", {"map": triggers})
        await ctx.send(f"Đã thêm trigger `{key}`.")

    @trigger.command(name="remove", aliases=["del", "xoa"], description="Xóa trigger")
    @staff_only()
    async def trigger_remove(self, ctx, *, key: str):
        triggers = self._triggers()
        triggers.pop(key.strip().lower(), None)
        self.store.put("config", "triggers", {"map": triggers})
        await ctx.send(f"Đã xóa trigger `{key}`.")

    @commands.hybrid_command(name="tag", description="Tag một thành viên")
    async def tag(self, ctx, member: discord.Member, *, text: str = ""):
        await ctx.send(f"{member.mention} {text}".strip())

    # -- snipe ------------------------------------------------------------
    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        self._snipes[message.channel.id] = {
            "author": str(message.author), "content": message.content}
        await self._log(message.guild, "Tin nhắn bị xóa",
                        f"{message.author.mention} ở {message.channel.mention}:\n"
                        f"{message.content[:500]}")

    @commands.hybrid_command(name="snipe", description="Xem tin vừa bị xóa")
    async def snipe(self, ctx):
        data = self._snipes.get(ctx.channel.id)
        if not data:
            return await ctx.send("Kênh này chưa có tin nào bị xóa để soi đâu.")
        await ctx.send(embed=embed("Tin vừa bị xóa",
                                   f"**{data['author']}**: {data['content']}"))

    # -- mute / clear / lock ---------------------------------------------
    @commands.hybrid_command(name="mute", description="Mute thành viên")
    @staff_only()
    async def mute(self, ctx, member: discord.Member, duration: str = "10m",
                   *, reason: str = ""):
        delta = util.parse_duration(duration) or timedelta(minutes=10)
        await member.timeout(delta, reason=reason or "Mute bởi Ban kỷ luật")
        await ctx.send(f"Đã mute {member.mention} trong {duration}. {reason}")
        await self._log(ctx.guild, "Mute",
                        f"{member.mention} bị mute {duration} bởi "
                        f"{ctx.author.mention}. {reason}")

    @commands.hybrid_command(name="unmute", description="Gỡ mute thành viên")
    @staff_only()
    async def unmute(self, ctx, member: discord.Member):
        await member.timeout(None)
        await ctx.send(f"Đã gỡ mute {member.mention}.")

    @commands.hybrid_command(name="clear", description="Dọn tin nhắn trong kênh", aliases=["purge"])
    @staff_only()
    async def clear(self, ctx, amount: int = 10):
        amount = max(1, min(amount, 200))
        if ctx.interaction:
            await ctx.defer(ephemeral=True)
        deleted = await ctx.channel.purge(
            limit=amount if ctx.interaction else amount + 1)
        count = len(deleted) if ctx.interaction else len(deleted) - 1
        await ctx.send(f"Đã dọn {count} tin nhắn.",
                       ephemeral=bool(ctx.interaction),
                       delete_after=None if ctx.interaction else 5)

    @commands.hybrid_command(name="lock", description="Khóa kênh")
    @staff_only()
    async def lock(self, ctx, channel: discord.TextChannel | None = None):
        channel = channel or ctx.channel
        await channel.set_permissions(ctx.guild.default_role,
                                      send_messages=False)
        await ctx.send(f"Đã khóa {channel.mention}.")

    @commands.hybrid_command(name="unlock", description="Mở khóa kênh")
    @staff_only()
    async def unlock(self, ctx, channel: discord.TextChannel | None = None):
        channel = channel or ctx.channel
        await channel.set_permissions(ctx.guild.default_role,
                                      send_messages=None)
        await ctx.send(f"Đã mở khóa {channel.mention}.")

    # -- log sự kiện ------------------------------------------------------
    @commands.Cog.listener()
    async def on_message_edit(self, before, after):
        if before.author.bot or before.content == after.content:
            return
        await self._log(before.guild, "Tin nhắn đã sửa",
                        f"{before.author.mention} ở {before.channel.mention}:\n"
                        f"Trước: {before.content[:300]}\nSau: {after.content[:300]}")

    @commands.Cog.listener()
    async def on_member_join(self, member):
        await self._log(member.guild, "Thành viên vào",
                        f"{member.mention} ({member})")

    @commands.Cog.listener()
    async def on_member_remove(self, member):
        await self._log(member.guild, "Thành viên rời",
                        f"{member} ({member.id})")

    @commands.Cog.listener()
    async def on_member_ban(self, guild, user):
        await self._log(guild, "Ban", f"{user} ({user.id})")

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel):
        await self._log(channel.guild, "Tạo kênh", channel.mention)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel):
        await self._log(channel.guild, "Xóa kênh", f"#{channel.name}")
