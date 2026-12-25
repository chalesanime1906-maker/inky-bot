"""Quản lý bot cho chủ bot — đúng MỘT lệnh `iyquanly`/`/quanly`.

Kou chê nhiều lệnh phiền phức: không iyservers/iyout/iyserverinfo,
mọi thứ trong một board: tổng server/thành viên, select chọn
server, chi tiết + nút Rời server (xác nhận 2 bước, Động Yan
thêm bước force ngay trong board), Blacklist bật/tắt, Làm mới,
Link mời, phân trang 10 server/trang.

Chỉ chủ bot (BOT_OWNER_ID) dùng được: người khác bị từ chối
ephemeral gọn, không lộ danh sách/ID server. Nút/select là
DynamicItem (custom_id chứa trang + server chọn) nên board cũ
sống qua restart; callback kiểm tra owner lại từ đầu.

Sự kiện vào/rời server lưu store từ nay (`admin_meta/events`,
giữ 50 gần nhất) hiện 3 dòng cuối board; blacklist
(`admin_meta/blacklist`) — bot bị mời lại server trong blacklist
thì tự rời ngay + DM chủ bot. Không có lệnh nguy hiểm kiểu xóa
kênh/ban hàng loạt.
"""
import time
from datetime import timezone

import discord
from discord.ext import commands

from . import config
from . import neko_logic as nk
from .common import (PROCESS_STARTED_AT, BoardView, _btn_emoji,
                     ack_interaction, board_kwargs, reply_ephemeral,
                     text_board)

OWNER_ID = nk.BOT_OWNER_ID
HOME_GUILD_ID = config.GUILD_ID  # Động Yan — chặn rời mặc định
PAGE_SIZE = 10
EVENTS_KEEP = 50
ACCENT = discord.Color.from_rgb(167, 139, 250)  # lavender quản lý
DANGER = discord.ButtonStyle.danger
GREY = discord.ButtonStyle.secondary
GREEN = discord.ButtonStyle.success
BLURPLE = discord.ButtonStyle.primary

# Quyền bot cần để chạy đủ tính năng; thiếu thì cảnh báo trong
# board, có Administrator thì cảnh báo quyền thừa.
NEEDED_PERMS = (
    ("view_channel", "Xem kênh"),
    ("send_messages", "Gửi tin"),
    ("embed_links", "Nhúng link"),
    ("attach_files", "Đính kèm file"),
    ("read_message_history", "Đọc lịch sử tin"),
    ("add_reactions", "Thả reaction"),
    ("manage_messages", "Quản lý tin nhắn"),
    ("connect", "Vào voice"),
    ("speak", "Nói voice"),
)
KEY_PERMS = NEEDED_PERMS + (
    ("manage_channels", "Quản lý kênh"),
    ("manage_roles", "Quản lý role"),
    ("kick_members", "Kick"),
    ("ban_members", "Ban"),
    ("administrator", "Administrator"),
)

REFUSED = "Chỉ owner mới dùng được iyquanly"


def is_owner(user_id) -> bool:
    return int(user_id or 0) == OWNER_ID


def fmt_uptime(seconds: float) -> str:
    seconds = max(0, int(seconds))
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d} ngày {h} giờ"
    if h:
        return f"{h} giờ {m} phút"
    if m:
        return f"{m} phút {s} giây"
    return f"{s} giây"


def _fmt_date(dt) -> str:
    if dt is None:
        return "không rõ"
    try:
        return dt.astimezone(timezone.utc).strftime("%d/%m/%Y")
    except Exception:
        return "không rõ"


def _short(name, limit=60) -> str:
    name = str(name or "?")
    return name if len(name) <= limit else name[:limit - 1] + "…"


def _members(guild) -> int:
    count = getattr(guild, "member_count", None)
    if count is None:
        count = len(getattr(guild, "members", None) or [])
    return int(count or 0)


