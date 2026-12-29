"""/lichsu — lịch sử chat cho quản trị.

Staff mới xem được, staff cũng không đọc kênh mình không xem
được qua bot, board riêng tư (slash ephemeral / prefix DM),
tin sửa còn hiện chỉ hiện một lần, nút sống qua restart nhờ
session trong store và kiểm tra lại quyền mỗi lần bấm.
"""
import asyncio
import io
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import discord

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky import config
from inky.bot import HELP_CATEGORIES
from inky.cogs_moderation import (HISTORY_CHANNEL_NAME,
                                  HISTORY_EVENTS_KEEP, Moderation,
                                  history_export_text, merge_history)
from inky import cards
from inky.common import HONEY, ROSE
from inky.common import resolve_prefix_command
from inky.store import MemoryStore

EMOJI_UNICODE = re.compile(
    "[\U0001F000-\U0001FAFF☀-➿️]")


def perms(staff=False, manage_channels=True):
    return SimpleNamespace(
        administrator=staff, manage_messages=False,
        moderate_members=False, manage_channels=manage_channels)


class FakeMember:
    def __init__(self, uid, name, staff=False, can_view=True,
                 dm_closed=False, manage_channels=True):
        self.id, self.name = uid, name
        self.display_name = name
        self.display_avatar = SimpleNamespace(
            url=f"https://cdn.example/avatar/{uid}.png")
        self.bot = False
        self.can_view = can_view
        self.dm_closed = dm_closed
        self.guild_permissions = perms(
            staff, manage_channels=manage_channels)
        self.roles = []
        self.mention = f"<@{uid}>"
        self.dms = []

    def __str__(self):
        return self.name

    async def send(self, content=None, **kwargs):
        if self.dm_closed:
            raise discord.Forbidden(
                SimpleNamespace(status=403, reason="Forbidden"),
                "DM đóng")
        self.dms.append((content, kwargs))


class FakeMsg:
    def __init__(self, mid, author, content, channel, guild, ts,
                 attachments=()):
        self.id, self.author, self.content = mid, author, content
        self.channel, self.guild = channel, guild
        self.created_at = datetime.fromtimestamp(ts, timezone.utc)
        self.attachments = [SimpleNamespace(
            filename=n, url=f"https://cdn.example/{n}",
            content_type="image/png" if n.endswith(".png")
            else "application/octet-stream")
            for n in attachments]
        self.jump_url = (f"https://discord.com/channels/"
                         f"{guild.id}/{channel.id}/{mid}")


class FakeChannel:
    def __init__(self, cid, name, guild, category=None):
        self.id, self.name, self.guild = cid, name, guild
        self.category = category
        self.messages = []
        self.mention = f"<#{cid}>"
        self.sent = []
        self.edits = []
        self.overwrites = {}

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))
        return SimpleNamespace(id=9000 + len(self.sent))

    async def edit(self, **kwargs):
        self.edits.append(kwargs)
        if "overwrites" in kwargs:
            self.overwrites = kwargs["overwrites"]

    def permissions_for(self, member):
        view = bool(getattr(member, "can_view", True))
        return SimpleNamespace(view_channel=view,
                               read_message_history=view)

    async def history(self, limit=None):
        for msg in self.messages[:limit]:
            yield msg


class FakeRole:
    def __init__(self, rid, name):
        self.id, self.name = rid, name

    def __hash__(self):
        return hash(self.id)

    def __eq__(self, other):
        return isinstance(other, FakeRole) and self.id == other.id


class FakeGuild:
    def __init__(self, gid=111, name="Động Yan của Inky"):
        self.id, self.name = gid, name
        self.me = FakeMember(9999, "Inky")
        self.members = {}
        self.channels = {}
        self.text_channels = []  # không kênh nhật ký trong test
        self.default_role = FakeRole(gid, "@everyone")
        self.roles = [self.default_role] + [
            FakeRole(100 + i, name)
            for i, name in enumerate(config.SUPPORT_ROLE_NAMES)]
        self.icon = SimpleNamespace(
            url="https://cdn.example/guild.png")
        self.created_channels = []

    async def create_text_channel(self, name, **kwargs):
        channel = FakeChannel(
            555 + len(self.created_channels), name, self,
            category=kwargs.get("category"))
        channel.overwrites = kwargs.get("overwrites") or {}
        channel.topic = kwargs.get("topic")
        self.channels[channel.id] = channel
        self.text_channels.append(channel)
        self.created_channels.append((name, kwargs, channel))
        return channel

    def add(self, member):
        self.members[member.id] = member
        return member

    def get_channel(self, cid):
        return self.channels.get(cid)

    def get_member(self, uid):
        return self.members.get(uid)

    async def fetch_member(self, uid):
        member = self.members.get(uid)
        if member is None:
            raise discord.NotFound(
                SimpleNamespace(status=404, reason="Not Found"), "x")
        return member


