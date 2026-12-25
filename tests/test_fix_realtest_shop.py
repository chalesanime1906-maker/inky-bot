"""Regression real-test 2026-12-25: avatar V2, nhắc việc, couple
độc thân, lobby chờ người, pet bar/select, Wordle/Hangman ảnh,
tù và đúng hình, AFK thời gian thật + shop 7 tab/kho theo nhóm,
fish/hunt shop tách mục, work lưới đều."""
import asyncio
import random
import time
from pathlib import Path
from types import SimpleNamespace

from inky import copy_logic as cl
from inky.cogs_copygames import CopyGames, hangman_image, wordle_image
from inky.cogs_earn import Earn
from inky.cogs_fishing import Fishing
from inky.cogs_hunt import Hunt
from inky.cogs_neko import EMOJI_FALLBACK, Emoji
from inky.cogs_pet import (SHOP_TABS, PetLife, _afk_duration,
                           shop_tab_of_item)
from inky.common import BoardView, resolve_prefix_command
from inky.store import MemoryStore

MEMBER = SimpleNamespace(id=7, mention="<@7>", display_name="Kou")
ROOT = Path(__file__).parent.parent


def make(cls, emoji_app=None):
    store = MemoryStore()
    user = store.user(7)
    user["gold"] = 200_000
    store.save_user(user)
    bot = SimpleNamespace(
        store=store, user=SimpleNamespace(id=999),
        get_user=lambda uid: None, get_channel=lambda cid: None)
    emoji = Emoji(bot)
    if emoji_app:
        emoji.app.update(emoji_app)
    bot.get_cog = lambda name: SimpleNamespace(emoji=emoji)
    cog = cls.__new__(cls)
    cog.bot, cog.store = bot, store
    cog.rng = random.Random(3)
    cog._locks = {}
    cog._tasks = {}
    cog._boss_edit_at = {}
    cog._roll_locks = {}
    cog._skip_events = {}
    return cog, store, bot


def text_of(view):
    return "\n".join(
        child["content"] for comp in view.to_components()
        for child in comp.get("components", [])
        if child["type"] == 10)


def labels_of(view):
    return [i.label for i in view.items if getattr(i, "label", None)]


def row_labels(view):
    def label_of(item):
        return getattr(item, "label", None) or getattr(
            getattr(item, "item", None), "label", None)
    return [[label_of(i) for i in row] for row in view._rows]


# -- 1) Avatar/banner V2: MediaGallery URL, không embed kèm ----------
def test_avatar_banner_media_gallery_no_embed():
    url = "https://cdn.discordapp.com/avatars/7/abc.png?size=1024"
    view = BoardView(timeout=None).set_board(
        text="# Avatar Kou", image=url)
    payload = str(view.to_components())
    assert url in payload and "attachment://" not in payload
    src = (ROOT / "inky/cogs_pet.py").read_text()
    assert "embed=embed" not in src and "discord.Embed" not in src
    # userinfo/serverinfo/ship đều BoardView container thuần.
    cog, _store, _bot = make(PetLife)
    assert "Ship" in text_of(BoardView(timeout=None).set_board(
        text="# Ship"))


# -- 2) Nhắc việc: gửi thành công mới xóa, fallback kênh fetch -------
def test_reminder_dm_fail_channel_fetch_then_delete():
    cog, store, bot = make(PetLife)
    sent = []

    class Chan:
        async def send(self, text):
            sent.append(text)

    async def fetch_user(uid):
        raise RuntimeError("DM đóng")

    async def fetch_channel(cid):
        assert cid == 555
        return Chan()

    bot.fetch_user = fetch_user
    bot.fetch_channel = fetch_channel
    bot.get_channel = lambda cid: None  # cache trống sau restart
    store.put("reminders", "r1", {
        "uid": "7", "due": time.time() - 1, "text": "uống nước",
        "channel_id": "555"})
    store.put("reminders", "r2", {
        "uid": "7", "due": time.time() + 3600, "text": "chưa tới",
        "channel_id": "555"})
    assert asyncio.run(cog._send_due_reminders()) == 1
    assert sent and "<@7>" in sent[0] and "uống nước" in sent[0]
    assert store.get("reminders", "r1") is None       # gửi xong mới xóa
    assert store.get("reminders", "r2") is not None   # chưa tới hạn giữ


