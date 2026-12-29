"""iyquanly — MỘT lệnh quản lý duy nhất, chỉ chủ bot.

Board: tổng server/thành viên, select chi tiết, phân trang,
Rời server xác nhận 2 bước (Động Yan thêm bước force trong
board), Blacklist bật/tắt + tự rời khi bị mời lại, Làm mới,
Link mời. Không iyservers/iyout/iyserverinfo. Rời server chỉ
mock, không rời server thật.
"""
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky.bot import HELP_CATEGORIES, build_bot
from inky.cogs_admin import (HOME_GUILD_ID, OWNER_ID, Admin,
                             AdminConfirmButton, fmt_uptime,
                             perm_warnings)
from inky.common import resolve_prefix_command
from inky.store import MemoryStore

NOW = datetime(2026, 1, 2, tzinfo=timezone.utc)


def perms(**over):
    base = {name: True for name in (
        "view_channel", "send_messages", "embed_links",
        "attach_files", "read_message_history", "add_reactions",
        "manage_messages", "connect", "speak", "manage_channels",
        "manage_roles", "kick_members", "ban_members")}
    base["administrator"] = False
    base.update(over)
    return SimpleNamespace(**base)


class FakeGuild:
    def __init__(self, gid, name, members=100, owner_id=999,
                 guild_perms=None, icon=True):
        self.id, self.name = gid, name
        self.member_count = members
        self.owner_id = owner_id
        self.owner = SimpleNamespace(
            id=owner_id, mention=f"<@{owner_id}>",
            __str__=lambda s: "Chủ Server")
        self.me = SimpleNamespace(
            guild_permissions=guild_perms or perms(),
            joined_at=NOW,
            top_role=SimpleNamespace(mention="@Inky"))
        self.icon = SimpleNamespace(
            url=f"https://cdn.example/{gid}.png") if icon else None
        self.text_channels = [object()] * 7
        self.voice_channels = [object()] * 3
        self.roles = [object()] * 12
        self.premium_tier = 2
        self.premium_subscription_count = 14
        self.created_at = NOW
        self.left = False
        self.on_leave = None

    async def leave(self):
        self.left = True
        if self.on_leave:
            self.on_leave(self)


class FakeOwner:
    id = OWNER_ID

    def __init__(self):
        self.dms = []

    async def send(self, content=None, **kwargs):
        self.dms.append(content)


class FakeBot:
    def __init__(self, guilds):
        self.guilds = list(guilds)
        self.store = MemoryStore()
        self.latency = 0.042
        self.tree = SimpleNamespace(
            get_commands=lambda: [object()] * 93)
        self.owner_user = FakeOwner()
        self.board_edits = []
        for guild in self.guilds:
            guild.on_leave = lambda g: self.guilds.remove(g) \
                if g in self.guilds else None

    def get_cog(self, name):
        return None

    def get_guild(self, gid):
        return next((g for g in self.guilds if g.id == gid), None)

    def get_user(self, uid):
        return self.owner_user if uid == OWNER_ID else None

    async def fetch_user(self, uid):
        return self.owner_user

    def get_channel(self, cid):
        edits = self.board_edits

        async def fetch_message(mid):
            async def edit(**kwargs):
                edits.append(kwargs)
            return SimpleNamespace(edit=edit)
        return SimpleNamespace(fetch_message=fetch_message)


class FakeResp:
    def __init__(self):
        self.done = False
        self.messages = []

    def is_done(self):
        return self.done

    async def defer(self, ephemeral=False):
        self.done = True

    async def send_message(self, content=None, **kwargs):
        self.done = True
        self.messages.append((content, kwargs))


class FakeInteraction:
    def __init__(self, uid=OWNER_ID, values=None):
        self.user = SimpleNamespace(id=uid)
        self.data = {"values": values or []}
        self.message = SimpleNamespace(id=555, components=[])
        self.channel = SimpleNamespace(id=777)
        self.response = FakeResp()
        self.followups = []
        self.edits = []

        async def followup_send(content=None, **kwargs):
            self.followups.append((content, kwargs))
        self.followup = SimpleNamespace(send=followup_send)

    async def edit_original_response(self, **kwargs):
        self.edits.append(kwargs)
        return SimpleNamespace(attachments=[])


def board_text(view):
    texts = []
    for comp in view.to_components():
        for child in comp.get("components", []):
            if child["type"] == 10:
                texts.append(child["content"])
    return "\n".join(texts)


def make_cog(guilds=None):
    guilds = guilds if guilds is not None else [
        FakeGuild(HOME_GUILD_ID, "Động Yan của Inky", 500),
        FakeGuild(111, "Server A", 300,
                  guild_perms=perms(administrator=True)),
        FakeGuild(222, "Server B", 50,
                  guild_perms=perms(manage_messages=False,
                                    connect=False), icon=False),
    ]
    bot = FakeBot(guilds)
    return Admin(bot), bot


