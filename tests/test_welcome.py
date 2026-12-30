"""Welcome theo tên từng guild + nút ping chỉ hiện role có thật."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from PIL import Image, ImageDraw

from inky import cards
from inky.cogs_community import Community, PickRolesView, existing_pick_roles


class FakeChannel:
    def __init__(self, name):
        self.name = name
        self.mention = f"#{name}"
        self.sent = []

    async def send(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace()


def fake_guild(name, role_names=(), member_count=50, channels=None):
    return SimpleNamespace(
        name=name,
        member_count=member_count,
        members=[object()] * member_count,
        roles=[SimpleNamespace(name=r) for r in role_names],
        text_channels=channels or [],
        system_channel=None,
        get_channel=lambda _id: None,
    )


def run_welcome(monkeypatch, guild):
    captured = {}

    def fake_card(name, count, guild_name="server"):
        captured.update(name=name, count=count, guild_name=guild_name)
        return b"\x89PNG fake"

    monkeypatch.setattr(cards, "render_welcome_card", fake_card)
    member = SimpleNamespace(
        id=123, display_name="Savi", mention="<@123>", guild=guild,
        display_avatar=SimpleNamespace(url="https://example.com/a.png"))
    cog = SimpleNamespace(send_welcome=Community.send_welcome)
    asyncio.run(Community.on_member_join(cog, member))
    return captured


def test_welcome_uses_guild_name_and_count(monkeypatch):
    channel = FakeChannel("👋・chào-mừng welcome")
    guild = fake_guild("Nhà Cái Uy Tín", member_count=137,
                       channels=[channel])
    captured = run_welcome(monkeypatch, guild)
    assert captured == {"name": "Savi", "count": 137,
                        "guild_name": "Nhà Cái Uy Tín"}
    sent = channel.sent[0]
    desc = sent["embed"].description
    assert "đến **Nhà Cái Uy Tín**" in desc
    assert "ở lại với Nhà Cái Uy Tín nhé" in desc
    assert "Động Yan" not in desc
    # Server không có ping role nào -> không gắn view nút chết.
    assert sent["view"] is None
    assert "bấm nút" not in desc.lower()


def test_welcome_buttons_only_existing_roles(monkeypatch):
    channel = FakeChannel("welcome")
    guild = fake_guild("Server Khác",
                       role_names=["Ping Event", "Ping Giveaway", "Mod"],
                       channels=[channel])
    run_welcome(monkeypatch, guild)
    view = channel.sent[0]["view"]
    assert [b.label for b in view.children] == ["Ping Event",
                                                "Ping Giveaway"]
    assert [b.custom_id for b in view.children] == [
        "inky_pick:Ping Event", "inky_pick:Ping Giveaway"]
    assert "bấm nút dưới đây" in \
        channel.sent[0]["embed"].description.lower()


def test_pick_roles_view_persistent_full_set_without_guild():
    # Đăng ký persistent lúc khởi động: đủ custom_id cho tin cũ.
    view = PickRolesView()
    assert [b.label for b in view.children] == [
        "Ping Video", "Ping Event", "Ping Gaming", "Ping Giveaway"]
    assert existing_pick_roles(fake_guild("X")) == []


def test_welcome_card_long_guild_name_fits():
    long_name = "Hội Những Người Thích Chơi Game Cùng Nhau Mỗi Tối Cuối Tuần"
    png = cards.render_welcome_card("Savi", 50, long_name)
    assert png.startswith(b"\x89PNG")
    d = ImageDraw.Draw(Image.new("RGB", (900, 320)))
    title, font = cards._fit_line(
        d, f"Chào mừng đến {long_name}", 810, 40, 22, bold=True)
    assert cards._text_w(d, title, font) <= 810
    body = (f"Cậu là thành viên thứ 50. Đọc luật, chọn vai trò rồi "
            f"ở lại với {long_name} nhé")
    lines = cards._wrap_lines(d, body, cards._font(24), 810)
    assert 1 <= len(lines) <= 2
    assert all(cards._text_w(d, line, cards._font(24)) <= 810
               for line in lines)


def test_welcome_card_short_and_default_names():
    assert cards.render_welcome_card("Savi", 3, "KYO").startswith(
        b"\x89PNG")
    # Chữ ký cũ 2 tham số vẫn chạy.
    assert cards.render_welcome_card("Savi", 3).startswith(b"\x89PNG")


# -- Tag @Lễ Tân chỉ ở KYO CLUB + lệnh test chào (2026-12-29) --
from inky.cogs_community import KYO_GUILD_ID


def kyo_guild(role_names=("Lễ Tân",), channels=None):
    guild = fake_guild("KYO CLUB", role_names=(), channels=channels)
    guild.id = KYO_GUILD_ID
    guild.roles = [SimpleNamespace(name=r, id=900 + i,
                                   mention=f"<@&{900 + i}>")
                   for i, r in enumerate(role_names)]
    return guild


def test_kyo_join_tags_le_tan_in_general_chat_channel(monkeypatch):
    general = FakeChannel("╭»│💬・general-chat")
    chao = FakeChannel("╭»│🎉・chào-mừng")
    guild = kyo_guild(channels=[general, chao])
    guild.system_channel = general
    run_welcome(monkeypatch, guild)
    assert chao.sent == []             # không còn gửi chào-mừng
    sent = general.sent[0]
    assert sent["content"] == \
        "🛎️ <@&900> đâu rồi, ra chào bạn mới đi!"
    allowed = sent["allowed_mentions"].to_dict()
    assert allowed["roles"] == [900]
    assert allowed["users"] == [123]
    assert allowed["parse"] == []      # không everyone/role khác


def test_other_guild_join_no_le_tan_tag(monkeypatch):
    channel = FakeChannel("welcome")
    guild = fake_guild("Động Yan", role_names=["Lễ Tân"],
                       channels=[channel])
    guild.id = 1584611519042162832
    guild.roles[0].id = 900
    guild.roles[0].mention = "<@&900>"
    run_welcome(monkeypatch, guild)
    sent = channel.sent[0]
    assert sent["content"] is None
    assert sent["allowed_mentions"].to_dict()["roles"] == []


def test_kyo_join_without_le_tan_role_no_crash(monkeypatch):
    chao = FakeChannel("chào-mừng")
    guild = kyo_guild(role_names=(), channels=[chao])
    run_welcome(monkeypatch, guild)
    sent = chao.sent[0]
    assert sent["content"] is None
    assert "Chào mừng" in sent["embed"].description


def _fake_ctx(guild, channel, staff):
    author = SimpleNamespace(
        id=123, display_name="Savi", mention="<@123>", guild=guild,
        display_avatar=SimpleNamespace(url="https://example.com/a.png"),
        roles=[],
        guild_permissions=SimpleNamespace(
            administrator=staff, manage_messages=staff,
            moderate_members=False))
    return SimpleNamespace(guild=guild, channel=channel, author=author,
                           interaction=None)


def test_testchao_admin_sends_sample_with_tag(monkeypatch):
    monkeypatch.setattr(cards, "render_welcome_card",
                        lambda *a, **k: b"\x89PNG fake")
    spam = FakeChannel("bot-spam")
    guild = kyo_guild(channels=[spam])
    ctx = _fake_ctx(guild, spam, staff=True)
    cog = SimpleNamespace(send_welcome=Community.send_welcome)
    asyncio.run(Community.testchao.callback(cog, ctx))
    sent = spam.sent[0]
    assert sent["content"] == \
        "🛎️ <@&900> đâu rồi, ra chào bạn mới đi!"
    assert sent["allowed_mentions"].to_dict()["roles"] == [900]


def test_testchao_regular_member_blocked():
    import pytest
    from discord.ext import commands as dcommands
    from inky.common import is_staff
    guild = kyo_guild(channels=[])
    ctx = _fake_ctx(guild, FakeChannel("bot-spam"), staff=False)
    # staff_only predicate: người thường bị CheckFailure.
    checks = Community.testchao.checks
    assert checks, "testchao phải có check staff_only"
    for check in checks:
        with pytest.raises(dcommands.CheckFailure):
            asyncio.run(check(ctx))
    assert not is_staff(ctx.author)