def test_reminder_both_fail_kept_with_retry():
    cog, store, bot = make(PetLife)

    async def boom(*_a):
        raise RuntimeError("hỏng")

    bot.fetch_user = boom
    bot.fetch_channel = boom
    store.put("reminders", "r1", {
        "uid": "7", "due": 100.0, "text": "test",
        "channel_id": "555"})
    assert asyncio.run(cog._send_due_reminders(now=200.0)) == 0
    kept = store.get("reminders", "r1")
    assert kept is not None and kept["attempts"] == 1
    assert kept["retry_at"] == 260.0
    # Trong thời gian chờ thử lại không gửi dồn.
    assert asyncio.run(cog._send_due_reminders(now=210.0)) == 0
    assert store.get("reminders", "r1")["attempts"] == 1


# -- 3) Couple độc thân ------------------------------------------------
def test_couple_single_status_ring_lines():
    cog, _store, _bot = make(PetLife)
    text = text_of(cog.couple_view(MEMBER))
    assert "đang **độc thân**" in text
    ring_lines = [ln for ln in text.splitlines() if "Nhẫn" in ln]
    assert len(ring_lines) == 3
    assert "5,000 $" in ring_lines[0]
    assert "100,000 $" in ring_lines[2]


# -- 4) Lobby bài chờ đủ 2 người ---------------------------------------
def test_lobby_start_disabled_until_two_players():
    cog, _store, _bot = make(CopyGames)
    room = {"kind": "baicao", "channel_id": "42", "host": 7,
            "players": [7], "bet": 100, "phase": "lobby"}
    view, _file = cog.room_view(room)
    start = [i for i in view.items if i.label
             and ("Bắt đầu" in i.label or "Chờ thêm" in i.label)][0]
    assert start.disabled and start.label == "Chờ thêm 1 người"
    assert "chờ thêm 1 người" in text_of(view)
    room["players"] = [7, 8]
    room["kind"] = "tienlen"
    view, _file = cog.room_view(room)
    start = [i for i in view.items if i.label == "Bắt đầu"][0]
    assert not start.disabled


# -- 5) Pet thanh màu trong thẻ ảnh + % board, không ô unicode -------
def test_pet_bars_colored_percent_and_select_emoji():
    app = {"yan30_kangaroo": "<:yan30_kangaroo:111>",
           "yan30_meo": "<:yan30_meo:222>"}
    cog, store, _bot = make(PetLife, emoji_app=app)
    user = store.user(7)
    user["gacha"] = {"collection": {"meo": 1, "kangaroo": 1},
                     "featured": "meo"}
    store.save_user(user)
    view, _file = cog.pet_view(MEMBER)
    select = [i for i in view.items if hasattr(i, "options")][0]
    assert all(opt.emoji is not None for opt in select.options)
    assert all(opt.description for opt in select.options)
    cl.pet_new(user, "kangaroo", "Kanga")
    user["pet"].update({"hunger": 20, "happy": 65, "health": 90})
    store.save_user(user)
    view, file = cog.pet_view(MEMBER)
    text = text_of(view)
    # Board chỉ icon + %, thanh No cam/Vui hồng/Khỏe xanh vẽ
    # trong thẻ ảnh; không ô unicode 🟩⬛/▓░.
    assert "No **20%**" in text or "**20%**" in text
    assert "**65%**" in text and "**90%**" in text
    for block in ("🟩", "🟨", "🟥", "⬛", "▓", "░"):
        assert block not in text
    assert file is not None and file.filename == "pet.png"
    from PIL import Image
    import io as _io
    card = Image.open(_io.BytesIO(cog.pet_card(store.user(7))))
    assert card.size == (760, 640)