def test_only_one_admin_command_quanly():
    bot = build_bot()
    asyncio.run(bot.setup_hook())
    names = {c.name for c in bot.commands}
    assert "quanly" in names
    # không tạo lệnh quản lý phụ; iyserverinfo là tiện ích cũ xem
    # server hiện tại (PetLife), không phải lệnh quản lý
    assert bot.get_command("servers") is None
    assert bot.get_command("out") is None
    assert type(bot.get_command("serverinfo").cog).__name__ == "PetLife"
    assert bot.get_command("quanly").aliases == []
    slash = {c.name for c in bot.tree.get_commands()}
    assert "quanly" in slash and len(slash) == 97  # + /wordladder
    # iyquanly / lyquanly / dạng cách đều về cùng một lệnh
    for content in ("iyquanly", "lyquanly", "iy quanly",
                    "LYQUANLY"):
        assert resolve_prefix_command(
            content, bot.all_commands) == "iy quanly"
    # help đúng 1 dòng quản lý, không lệnh phụ
    bodies = "\n".join(body for *_x, body in HELP_CATEGORIES)
    assert bodies.count("iyquanly") == 1
    assert "Quản lý bot (chỉ owner)" in bodies
    for gone in ("iyservers", "iyout"):
        assert gone not in bodies


def test_board_totals_warnings_pagination():
    guilds = [FakeGuild(1000 + i, f"Server {i:02d}", 1000 - i)
              for i in range(25)]
    guilds[0].me.guild_permissions = perms(administrator=True)
    guilds[1].me.guild_permissions = perms(manage_messages=False)
    cog, _bot = make_cog(guilds)
    view = cog.build_view(0, 0)
    text = board_text(view)
    assert "25 server" in text and "Trang 1/3" in text
    assert "cộng theo server" in text and "93 slash" in text
    assert "Administrator (quyền thừa)" in text
    assert "thiếu: Quản lý tin nhắn" in text
    select = next(i for i in view.items
                  if i.custom_id.startswith("inky_admin_sel"))
    assert len(select.options) == 10
    labels = [getattr(i, "label", None) for i in view.items]
    assert labels.count("Link mời bot") == 1
    assert "Làm mới" in labels
    ids = [i.custom_id for i in view.items if i.custom_id]
    assert len(ids) == len(set(ids))
    last = cog.build_view(2, 0)
    select = next(i for i in last.items
                  if i.custom_id.startswith("inky_admin_sel"))
    assert len(select.options) == 5
    assert "Trang 3/3" in board_text(last)
    # trang vượt biên bị kẹp, không vỡ board
    assert "Trang 3/3" in board_text(cog.build_view(99, 0))


def test_select_detail_and_non_owner_refused():
    cog, _bot = make_cog()
    text = board_text(cog.build_view(0, 111))
    assert "Chi tiết: Server A" in text
    assert "7 text" in text and "3 voice" in text
    assert "cấp 2 (14 boost)" in text
    assert "Role bot cao nhất: @Inky" in text
    assert "Rời server này" in [
        getattr(i, "label", None)
        for i in cog.build_view(0, 111).items]
    # người khác bấm select/nút: ephemeral từ chối, không sửa board
    stranger = FakeInteraction(uid=424242, values=["111"])
    asyncio.run(cog.on_select(stranger, 0, 111))
    assert stranger.edits == []
    assert stranger.response.messages[0][0] == \
        "Chỉ owner mới dùng được iyquanly"
    assert stranger.response.messages[0][1]["ephemeral"] is True
    stranger2 = FakeInteraction(uid=424242)
    asyncio.run(cog.on_button(stranger2, "leave", 0, 111))
    assert stranger2.followups == []
    # owner chọn: board sửa tại chỗ
    owner = FakeInteraction(values=["222"])
    asyncio.run(cog.on_select(owner, 0, 222))
    assert len(owner.edits) == 1


def test_command_owner_vs_non_owner():
    cog, _bot = make_cog()

    class Ctx:
        def __init__(self, uid, interaction=None):
            self.author = SimpleNamespace(id=uid)
            self.interaction = interaction
            self.sent = []

        async def send(self, content=None, **kwargs):
            self.sent.append((content, kwargs))

    stranger = Ctx(424242, interaction=object())
    asyncio.run(cog.quanly.callback(cog, stranger))
    content, kwargs = stranger.sent[0]
    assert content == "Chỉ owner mới dùng được iyquanly"
    assert kwargs["ephemeral"] is True
    assert "view" not in kwargs  # không lộ danh sách server
    # Prefix non-owner: reply thẳng tin lệnh, tự xóa tin bot 5s,
    # không xóa tin người dùng, không im lặng.
    replies = []
    deleted = []

    class Msg:
        async def reply(self, content=None, **kwargs):
            replies.append((content, kwargs))

        async def delete(self):
            deleted.append(True)

    stranger_prefix = Ctx(424242)
    stranger_prefix.message = Msg()
    asyncio.run(cog.quanly.callback(cog, stranger_prefix))
    assert replies == [("Chỉ owner mới dùng được iyquanly",
                        {"mention_author": False,
                         "delete_after": 5})]
    assert deleted == [] and stranger_prefix.sent == []
    owner = Ctx(OWNER_ID)
    asyncio.run(cog.quanly.callback(cog, owner))
    text = board_text(owner.sent[0][1]["view"])
    assert "3 server" in text and "Động Yan" in text


