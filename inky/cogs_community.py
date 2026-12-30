"""Welcome card + nút pick-roles, confession, sinh nhật, ticket theo loại,
giveaway + reroll, announce/lịch."""
import io
import random
import uuid
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands, tasks

from . import cards, config, neko_logic as nk, util
from .common import (ack_interaction, embed, find_channel,
                     find_role, staff_only)

TICKET_TYPES = {
    "support": "Hỗ trợ / Ban kỷ luật",
    "report": "Báo cáo thành viên",
    "inky": "Hỏi Inky riêng",
    "giveaway": "Nhận giveaway",
    "feedback": "Góp ý server",
}


# Chỉ KYO CLUB: lời chào tag role Lễ Tân ra chào bạn mới (Kou
# 2026-12-29). Server khác giữ nguyên chào cũ, không tag.
KYO_GUILD_ID = 1432010179511062649
LE_TAN_ROLE_NAME = "Lễ Tân"


def find_welcome_channel(guild):
    """Kênh chào: KYO CLUB gửi vào #general-chat (kênh chat chính,
    Kou chốt 2026-12-30; chào-mừng đã có bot chào khác), thiếu
    general-chat mới rơi về #chào-mừng. Server khác: kênh welcome
    theo env/tên, cuối cùng kênh hệ thống."""
    if getattr(guild, "id", None) == KYO_GUILD_ID:
        for wanted in ("general-chat", "chào-mừng", "chao-mung"):
            for ch in guild.text_channels:
                if wanted in ch.name.lower():
                    return ch
    return find_channel(guild, "welcome") or guild.system_channel


def le_tan_role(guild):
    """Role Lễ Tân chỉ ở KYO CLUB; server khác/không có -> None."""
    if getattr(guild, "id", None) != KYO_GUILD_ID:
        return None
    return find_role(guild, LE_TAN_ROLE_NAME)


PICK_ROLE_DESCS = {
    "Ping Video": "Thông báo video mới",
    "Ping Event": "Sự kiện trong server",
    "Ping Gaming": "Rủ chơi game",
    "Ping Giveaway": "Giveaway mới",
}


def existing_pick_roles(guild) -> list:
    """Role ping thật sự có trong guild này (guild None = đủ bộ,
    dùng cho view persistent đăng ký lúc khởi động)."""
    if guild is None:
        return list(config.PICK_ROLE_NAMES)
    return [name for name in config.PICK_ROLE_NAMES
            if find_role(guild, name)]


class PickRolesView(discord.ui.View):
    """Nút bật/tắt role ping ngay trên tin welcome (persistent).

    Truyền guild thì chỉ hiện nút role nào server đó có thật, tránh
    nút bấm vào chỉ báo role chưa có. Không truyền (đăng ký
    persistent ở bot.py) thì đủ bộ custom_id để tin cũ mọi server
    bấm vẫn dispatch được sau restart."""

    def __init__(self, guild=None):
        super().__init__(timeout=None)
        for name in existing_pick_roles(guild):
            button = discord.ui.Button(
                label=name,
                style=discord.ButtonStyle.secondary,
                custom_id=f"inky_pick:{name}")
            button.callback = self._make_callback(name)
            self.add_item(button)

    @staticmethod
    def _make_callback(role_name: str):
        async def callback(interaction: discord.Interaction):
            role = find_role(interaction.guild, role_name)
            if not role:
                return await interaction.response.send_message(
                    "Role này chưa có trong server.", ephemeral=True)
            if role in interaction.user.roles:
                await interaction.user.remove_roles(role)
                msg = f"Đã gỡ role **{role_name}**."
            else:
                await interaction.user.add_roles(role)
                msg = f"Đã nhận role **{role_name}**. Bot sẽ gọi cậu khi cần."
            await interaction.response.send_message(msg, ephemeral=True)
        return callback


class TicketSelect(discord.ui.Select):
    def __init__(self, cog):
        self.cog = cog
        super().__init__(
            placeholder="Chọn loại ticket…", custom_id="inky_ticket_select",
            options=[discord.SelectOption(label=label, value=key)
                     for key, label in TICKET_TYPES.items()])

    async def callback(self, interaction: discord.Interaction):
        # Ack NGAY trước khi tạo category/kênh (API nặng, quá 3s
        # là Discord báo không phản hồi kịp thời).
        if not await ack_interaction(interaction, ephemeral=True):
            return
        await self.cog.open_ticket(interaction, self.values[0])