def _owner_text(guild) -> str:
    owner = getattr(guild, "owner", None)
    if owner is not None:
        return f"{owner.mention} ({owner})"
    return f"<@{guild.owner_id}>"


def perm_warnings(guild) -> list[str]:
    """Cảnh báo quyền bot trong server: thừa Administrator /
    thiếu quyền cần. Rỗng = đủ và không thừa."""
    me = getattr(guild, "me", None)
    perms = getattr(me, "guild_permissions", None)
    if perms is None:
        return ["không đọc được quyền bot"]
    if getattr(perms, "administrator", False):
        return ["bot có Administrator (quyền thừa)"]
    missing = [label for attr, label in NEEDED_PERMS
               if not getattr(perms, attr, False)]
    return [f"thiếu: {', '.join(missing)}"] if missing else []


def sorted_guilds(bot) -> list:
    return sorted(bot.guilds,
                  key=lambda g: (-_members(g), (g.name or "").lower()))


class AdminButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_admin:(?P<action>prev|next|refresh|leave|"
                 r"blacklist|deselect):(?P<page>[0-9]+):"
                 r"(?P<sel>[0-9]+)"):
    def __init__(self, action, page, sel, label, style=GREY,
                 emoji=None, disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            disabled=disabled,
            custom_id=f"inky_admin:{action}:{int(page)}:{int(sel)}"))
        self.action, self.page, self.sel = action, int(page), int(sel)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], match["page"], match["sel"],
                   item.label, item.style, disabled=item.disabled)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Admin")
        if cog is None:
            return await reply_ephemeral(
                interaction, "Bot chưa sẵn sàng, bấm lại sau nhé.")
        await cog.on_button(interaction, self.action, self.page,
                            self.sel)


class AdminSelect(
        discord.ui.DynamicItem[discord.ui.Select],
        template=r"inky_admin_sel:(?P<page>[0-9]+)"):
    def __init__(self, page, options):
        super().__init__(discord.ui.Select(
            custom_id=f"inky_admin_sel:{int(page)}",
            placeholder="Chọn server xem chi tiết",
            options=options))
        self.page = int(page)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["page"], item.options)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Admin")
        if cog is None:
            return await reply_ephemeral(
                interaction, "Bot chưa sẵn sàng, bấm lại sau nhé.")
        values = (interaction.data or {}).get("values") or []
        await cog.on_select(interaction, self.page,
                            int(values[0]) if values else 0)


class AdminConfirmButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_admin_cf:(?P<step>ask|final|do|cancel):"
                 r"(?P<gid>[0-9]+):(?P<force>[01]):"
                 r"(?P<chan>[0-9]+):(?P<msg>[0-9]+):"
                 r"(?P<page>[0-9]+)"):
    """Nút xác nhận rời server (ephemeral): ask = cảnh báo force
    Động Yan, final = hiện xác nhận cuối cho Động Yan, do = rời
    thật, cancel = hủy. chan/msg = board gốc để cập nhật danh
    sách sau khi rời (0 = không có)."""

    def __init__(self, step, gid, force, chan, msg, page, label,
                 style=GREY, emoji=None, disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            disabled=disabled,
            custom_id=(f"inky_admin_cf:{step}:{int(gid)}:"
                       f"{1 if force else 0}:{int(chan)}:"
                       f"{int(msg)}:{int(page)}")))
        self.step, self.gid = step, int(gid)
        self.force = bool(force)
        self.chan, self.msg, self.page = int(chan), int(msg), int(page)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["step"], match["gid"], match["force"] == "1",
                   match["chan"], match["msg"], match["page"],
                   item.label, item.style, disabled=item.disabled)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Admin")
        if cog is None:
            return await reply_ephemeral(
                interaction, "Bot chưa sẵn sàng, bấm lại sau nhé.")
        await cog.on_confirm(interaction, self)


ADMIN_DYNAMIC_ITEMS = (AdminButton, AdminSelect, AdminConfirmButton)