class FakeEmoji:
    def get(self, name, guild=None):
        if name == "yan31_clock":
            return "🕐"  # fallback unicode: board phải bỏ qua
        return f"<:{name}:123456>"


class FakeBot:
    def __init__(self, guild):
        self.store = MemoryStore()
        self.guild = guild

    def get_cog(self, name):
        return SimpleNamespace(emoji=FakeEmoji()) \
            if name == "Neko" else None

    def get_guild(self, gid):
        return self.guild if gid == self.guild.id else None


class FakeCtx:
    def __init__(self, guild, channel, author, interaction=None):
        self.guild, self.channel, self.author = guild, channel, author
        self.interaction = interaction
        self.message = SimpleNamespace(id=424242)
        self.sent = []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))


class FakeInteraction:
    def __init__(self, bot, user, guild=None):
        self.client, self.user, self.guild = bot, user, guild
        self.data = {}
        self.edits = []
        self.followups = []
        outer = self

        class Response:
            def __init__(self):
                self.done = False
                self.deferred = []

            def is_done(self):
                return self.done

            async def defer(self, ephemeral=False):
                self.done = True
                self.deferred.append(ephemeral)

            async def send_message(self, content=None, **kwargs):
                self.done = True
                outer.followups.append((content, kwargs))

        class Followup:
            async def send(self, content=None, **kwargs):
                outer.followups.append((content, kwargs))

        self.response = Response()
        self.followup = Followup()

    async def edit_original_response(self, **kwargs):
        self.edits.append(kwargs)