class TicketPanelView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.add_item(TicketSelect(cog))


class CloseTicketView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Đóng ticket", style=discord.ButtonStyle.danger,
                       custom_id="inky_ticket_close")
    async def close(self, interaction: discord.Interaction, _button):
        if not await ack_interaction(interaction, ephemeral=True):
            return
        await self.cog.close_ticket(interaction.channel, interaction.user)


class Community(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self.daily_loop.start()
        self.schedule_loop.start()
        self.giveaway_loop.start()

    def cog_unload(self):
        self.daily_loop.cancel()
        self.schedule_loop.cancel()
        self.giveaway_loop.cancel()

    # -- welcome ----------------------------------------------------------
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        channel = find_welcome_channel(member.guild)
        if not channel:
            return
        await self.send_welcome(channel, member)

    @staticmethod
    async def send_welcome(channel, member):
        guild = member.guild
        guild_name = discord.utils.escape_markdown(guild.name)
        count = guild.member_count or len(guild.members)
        png = cards.render_welcome_card(member.display_name, count,
                                        guild.name)
        view = PickRolesView(guild)
        has_buttons = bool(view.children)
        pick = find_channel(guild, "pickroles")
        desc = (f"Chào mừng {member.mention} đến **{guild_name}**\n"
                f"Đọc luật, chọn vai trò rồi ở lại với {guild_name} nhé.")
        if pick and has_buttons:
            desc += f"\nGhé {pick.mention} hoặc bấm nút dưới đây:"
        elif pick:
            desc += f"\nGhé {pick.mention} để chọn vai trò nhé."
        elif has_buttons:
            desc += "\nBấm nút dưới đây để chọn role thông báo:"
        card = embed("Thành viên mới", desc,
                     thumbnail=member.display_avatar.url,
                     image="attachment://welcome.png")
        role = le_tan_role(guild)
        content = (f"🛎️ {role.mention} đâu rồi, ra chào bạn mới đi!"
                   if role else None)
        # Chỉ ping đúng role Lễ Tân + bạn mới, không everyone/role khác.
        allowed = discord.AllowedMentions(
            everyone=False, users=[member],
            roles=[role] if role else [])
        await channel.send(content=content,
                           file=discord.File(io.BytesIO(png), "welcome.png"),
                           embed=card,
                           view=view if has_buttons else None,
                           allowed_mentions=allowed)

    @commands.hybrid_command(
        name="testchao", aliases=["testwelcome"],
        description="Test tin chào người mới (quản trị)")
    @staff_only()
    async def testchao(self, ctx):
        """Gửi mẫu tin chào vào kênh hiện tại, người gọi làm bạn
        mới mẫu. Ở KYO CLUB có tag @Lễ Tân như join thật; server
        khác chỉ mẫu chào thường, không tag lễ tân."""
        await self.send_welcome(ctx.channel, ctx.author)

    @commands.hybrid_command(name="pickroles", description="Đăng bảng chọn role thông báo")
    @staff_only()
    async def pickroles(self, ctx):
        names = existing_pick_roles(ctx.guild)
        if not names:
            return await ctx.send(embed=embed(
                "Chọn role thông báo",
                "Server này chưa có role ping nào "
                "(Ping Video/Event/Gaming/Giveaway) để chọn."))
        await ctx.send(embed=embed(
            "Chọn role thông báo",
            "Bấm nút để bật/tắt role ping. Bot chỉ gọi khi có việc thôi.",
            fields=[(name, PICK_ROLE_DESCS[name], True)
                    for name in names]),
            view=PickRolesView(ctx.guild))

    # -- confession -------------------------------------------------------
    # Slash /confess (media/kênh, phí 100k) ở cogs_extra; prefix
    # iyconfess text miễn phí, kèm ảnh thì phí 100k như slash.
    @commands.command(name="confess", aliases=["confession"])
    async def confess(self, ctx, *, text: str = ""):
        attachment = ctx.message.attachments[0] \
            if ctx.message.attachments else None
        if not text and attachment is None:
            return await ctx.send(
                "Gõ nội dung: `iyconfess <nội dung>`", delete_after=5)
        fee = 100_000 if attachment is not None else 0
        if fee:
            user = self.store.user(ctx.author.id)
            if nk.gold_of(user) < fee:
                return await ctx.send(
                    f"Confess kèm media cần {fee:,} $.",
                    delete_after=5)
            nk.add_gold(user, -fee)
            self.store.save_user(user)
        try:
            await ctx.message.delete()
        except discord.Forbidden:
            pass
        channel = find_channel(ctx.guild, "confession")
        if not channel:
            if fee:
                user = self.store.user(ctx.author.id)
                nk.add_gold(user, fee)
                self.store.save_user(user)
            return await ctx.send("Chưa tìm thấy kênh confession.",
                                  delete_after=5)
        counter = self.store.get("config", "confession_counter") or {"n": 0}
        counter["n"] += 1
        self.store.put("config", "confession_counter", counter)
        file = await attachment.to_file() if attachment else None
        await channel.send(embed=embed(f"Confession #{counter['n']}", text,
                                       footer="Ẩn danh • Động Yan của Inky "),
                           file=file)
        log = find_channel(ctx.guild, "log")
        if log:  # chống lạm dụng: chỉ Ban kỷ luật xem được kênh log
            await log.send(embed=embed(
                "Confession (log riêng)",
                f"#{counter['n']} bởi {ctx.author.mention}: {text[:500]}"))
        await ctx.send(f"Đã đăng confession #{counter['n']} ẩn danh.",
                       delete_after=5)

    # -- sinh nhật --------------------------------------------------------
    @commands.hybrid_command(name="birthday", description="Đăng ký sinh nhật DD/MM", aliases=["sinhnhat"])
    async def birthday(self, ctx, day_month: str):
        parsed = util.parse_birthday(day_month)
        if not parsed:
            return await ctx.send("Dùng: `/birthday 09/02`")
        day, month = parsed
        self.store.put("birthdays", str(ctx.author.id),
                       {"day": day, "month": month})
        nxt = util.next_birthday(day, month)
        await ctx.send(f"Đã nhớ sinh nhật {day:02d}/{month:02d} của "
                       f"{ctx.author.mention} (sắp tới: {nxt:%d/%m/%Y}).")

    @commands.hybrid_command(name="birthdays", description="Xem sinh nhật sắp tới")
    async def birthdays(self, ctx):
        rows = []
        for doc in self.store.list_all("birthdays"):
            member = ctx.guild.get_member(int(doc["_id"]))
            if member:
                nxt = util.next_birthday(doc["day"], doc["month"])
                rows.append((nxt, f"{member.display_name} — "
                                  f"{doc['day']:02d}/{doc['month']:02d}"))
        rows.sort()
        await ctx.send(embed=embed(
            "Sinh nhật sắp tới",
            "\n".join(r for _, r in rows[:15]) or "Chưa ai đăng ký."))

    @tasks.loop(hours=1)
    async def daily_loop(self):
        guild = self.bot.get_guild(config.GUILD_ID)
        if not guild:
            return
        now = datetime.now(util.TZ)
        if now.hour != 8:
            return
        marker = self.store.get("config", "birthday_announced") or {}
        if marker.get("date") == now.date().isoformat():
            return
        self.store.put("config", "birthday_announced",
                       {"date": now.date().isoformat()})
        channel = find_channel(guild, "birthday") \
            or find_channel(guild, "announce")
        role = find_role(guild, "Sinh nhật")
        for doc in self.store.list_all("birthdays"):
            member = guild.get_member(int(doc["_id"]))
            if not member:
                continue
            is_today = (doc["day"], doc["month"]) == (now.day, now.month)
            if role:
                try:
                    if is_today and role not in member.roles:
                        await member.add_roles(role)
                    elif not is_today and role in member.roles:
                        await member.remove_roles(role)
                except discord.Forbidden:
                    pass
            if is_today and channel:
                await channel.send(
                    f"Hôm nay sinh nhật {member.mention}! "
                    "Ở lại Động với Inky thêm một năm nữa nhé ")

    # -- ticket -----------------------------------------------------------
    @commands.hybrid_command(name="ticketpanel", description="Đăng bảng mở ticket")
    @staff_only()
    async def ticketpanel(self, ctx):
        await ctx.send(embed=embed(
            "Mở ticket",
            "Chọn loại ticket bên dưới, Inky và Ban kỷ luật sẽ vào hỗ trợ.",
            fields=[(label, "Bấm menu để mở kênh riêng", True)
                    for label in TICKET_TYPES.values()]),
            view=TicketPanelView(self))

    async def open_ticket(self, interaction: discord.Interaction, kind: str):
        guild = interaction.guild
        category = discord.utils.get(guild.categories, name="Tickets") \
            or await guild.create_category("Tickets")
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(view_channel=True),
        }
        for name in config.SUPPORT_ROLE_NAMES:
            role = find_role(guild, name)
            if role:
                overwrites[role] = discord.PermissionOverwrite(
                    view_channel=True, send_messages=True)
        channel = await guild.create_text_channel(
            f"ticket-{kind}-{interaction.user.name}"[:90],
            category=category, overwrites=overwrites,
            topic=f"{TICKET_TYPES[kind]} • {interaction.user.id}")
        opener = self.store.user(interaction.user.id)
        opener["tickets_opened"] = int(opener.get("tickets_opened", 0)) + 1
        self.store.save_user(opener)
        self.store.put("tickets", str(channel.id), {
            "owner_id": interaction.user.id, "kind": kind,
            "opened_at": datetime.now(timezone.utc).isoformat()})
        await channel.send(
            interaction.user.mention,
            embed=embed(f"{TICKET_TYPES[kind]}",
                        "Cậu trình bày ở đây nhé, Ban kỷ luật sẽ vào hỗ trợ. "
                        "Xong thì bấm nút đóng ticket."),
            view=CloseTicketView(self))
        msg = f"Đã mở {channel.mention} cho cậu."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

    async def close_ticket(self, channel, closer):
        lines = [f"Ticket {channel.name} đóng bởi {closer}"]
        async for msg in channel.history(limit=200, oldest_first=True):
            lines.append(f"[{msg.created_at:%d/%m %H:%M}] "
                         f"{msg.author}: {msg.content}")
        log = find_channel(channel.guild, "log")
        if log:
            await log.send(file=discord.File(
                io.BytesIO("\n".join(lines).encode()), "ticket.txt"))
        self.store.delete("tickets", str(channel.id))
        await channel.delete(reason=f"Đóng ticket bởi {closer}")

    @commands.hybrid_command(name="close", description="Đóng ticket hiện tại")
    async def close_cmd(self, ctx):
        if self.store.get("tickets", str(ctx.channel.id)):
            await self.close_ticket(ctx.channel, ctx.author)
        else:
            await ctx.send("Kênh này không phải ticket.")

    # -- giveaway ---------------------------------------------------------
    @commands.hybrid_command(name="giveaway", description="Mở giveaway")
    @staff_only()
    async def giveaway(self, ctx, duration: str, winners: int,
                       *, prize: str):
        delta = util.parse_duration(duration)
        if not delta:
            return await ctx.send(
                "Dùng: `/giveaway 2h 1 Phần quà` (thời gian, số trúng, quà)")
        ends = datetime.now(timezone.utc) + delta
        msg = await ctx.send(embed=embed(
            "GIVEAWAY", f"**{prize}**",
            fields=[("Cách tham gia", "Thả cúp vào tin này", True),
                    ("Số người trúng", str(winners), True),
                    ("Kết thúc", f"<t:{int(ends.timestamp())}:R>", True)]))
        neko = self.bot.get_cog("Neko")
        trophy = neko.emoji.get("yan5_trophy", ctx.guild) if neko else ""
        if trophy.startswith("<"):
            await msg.add_reaction(discord.PartialEmoji.from_str(trophy))
        self.store.put("giveaways", str(msg.id), {
            "channel_id": ctx.channel.id, "prize": prize,
            "winners": winners,
            "ends_at": ends.isoformat(), "done": False, "winner_ids": []})

    async def _draw(self, guild, doc) -> list[int]:
        channel = guild.get_channel(doc["channel_id"])
        if not channel:
            return []
        try:
            msg = await channel.fetch_message(int(doc["_id"]))
        except discord.NotFound:
            return []
        entrants = []
        for reaction in msg.reactions:
            if getattr(reaction.emoji, "name", "") == "yan5_trophy":
                async for user in reaction.users():
                    if not user.bot:
                        entrants.append({"user_id": user.id})
        return util.pick_winners(entrants, doc["winners"])

    @tasks.loop(minutes=1)
    async def giveaway_loop(self):
        guild = self.bot.get_guild(config.GUILD_ID)
        if not guild:
            return
        now = datetime.now(timezone.utc)
        for doc in self.store.list_all("giveaways"):
            if doc.get("done") or datetime.fromisoformat(doc["ends_at"]) > now:
                continue
            winner_ids = await self._draw(guild, doc)
            doc.update(done=True, winner_ids=winner_ids)
            self.store.put("giveaways", doc["_id"], doc)
            channel = guild.get_channel(doc["channel_id"])
            if channel:
                mentions = " ".join(f"<@{i}>" for i in winner_ids) \
                    or "không ai tham gia"
                await channel.send(
                    f"Giveaway **{doc['prize']}** kết thúc! "
                    f"Chúc mừng {mentions}")

    @commands.hybrid_command(name="reroll", description="Quay lại người trúng giveaway")
    @staff_only()
    async def reroll(self, ctx, message_id: int):
        doc = self.store.get("giveaways", str(message_id))
        if not doc:
            return await ctx.send("Không tìm thấy giveaway với ID tin đó.")
        winner_ids = await self._draw(ctx.guild, doc)
        doc["winner_ids"] = winner_ids
        self.store.put("giveaways", doc["_id"], doc)
        mentions = " ".join(f"<@{i}>" for i in winner_ids) \
            or "không ai tham gia"
        await ctx.send(f"Reroll **{doc['prize']}**: {mentions}")

    # -- announce / lịch --------------------------------------------------
    @commands.hybrid_command(name="announce", description="Đăng thông báo vào kênh", aliases=["thongbao"])
    @staff_only()
    async def announce(self, ctx, channel: discord.TextChannel, *, text: str):
        await channel.send(embed=embed("Thông báo", text))
        await ctx.send(f"Đã đăng ở {channel.mention}.",
                       ephemeral=bool(ctx.interaction),
                       delete_after=None if ctx.interaction else 5)

    @commands.hybrid_command(name="schedule", description="Hẹn giờ đăng thông báo", aliases=["lich"])
    @staff_only()
    async def schedule(self, ctx, when: str, time_: str,
                       channel: discord.TextChannel, *, text: str):
        parsed = util.parse_schedule(f"{when} {time_}")
        if not parsed:
            return await ctx.send(
                "Dùng: `/schedule 2026-12-25 20:00 #kênh Nội dung`")
        sid = uuid.uuid4().hex[:8]
        self.store.put("schedules", sid, {
            "when": parsed.isoformat(), "channel_id": channel.id,
            "text": text, "done": False})
        await ctx.send(f"Đã hẹn `{sid}` lúc {parsed:%d/%m/%Y %H:%M} "
                       f"ở {channel.mention}.")

    @commands.hybrid_command(name="schedules", description="Xem lịch thông báo")
    @staff_only()
    async def schedules(self, ctx):
        rows = [f"`{d['_id']}` {d['when'][:16].replace('T', ' ')} — "
                f"{d['text'][:60]}"
                for d in self.store.list_all("schedules") if not d.get("done")]
        await ctx.send(embed=embed("Lịch thông báo",
                                   "\n".join(rows) or "Chưa có lịch nào."))

    @commands.hybrid_command(name="unschedule", description="Hủy lịch thông báo")
    @staff_only()
    async def unschedule(self, ctx, schedule_id: str):
        self.store.delete("schedules", schedule_id)
        await ctx.send(f"Đã hủy lịch `{schedule_id}`.")

    @tasks.loop(minutes=1)
    async def schedule_loop(self):
        guild = self.bot.get_guild(config.GUILD_ID)
        if not guild:
            return
        now = datetime.now(util.TZ)
        for doc in self.store.list_all("schedules"):
            if doc.get("done") or datetime.fromisoformat(doc["when"]) > now:
                continue
            channel = guild.get_channel(doc["channel_id"])
            if channel:
                await channel.send(embed=embed("Thông báo", doc["text"]))
            doc["done"] = True
            self.store.put("schedules", doc["_id"], doc)

    @daily_loop.before_loop
    @schedule_loop.before_loop
    @giveaway_loop.before_loop
    async def _before_loops(self):
        try:
            await self.bot.wait_until_ready()
        except RuntimeError:
            pass  # test wiring chưa đăng nhập
