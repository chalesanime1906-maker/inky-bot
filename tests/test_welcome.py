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
        display_name="Savi", mention="<@123>", guild=guild,
        display_avatar=SimpleNamespace(url="https://example.com/a.png"))
    asyncio.run(Community.on_member_join(SimpleNamespace(), member))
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
