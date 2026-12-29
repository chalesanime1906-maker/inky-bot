"""Trigger/tag, snipe, mute/clear/lock, log sự kiện, lịch sử chat
cho quản trị: thông báo tự động tin xóa/sửa vào kênh riêng
#lịch-sử-chat (chỉ Động Yan) + `/lichsu`/`iylichsu` tra cứu
tin hiện/đã xóa/đã sửa, board riêng tư ephemeral/DM, xuất .txt."""
import asyncio
import io
import random
import re
import time
import uuid
from collections import deque
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands

from . import util
from . import config
from .common import (BoardView, HONEY, LAVENDER, ROSE, _btn_emoji,
                     ack_interaction, board_kwargs, embed,
                     find_channel, is_staff, reply_ephemeral,
                     resolve_prefix_command, staff_only)
from .yandere_lines import pick_yandere_line

# Lịch sử chat quản trị: đọc 150 tin gần nhất của kênh, gộp sự
# kiện xóa/sửa đã ghi store (500 gần nhất/server). Board riêng tư
# nên nội dung không bao giờ đăng công khai trong kênh.
HISTORY_FETCH_LIMIT = 150
HISTORY_EVENTS_KEEP = 500
HISTORY_PAGE_SIZE = 8
HISTORY_CONTENT_CAP = 1000   # trần lưu store cho 1 tin
HISTORY_SESSIONS_KEEP = 300
HISTORY_MODES = ("all", "xoa", "sua")
HISTORY_LABELS = {"hien": "Hiện", "xoa": "Đã xóa", "sua": "Đã sửa"}
HISTORY_EMOJI = {"hien": "yan10_tick", "xoa": "yan10_cross",
                 "sua": "yan31_clock"}
ICT = timezone(timedelta(hours=7))  # Asia/Ho_Chi_Minh, không DST
NO_PING = discord.AllowedMentions.none()

# Kênh thông báo tự động cho quản trị (chỉ server nhà Động Yan):
# container Components V2 native (Section + thumbnail avatar theo
# URL + quote), KHÔNG vẽ ảnh/tải avatar nên gửi tức thì kể cả khi
# spam xóa. Không copy layout field của bot tham chiếu. Emoji là
# custom đã gắn; chưa gắn thì bỏ icon, không lọt unicode mặc định.
# Tên kênh đồng bộ khung/icon với các kênh mục Quản Trị
# (╭»│📓・nhật・ký / ╰»│🔑・phòng・quản・gia): kênh này nằm giữa.
HISTORY_CHANNEL_NAME = "├»│📜・lịch・sử・chat"
HISTORY_CHANNEL_TOPIC = (
    "Lịch sử chat quản trị — Inky tự báo tin đã xóa/đã sửa ở đây. "
    "Chỉ Ban kỷ luật/Admin xem được. Gõ /lichsu để tra cứu.")
HISTORY_NOTIFY_EMOJI = {
    "deleted": "yan10_cross", "edited": "yan36_pencil",
    "bulk": "yan36_speech", "attach": "yan36_paperclip",
    "before": "yan36_memo", "after": "yan31_sparkles",
    "clock": "yan31_clock", "heart": "yan5_heart",
    "sparkles": "yan31_sparkles",
}


def _short_text(text, limit):
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    # Cắt không đứt giữa markup emoji/mention (lòi mảnh thô).
    return re.sub(r"<[^>\s]*$", "", text[:limit - 1]).rstrip() + "…"


_MARKUP_RE = re.compile(
    r"<a?:\w+:\d+>|<@[!&]?\d+>|<#\d+>|<t:\d+(?::[tTdDfFR])?>")


def _escape_keep_markup(text):
    """Escape markdown nhưng giữ markup Discord (emoji custom/
    mention/kênh/thời gian): escape_markdown chèn dấu gạch chéo vào tên emoji
    làm vỡ markup, thẻ log lòi <:ten:id> thô (Tiểu Hy 2026-12-29)."""
    tokens = []

    def _keep(m):
        tokens.append(m.group(0))
        return f"\ue000{len(tokens) - 1}\ue001"

    body = _MARKUP_RE.sub(
        _keep, str(text or "").replace("\ue000", "").replace("\ue001", ""))
    body = discord.utils.escape_markdown(body)
    for i, token in enumerate(tokens):
        body = body.replace(f"\ue000{i}\ue001", token)
    return body


def _code_text(text):
    """Chữ trong `inline code`: chỉ bỏ backtick, escape ở đây
    hiện nguyên dấu gạch chéo (username xấu)."""
    return str(text or "").replace("`", "'").replace("\n", " ")


