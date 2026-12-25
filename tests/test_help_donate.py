"""Help chính gắn thẻ QR donate dưới mục Donate + ack select ngay."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from inky.bot import DONATE_CARD, HelpView, donate_embed, help_home_embed


def _texts(view):
    out = []
    for comp in view.to_components():
        for child in comp.get("components", []):
            if child["type"] == 10:
                out.append(child["content"])
    return out


def _kinds(view):
    return [c["type"] for c in view.to_components()[0]["components"]]


class _Resp:
    def __init__(self, events):
        self.events = events

    def is_done(self):
        return "defer" in self.events or any(
            isinstance(e, tuple) and e[0] == "edit"
            for e in self.events)

    async def defer(self, **kw):
        self.events.append("defer")

    async def edit_message(self, **kwargs):
        self.events.append(("edit", kwargs.get("attachments"),
                            _texts(kwargs["view"])[0]
                            .splitlines()[0]))
        return SimpleNamespace(resource=SimpleNamespace(
            attachments=[], components=[]))


def _run(select, inter):
    async def main():
        await select.callback(inter)
        import inky.bot as botmod
        if botmod._DONATE_LEARN_TASKS:
            await asyncio.gather(*botmod._DONATE_LEARN_TASKS)
    asyncio.run(main())


def _interaction(events, value):
    return SimpleNamespace(
        user=SimpleNamespace(id=999), data={"values": [value]},
        response=_Resp(events),
        message=SimpleNamespace(
            id=777,
            attachments=[SimpleNamespace(
                filename="donate_card.png", url="")],
            components=[]),
        followup=SimpleNamespace(
            send=lambda *a, **k: asyncio.sleep(0)))


def test_help_home_qr_under_donate_before_select():
    view = HelpView()
    kinds = _kinds(view)
    # TextDisplay(s) -> MediaGallery(12) -> Separator(14) -> select(1)
    assert kinds.index(12) < kinds.index(14) < kinds.index(1)
    assert kinds[-1] == 1
    text = "\n".join(_texts(view))
    order = [text.index(x) for x in (
        "Hướng dẫn sử dụng BOT", "Chọn một mục trợ giúp",
        "**Invite**", "Mời Inky vào server", "**Hỗ trợ**",
        "Động Yan của Inky", "**Donate**", "VietQR/Napas 247")]
    assert order == sorted(order), text
    assert "Chưa mở donate" not in text
    gallery = [c for c in view.to_components()[0]["components"]
               if c["type"] == 12][0]
    assert "donate_card.png" in str(gallery)
    select = view.items[0]
    assert select.options[0].value == "home"
    assert "Donate" in select.options[0].label


def test_help_select_one_edit_request_and_attachment_switch():
    view = HelpView()
    select = view.items[0]
    events = []
    _run(select, _interaction(events, "gold"))
    # Đúng một request edit_message (ack+edit), không defer riêng;
    # sang mục khác gỡ attachment QR đang có trên tin.
    assert len(events) == 1
    assert events[0][0] == "edit" and events[0][1] == []
    assert "Hướng dẫn kiếm Đô" in events[0][2]
    # Quay lại trang chính: gắn lại đúng file thẻ QR.
    events = []
    _run(select, _interaction(events, "home"))
    assert len(events) == 1
    files = events[0][1]
    assert len(files) == 1 and files[0].filename == "donate_card.png"
    assert "Hướng dẫn sử dụng BOT" in events[0][2]
    assert 12 in _kinds(view)


def test_help_select_duplicate_dispatch_no_second_edit():
    view = HelpView()
    select = view.items[0]
    events = [("edit", [], "đã sửa")]  # dispatch đầu đã trả lời
    _run(select, _interaction(events, "gold"))
    assert events == [("edit", [], "đã sửa")]


def test_donate_board_and_card_asset_qr_pixels():
    view = HelpView(initial="donate")
    assert 12 in _kinds(view)
    assert "Ủng hộ Inky" in "\n".join(_texts(view))
    assert "VietQR/Napas 247" in donate_embed().description
    assert DONATE_CARD.exists()
    card = Image.open(DONATE_CARD)
    assert card.size == (900, 1180)
    # Vùng QR trong thẻ là crop nguyên pixel từ ảnh Kou cấp
    # (module bbox 107,147-682,722), không resize/vẽ lại.
    src = Path.home() / "workspace/user/files/10967_21_xcpj.png"
    if src.exists():
        orig_qr = Image.open(src).convert("RGB").crop((107, 147, 682, 722))
        card_qr = card.convert("RGB").crop((162, 294, 737, 869))
        assert list(orig_qr.getdata()) == list(card_qr.getdata())


def test_donate_command_registered():
    from inky.bot import build_bot
    bot = build_bot()
    cmd = bot.get_command("donate")
    assert cmd is not None and "ungho" in cmd.aliases
    assert bot.get_command("help") is not None


def test_ticket_and_farm_select_ack_before_heavy_work():
    from inky.cogs_community import TicketSelect
    from inky.cogs_games import FarmSelect
    events = []

    class TicketCog:
        async def open_ticket(self, interaction, kind):
            events.append(("open", kind,
                           interaction.response.is_done()))

    sel = TicketSelect(TicketCog())
    sel._values = ["support"]
    inter = SimpleNamespace(response=_Resp(events))
    asyncio.run(sel.callback(inter))
    assert events == ["defer", ("open", "support", True)]

    events = []

    class FarmCog:
        async def _ack(self, interaction, ephemeral=False):
            events.append("ack")

        async def _ephemeral(self, interaction, text):
            events.append(("eph", text))

        async def farm_button(self, interaction, action, value=None):
            events.append(("farm", action, value))

    farm_sel = FarmSelect(42, "plant", [], "Chọn")
    inter = SimpleNamespace(
        user=SimpleNamespace(id=42), data={"values": ["lua"]},
        client=SimpleNamespace(get_cog=lambda name: FarmCog()))
    asyncio.run(farm_sel.callback(inter))
    assert events == ["ack", ("farm", "plant", "lua")]


def test_help_categories_no_unicode_emoji():
    # Mục Minigame từng lọt 💥🐎🐇🐢🦊🐼🐸: token {em:...} phải
    # thành emoji custom, chưa gắn thì bỏ — mọi mục sạch unicode.
    from inky.bot import HELP_CATEGORIES, help_category_embed
    fake = lambda name, guild=None: f"<:{name}:1>"
    for key, label, desc, _body in HELP_CATEGORIES:
        for emoji in (fake, None):
            text = help_category_embed(key, emoji).description
            bad = [c for c in text if ord(c) >= 0x1F000
                   or c in "💥⭐✨❌⭕⚔️🏳️"]
            assert not bad, (key, bad, text)
            assert "{em:" not in text
        assert not [c for c in label + desc if ord(c) >= 0x1F000]
    mini = help_category_embed("minigame", fake).description
    for name in ("yan18_boom", "yan18_horse", "yan19_rabbit",
                 "yan25_rua", "yan25_cao", "yan29_gau_truc",
                 "yan25_ech"):
        assert f"<:{name}:1>" in mini


def test_help_home_qr_cdn_cache_no_reupload():
    # Quay Trang chính dùng URL CDN còn hạn, không upload lại file;
    # URL hết hạn thì quay về attachment + file.
    import time as _time
    import inky.bot as botmod
    url = ("https://cdn.discordapp.com/attachments/1/2/"
           f"donate_card.png?ex={int(_time.time()) + 3600:x}&is=1&hm=x")
    old = dict(botmod._DONATE_CDN)
    try:
        botmod._DONATE_CDN.update(url=None, expires=0.0)
        botmod._remember_donate_url(SimpleNamespace(attachments=[
            SimpleNamespace(filename="donate_card.png", url=url)]))
        view = HelpView()
        assert view.donate_files == []
        assert url in str(view.to_components())
        events = []
        _run(view.items[0], _interaction(events, "home"))
        # CDN cache + tin hiện tại còn attachment cũ: gỡ file cũ,
        # không upload file mới.
        assert events[0][1] == []
        botmod._DONATE_CDN["expires"] = _time.time() - 1
        image, files = botmod.donate_image()
        assert image == "donate_card.png"
        assert len(files) == 1 and files[0].filename == image
    finally:
        botmod._DONATE_CDN.update(old)