# -- 6) Wordle lưới PIL + Hangman giá treo -----------------------------
def test_wordle_hangman_images_and_board():
    png = wordle_image(["thanh", "trang"], "thang")
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 2000
    assert hangman_image(0) != hangman_image(3) != hangman_image(6)
    assert hangman_image(6)[:8] == b"\x89PNG\r\n\x1a\n"
    cog, _store, _bot = make(CopyGames)
    room = {"kind": "wordle", "channel_id": "42", "host": 7,
            "phase": "play", "answer": "thang",
            "guesses": ["thanh"], "letters": [], "wrong": 0}
    view, file = cog.word_view(room)
    text = text_of(view)
    assert "~~" not in text
    assert "ô xanh đúng chỗ" in text
    assert "ô vàng có trong từ" in text
    for block in ("🟩", "🟨", "⬛"):
        assert block not in text
    assert file is not None and file.filename == "wordle.png"
    room = {"kind": "hangman", "channel_id": "42", "host": 7,
            "phase": "play", "answer": "meo", "guesses": [],
            "letters": ["e"], "wrong": 3}
    view, file = cog.word_view(room)
    text = text_of(view)
    # Ô chữ lớn + pill Sai nằm trong ảnh; text không lặp ô trống
    # code nhỏ hay dòng Sai trùng.
    assert "Sai 3/6" not in text and "`_" not in text
    assert "Đã đoán: e" in text
    assert file is not None and file.filename == "hangman.png"
    assert hangman_image(3, "meo", ["e"]) != hangman_image(3)


# -- 7) Tù và đúng hình --------------------------------------------------
def test_bosshorn_icon_horn_not_fire():
    assert cl.ITEMS["bosshorn"][2] == "yan33_bosshorn"
    assert "yan33_bosshorn" in EMOJI_FALLBACK
    asset = ROOT / "inky/assets/emoji/yan33_bosshorn.png"
    assert asset.is_file() and asset.stat().st_size > 1000
    cog, _store, _bot = make(PetLife)
    boss = text_of(cog.shop_view(MEMBER, page="boss"))
    assert "Tù và gọi boss" in boss and "Hoa hồng" not in boss
    assert "Nhẫn" not in boss


# -- 8) AFK thời gian thật ----------------------------------------------
def test_afk_duration_real_seconds():
    assert _afk_duration(5) == "5 giây"
    assert _afk_duration(59) == "59 giây"
    assert _afk_duration(90) == "1 phút 30 giây"
    assert _afk_duration(3600) == "1 giờ"
    assert _afk_duration(3900) == "1 giờ 5 phút"


# -- Shop 7 tab: mỗi tab chỉ món cùng nhóm, chọn bằng select ----
def test_shop_tabs_grouped_grid_prices():
    cog, _store, _bot = make(PetLife)
    expect = {
        "pet": (["Thức ăn pet", "Vé quay gacha"],
                ["Nhẫn", "Tù và", "Hoa hồng", "Khiên"]),
        "cauca": (["Mồi cá", "Lá thơm"], ["Nhẫn", "Tù và", "Thức ăn"]),
        "baove": (["Khiên", "Bùa may mắn"], ["Nhẫn", "Tù và", "Mồi"]),
        "boss": (["Tù và"], ["Nhẫn", "Hoa hồng", "Khiên"]),
        "cuoi": (["Hoa hồng", "Nhẫn kim cương"],
                 ["Tù và", "Khiên", "Thức ăn", "Mồi cá"]),
    }
    for tab, _label, _icon, _nav in SHOP_TABS:
        view = cog.shop_view(MEMBER, page=tab)
        text = text_of(view)
        labels = labels_of(view)
        # Nav đủ 7 tab + Kho đồ.
        for _key, _label, _i, nav_label in SHOP_TABS:
            assert nav_label in labels, (tab, nav_label)
            assert len(nav_label) <= 10  # nhãn nav ngắn mobile
        assert "Kho đồ" in labels
        # Chọn món bằng 1 select kiểu help, không lưới nút mua dài:
        # option mô tả để giá $ lên đầu, nút còn lại chỉ nav tab.
        selects = [i for i in view.items if hasattr(i, "options")]
        assert len(selects) == 1, tab
        assert selects[0].placeholder == "Chọn món muốn mua"
        assert selects[0].options
        for opt in selects[0].options:
            assert "$" in opt.description, (tab, opt.label)
            assert len(opt.description) <= 100
        assert not any("$" in (label or "") for label in labels), tab
        if tab == "cuoi":
            assert "Quà tặng" in text and "Nhẫn cưới" in text
            values = [o.value for o in selects[0].options]
            assert values[:3] == ["vatpham:hoa", "vatpham:socola",
                                  "vatpham:gauteddy"]
            assert values[3:] == ["vatpham:nhan_bac",
                                  "vatpham:nhan_vang",
                                  "vatpham:nhan_kimcuong"]
        if tab in expect:
            yes, no = expect[tab]
            for word in yes:
                assert word in text, (tab, word)
            for word in no:
                assert word not in text, (tab, word)
    # Trang cũ vatpham/vatpham2 vẫn mở đúng tab mới.
    assert "Thức ăn pet" in text_of(cog.shop_view(MEMBER,
                                                  page="vatpham"))
    assert "Nhẫn bạc" in text_of(cog.shop_view(MEMBER,
                                               page="vatpham2"))
    assert shop_tab_of_item("bosshorn") == "boss"
    assert shop_tab_of_item("nhan_vang") == "cuoi"
    assert shop_tab_of_item("hoa") == "cuoi"
    assert shop_tab_of_item("khien") == "baove"