def merge_history(present, events, *, channel_id, member_id=0,
                  keyword="", exclude_id=0):
    """Gộp tin còn hiện (list dict) + sự kiện xóa/sửa đã ghi.

    Tin đã sửa còn hiện chỉ xuất hiện một lần dạng "Đã sửa"
    (trước -> sau), tin đã xóa thắng sự kiện sửa của chính nó.
    Lọc thành viên/từ khóa áp cho mọi nguồn. Mới nhất trước.
    """
    kw = (keyword or "").strip().casefold()
    by_id = {}
    for msg in present or []:
        if int(msg.get("message_id") or 0) == int(exclude_id or 0):
            continue
        by_id[int(msg["message_id"])] = {
            "status": "hien", "message_id": int(msg["message_id"]),
            "author_id": int(msg.get("author_id") or 0),
            "author_name": str(msg.get("author_name") or "?"),
            "content": str(msg.get("content") or ""),
            "before": "", "attachments": list(
                msg.get("attachments") or []),
            "ts": float(msg.get("ts") or 0),
            "jump_url": str(msg.get("jump_url") or "")}
    deleted, edited = {}, {}
    for ev in events or []:  # cũ -> mới: bản sau ghi đè bản trước
        if int(ev.get("channel_id") or 0) != int(channel_id):
            continue
        mid = int(ev.get("message_id") or 0)
        if not mid or mid == int(exclude_id or 0):
            continue
        if ev.get("kind") == "delete":
            deleted[mid] = ev
        elif ev.get("kind") == "edit":
            edited[mid] = ev
    for mid, ev in edited.items():
        if mid in deleted:
            continue  # đã xóa thì chỉ hiện bản đã xóa
        if mid in by_id:
            by_id[mid]["status"] = "sua"
            by_id[mid]["before"] = str(ev.get("content") or "")
        else:  # tin sửa đã trôi khỏi 150 tin gần nhất
            by_id[mid] = {
                "status": "sua", "message_id": mid,
                "author_id": int(ev.get("author_id") or 0),
                "author_name": str(ev.get("author_name") or "?"),
                "content": str(ev.get("after") or ""),
                "before": str(ev.get("content") or ""),
                "attachments": list(ev.get("attachments") or []),
                "ts": float(ev.get("created_ts") or ev.get("ts") or 0),
                "jump_url": str(ev.get("jump_url") or "")}
    for mid, ev in deleted.items():
        by_id[mid] = {
            "status": "xoa", "message_id": mid,
            "author_id": int(ev.get("author_id") or 0),
            "author_name": str(ev.get("author_name") or "?"),
            "content": str(ev.get("content") or ""), "before": "",
            "attachments": list(ev.get("attachments") or []),
            "ts": float(ev.get("created_ts") or ev.get("ts") or 0),
            "jump_url": ""}
    entries = list(by_id.values())
    if member_id:
        entries = [e for e in entries
                   if e["author_id"] == int(member_id)]
    if kw:
        entries = [e for e in entries if kw in (
            e["content"] + "\n" + e["before"]).casefold()]
    entries.sort(key=lambda e: (-e["ts"], -e["message_id"]))
    return entries


def history_export_text(entries, *, guild_name, channel_name,
                        member_label="", keyword="", mode="all"):
    """File .txt xuất lịch sử: giờ Việt Nam, tác giả, trạng thái."""
    lines = [f"Lịch sử chat — {guild_name} / #{channel_name}",
             f"Xuất lúc {datetime.now(ICT):%d/%m/%Y %H:%M:%S} "
             "(Asia/Ho_Chi_Minh)"]
    filters = []
    if member_label:
        filters.append(f"thành viên: {member_label}")
    if keyword:
        filters.append(f"từ khóa: {keyword}")
    if mode != "all":
        filters.append("chỉ: " + HISTORY_LABELS[
            "xoa" if mode == "xoa" else "sua"])
    lines.append("Bộ lọc: " + ("; ".join(filters) or "không"))
    lines.append(f"Tổng: {len(entries)} tin")
    lines.append("-" * 60)
    for e in entries:
        when = datetime.fromtimestamp(e["ts"], ICT) \
            if e["ts"] else None
        stamp = f"{when:%d/%m/%Y %H:%M:%S}" if when else "không rõ giờ"
        lines.append(
            f"[{stamp}] {e['author_name']} ({e['author_id']}) — "
            f"{HISTORY_LABELS[e['status']]}")
        if e["status"] == "sua":
            lines.append(f"  Trước: {e['before'] or '(trống)'}")
            lines.append(f"  Sau: {e['content'] or '(trống)'}")
        else:
            lines.append(f"  {e['content'] or '(không có chữ)'}")
        if e["attachments"]:
            lines.append("  Đính kèm: "
                         + ", ".join(e["attachments"]))
        if e["jump_url"]:
            lines.append(f"  Link: {e['jump_url']}")
    return "\n".join(lines) + "\n"


class HistoryButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_lichsu:(?P<action>all|xoa|sua|prev|next|"
                 r"refresh|export):(?P<sid>[0-9a-f]{8,32})"):
    """Nút board lịch sử chat: session trong store nên board cũ
    (ephemeral/DM) bấm tiếp được sau restart; callback kiểm tra
    lại staff + quyền xem kênh đích mỗi lần bấm."""

    def __init__(self, action, sid, label, style=None, emoji=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label,
            style=style or discord.ButtonStyle.secondary,
            emoji=_btn_emoji(emoji), disabled=disabled,
            custom_id=f"inky_lichsu:{action}:{sid}"))
        self.action, self.sid = action, sid

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], match["sid"], item.label,
                   item.style, disabled=item.disabled)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Moderation")
        if cog is None:
            return await reply_ephemeral(
                interaction, "Bot chưa sẵn sàng, bấm lại sau nhé.")
        await cog.on_history_button(interaction, self.action,
                                    self.sid)