class Admin(commands.Cog):
    """Board quản lý server của bot — chỉ chủ bot."""

    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._leaving: set[int] = set()  # chống bấm rời đôi

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        mark = self.emoji.get(name, guild) if self.emoji else ""
        return mark if mark.startswith("<") else ""

    # -- store: sự kiện + blacklist --------------------------------
    def _events(self) -> list:
        doc = self.store.get("admin_meta", "events") or {}
        return list(doc.get("events") or [])

    def _record_event(self, kind, guild, note=""):
        events = self._events()
        now = time.time()
        # Rời thủ công ghi trước rồi on_guild_remove bắn theo:
        # trùng server + loại trong 60s thì không ghi đôi.
        if events and events[-1].get("guild_id") == guild.id \
                and events[-1].get("kind") == kind \
                and now - float(events[-1].get("at", 0)) < 60:
            return
        events.append({"kind": kind, "guild_id": guild.id,
                       "name": guild.name, "members": _members(guild),
                       "at": now, "note": note})
        self.store.put("admin_meta", "events",
                       {"events": events[-EVENTS_KEEP:]})

    def _blacklist(self) -> set[int]:
        doc = self.store.get("admin_meta", "blacklist") or {}
        return {int(i) for i in doc.get("ids") or []}

    def _save_blacklist(self, ids: set[int]):
        self.store.put("admin_meta", "blacklist",
                       {"ids": sorted(ids)})

    async def _dm_owner(self, text):
        try:
            user = self.bot.get_user(OWNER_ID) \
                or await self.bot.fetch_user(OWNER_ID)
            await user.send(text)
        except Exception:
            pass  # DM đóng: board vẫn hiện sự kiện, không sập

    # -- sự kiện vào/rời -------------------------------------------
    @commands.Cog.listener()
    async def on_guild_join(self, guild):
        if guild.id in self._blacklist():
            self._record_event("blacklist", guild,
                               "blacklist: tự rời khi bị mời lại")
            try:
                await guild.leave()
            except Exception:
                pass
            await self._dm_owner(
                f"Server blacklist **{guild.name}** (`{guild.id}`) "
                "vừa mời lại Inky — bot đã tự rời ngay.")
            return
        self._record_event("join", guild)
        await self._dm_owner(
            f"Inky vừa vào server **{guild.name}** (`{guild.id}`, "
            f"{_members(guild):,} thành viên). Gõ `iyquanly` xem "
            "board quản lý.")

    @commands.Cog.listener()
    async def on_guild_remove(self, guild):
        self._record_event("leave", guild)

    # -- board ------------------------------------------------------
    def _detail_lines(self, guild, blacklist) -> list[str]:
        me = getattr(guild, "me", None)
        perms = getattr(me, "guild_permissions", None)
        key = [label for attr, label in KEY_PERMS
               if perms is not None and getattr(perms, attr, False)]
        top = getattr(me, "top_role", None)
        lines = [
            "",
            f"**Chi tiết: {_short(guild.name)}**"
            + (" • Động Yan (server nhà)" if guild.id == HOME_GUILD_ID
               else "")
            + (" • ĐANG BLACKLIST" if guild.id in blacklist else ""),
            f"ID `{guild.id}` • {_members(guild):,} thành viên • "
            f"chủ {_owner_text(guild)}",
            f"Kênh: {len(getattr(guild, 'text_channels', []) or [])} "
            f"text • {len(getattr(guild, 'voice_channels', []) or [])} "
            f"voice • {len(getattr(guild, 'roles', []) or [])} role",
            f"Role bot cao nhất: {top.mention if top else 'không rõ'}"
            f" • bot vào {_fmt_date(getattr(me, 'joined_at', None))}",
            f"Quyền chính: {', '.join(key) if key else 'không có'}",
            f"Boost: cấp {getattr(guild, 'premium_tier', 0)} "
            f"({getattr(guild, 'premium_subscription_count', 0) or 0} "
            f"boost) • tạo {_fmt_date(guild.created_at)}",
        ]
        warnings = perm_warnings(guild)
        if warnings:
            lines.append("Cảnh báo quyền: " + "; ".join(warnings))
        return lines

    def build_view(self, page=0, sel=0) -> BoardView:
        guilds = sorted_guilds(self.bot)
        blacklist = self._blacklist()
        pages = max(1, (len(guilds) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(max(0, int(page)), pages - 1)
        chunk = guilds[page * PAGE_SIZE:(page + 1) * PAGE_SIZE]
        selected = next((g for g in guilds if g.id == sel), None)
        total_members = sum(_members(g) for g in guilds)
        latency = getattr(self.bot, "latency", 0) or 0
        ping = f"{round(latency * 1000)}ms" \
            if latency == latency and latency > 0 else "—"
        slash = len(self.bot.tree.get_commands())
        icon = self.em("yan31_briefcase")
        lines = [
            f"# {icon + ' ' if icon else ''}Quản lý Inky",
            f"**{len(guilds)} server** • **{total_members:,} thành "
            "viên** (cộng theo server, người ở nhiều server tính "
            f"nhiều lần) • uptime "
            f"{fmt_uptime(time.time() - PROCESS_STARTED_AT)} • "
            f"ping {ping} • {slash} slash",
            f"Trang {page + 1}/{pages}"
            + (f" • blacklist {len(blacklist)} server"
               if blacklist else ""),
        ]
        if not chunk:
            lines.append("Bot chưa ở server nào.")
        for i, guild in enumerate(chunk, page * PAGE_SIZE + 1):
            me = getattr(guild, "me", None)
            name = discord.utils.escape_markdown(_short(guild.name))
            gicon = getattr(guild, "icon", None)
            if gicon is not None:
                name = f"[{name}]({gicon.url})"
            mark = " • BLACKLIST" if guild.id in blacklist else ""
            home = " • server nhà" if guild.id == HOME_GUILD_ID else ""
            lines.append(
                f"`{i}.` **{name}** — {_members(guild):,} tv • chủ "
                f"{_owner_text(guild)} • bot vào "
                f"{_fmt_date(getattr(me, 'joined_at', None))}"
                f"{home}{mark}")
            warn = perm_warnings(guild)
            lines.append(f"ID `{guild.id}`"
                         + (f" • {'; '.join(warn)}" if warn else ""))
        events = self._events()[-3:]
        if events:
            label = {"join": "vào", "leave": "rời",
                     "blacklist": "blacklist tự rời"}
            lines.append("Gần đây: " + " • ".join(
                f"{label.get(e.get('kind'), e.get('kind'))} "
                f"**{discord.utils.escape_markdown(str(e.get('name', '?')))}**"
                f" <t:{int(float(e.get('at', 0)))}:R>"
                for e in reversed(events)))
        if selected is not None:
            lines += self._detail_lines(selected, blacklist)

        rows = []
        if chunk:
            rows.append([AdminSelect(page, [
                discord.SelectOption(
                    label=(guild.name or "?")[:100],
                    description=(f"{_members(guild):,} thành viên • "
                                 f"ID {guild.id}")[:100],
                    value=str(guild.id),
                    default=selected is not None
                    and guild.id == selected.id)
                for guild in chunk])])
        rows.append([
            AdminButton("prev", page, sel, "Trang trước",
                        disabled=page <= 0),
            AdminButton("refresh", page, sel, "Làm mới", BLURPLE,
                        emoji=self.em("yan12_loading")),
            discord.ui.Button(label="Link mời bot",
                              url=config.INVITE_URL),
            AdminButton("next", page, sel, "Trang sau",
                        disabled=page >= pages - 1),
        ])
        if selected is not None:
            rows.append([
                AdminButton("leave", page, sel, "Rời server này",
                            DANGER, emoji=self.em("yan10_cross")),
                AdminButton(
                    "blacklist", page, sel,
                    "Blacklist: Tắt" if selected.id in blacklist
                    else "Blacklist: Bật",
                    GREY, emoji=self.em("yan31_star")),
                AdminButton("deselect", page, sel, "Bỏ chọn"),
            ])
        view = BoardView()
        image = None
        if selected is not None:
            gicon = getattr(selected, "icon", None)
            image = gicon.url if gicon is not None else None
        view.set_board(text="\n".join(lines), accent=ACCENT,
                       rows=rows, image=image)
        return view

    async def _edit_board(self, interaction, page, sel):
        if not await ack_interaction(interaction):
            return
        await interaction.edit_original_response(
            **board_kwargs(self.build_view(page, sel), files=[]))

    async def on_select(self, interaction, page, sel):
        if not is_owner(interaction.user.id):
            return await reply_ephemeral(interaction, REFUSED)
        await self._edit_board(interaction, page, sel)

    async def on_button(self, interaction, action, page, sel):
        if not is_owner(interaction.user.id):
            return await reply_ephemeral(interaction, REFUSED)
        if action == "prev":
            return await self._edit_board(interaction, page - 1, sel)
        if action == "next":
            return await self._edit_board(interaction, page + 1, sel)
        if action == "refresh":
            return await self._edit_board(interaction, page, sel)
        if action == "deselect":
            return await self._edit_board(interaction, page, 0)
        guild = self.bot.get_guild(sel)
        if guild is None:
            if await ack_interaction(interaction, ephemeral=True):
                await interaction.followup.send(
                    "Bot không còn ở server đó nữa.", ephemeral=True)
            return
        if action == "blacklist":
            ids = self._blacklist()
            if sel in ids:
                ids.discard(sel)
            else:
                ids.add(sel)
            self._save_blacklist(ids)
            return await self._edit_board(interaction, page, sel)
        if action == "leave":
            await self._ask_leave(interaction, guild, page)

    # -- rời server: xác nhận 2 bước --------------------------------
    def _confirm_view(self, guild, step, force, chan, msg, page):
        home = guild.id == HOME_GUILD_ID
        if step == "ask":  # chỉ Động Yan: bước cảnh báo force
            text = (
                f"# Rời Động Yan?\nĐây là **server nhà** "
                f"**{guild.name}** (`{guild.id}`, "
                f"{_members(guild):,} thành viên). Rời xong bot mất "
                "kênh nối từ/ticket/welcome ở đây, muốn quay lại "
                "phải mời lại bằng link mời.\n"
                "Chắc chắn vẫn rời thì bấm tiếp tục để xác nhận "
                "lần cuối.")
            rows = [[
                AdminConfirmButton("final", guild.id, True, chan,
                                   msg, page, "Tôi hiểu, tiếp tục",
                                   DANGER),
                AdminConfirmButton("cancel", guild.id, force, chan,
                                   msg, page, "Hủy"),
            ]]
        else:
            text = (
                f"# Xác nhận rời server\nBot sẽ rời **{guild.name}** "
                f"(`{guild.id}`, {_members(guild):,} thành viên) "
                "ngay. Dữ liệu $/game của thành viên vẫn giữ trong "
                "store, mời lại là dùng tiếp.")
            rows = [[
                AdminConfirmButton(
                    "do", guild.id, force, chan, msg, page,
                    "Xác nhận rời hẳn" if home else "Xác nhận rời",
                    DANGER, emoji=self.em("yan10_cross")),
                AdminConfirmButton("cancel", guild.id, force, chan,
                                   msg, page, "Hủy"),
            ]]
        view = BoardView()
        view.set_board(text=text, accent=discord.Color.red(),
                       rows=rows)
        return view

    async def _ask_leave(self, interaction, guild, page):
        if not await ack_interaction(interaction, ephemeral=True):
            return
        chan = getattr(interaction.channel, "id", 0) or 0
        msg = getattr(getattr(interaction, "message", None),
                      "id", 0) or 0
        home = guild.id == HOME_GUILD_ID
        view = self._confirm_view(
            guild, "ask" if home else "do", home, chan, msg, page)
        await interaction.followup.send(view=view, ephemeral=True)

    async def on_confirm(self, interaction, btn: AdminConfirmButton):
        if not is_owner(interaction.user.id):
            return await reply_ephemeral(interaction, REFUSED)
        if btn.step == "cancel":
            if await ack_interaction(interaction):
                await interaction.edit_original_response(**board_kwargs(
                    text_board("Đã hủy — bot vẫn ở server đó.",
                               accent=ACCENT), files=[]))
            return
        guild = self.bot.get_guild(btn.gid)
        if guild is None:
            if await ack_interaction(interaction):
                await interaction.edit_original_response(**board_kwargs(
                    text_board("Bot không còn ở server đó nữa.",
                               accent=ACCENT), files=[]))
            return
        if btn.step == "final":
            # Đã qua cảnh báo server nhà: hiện xác nhận cuối,
            # chưa rời ở bước này.
            if await ack_interaction(interaction):
                await interaction.edit_original_response(
                    **board_kwargs(self._confirm_view(
                        guild, "do", True, btn.chan, btn.msg,
                        btn.page), files=[]))
            return
        if guild.id == HOME_GUILD_ID and not btn.force:
            return await reply_ephemeral(
                interaction,
                "Động Yan là server nhà — rời phải qua bước xác "
                "nhận force trong board `iyquanly`.")
        if btn.gid in self._leaving:
            return await reply_ephemeral(
                interaction, "Đang rời server đó rồi, chờ chút nhé.")
        self._leaving.add(btn.gid)
        try:
            if not await ack_interaction(interaction):
                return
            name, members = guild.name, _members(guild)
            self._record_event("leave", guild, "chủ bot cho rời")
            await guild.leave()
            await interaction.edit_original_response(**board_kwargs(
                text_board(
                    f"Đã rời **{name}** (`{btn.gid}`, "
                    f"{members:,} thành viên).", accent=ACCENT),
                files=[]))
            await self._dm_owner(
                f"Inky đã rời server **{name}** (`{btn.gid}`, "
                f"{members:,} thành viên) theo board quản lý.")
            # Cập nhật board gốc: danh sách bỏ server vừa rời.
            if btn.chan and btn.msg:
                try:
                    channel = self.bot.get_channel(btn.chan) \
                        or await self.bot.fetch_channel(btn.chan)
                    board_msg = await channel.fetch_message(btn.msg)
                    await board_msg.edit(**board_kwargs(
                        self.build_view(btn.page, 0), files=[]))
                except Exception:
                    pass
        except Exception as exc:
            print(f"[inky] Rời server {btn.gid} lỗi: "
                  f"{type(exc).__name__}: {exc}")
            try:
                await interaction.followup.send(
                    "Rời server lỗi rồi, thử lại sau nhé.",
                    ephemeral=True)
            except Exception:
                pass
        finally:
            self._leaving.discard(btn.gid)

    # -- lệnh duy nhất ----------------------------------------------
    @commands.hybrid_command(
        name="quanly",
        description="Quản lý bot: server bot đang ở (chỉ chủ bot)")
    async def quanly(self, ctx):
        if not is_owner(ctx.author.id):
            if ctx.interaction is not None:
                await ctx.send(REFUSED, ephemeral=True)
            elif getattr(ctx, "message", None) is not None:
                # Reply thẳng tin lệnh, tự xóa tin bot sau 5s;
                # tuyệt đối không xóa tin người dùng/im lặng
                # (real-test non-owner từng thấy lệnh biến mất
                # không kèm tin từ chối nào).
                await ctx.message.reply(
                    REFUSED, mention_author=False, delete_after=5)
            else:
                await ctx.send(REFUSED, delete_after=5)
            return
        await ctx.send(view=self.build_view(0, 0),
                       ephemeral=ctx.interaction is not None)
