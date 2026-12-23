"""XP chat + voice, level-up + role mốc, rank/top card, daily quest x2."""
import io
import random
import time

import discord
from discord.ext import commands, tasks

from . import cards, config, xp as xpmod
from .common import embed, find_channel, find_role


class Leveling(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._chat_cooldown: dict[int, float] = {}
        self.voice_loop.start()

    def cog_unload(self):
        self.voice_loop.cancel()

    # -- lõi cộng XP -----------------------------------------------------
    async def award(self, member: discord.Member, amount: int,
                    source: str) -> None:
        day = xpmod.today_key()
        user = self.store.user(member.id)
        _, new_level, leveled = xpmod.apply_xp(user, amount, day)
        week = user.setdefault("weekly", {}).setdefault(
            xpmod.week_key(), {"xp": 0, "chat": 0, "voice": 0})
        week["xp"] = week.get("xp", 0) + amount * xpmod.xp_multiplier(user, day)
        for old in sorted(user["weekly"])[:-4]:
            del user["weekly"][old]
        self.store.save_user(user)
        if leveled:
            await self._on_level_up(member, new_level)

    async def _on_level_up(self, member: discord.Member, level: int) -> None:
        roles = config.level_roles()
        milestone = max((lv for lv in roles if lv <= level), default=None)
        if milestone:
            role = find_role(member.guild, roles[milestone])
            if role and role not in member.roles:
                try:
                    await member.add_roles(role, reason=f"Lên cấp {level}")
                    lower = [find_role(member.guild, roles[lv])
                             for lv in roles if lv < milestone]
                    await member.remove_roles(
                        *[r for r in lower if r and r in member.roles],
                        reason="Thay role mốc level")
                except discord.Forbidden:
                    pass
        channel = find_channel(member.guild, "level") or member.guild.system_channel
        if channel:
            await channel.send(
                f"🖤 {member.mention} lên **cấp {level}** rồi. "
                "Càng ở lâu trong Động càng khó rời đi đấy.")

    # -- XP chat ----------------------------------------------------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        if message.content.lower().startswith(config.PREFIX):
            return
        user = self.store.user(message.author.id)
        day = xpmod.today_key()
        user["chat_count"] = user.get("chat_count", 0) + 1
        just_done = xpmod.bump_quest(user, day, chat=1)
        week = user.setdefault("weekly", {}).setdefault(
            xpmod.week_key(), {"xp": 0, "chat": 0, "voice": 0})
        week["chat"] = week.get("chat", 0) + 1
        self.store.save_user(user)
        if just_done:
            await message.channel.send(
                f"🎯 {message.author.mention} xong nhiệm vụ hôm nay, "
                "**x2 XP** đến hết ngày nhé.")
        now = time.monotonic()
        if now - self._chat_cooldown.get(message.author.id, 0) \
                < xpmod.CHAT_COOLDOWN_SECONDS:
            return
        self._chat_cooldown[message.author.id] = now
        await self.award(message.author,
                         random.randint(xpmod.CHAT_XP_MIN, xpmod.CHAT_XP_MAX),
                         "chat")

    # -- XP voice ---------------------------------------------------------
    @tasks.loop(minutes=1)
    async def voice_loop(self):
        guild = self.bot.get_guild(config.GUILD_ID)
        if not guild:
            return
        day = xpmod.today_key()
        for channel in guild.voice_channels:
            for member in channel.members:
                if member.bot or (member.voice and member.voice.self_deaf):
                    continue
                user = self.store.user(member.id)
                user["voice_minutes"] = user.get("voice_minutes", 0) + 1
                xpmod.bump_quest(user, day, voice=1)
                week = user.setdefault("weekly", {}).setdefault(
                    xpmod.week_key(), {"xp": 0, "chat": 0, "voice": 0})
                week["voice"] = week.get("voice", 0) + 1
                self.store.save_user(user)
                await self.award(member, xpmod.VOICE_XP_PER_MINUTE, "voice")

    @voice_loop.before_loop
    async def _before_voice(self):
        try:
            await self.bot.wait_until_ready()
        except RuntimeError:
            pass  # test wiring chưa đăng nhập

    # -- lệnh -------------------------------------------------------------
    @commands.command(name="rank", aliases=["level", "cap"])
    async def rank(self, ctx, member: discord.Member | None = None):
        member = member or ctx.author
        user = self.store.user(member.id)
        level, in_level, span, ratio = xpmod.level_progress(user["xp"])
        everyone = sorted(self.store.list_all("users"),
                          key=lambda u: u.get("xp", 0), reverse=True)
        rank_no = next((i + 1 for i, u in enumerate(everyone)
                        if u["_id"] == str(member.id)), len(everyone) + 1)
        png = cards.render_rank_card(
            member.display_name, level, user["xp"], in_level, span, ratio,
            rank_no, user.get("chat_count", 0), user.get("voice_minutes", 0))
        await ctx.send(file=discord.File(io.BytesIO(png), "rank.png"))

    @commands.command(name="top", aliases=["leaderboard", "bxh"])
    async def top(self, ctx, kind: str = "level"):
        users = self.store.list_all("users")
        key = {"chat": "chat_count", "voice": "voice_minutes"}.get(kind, "xp")
        users.sort(key=lambda u: u.get(key, 0), reverse=True)
        lines = []
        for i, u in enumerate(users[:10], 1):
            member = ctx.guild.get_member(int(u["_id"]))
            name = member.display_name if member else f"ID {u['_id']}"
            value = u.get(key, 0)
            extra = f" (cấp {xpmod.level_from_xp(u.get('xp', 0))})" \
                if key == "xp" else ""
            lines.append(f"**{i}.** {name} — {value:,}{extra}")
        await ctx.send(embed=embed(f"🏆 Bảng xếp hạng {kind}",
                                   "\n".join(lines) or "Chưa có dữ liệu."))

    @commands.command(name="quest", aliases=["nhiemvu"])
    async def quest(self, ctx):
        user = self.store.user(ctx.author.id)
        day = xpmod.today_key()
        q = (user.get("quest") or {}).get(day) or {"chat": 0, "voice": 0}
        done = xpmod.quest_done(user, day)
        await ctx.send(embed=embed(
            "🎯 Nhiệm vụ hôm nay",
            f"Chat: {min(q.get('chat', 0), xpmod.QUEST_CHAT_TARGET)}"
            f"/{xpmod.QUEST_CHAT_TARGET} tin\n"
            f"Voice: {min(q.get('voice', 0), xpmod.QUEST_VOICE_TARGET)}"
            f"/{xpmod.QUEST_VOICE_TARGET} phút\n"
            + ("✅ Đã xong — đang **x2 XP** đến hết ngày."
               if done else "Xong cả hai là x2 XP đến hết ngày đó.")))