HISTORY_DYNAMIC_ITEMS = (HistoryButton,)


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
        # Kênh #lịch-sử-chat: cache id + khóa chống tạo trùng khi
        # on_ready và sự kiện xóa/sửa cùng lúc đòi kênh.
        self._history_channel_id = 0
        self._history_secured_id = 0
        self._history_fallback_warned = False
        self._history_lock = asyncio.Lock()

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

    # -- kênh thông báo #lịch-sử-chat (chỉ Động Yan) -------------------
    @staticmethod
    def _is_home_guild(guild) -> bool:
        return guild is not None and guild.id == config.GUILD_ID

    @staticmethod
    def _history_name_match(channel) -> bool:
        # Bỏ mọi ký tự khung/dấu nối để khớp cả tên trơn lẫn tên
        # có khung/icon: lịch-sử-chat, ├»│📜・lịch・sử・chat...
        name = str(getattr(channel, "name", "") or "").lower()
        squashed = "".join(ch for ch in name if ch.isalnum())
        return "lịchsửchat" in squashed or "lichsuchat" in squashed

    def _is_history_channel(self, channel) -> bool:
        if channel is None:
            return False
        if self._history_name_match(channel):
            return True
        if self._history_channel_id and \
                channel.id == self._history_channel_id:
            return True
        doc = self.store.get(
            "chat_history", f"{config.GUILD_ID}:channel") or {}
        return bool(doc.get("channel_id")
                    and channel.id == int(doc["channel_id"]))

    def _history_overwrites(self, guild, existing=None) -> dict:
        """Quyền kênh riêng: @everyone không thấy, staff chỉ đọc,
        bot đăng thẻ. Gộp lên overwrites cũ khi sửa kênh có sẵn."""
        overwrites = dict(existing or {})
        overwrites[guild.default_role] = discord.PermissionOverwrite(
            view_channel=False)
        for role in getattr(guild, "roles", []) or []:
            if role.name in config.SUPPORT_ROLE_NAMES:
                overwrites[role] = discord.PermissionOverwrite(
                    view_channel=True, read_message_history=True,
                    send_messages=False)
        if getattr(guild, "me", None) is not None:
            overwrites[guild.me] = discord.PermissionOverwrite(
                view_channel=True, read_message_history=True,
                send_messages=True, embed_links=True,
                attach_files=True)
        return overwrites

    def _save_history_channel(self, channel):
        self._history_channel_id = int(channel.id)
        self.store.put("chat_history",
                       f"{config.GUILD_ID}:channel",
                       {"channel_id": int(channel.id)})

    def _forget_history_channel(self):
        self._history_channel_id = 0
        self._history_secured_id = 0
        self.store.put("chat_history",
                       f"{config.GUILD_ID}:channel", {})

    def _history_fallback(self, guild, reason):
        """Không tạo được kênh riêng: báo vào nhật ký cũ, in cảnh
        báo một lần, không bao giờ sập vì thiếu quyền."""
        if not self._history_fallback_warned:
            self._history_fallback_warned = True
            print(f"[inky] Lịch sử chat: {reason}; tạm báo vào "
                  "kênh nhật ký.")
        return find_channel(guild, "log")

    async def _secure_history_channel(self, guild, channel):
        """Kênh có sẵn mà @everyone còn thấy thì khóa lại thành
        riêng tư (một lần mỗi process, cần Manage Channels)."""
        if self._history_secured_id == channel.id:
            return
        me = getattr(guild, "me", None)
        perms = getattr(me, "guild_permissions", None)
        if not getattr(perms, "manage_channels", False):
            return
        try:
            await channel.edit(
                overwrites=self._history_overwrites(
                    guild, getattr(channel, "overwrites", None)),
                reason="Khóa kênh lịch sử chat cho quản trị")
            self._history_secured_id = int(channel.id)
        except Exception as exc:
            print(f"[inky] Khóa kênh lịch sử chat lỗi: "
                  f"{type(exc).__name__}: {exc}")

    async def ensure_history_channel(self, guild):
        """Kênh #lịch-sử-chat của Động Yan: dùng lại theo id đã
        lưu/tên, chưa có thì tạo riêng tư dưới cùng mục với kênh
        nhật ký. Server khác trả None, không tạo kênh lạ."""
        if not self._is_home_guild(guild):
            return None
        async with self._history_lock:
            doc = self.store.get(
                "chat_history", f"{guild.id}:channel") or {}
            known_id = self._history_channel_id or int(
                doc.get("channel_id") or 0)
            channel = guild.get_channel(known_id) if known_id \
                else None
            if channel is None:
                channel = next(
                    (ch for ch in guild.text_channels
                     if self._history_name_match(ch)), None)
            if channel is not None:
                self._save_history_channel(channel)
                await self._secure_history_channel(guild, channel)
                return channel
            if known_id:
                self._forget_history_channel()  # kênh đã bị xóa
            me = getattr(guild, "me", None)
            perms = getattr(me, "guild_permissions", None)
            if not getattr(perms, "manage_channels", False):
                return self._history_fallback(
                    guild, "bot thiếu quyền Manage Channels nên "
                    "không tạo được #lịch-sử-chat")
            # Ưu tiên mục Quản Trị; không có mới theo mục của
            # kênh nhật ký.
            category = next(
                (c for c in getattr(guild, "categories", []) or []
                 if "quản trị" in str(
                     getattr(c, "name", "")).lower()), None)
            if category is None:
                log_channel = find_channel(guild, "log")
                category = getattr(log_channel, "category", None)
            try:
                channel = await guild.create_text_channel(
                    HISTORY_CHANNEL_NAME,
                    overwrites=self._history_overwrites(guild),
                    topic=HISTORY_CHANNEL_TOPIC, category=category,
                    reason="Kênh lịch sử chat cho quản trị")
            except Exception as exc:
                return self._history_fallback(
                    guild, f"tạo #lịch-sử-chat lỗi "
                    f"{type(exc).__name__}: {exc}")
            self._save_history_channel(channel)
            self._history_secured_id = int(channel.id)
            print(f"[inky] Đã tạo kênh riêng "
                  f"#{HISTORY_CHANNEL_NAME} ({channel.id}) cho "
                  "lịch sử chat quản trị.")
            return channel

    @commands.Cog.listener()
    async def on_ready(self):
        """Online là đảm bảo kênh lịch sử chat sẵn sàng (chỉ
        Động Yan); lỗi ở đây không chặn bot."""
        guild = self.bot.get_guild(config.GUILD_ID) \
            if hasattr(self.bot, "get_guild") else None
        if guild is not None:
            try:
                await self.ensure_history_channel(guild)
            except Exception as exc:
                print(f"[inky] Đảm bảo kênh lịch sử chat lỗi: "
                      f"{type(exc).__name__}: {exc}")

    async def _post_history_notify(self, guild, payload):
        """Đăng payload thông báo vào #lịch-sử-chat, không ping
        ai. Kênh bị xóa giữa chừng thì quên id cũ, tạo/tìm lại
        rồi đăng lại đúng một lần."""
        for attempt in range(2):
            channel = await self.ensure_history_channel(guild)
            if channel is None:
                return False
            try:
                await channel.send(allowed_mentions=NO_PING,
                                   **payload)
                return True
            except discord.NotFound:
                self._forget_history_channel()
                if attempt:
                    return False
            except Exception as exc:
                print(f"[inky] Đăng lịch sử chat lỗi: "
                      f"{type(exc).__name__}: {exc}")
                return False
        return False

    # -- thông báo xóa/sửa: container native, không vẽ ảnh -------
    @staticmethod
    def _notify_quote(text, limit=500):
        """Nội dung an toàn cho quote: cắt trần, escape markdown,
        trung hòa @everyone/@here, giữ xuống dòng."""
        body = str(text or "").strip()
        if len(body) > limit:
            body = re.sub(r"<[^>\n]*$", "",
                          body[:limit - 1]).rstrip() + "…"
        body = _escape_keep_markup(body)
        return body.replace("@everyone", "@\u200beveryone").replace(
            "@here", "@\u200bhere")

    def _notify_quote_block(self, text, label="", limit=500):
        body = self._notify_quote(text, limit) \
            or "*(không có nội dung chữ)*"
        lines = body.split("\n")
        if label:
            lines[0] = f"**{label}** {lines[0]}"
        return "\n".join(f"> {line}" if line else ">"
                          for line in lines)

    @staticmethod
    def _notify_attachment_links(message):
        links = []
        for att in (message.attachments or [])[:3]:
            name = discord.utils.escape_markdown(
                str(att.filename)).replace("[", "(").replace(
                    "]", ")")
            url = str(getattr(att, "url", "") or "")
            links.append(f"[{name}]({url})" if url else f"`{name}`")
        extra = len(message.attachments or []) - 3
        if extra > 0:
            links.append(f"+{extra} tệp nữa")
        return " · ".join(links)

    @staticmethod
    def _notify_first_image(message):
        for att in message.attachments or []:
            ctype = str(getattr(att, "content_type", "") or "")
            name = str(getattr(att, "filename", "")).lower()
            if ctype.startswith("image/") or name.endswith(
                    (".png", ".jpg", ".jpeg", ".gif", ".webp")):
                return str(getattr(att, "url", "") or "")
        return ""

    def _notify_payload(self, message, kind, before_content=None):
        """Payload một sự kiện, dựng đồng bộ tức thì: container V2
        accent hồng/vàng, Section header + thumbnail avatar (chỉ
        URL, không tải), quote nội dung, meta nhỏ một dòng, nút
        nhảy tin khi sửa. Không file, không render."""
        guild, author = message.guild, message.author
        edited = kind == "edited"
        icon = self.em(HISTORY_NOTIFY_EMOJI[kind], guild)
        sparkles = self.em(HISTORY_NOTIFY_EMOJI["sparkles"], guild)
        status = "ĐÃ CHỈNH SỬA" if edited else "ĐÃ XÓA"
        display = _escape_keep_markup(_short_text(
            getattr(author, "display_name", "") or str(author), 60))
        username = _code_text(_short_text(
            getattr(author, "name", "") or str(author), 40))
        header = "\n".join(filter(None, [
            f"{icon} **{status}** {sparkles}".strip(),
            f"**{display}** `@{username}` · "
            f"{message.channel.mention}"]))
        avatar = getattr(author, "display_avatar", None) \
            or getattr(author, "avatar", None)
        avatar_url = str(getattr(avatar, "url", "") or "")
        if avatar_url:
            head = discord.ui.Section(
                discord.ui.TextDisplay(header),
                accessory=discord.ui.Thumbnail(
                    avatar_url, description=display))
        else:
            head = discord.ui.TextDisplay(header)
        children = [head, discord.ui.Separator()]
        if edited:
            before_icon = self.em(
                HISTORY_NOTIFY_EMOJI["before"], guild)
            after_icon = self.em(
                HISTORY_NOTIFY_EMOJI["after"], guild)
            children.append(discord.ui.TextDisplay(
                self._notify_quote_block(
                    before_content,
                    f"{before_icon} Trước:".strip(), 400)))
            children.append(discord.ui.TextDisplay(
                self._notify_quote_block(
                    message.content,
                    f"{after_icon} Sau:".strip(), 400)))
        else:
            children.append(discord.ui.TextDisplay(
                self._notify_quote_block(message.content)))
        links = self._notify_attachment_links(message)
        if links:
            clip = self.em(HISTORY_NOTIFY_EMOJI["attach"], guild)
            children.append(discord.ui.TextDisplay(
                f"{clip} {links}".strip()))
        image = self._notify_first_image(message)
        if image:
            children.append(discord.ui.MediaGallery(
                discord.MediaGalleryItem(image)))
        # Footer giờ tuyệt đối HH:mm gọn một dòng: mốc <t:R> hiện
        # thành hộp xám + ID dài làm footer vỡ dòng rất xấu.
        created = getattr(message, "created_at", None)
        sent = (created.astimezone(ICT).strftime("%H:%M")
                if created else "--:--")
        verb = "Sửa" if edited else "Xóa"
        now = datetime.now(ICT).strftime("%H:%M · %d/%m/%Y")
        clock = self.em(HISTORY_NOTIFY_EMOJI["clock"], guild)
        heart = self.em(HISTORY_NOTIFY_EMOJI["heart"], guild)
        footer = (f"-# {clock} Gửi {sent} · {verb} {now} · "
                  f"{heart} Động Yan")
        children.append(discord.ui.Separator())
        children.append(discord.ui.TextDisplay(
            " ".join(footer.split())))
        jump = str(getattr(message, "jump_url", "") or "")
        if edited and jump:
            link_icon = self.em("yan36_link", guild)
            children.append(discord.ui.ActionRow(discord.ui.Button(
                label="Nhảy đến tin nhắn",
                style=discord.ButtonStyle.link, url=jump,
                emoji=_btn_emoji(link_icon))))
        view = BoardView(timeout=None)
        view.add_item(discord.ui.Container(
            *children, accent_color=HONEY if edited else ROSE))
        return {"view": view}

    def _bulk_notify_payload(self, messages):
        """Xóa hàng loạt: một container gọn cùng ngôn ngữ thị
        giác, header đếm + tối đa 10 dòng quote, meta nhỏ."""
        first = messages[0]
        guild, channel = first.guild, first.channel
        icon = self.em(HISTORY_NOTIFY_EMOJI["bulk"], guild)
        sparkles = self.em(HISTORY_NOTIFY_EMOJI["sparkles"], guild)
        lines = [(f"{icon} **{len(messages)} TIN ĐÃ XÓA** "
                  f"{sparkles}").strip(),
                 f"Xóa hàng loạt ở {channel.mention}"]
        for msg in messages[:10]:
            extra = (f" (+{len(msg.attachments)} tệp)"
                     if msg.attachments else "")
            lines.append(
                f"> {msg.author.mention}: "
                f"{self._notify_quote(msg.content, 90)}"
                f"{extra}")
        if len(messages) > 10:
            lines.append(f"> +{len(messages) - 10} tin nữa")
        clock = self.em(HISTORY_NOTIFY_EMOJI["clock"], guild)
        heart = self.em(HISTORY_NOTIFY_EMOJI["heart"], guild)
        lines.append(" ".join((
            f"-# {clock} "
            f"{datetime.now(ICT).strftime('%H:%M · %d/%m/%Y')} · "
            f"{heart} Động Yan").split()))
        view = BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=ROSE)
        return {"view": view}

    # -- lịch sử chat cho quản trị ---------------------------------------
    def em(self, name, guild=None):
        """Emoji custom đã gắn mới hiện; fallback unicode thì bỏ,
        board không bao giờ lọt emoji mặc định."""
        neko = self.bot.get_cog("Neko") \
            if hasattr(self.bot, "get_cog") else None
        mark = neko.emoji.get(name, guild) if neko else ""
        return mark if mark.startswith("<") else ""

    def _history_events(self, guild_id) -> list:
        doc = self.store.get("chat_history", str(guild_id)) or {}
        return list(doc.get("events") or [])

    def _record_history_event(self, kind, message, after=None):
        """Ghi sự kiện xóa/sửa vào store cho /lichsu (giữ 500
        gần nhất/server, nội dung cắt 1000 ký tự)."""
        guild = getattr(message, "guild", None)
        if guild is None or message.author.bot:
            return
        created = getattr(message, "created_at", None)
        event = {
            "kind": kind, "guild_id": guild.id,
            "channel_id": message.channel.id,
            "message_id": message.id,
            "author_id": message.author.id,
            "author_name": str(message.author),
            "content": (message.content or "")[:HISTORY_CONTENT_CAP],
            "attachments": [a.filename for a in
                            (message.attachments or [])][:10],
            "ts": time.time(),
            "created_ts": created.timestamp() if created else 0,
            "jump_url": getattr(message, "jump_url", "") or ""}
        if after is not None:
            event["after"] = (after.content or "")[:HISTORY_CONTENT_CAP]
        events = self._history_events(guild.id)
        events.append(event)
        self.store.put("chat_history", str(guild.id),
                       {"events": events[-HISTORY_EVENTS_KEEP:]})

    def _history_access_error(self, guild, channel, member):
        """None nếu được xem; ngược lại câu từ chối (không lộ dữ
        liệu). Staff cũng không đọc được kênh mình không xem
        được qua bot; bot thiếu quyền đọc lịch sử cũng báo rõ."""
        if member is None or not is_staff(member):
            return ("Lịch sử chat chỉ dành cho Ban kỷ luật/Admin "
                    "thôi.")
        perms = channel.permissions_for(member)
        if not (perms.view_channel and perms.read_message_history):
            return ("Bạn không xem được kênh đó nên Inky không mở "
                    "lịch sử của kênh ấy.")
        me = getattr(guild, "me", None)
        bot_perms = channel.permissions_for(me) if me else None
        if bot_perms is None or not (
                bot_perms.view_channel
                and bot_perms.read_message_history):
            return ("Inky thiếu quyền Xem kênh / Đọc lịch sử tin ở "
                    "kênh đó, cấp quyền rồi thử lại nhé.")
        return None

    async def _fetch_history(self, guild, channel, session,
                             exclude_id=0):
        """Đọc tin còn hiện + gộp sự kiện đã ghi -> entries đã lọc
        thành viên/từ khóa (chưa lọc tab), mới nhất trước."""
        present = []
        async for msg in channel.history(limit=HISTORY_FETCH_LIMIT):
            if msg.author.bot:
                continue
            created = getattr(msg, "created_at", None)
            present.append({
                "message_id": msg.id, "author_id": msg.author.id,
                "author_name": str(msg.author),
                "content": msg.content or "",
                "attachments": [a.filename for a in
                                (msg.attachments or [])][:10],
                "ts": created.timestamp() if created else 0,
                "jump_url": getattr(msg, "jump_url", "") or ""})
        return merge_history(
            present, self._history_events(guild.id),
            channel_id=channel.id,
            member_id=int(session.get("member_id") or 0),
            keyword=session.get("keyword") or "",
            exclude_id=exclude_id)

    def _history_view(self, guild, channel, session, entries):
        """Board container lavender: tiêu đề khiên, kênh + bộ lọc,
        đếm hiện/xóa/sửa, 8 tin/trang, tab + phân trang trong khung."""
        mode = session.get("mode") or "all"
        counts = {s: sum(1 for e in entries if e["status"] == s)
                  for s in HISTORY_LABELS}
        shown = entries if mode == "all" else [
            e for e in entries if e["status"] == mode]
        pages = max(1, (len(shown) + HISTORY_PAGE_SIZE - 1)
                    // HISTORY_PAGE_SIZE)
        page = min(max(0, int(session.get("page") or 0)), pages - 1)
        session["page"] = page
        chunk = shown[page * HISTORY_PAGE_SIZE:
                      (page + 1) * HISTORY_PAGE_SIZE]
        esc = discord.utils.escape_markdown
        shield = self.em("yan5_shield", guild)
        lines = [
            f"# {shield + ' ' if shield else ''}Lịch sử chat — quản trị",
            f"**#{esc(str(channel.name))}** · {esc(str(guild.name))}",
        ]
        filters = []
        if session.get("member_id"):
            filters.append(f"thành viên <@{session['member_id']}>")
        if session.get("keyword"):
            filters.append(
                f"từ khóa “{esc(_short_text(session['keyword'], 40))}”")
        lines.append("Lọc: " + (" · ".join(filters)
                                or "tất cả thành viên, không từ khóa"))
        lines.append(
            f"Hiện **{counts['hien']}** · Đã xóa **{counts['xoa']}**"
            f" · Đã sửa **{counts['sua']}** · Trang {page + 1}/{pages}")
        if not chunk:
            lines.append("")
            lines.append("Chưa có tin nào khớp bộ lọc này trong "
                         f"{HISTORY_FETCH_LIMIT} tin gần nhất.")
        for e in chunk:
            mark = self.em(HISTORY_EMOJI[e["status"]], guild)
            head = (f"{mark + ' ' if mark else ''}"
                    f"**{HISTORY_LABELS[e['status']]}** · "
                    f"<@{e['author_id']}>")
            if e["ts"]:
                head += f" · <t:{int(e['ts'])}:R>"
            if e["jump_url"] and e["status"] != "xoa":
                head += f" · [Mở tin]({e['jump_url']})"
            lines.append("")
            lines.append(head)
            if e["status"] == "sua":
                lines.append("Trước: " + _escape_keep_markup(_short_text(
                    e["before"], 140)) if e["before"]
                    else "Trước: *(trống)*")
                lines.append("Sau: " + _escape_keep_markup(_short_text(
                    e["content"], 140)) if e["content"]
                    else "Sau: *(trống)*")
            else:
                lines.append(_escape_keep_markup(
                    _short_text(e["content"], 200))
                             if e["content"]
                             else "*(không có chữ)*")
            if e["attachments"]:
                lines.append("Đính kèm: " + esc(_short_text(
                    ", ".join(e["attachments"]), 120)))
        lines.append("")
        lines.append("-# Chỉ quản trị xem được · tin xóa/sửa được "
                     "ghi từ khi tính năng này bật")
        sid = session["_id"]
        primary = discord.ButtonStyle.primary
        tabs = [HistoryButton(
            action, sid, label,
            style=primary if mode == action else None,
            emoji=self.em(HISTORY_EMOJI[status], guild)
            if status else None)
            for action, label, status in (
                ("all", "Tất cả", None), ("xoa", "Đã xóa", "xoa"),
                ("sua", "Đã sửa", "sua"))]
        rows = [tabs, [
            HistoryButton("prev", sid, "Trước", disabled=page <= 0),
            HistoryButton("next", sid, "Sau",
                          disabled=page >= pages - 1),
            HistoryButton("refresh", sid, "Làm mới",
                          emoji=self.em("yan31_refresh", guild)),
            HistoryButton("export", sid, "Xuất .txt",
                          emoji=self.em("yan12_bag", guild)),
        ]]
        return BoardView().set_board(
            text="\n".join(lines), accent=LAVENDER, rows=rows)

    def _new_history_session(self, guild, channel, author_id,
                             member_id, keyword):
        sid = uuid.uuid4().hex[:12]
        session = {
            "_id": sid, "guild_id": guild.id,
            "channel_id": channel.id, "owner_id": int(author_id),
            "member_id": int(member_id or 0),
            "keyword": (keyword or "").strip()[:100],
            "mode": "all", "page": 0, "created": time.time()}
        self.store.put("lichsu_sessions", sid, session)
        sessions = self.store.list_all("lichsu_sessions")
        if len(sessions) > HISTORY_SESSIONS_KEEP:
            sessions.sort(key=lambda s: float(s.get("created") or 0))
            for old in sessions[:-HISTORY_SESSIONS_KEEP]:
                self.store.delete("lichsu_sessions", old["_id"])
        return session

    @commands.hybrid_command(
        name="lichsu", aliases=["lichsuchat"],
        description="Lịch sử chat cho quản trị: tin hiện/đã xóa/đã sửa")
    @discord.app_commands.describe(
        kenh="Kênh cần xem (mặc định kênh hiện tại)",
        thanh_vien="Chỉ xem tin của thành viên này",
        tu_khoa="Chỉ xem tin chứa từ khóa này")
    @staff_only()
    async def lichsu(self, ctx, kenh: discord.TextChannel | None = None,
                     thanh_vien: discord.Member | None = None,
                     *, tu_khoa: str = ""):
        channel = kenh or ctx.channel
        if ctx.guild is None or getattr(channel, "guild", None) is None \
                or channel.guild.id != ctx.guild.id:
            return await self._history_reply(
                ctx, "Lệnh này dùng trong server, với kênh của "
                     "server đó thôi.")
        error = self._history_access_error(ctx.guild, channel,
                                           ctx.author)
        if error:
            return await self._history_reply(ctx, error)
        if ctx.interaction is not None:
            # Ack ephemeral trước khi đọc lịch sử (có thể chậm).
            await ack_interaction(ctx.interaction, ephemeral=True)
        session = self._new_history_session(
            ctx.guild, channel, ctx.author.id,
            thanh_vien.id if thanh_vien else 0, tu_khoa)
        try:
            entries = await self._fetch_history(
                ctx.guild, channel, session,
                exclude_id=ctx.message.id if ctx.message else 0)
        except discord.Forbidden:
            return await self._history_reply(
                ctx, "Inky không đọc được lịch sử kênh đó "
                     "(thiếu quyền).")
        view = self._history_view(ctx.guild, channel, session,
                                  entries)
        self.store.put("lichsu_sessions", session["_id"], session)
        if ctx.interaction is not None:
            await ctx.interaction.followup.send(
                view=view, ephemeral=True, allowed_mentions=NO_PING)
            return
        # Prefix: không đăng lịch sử công khai — gửi DM cho quản
        # trị, trong kênh chỉ báo ngắn rồi tự xóa.
        try:
            await ctx.author.send(view=view, allowed_mentions=NO_PING)
        except discord.Forbidden:
            return await ctx.send(
                "DM của bạn đang đóng nên Inky không gửi lịch sử "
                "riêng được. Mở DM hoặc dùng `/lichsu` nhé.",
                delete_after=10)
        await ctx.send("Đã gửi lịch sử chat vào DM của bạn.",
                       delete_after=8)

    async def _history_reply(self, ctx, text):
        """Trả lời lỗi riêng tư: slash ephemeral, prefix tự xóa."""
        if ctx.interaction is not None:
            if ctx.interaction.response.is_done():
                await ctx.interaction.followup.send(
                    text, ephemeral=True)
            else:
                await ctx.interaction.response.send_message(
                    text, ephemeral=True)
        else:
            await ctx.send(text, delete_after=10)

    async def on_history_button(self, interaction, action, sid):
        session = self.store.get("lichsu_sessions", sid)
        if not session:
            return await reply_ephemeral(
                interaction, "Phiên lịch sử này đã hết, gõ lại "
                             "`/lichsu` nhé.")
        if int(session.get("owner_id") or 0) != interaction.user.id:
            return await reply_ephemeral(
                interaction, "Board lịch sử này của quản trị khác, "
                             "bạn gõ `/lichsu` để mở bản của mình.")
        if action in HISTORY_MODES:
            session["mode"], session["page"] = action, 0
        elif action == "prev":
            session["page"] = max(
                0, int(session.get("page") or 0) - 1)
        elif action == "next":
            session["page"] = int(session.get("page") or 0) + 1
        # Ack trước khi fetch lịch sử: export là tin ephemeral mới,
        # còn lại sửa board tại chỗ (ephemeral/DM giữ nguyên tính
        # riêng tư của tin gốc).
        if not await ack_interaction(
                interaction, ephemeral=(action == "export"
                                        and interaction.guild
                                        is not None)):
            return
        guild = self.bot.get_guild(int(session["guild_id"]))
        channel = guild.get_channel(int(session["channel_id"])) \
            if guild else None
        if guild is None or channel is None:
            return await interaction.followup.send(
                "Kênh/server của phiên này không còn nữa.",
                ephemeral=True)
        member = guild.get_member(interaction.user.id)
        if member is None:
            try:
                member = await guild.fetch_member(interaction.user.id)
            except discord.HTTPException:
                member = None
        error = self._history_access_error(guild, channel, member)
        if error:
            return await interaction.followup.send(
                error, ephemeral=True)
        try:
            entries = await self._fetch_history(guild, channel,
                                                session)
        except discord.Forbidden:
            return await interaction.followup.send(
                "Inky không đọc được lịch sử kênh đó (thiếu quyền).",
                ephemeral=True)
        self.store.put("lichsu_sessions", sid, session)
        if action == "export":
            mode = session.get("mode") or "all"
            shown = entries if mode == "all" else [
                e for e in entries if e["status"] == mode]
            member_label = ""
            if session.get("member_id"):
                target = guild.get_member(int(session["member_id"]))
                member_label = (f"{target} ({session['member_id']})"
                                if target else
                                str(session["member_id"]))
            text = history_export_text(
                shown, guild_name=guild.name,
                channel_name=channel.name,
                member_label=member_label,
                keyword=session.get("keyword") or "", mode=mode)
            await interaction.followup.send(
                file=discord.File(
                    io.BytesIO(text.encode("utf-8")),
                    filename=f"lich-su-chat-{channel.id}.txt"),
                ephemeral=True, allowed_mentions=NO_PING)
            return
        view = self._history_view(guild, channel, session, entries)
        self.store.put("lichsu_sessions", sid, session)
        await interaction.edit_original_response(
            **board_kwargs(view), allowed_mentions=NO_PING)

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
        self._record_history_event("delete", message)
        self._snipes[message.channel.id] = {
            "author": str(message.author), "content": message.content}
        # Container hồng vào #lịch-sử-chat thay log nhật ký cũ (không
        # trùng hai nơi); chỉ server nhà, bỏ qua chính kênh đó.
        if self._is_home_guild(message.guild) and not \
                self._is_history_channel(message.channel):
            await self._post_history_notify(
                message.guild,
                self._notify_payload(message, "deleted"))

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages):
        """Xóa hàng loạt: gateway gửi sự kiện bulk riêng, không
        kèm on_message_delete từng tin nên ghi store ở đây và
        đăng đúng một board tổng kết, không spam từng tin."""
        human = [m for m in messages or []
                 if not m.author.bot and m.guild]
        if not human:
            return
        for message in human:
            self._record_history_event("delete", message)
        last = human[-1]
        self._snipes[last.channel.id] = {
            "author": str(last.author), "content": last.content}
        if self._is_home_guild(last.guild) and not \
                self._is_history_channel(last.channel):
            await self._post_history_notify(
                last.guild, self._bulk_notify_payload(human))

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
        # Chỉ sửa nội dung chữ mới tính; sửa embed/đính kèm mà
        # content không đổi thì bỏ qua.
        if before.author.bot or not before.guild \
                or before.content == after.content:
            return
        self._record_history_event("edit", before, after=after)
        if self._is_home_guild(before.guild) and not \
                self._is_history_channel(before.channel):
            await self._post_history_notify(
                before.guild,
                self._notify_payload(
                    after, "edited", before_content=before.content))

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
        if self._is_home_guild(channel.guild) and \
                self._is_history_channel(channel):
            # Kênh lịch sử bị xóa: quên id để sự kiện sau tạo lại.
            self._forget_history_channel()
        await self._log(channel.guild, "Xóa kênh", f"#{channel.name}")