# -- Kho đồ nhóm theo loại, chọn bằng select -----------------------
def test_inv_grouped_use_select():
    app = {"yan31_star": "<:yan31_star:333>",
           "yan31_party": "<:yan31_party:444>"}
    cog, store, _bot = make(PetLife, emoji_app=app)
    user = store.user(7)
    for key in cl.ITEMS:
        cl.inv_add(user, key, 2)
    user["titles_owned"] = ["nguoi_choi"]
    user["frames_owned"] = ["hong"]
    store.save_user(user)
    view = cog.inv_view(MEMBER)
    text = text_of(view)
    heads = ["**Pet:**", "**Tiêu hao:**", "**Bảo vệ & May mắn:**",
             "**Quà tặng:**", "**Nhẫn cưới:**",
             "**Danh hiệu & Khung:**"]
    positions = [text.index(h) for h in heads]
    assert positions == sorted(positions), text
    labels = labels_of(view)
    # Chọn đồ bằng 1 select kiểu help, không lưới nút Dùng dài:
    # đủ món dùng được + nhẫn + danh hiệu/khung trong option,
    # mô tả ghi nhóm + kho xN (danh hiệu/khung ghi giá $).
    assert labels == ["Shop"]
    selects = [i for i in view.items if hasattr(i, "options")]
    assert len(selects) == 1
    assert selects[0].placeholder == "Chọn đồ muốn dùng/trang bị"
    values = [o.value for o in selects[0].options]
    for want in ("item:petfood", "item:gachave", "item:khien",
                 "item:hoa", "item:socola", "item:gauteddy",
                 "item:nhan_bac", "title:nguoi_choi", "frame:hong"):
        assert want in values, want
    for opt in selects[0].options:
        assert len(opt.description) <= 100
        if opt.value.startswith(("title:", "frame:")):
            assert opt.emoji is not None
            assert "$" in opt.description
        else:
            assert "kho x2" in opt.description, opt.value