def board_text(view):
    texts = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == 10:  # TextDisplay
                texts.append(node["content"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(view.to_components())
    return "\n".join(texts)


def container_of(view):
    comps = view.to_components()
    assert len(comps) == 1 and comps[0]["type"] == 17
    return comps[0]


def board_buttons(view):
    """Nút phải nằm TRONG container (ActionRow type 1)."""
    labels = []
    for comp in view.to_components():
        assert comp["type"] == 17  # Container
        for child in comp.get("components", []):
            if child["type"] == 1:
                labels += [b.get("label") for b in
                           child.get("components", [])]
    return labels


def setup(messages=10):
    guild = FakeGuild()
    channel = FakeChannel(222, "chat・chung", guild)
    guild.channels[channel.id] = channel
    admin = guild.add(FakeMember(1, "Quản Trị", staff=True))
    member = guild.add(FakeMember(2, "Thành Viên"))
    bot = FakeBot(guild)
    cog = Moderation(bot)
    base = 1_767_000_000
    for i in range(messages):
        channel.messages.append(FakeMsg(
            1000 + i, member, f"tin số {i}", channel, guild,
            base + i * 60))
    channel.messages.reverse()  # history trả mới nhất trước
    return guild, channel, admin, member, bot, cog


def run_lichsu(cog, ctx, **kwargs):
    asyncio.run(cog.lichsu.callback(cog, ctx, **kwargs))


def test_merge_dedupe_and_filters():
    present = [
        {"message_id": 10, "author_id": 2, "author_name": "A",
         "content": "bản sau", "attachments": [], "ts": 300,
         "jump_url": "u10"},
        {"message_id": 11, "author_id": 3, "author_name": "B",
         "content": "tin thường", "attachments": [], "ts": 200,
         "jump_url": "u11"},
        {"message_id": 99, "author_id": 2, "author_name": "A",
         "content": "iylichsu", "attachments": [], "ts": 400,
         "jump_url": "u99"},
    ]
    events = [
        {"kind": "edit", "channel_id": 222, "message_id": 10,
         "author_id": 2, "author_name": "A", "content": "bản trước",
         "after": "bản sau", "attachments": [], "ts": 310,
         "created_ts": 300, "jump_url": "u10"},
        {"kind": "edit", "channel_id": 222, "message_id": 12,
         "author_id": 2, "author_name": "A", "content": "xóa sau",
         "after": "bản sửa", "attachments": [], "ts": 110,
         "created_ts": 100, "jump_url": "u12"},
        {"kind": "delete", "channel_id": 222, "message_id": 12,
         "author_id": 2, "author_name": "A", "content": "bản sửa",
         "attachments": ["anh.png"], "ts": 120,
         "created_ts": 100, "jump_url": "u12"},
        {"kind": "delete", "channel_id": 333, "message_id": 13,
         "author_id": 2, "author_name": "A", "content": "kênh khác",
         "attachments": [], "ts": 130, "created_ts": 130},
    ]
    entries = merge_history(present, events, channel_id=222,
                            exclude_id=99)
    assert [e["message_id"] for e in entries] == [10, 11, 12]
    assert entries[0]["status"] == "sua"
    assert entries[0]["before"] == "bản trước"
    assert entries[0]["content"] == "bản sau"
    assert entries[2]["status"] == "xoa"  # sửa rồi xóa: chỉ 1 bản
    assert entries[2]["attachments"] == ["anh.png"]
    only_a = merge_history(present, events, channel_id=222,
                           member_id=2, exclude_id=99)
    assert [e["message_id"] for e in only_a] == [10, 12]
    kw = merge_history(present, events, channel_id=222,
                       keyword="BẢN TRƯỚC", exclude_id=99)
    assert [e["message_id"] for e in kw] == [10]


def test_non_staff_gets_refusal_and_no_data():
    guild, channel, admin, member, bot, cog = setup()
    ctx = FakeCtx(guild, channel, member)
    run_lichsu(cog, ctx)
    assert member.dms == []
    assert bot.store.list_all("lichsu_sessions") == []
    assert "Ban kỷ luật" in ctx.sent[0][0]
    assert "tin số" not in ctx.sent[0][0]


def test_staff_cannot_read_hidden_channel():
    guild, channel, admin, member, bot, cog = setup()
    hidden = FakeChannel(333, "phòng-kín", guild)
    guild.channels[hidden.id] = hidden
    admin.can_view = False
    ctx = FakeCtx(guild, hidden, admin)
    run_lichsu(cog, ctx, kenh=hidden)
    assert admin.dms == []
    assert bot.store.list_all("lichsu_sessions") == []
    assert "không xem được kênh" in ctx.sent[0][0]


def test_prefix_sends_board_to_dm_only_and_paginates():
    guild, channel, admin, member, bot, cog = setup(messages=10)
    # 1 tin đã xóa + 1 tin đã sửa ghi sẵn vào store
    cog._record_history_event("delete", FakeMsg(
        500, member, "tin bị xóa nè", channel, guild,
        1_767_000_000 + 20 * 60, attachments=("anh.png",)))
    edited = channel.messages[0]
    cog._record_history_event(
        "edit",
        FakeMsg(edited.id, member, "trước khi sửa", channel, guild,
                edited.created_at.timestamp()),
        after=edited)
    ctx = FakeCtx(guild, channel, admin)
    run_lichsu(cog, ctx)
    # Trong kênh chỉ có báo ngắn tự xóa, không lộ nội dung
    assert ctx.sent[0][0] == "Đã gửi lịch sử chat vào DM của bạn."
    assert ctx.sent[0][1]["delete_after"] == 8
    view = admin.dms[0][1]["view"]
    text = board_text(view)
    assert "Lịch sử chat — quản trị" in text
    assert "<:yan5_shield:123456>" in text
    assert "Hiện **9** · Đã xóa **1** · Đã sửa **1**" in text
    assert "Trang 1/2" in text
    assert "tin bị xóa nè" in text and "Đính kèm: anh.png" in text
    assert "Trước: trước khi sửa" in text
    assert not EMOJI_UNICODE.search(text), text
    assert board_buttons(view) == [
        "Tất cả", "Đã xóa", "Đã sửa",
        "Trước", "Sau", "Làm mới", "Xuất .txt"]
    # Bấm Sau trong DM (guild None) vẫn chạy nhờ session store
    sid = bot.store.list_all("lichsu_sessions")[0]["_id"]
    interaction = FakeInteraction(bot, admin, guild=None)
    asyncio.run(cog.on_history_button(interaction, "next", sid))
    page2 = board_text(interaction.edits[0]["view"])
    assert "Trang 2/2" in page2 and "tin số 0" in page2
    items = {b.label: b for b in interaction.edits[0]["view"].items}
    assert items["Sau"].disabled and not items["Trước"].disabled
    # Tab Đã xóa chỉ còn tin xóa
    interaction = FakeInteraction(bot, admin, guild=None)
    asyncio.run(cog.on_history_button(interaction, "xoa", sid))
    tab = board_text(interaction.edits[0]["view"])
    assert "tin bị xóa nè" in tab and "tin số 5" not in tab
    assert "Trang 1/1" in tab


def test_button_rechecks_owner_and_channel_access():
    guild, channel, admin, member, bot, cog = setup()
    run_lichsu(cog, FakeCtx(guild, channel, admin))
    sid = bot.store.list_all("lichsu_sessions")[0]["_id"]
    # Người khác (kể cả staff khác) không bấm board của admin
    other = guild.add(FakeMember(7, "Staff Khác", staff=True))
    interaction = FakeInteraction(bot, other, guild=None)
    asyncio.run(cog.on_history_button(interaction, "next", sid))
    assert interaction.edits == []
    assert "quản trị khác" in interaction.followups[0][0]
    # Admin mất quyền xem kênh đích: bấm nữa bị chặn, không lộ tin
    admin.can_view = False
    interaction = FakeInteraction(bot, admin, guild=None)
    asyncio.run(cog.on_history_button(interaction, "refresh", sid))
    assert interaction.edits == []
    assert "không xem được kênh" in interaction.followups[0][0]


def test_slash_is_ephemeral():
    guild, channel, admin, member, bot, cog = setup()
    interaction = FakeInteraction(bot, admin, guild=guild)
    ctx = FakeCtx(guild, channel, admin, interaction=interaction)
    run_lichsu(cog, ctx)
    assert interaction.response.deferred == [True]
    content, kwargs = interaction.followups[0]
    assert kwargs["ephemeral"] is True
    assert "Lịch sử chat" in board_text(kwargs["view"])
    assert admin.dms == [] and ctx.sent == []


def test_record_events_cap_and_snipe_kept():
    guild, channel, admin, member, bot, cog = setup(messages=0)
    msg = FakeMsg(700, member, "x" * 1500, channel, guild,
                  1_767_000_000)
    asyncio.run(cog.on_message_delete(msg))
    assert cog._snipes[channel.id]["content"] == "x" * 1500
    events = cog._history_events(guild.id)
    assert events[0]["kind"] == "delete"
    assert len(events[0]["content"]) == 1000
    before = FakeMsg(701, member, "cũ", channel, guild,
                     1_767_000_000)
    after = FakeMsg(701, member, "mới", channel, guild,
                    1_767_000_000)
    asyncio.run(cog.on_message_edit(before, after))
    events = cog._history_events(guild.id)
    assert events[-1]["kind"] == "edit"
    assert events[-1]["content"] == "cũ"
    assert events[-1]["after"] == "mới"
    for i in range(HISTORY_EVENTS_KEEP + 5):
        cog._record_history_event("delete", FakeMsg(
            800 + i, member, f"tin {i}", channel, guild,
            1_767_000_000 + i))
    assert len(cog._history_events(guild.id)) == HISTORY_EVENTS_KEEP


def test_export_txt_via_button():
    guild, channel, admin, member, bot, cog = setup(messages=2)
    cog._record_history_event("delete", FakeMsg(
        500, member, "tin đã xóa", channel, guild,
        1_767_000_000, attachments=("anh.png",)))
    run_lichsu(cog, FakeCtx(guild, channel, admin))
    sid = bot.store.list_all("lichsu_sessions")[0]["_id"]
    interaction = FakeInteraction(bot, admin, guild=guild)
    asyncio.run(cog.on_history_button(interaction, "export", sid))
    content, kwargs = interaction.followups[0]
    assert kwargs["ephemeral"] is True
    text = kwargs["file"].fp.getvalue().decode("utf-8")
    assert "Lịch sử chat — Động Yan của Inky / #chat・chung" in text
    assert "Asia/Ho_Chi_Minh" in text
    assert "Thành Viên (2) — Đã xóa" in text
    assert "tin đã xóa" in text and "Đính kèm: anh.png" in text
    assert "Link: https://discord.com/channels/111/222/" in text
    # Hàm xuất thuần: giờ ICT = UTC+7
    pure = history_export_text(
        [{"status": "hien", "author_id": 2, "author_name": "A",
          "content": "hi", "before": "", "attachments": [],
          "ts": 3600, "jump_url": ""}],
        guild_name="G", channel_name="c")
    assert "[01/01/1970 08:00:00] A (2) — Hiện" in pure


def test_joined_prefix_and_help():
    commands = {"lichsu": SimpleNamespace(name="lichsu"),
                "lichsuchat": SimpleNamespace(name="lichsu")}
    assert resolve_prefix_command("iylichsu", commands) == "iy lichsu"
    assert resolve_prefix_command("lylichsu", commands) == "iy lichsu"
    assert resolve_prefix_command(
        "iylichsuchat", commands) == "iy lichsuchat"
    khac = next(body for key, _label, _desc, body in HELP_CATEGORIES
                if key == "khac")
    assert "`/lichsu`" in khac and "iylichsu #kênh @người" in khac


# -- thông báo tự động vào #lịch-sử-chat ------------------------------

def home_setup(monkeypatch):
    guild, channel, admin, member, bot, cog = setup(messages=0)
    monkeypatch.setattr(config, "GUILD_ID", guild.id)
    category = SimpleNamespace(id=777, name="Quản Trị")
    log = FakeChannel(444, "nhật・ký", guild, category=category)
    guild.channels[log.id] = log
    guild.text_channels += [channel, log]
    return guild, channel, log, admin, member, bot, cog


def test_ensure_history_channel_creates_private_and_reuses(
        monkeypatch):
    guild, channel, log, admin, member, bot, cog = \
        home_setup(monkeypatch)
    created = asyncio.run(cog.ensure_history_channel(guild))
    assert created.name == HISTORY_CHANNEL_NAME
    assert created.category is log.category
    assert created.topic
    ow = created.overwrites
    assert ow[guild.default_role].view_channel is False
    staff_roles = [r for r in guild.roles
                   if r.name in config.SUPPORT_ROLE_NAMES]
    assert len(staff_roles) == len(config.SUPPORT_ROLE_NAMES)
    for role in staff_roles:
        assert ow[role].view_channel is True
        assert ow[role].read_message_history is True
        assert ow[role].send_messages is False
    assert ow[guild.me].send_messages is True
    assert ow[guild.me].embed_links is True
    assert ow[guild.me].attach_files is True
    # Lần sau dùng lại đúng kênh, không tạo trùng; id đã lưu store
    again = asyncio.run(cog.ensure_history_channel(guild))
    assert again is created
    assert len(guild.created_channels) == 1
    doc = bot.store.get("chat_history", f"{guild.id}:channel")
    assert doc["channel_id"] == created.id
    # on_ready cũng chỉ đảm bảo kênh sẵn sàng, không tạo thêm
    asyncio.run(cog.on_ready())
    assert len(guild.created_channels) == 1


def test_ensure_history_channel_existing_other_guild_fallback(
        monkeypatch):
    guild, channel, log, admin, member, bot, cog = \
        home_setup(monkeypatch)
    existing = FakeChannel(556, "╰»│🔒・lịch-sử-chat", guild)
    guild.channels[existing.id] = existing
    guild.text_channels.append(existing)
    found = asyncio.run(cog.ensure_history_channel(guild))
    assert found is existing
    assert guild.created_channels == []
    # Kênh có sẵn được khóa riêng tư lại
    assert existing.edits
    assert existing.overwrites[guild.default_role] \
        .view_channel is False
    # Server khác: không tạo kênh, không báo
    other = FakeGuild(gid=2222, name="Server Khác")
    assert asyncio.run(cog.ensure_history_channel(other)) is None
    assert other.created_channels == []
    # Thiếu Manage Channels: rơi về nhật ký, không sập
    guild2, channel2, log2, *_rest, bot2, cog2 = \
        home_setup(monkeypatch)
    guild2.me.guild_permissions.manage_channels = False
    fallback = asyncio.run(cog2.ensure_history_channel(guild2))
    assert fallback is log2
    assert guild2.created_channels == []


OLD_FIELD_LABELS = ("Người Gửi", "Khu Vực", "Nội Dung Đã Xóa",
                    "Thời Gian", "Tin Nhắn Đã Xóa",
                    "Tin Nhắn Đã Chỉnh Sửa")


def test_deleted_notify_native_posts_to_history_not_log(monkeypatch):
    guild, channel, log, admin, member, bot, cog = \
        home_setup(monkeypatch)
    msg = FakeMsg(
        700, member, "Sao ko chơi tập th đi @everyone ```x```",
        channel, guild, 1_767_000_000,
        attachments=("anh-chup.png", "ghi-chu.txt"))
    asyncio.run(cog.on_message_delete(msg))
    history = guild.created_channels[0][2]
    assert len(history.sent) == 1
    assert log.sent == []  # không trùng log nhật ký cũ
    _content, kwargs = history.sent[0]
    assert kwargs["allowed_mentions"].everyone is False
    assert kwargs["allowed_mentions"].users is False
    # Native container: không file ảnh vẽ, không embed field cũ
    assert "embed" not in kwargs and "file" not in kwargs
    container = container_of(kwargs["view"])
    assert container["accent_color"] == ROSE.value
    section = container["components"][0]
    assert section["type"] == 9  # Section header
    assert section["accessory"]["type"] == 11  # Thumbnail
    assert section["accessory"]["media"]["url"] == \
        member.display_avatar.url  # chỉ URL, không tải avatar
    text = board_text(kwargs["view"])
    assert "**ĐÃ XÓA**" in text
    assert f"**{member.display_name}**" in text
    assert channel.mention in text
    # Footer gọn: giờ HH:mm, không hộp <t:R>, không ID dài vỡ dòng
    assert "<t:" not in text and f"ID {member.id}" not in text
    assert "Gửi " in text and "Xóa " in text
    assert "> Sao ko chơi tập th đi" in text  # quote nội dung
    assert "@\u200beveryone" in text
    assert "[anh-chup.png](https://cdn.example/anh-chup.png)" in text
    assert "Động Yan" in text
    for label in OLD_FIELD_LABELS:
        assert label not in text
    assert not EMOJI_UNICODE.search(text), text
    comps = str(kwargs["view"].to_components())
    assert "attachment://" not in comps
    # Ảnh đính kèm đầu tiên hiện qua MediaGallery bằng CDN URL
    assert "https://cdn.example/anh-chup.png" in comps
    assert board_buttons(kwargs["view"]) == []  # xóa: không nút nhảy


def test_edited_notify_native_and_ignored_cases(monkeypatch):
    guild, channel, log, admin, member, bot, cog = \
        home_setup(monkeypatch)
    before = FakeMsg(701, member, "tối nay 8h mở nối từ",
                     channel, guild, 1_767_000_000)
    after = FakeMsg(701, member, "tối nay 9h mở nối từ, vào điểm danh",
                    channel, guild, 1_767_000_000)
    asyncio.run(cog.on_message_edit(before, after))
    history = guild.created_channels[0][2]
    assert len(history.sent) == 1 and log.sent == []
    kwargs = history.sent[0][1]
    assert "embed" not in kwargs and "file" not in kwargs
    container = container_of(kwargs["view"])
    assert container["accent_color"] == HONEY.value
    assert container["components"][0]["type"] == 9
    text = board_text(kwargs["view"])
    assert "**ĐÃ CHỈNH SỬA**" in text
    assert "> **" in text and "Trước:** tối nay 8h" in text
    assert "Sau:** tối nay 9h" in text
    for label in OLD_FIELD_LABELS:
        assert label not in text
    assert not EMOJI_UNICODE.search(text), text
    assert board_buttons(kwargs["view"]) == ["Nhảy đến tin nhắn"]
    comps = str(kwargs["view"].to_components())
    assert after.jump_url in comps
    # Sửa embed mà content không đổi: bỏ qua
    asyncio.run(cog.on_message_edit(after, after))
    # Tin của bot: bỏ qua
    bot_member = FakeMember(88, "Bot Khác")
    bot_member.bot = True
    asyncio.run(cog.on_message_delete(FakeMsg(
        702, bot_member, "tin bot", channel, guild, 1_767_000_000)))
    # Sự kiện ngay trong kênh lịch sử: bỏ qua, tránh vòng lặp
    asyncio.run(cog.on_message_delete(FakeMsg(
        703, member, "xóa trong kênh log", history, guild,
        1_767_000_000)))
    asyncio.run(cog.on_message_edit(
        FakeMsg(704, member, "cũ", history, guild, 1_767_000_000),
        FakeMsg(704, member, "mới", history, guild, 1_767_000_000)))
    assert len(history.sent) == 1
    # Server khác xóa tin: ghi store/snipe như cũ, không thông báo
    other = FakeGuild(gid=2222, name="Server Khác")
    other_channel = FakeChannel(333, "chat", other)
    asyncio.run(cog.on_message_delete(FakeMsg(
        705, member, "tin server khác", other_channel, other,
        1_767_000_000)))
    assert other.created_channels == []
    assert len(history.sent) == 1


def test_bulk_delete_one_summary_and_records(monkeypatch):
    guild, channel, log, admin, member, bot, cog = \
        home_setup(monkeypatch)
    messages = [FakeMsg(800 + i, member, f"spam {i}", channel,
                        guild, 1_767_000_000 + i)
                for i in range(12)]
    bot_member = FakeMember(88, "Bot Khác")
    bot_member.bot = True
    messages.append(FakeMsg(900, bot_member, "tin bot", channel,
                            guild, 1_767_000_100))
    asyncio.run(cog.on_bulk_message_delete(messages))
    history = guild.created_channels[0][2]
    assert len(history.sent) == 1  # một board tổng kết duy nhất
    assert log.sent == []
    kwargs = history.sent[0][1]
    assert "embed" not in kwargs and "file" not in kwargs
    text = board_text(kwargs["view"])
    assert "12 TIN ĐÃ XÓA" in text and "+2 tin nữa" in text
    assert channel.mention in text
    assert "spam 0" in text and "tin bot" not in text
    for label in OLD_FIELD_LABELS:
        assert label not in text
    assert not EMOJI_UNICODE.search(text), text
    events = [e for e in cog._history_events(guild.id)
              if e["kind"] == "delete"]
    assert len(events) == 12
    assert cog._snipes[channel.id]["content"] == "spam 11"


def test_notify_payload_sync_no_render_no_avatar_fetch(monkeypatch):
    """Payload dựng đồng bộ, không vẽ ảnh/tải avatar: spam xóa
    cũng gửi tức thì. Renderer card đã bị gỡ khỏi cards/moderation."""
    guild, channel, log, admin, member, bot, cog = \
        home_setup(monkeypatch)
    assert not hasattr(cards, "render_chat_history_card")
    source = (Path(__file__).parent.parent / "inky"
              / "cogs_moderation.py").read_text(encoding="utf-8")
    assert "render_chat_history_card" not in source
    assert "to_thread" not in source
    assert ".read()" not in source.split(
        "_notify_payload")[1].split("def ")[0]
    long_msg = FakeMsg(720, member, "chữ " * 400, channel, guild,
                       1_767_000_000)
    payload = cog._notify_payload(long_msg, "deleted")  # không await
    assert set(payload) == {"view"}
    text = board_text(payload["view"])
    assert "…" in text and len(text) < 1200  # quote bị trần 500
    # Không avatar: header TextDisplay thường, vẫn không sập
    member.display_avatar = None
    payload = cog._notify_payload(long_msg, "deleted")
    container = container_of(payload["view"])
    assert container["components"][0]["type"] == 10


def test_notify_emoji_custom_khong_lo_markup_tho():
    # Cùng lỗi Tiểu Hy 2026-12-29: escape_markdown chèn gạch chéo
    # vào tên emoji làm vỡ markup, thẻ log lòi <:ten:id> thô.
    from inky.cogs_moderation import _escape_keep_markup, _short_text
    out = _escape_keep_markup(
        "<:herta_chill:1587340446533816523> **hi** @everyone "
        "<a:tick4:123> <@42> <#7>")
    assert "<:herta_chill:1587340446533816523>" in out
    assert "<a:tick4:123>" in out and "<@42>" in out and "<#7>" in out
    assert "herta\\_chill" not in out
    assert "\\*\\*hi\\*\\*" in out
    quote = Moderation._notify_quote(
        "<:paimon_01:1432152186535546971> @everyone")
    assert "<:paimon_01:1432152186535546971>" in quote
    assert "@\u200beveryone" in quote
    # Cắt dài không đứt giữa markup.
    cut = _short_text("x " * 70 + "<:paimon_01:1432152186535546971>", 150)
    assert "<:paimon" not in cut