def test_leave_normal_two_step_mock():
    cog, bot = make_cog()
    guild = bot.get_guild(111)
    ask = FakeInteraction()
    asyncio.run(cog.on_button(ask, "leave", 0, 111))
    assert not guild.left  # bước 1 chưa rời
    _content, kwargs = ask.followups[0]
    assert kwargs["ephemeral"] is True
    confirm_text = board_text(kwargs["view"])
    assert "Server A" in confirm_text and "`111`" in confirm_text
    # hủy: không rời
    cancel = FakeInteraction()
    asyncio.run(cog.on_confirm(cancel, AdminConfirmButton(
        "cancel", 111, False, 777, 555, 0, "Hủy")))
    assert not guild.left
    # xác nhận: rời mock, ghi sự kiện, DM owner, board gốc cập nhật
    done = FakeInteraction()
    asyncio.run(cog.on_confirm(done, AdminConfirmButton(
        "do", 111, False, 777, 555, 0, "Xác nhận rời")))
    assert guild.left and bot.get_guild(111) is None
    events = cog._events()
    assert events[-1]["kind"] == "leave"
    assert events[-1]["guild_id"] == 111
    assert any("đã rời" in (dm or "") for dm in bot.owner_user.dms)
    assert len(bot.board_edits) == 1
    # bấm đôi sau khi rời: báo không còn, không lỗi/không rời đôi
    again = FakeInteraction()
    asyncio.run(cog.on_confirm(again, AdminConfirmButton(
        "do", 111, False, 777, 555, 0, "Xác nhận rời")))
    assert "không còn" in board_text(again.edits[0]["view"])


def test_leave_home_needs_force_steps_in_board():
    cog, bot = make_cog()
    home = bot.get_guild(HOME_GUILD_ID)
    # do không force: chặn, không rời
    blocked = FakeInteraction()
    asyncio.run(cog.on_confirm(blocked, AdminConfirmButton(
        "do", HOME_GUILD_ID, False, 777, 555, 0, "Xác nhận rời")))
    assert not home.left
    assert "server nhà" in blocked.response.messages[0][0]
    # bấm Rời trong board: cảnh báo force trước
    ask = FakeInteraction()
    asyncio.run(cog.on_button(ask, "leave", 0, HOME_GUILD_ID))
    warn = board_text(ask.followups[0][1]["view"])
    assert "server nhà" in warn and "mời lại" in warn
    assert not home.left
    # bước final: chỉ hiện xác nhận cuối, vẫn chưa rời
    final = FakeInteraction()
    asyncio.run(cog.on_confirm(final, AdminConfirmButton(
        "final", HOME_GUILD_ID, True, 777, 555, 0,
        "Tôi hiểu, tiếp tục")))
    assert not home.left
    assert "Xác nhận rời hẳn" in [
        getattr(i, "label", None)
        for i in final.edits[0]["view"].items]
    # xác nhận cuối force: mới rời
    done = FakeInteraction()
    asyncio.run(cog.on_confirm(done, AdminConfirmButton(
        "do", HOME_GUILD_ID, True, 777, 555, 0,
        "Xác nhận rời hẳn")))
    assert home.left


def test_blacklist_toggle_and_auto_leave_on_rejoin():
    cog, bot = make_cog()
    toggle = FakeInteraction()
    asyncio.run(cog.on_button(toggle, "blacklist", 0, 222))
    assert cog._blacklist() == {222}
    assert "ĐANG BLACKLIST" in board_text(
        cog.build_view(0, 222))
    # bị mời lại server blacklist: tự rời + sự kiện + DM
    rejoined = FakeGuild(222, "Server B", 50)
    asyncio.run(cog.on_guild_join(rejoined))
    assert rejoined.left
    assert cog._events()[-1]["kind"] == "blacklist"
    assert any("blacklist" in (dm or "")
               for dm in bot.owner_user.dms)
    # server thường vào: ghi sự kiện, không rời
    fresh = FakeGuild(333, "Server C", 10)
    asyncio.run(cog.on_guild_join(fresh))
    assert not fresh.left
    assert cog._events()[-1]["kind"] == "join"
    # tắt blacklist
    asyncio.run(cog.on_button(FakeInteraction(), "blacklist", 0, 222))
    assert cog._blacklist() == set()
    # on_guild_remove sau rời thủ công không ghi đôi
    cog._record_event("leave", fresh, "chủ bot cho rời")
    asyncio.run(cog.on_guild_remove(fresh))
    kinds = [e["kind"] for e in cog._events()
             if e["guild_id"] == 333]
    assert kinds == ["join", "leave"]


def test_helpers():
    assert fmt_uptime(45) == "45 giây"
    assert fmt_uptime(3661) == "1 giờ 1 phút"
    assert fmt_uptime(90000) == "1 ngày 1 giờ"
    assert perm_warnings(FakeGuild(1, "X")) == []
    assert "Administrator" in perm_warnings(
        FakeGuild(1, "X", guild_perms=perms(administrator=True)))[0]