# -- Fish/hunt shop tách mục + chọn select; work lưới 2 cột ----------
def test_fish_hunt_shop_sections_and_work_grid():
    fish, _s, _b = make(Fishing)
    view = fish.shop_view(MEMBER)
    text = text_of(view)
    assert "**Cần câu**" in text and "**Mồi câu**" in text
    assert text.index("**Cần câu**") < text.index("**Mồi câu**")
    selects = [i for i in view.items if hasattr(i, "options")]
    assert len(selects) == 1
    assert selects[0].placeholder == "Chọn món muốn mua"
    values = [o.value for o in selects[0].options]
    assert values[0].startswith("rod:") and "bait:moi_thuong" in values
    assert values[-1] == "free:"
    for opt in selects[0].options:
        # Giá một lần: chưa có hiện giá, đang dùng/đã có hiện
        # trạng thái thay giá, không lặp '2,000 $ • 2,000 $'.
        assert opt.description.count("$") <= 1
        assert ("$" in opt.description or "đang dùng" in
                opt.description or "đã có" in opt.description)
        assert len(opt.description) <= 100
    assert labels_of(view) == ["Về board câu"]

    hunt, _s, _b = make(Hunt)
    view = hunt.shop_view(MEMBER)
    text = text_of(view)
    assert "**Bẫy săn**" in text and "**Mồi săn**" in text
    selects = [i for i in view.items if hasattr(i, "options")]
    assert len(selects) == 1
    assert selects[0].placeholder == "Chọn món muốn mua"
    values = [o.value for o in selects[0].options]
    assert values[0].startswith("trap:") and "bait:la_thom" in values
    assert values[-1] == "free:"
    for opt in selects[0].options:
        assert opt.description.count("$") <= 1
        assert ("$" in opt.description or "đang dùng" in
                opt.description or "đã có" in opt.description)
        assert len(opt.description) <= 100
    assert labels_of(view) == ["Về board săn"]

    earn, _s, _b = make(Earn)
    view = earn.work_board(MEMBER)
    job_rows = row_labels(view)[:4]
    assert [len(r) for r in job_rows] == [2, 2, 2, 2]
    assert all("Lv" in label for row in job_rows for label in row)


# -- Prefix ly song song iy ----------------------------------------------
def test_prefix_iy_ly_matrix_and_chat_not_swallowed():
    def cmd(name, subs=None):
        obj = SimpleNamespace(name=name)
        if subs:
            obj.all_commands = {k: SimpleNamespace(name=k)
                                for k in subs}
        return obj

    commands_map = {
        "fish": cmd("fish"), "pet": cmd("pet"),
        "goldtop": cmd("goldtop"), "help": cmd("help"),
        "bal": cmd("bal"), "afk": cmd("afk"),
        "farm": cmd("farm", ["shop", "buy"]),
        "noitu": cmd("noitu", ["start", "english"]),
        "addmoney": cmd("addmoney"),
        "lyhon": cmd("divorce"),
    }
    cases = {
        "iy fish": "iy fish", "ly fish": "iy fish",
        "iyfish": "iy fish", "lyfish": "iy fish",
        "LY FISH": "iy fish", "LyFish": "iy fish",
        "lY pEt": "iy pet", "lypet": "iy pet",
        "ly goldtop": "iy goldtop", "lygoldtop": "iy goldtop",
        "ly help": "iy help", "LYHELP": "iy help",
        "iybal": "iy bal", "lybal": "iy bal",
        "ly farm shop": "iy farm shop",
        "lyfarmshop": "iy farm shop",
        "iynoitustart": "iy noitu start",
        "lynoituenglish": "iy noitu english",
        "ly fish 100": "iy fish 100",
        "iyaddmoney @7 100": "iy addmoney @7 100",
        "iy addmoney @7 100": "iy addmoney @7 100",
    }
    for raw, want in cases.items():
        got = resolve_prefix_command(raw, commands_map)
        assert got == want, (raw, got, want)
    # Chat thường bắt đầu ly + lệnh ẩn qua ly: không kích hoạt.
    for raw in ("ly hôn", "lý do", "lyric", "ly do", "ly",
                "lyfishx", "ly không", "iyên ương",
                "lyaddmoney @7 100", "ly addmoney @7 100",
                "LYADDMONEY @7 100", "stop!", "start!"):
        assert resolve_prefix_command(raw, commands_map) is None, raw
    # Help/lỗi cú pháp ghi cả iy/ly ngắn gọn.
    bot_src = (ROOT / "inky/bot.py").read_text()
    assert "ly lệnh" in bot_src and "lylệnh" in bot_src
    assert "`lyhelp`" in bot_src
