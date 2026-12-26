"""Chọn đồ bằng select kiểu help (shop/kho/cá/săn) + xác nhận
Mua/Hủy + /goiy owner vô hạn, người khác 5 lần/ngày, cooldown 2 giây."""
import asyncio
import random
from types import SimpleNamespace

from inky import copy_logic as cl
from inky.cogs_fishing import Fishing
from inky.cogs_hunt import Hunt
from inky.cogs_neko import Neko, Emoji
from inky.cogs_pet import SHOP_TABS, PetLife
from inky.store import MemoryStore

MEMBER = SimpleNamespace(id=7, mention="<@7>", display_name="Kou")
OTHER = SimpleNamespace(id=8, mention="<@8>", display_name="Khác")


def make(cls, gold=200_000, emoji_app=None):
    store = MemoryStore()
    user = store.user(7)
    user["gold"] = gold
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
    cog._goiy_locks = {}
    cog._goiy_until = {}
    return cog, store


def text_of(view):
    return "\n".join(
        child["content"] for comp in view.to_components()
        for child in comp.get("components", [])
        if child["type"] == 10)


def selects_of(view):
    return [i for i in view.items if hasattr(i, "options")]


def buttons_of(view):
    return [i for i in view.items if getattr(i, "label", None)]


def custom_ids(view):
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("custom_id"):
                found.append(node["custom_id"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(view.to_components())
    return found


class FakeInteraction:
    def __init__(self, user=MEMBER):
        self.user = user
        self.guild = None
        self.channel = None
        self.edited = []
        self.sent = []
        outer = self

        class Resp:
            def is_done(self):
                return True

            async def send_message(self, msg, ephemeral=False):
                outer.sent.append((msg, ephemeral))

        class Follow:
            async def send(self, msg=None, **kwargs):
                outer.sent.append((msg, kwargs.get("ephemeral")))

        self.response = Resp()
        self.followup = Follow()

    async def edit_original_response(self, **kwargs):
        self.edited.append(kwargs)


# -- Shop chính: select + xác nhận mua/hủy/đã sở hữu/thiếu $ ----------
def test_shop_select_confirm_buy_cancel():
    app = {f"yan32_ring_{k}": f"<:yan32_ring_{k}:1>"
           for k in ("silver", "gold", "diamond")}
    cog, store = make(PetLife, gold=1_000, emoji_app=app)

    # Tab danh hiệu: 1 select, option giá đầu mô tả, không nút mua.
    view = cog.shop_view(MEMBER, page="danhhieu")
    selects = selects_of(view)
    assert len(selects) == 1
    assert selects[0].placeholder == "Chọn món muốn mua"
    assert [o.value for o in selects[0].options] == [
        f"danhhieu:{k}" for k in cl.TITLES]
    assert selects[0].options[0].description.startswith("2,000 $")
    assert not any("$" in (b.label or "") for b in buttons_of(view))

    # Tab cưới: nhẫn option emoji nhẫn riêng từng bậc.
    view = cog.shop_view(MEMBER, page="cuoi")
    ring_opts = selects_of(view)[0].options[3:]
    assert [str(o.emoji) for o in ring_opts] == [
        "<:yan32_ring_silver:1>", "<:yan32_ring_gold:1>",
        "<:yan32_ring_diamond:1>"]

    # Chọn món rẻ -> board xác nhận giá/số dư + Mua ngay/Hủy.
    inter = FakeInteraction()
    asyncio.run(cog.handle_select(inter, 7, "shopbuy",
                                  "vatpham:petfood"))
    confirm = inter.edited[-1]["view"]
    assert "Thức ăn pet" in text_of(confirm)
    assert "120 $" in text_of(confirm)
    assert "1,000 $" in text_of(confirm)
    labels = [b.label for b in buttons_of(confirm)]
    assert labels == ["Mua ngay • 120 $", "Hủy"]

    # Hủy -> về đúng tab Pet, chưa trừ tiền.
    inter = FakeInteraction()
    asyncio.run(cog.handle(inter, 7, "shopp", "pet"))
    back = inter.edited[-1]["view"]
    assert "Shop • Pet" in text_of(back)
    assert store.user(7)["gold"] == 1_000

    # Mua ngay -> trừ đúng giá, vào kho, ở lại tab Pet.
    inter = FakeInteraction()
    asyncio.run(cog.handle(inter, 7, "buy", "vatpham-petfood"))
    assert store.user(7)["gold"] == 880
    assert cl.inv_of(store.user(7))["petfood"] == 1
    assert "Shop • Pet" in text_of(inter.edited[-1]["view"])

    # Người khác bấm select board người mua -> chặn ephemeral.
    inter = FakeInteraction(user=OTHER)
    asyncio.run(cog.handle_select(inter, 7, "shopbuy",
                                  "vatpham:petfood"))
    assert inter.edited == []
    assert inter.sent and inter.sent[0][1] is True


def test_shop_owned_and_insufficient_confirm():
    cog, store = make(PetLife, gold=10)
    user = store.user(7)
    user["titles_owned"] = ["nguoi_choi", "cao_thu"]
    user["equipped_title"] = "nguoi_choi"
    store.save_user(user)

    view = cog.shop_view(MEMBER, page="danhhieu")
    descs = {o.value: o.description
             for o in selects_of(view)[0].options}
    assert descs["danhhieu:nguoi_choi"].startswith("đang trang bị")
    assert descs["danhhieu:cao_thu"].startswith("đã sở hữu")

    # Đang trang bị: nút Trang bị khóa.
    confirm = cog.shop_confirm_view(MEMBER, None, "danhhieu",
                                    "nguoi_choi")
    main = buttons_of(confirm)[0]
    assert main.label == "Trang bị ngay" and main.disabled

    # Đã sở hữu chưa trang bị: bấm Trang bị ngay đổi danh hiệu.
    inter = FakeInteraction()
    asyncio.run(cog.handle(inter, 7, "equipshop",
                           "danhhieu-cao_thu"))
    assert store.user(7)["equipped_title"] == "cao_thu"

    # Thiếu $: Mua ngay khóa + ghi số thiếu, không trừ tiền.
    confirm = cog.shop_confirm_view(MEMBER, None, "danhhieu",
                                    "than_thu_su")
    main = buttons_of(confirm)[0]
    assert main.disabled and "Thiếu **499,990 $**" in text_of(confirm)
    assert store.user(7)["gold"] == 10


# -- Kho đồ: 1 select dùng/trang bị + xác nhận -------------------------
def test_inv_select_confirm_use_equip_ring():
    cog, store = make(PetLife)
    user = store.user(7)
    cl.inv_add(user, "petfood", 2)
    cl.inv_add(user, "nhan_bac", 1)
    user["titles_owned"] = ["nguoi_choi"]
    store.save_user(user)

    view = cog.inv_view(MEMBER)
    selects = selects_of(view)
    assert len(selects) == 1
    assert selects[0].placeholder == "Chọn đồ muốn dùng/trang bị"
    values = [o.value for o in selects[0].options]
    assert values == ["item:petfood", "item:nhan_bac",
                      "title:nguoi_choi"]
    assert "kho x2" in selects[0].options[0].description

    # Chọn thức ăn -> xác nhận Dùng ngay/Hủy -> dùng thật trừ kho.
    inter = FakeInteraction()
    asyncio.run(cog.handle_select(inter, 7, "invuse", "item:petfood"))
    confirm = inter.edited[-1]["view"]
    assert [b.label for b in buttons_of(confirm)] == ["Dùng ngay",
                                                      "Hủy"]
    # Chưa có pet nên dùng lỗi, kho giữ nguyên (không trừ oan).
    inter = FakeInteraction()
    asyncio.run(cog.handle(inter, 7, "use", "petfood"))
    assert cl.inv_of(store.user(7))["petfood"] == 2

    # Nhẫn: nút Dùng khóa, chỉ đường cầu hôn.
    confirm = cog.inv_confirm_view(MEMBER, None, "item", "nhan_bac")
    assert buttons_of(confirm)[0].disabled
    assert "iymarry @người" in text_of(confirm)

    # Danh hiệu: Trang bị ngay qua xác nhận kho.
    inter = FakeInteraction()
    asyncio.run(cog.handle(inter, 7, "equipinv",
                           "danhhieu-nguoi_choi"))
    assert store.user(7)["equipped_title"] == "nguoi_choi"
    assert "Kho đồ" in text_of(inter.edited[-1]["view"])


# -- Shop cá/săn: select + xác nhận, cần/bẫy đã có ---------------------
def test_fish_hunt_shop_select_confirm_buy():
    fish, store = make(Fishing, gold=5_000)
    view = fish.shop_view(MEMBER)
    selects = selects_of(view)
    assert len(selects) == 1
    assert selects[0].placeholder == "Chọn món muốn mua"
    descs = {o.value: o.description for o in selects[0].options}
    assert descs["rod:tre"].startswith("Cần câu • đang dùng")
    assert "2,000 $" in descs["rod:go"]
    assert descs["free:"].startswith("Mồi câu • 0 $")

    # Cần đang dùng: xác nhận khóa nút.
    confirm = fish.shop_confirm_view(MEMBER, None, "rod", "tre")
    assert buttons_of(confirm)[0].disabled
    assert buttons_of(confirm)[0].label == "Đang dùng"

    # Chọn cần gỗ -> xác nhận -> mua thật, ở lại shop.
    inter = FakeInteraction()
    asyncio.run(fish.handle_select(inter, 7, "shopbuy", "rod:go"))
    confirm = inter.edited[-1]["view"]
    assert [b.label for b in buttons_of(confirm)] == [
        "Mua ngay • 2,000 $", "Hủy"]
    inter = FakeInteraction()
    asyncio.run(fish.handle(inter, 7, "buyrod", "go"))
    assert store.user(7)["gold"] == 3_000
    assert "Shop Cần & Mồi" in text_of(inter.edited[-1]["view"])

    # Hủy xác nhận mồi -> về shop, không trừ tiền.
    inter = FakeInteraction()
    asyncio.run(fish.handle(inter, 7, "shop", ""))
    assert "Shop Cần & Mồi" in text_of(inter.edited[-1]["view"])
    assert store.user(7)["gold"] == 3_000

    hunt, store = make(Hunt, gold=5_000)
    view = hunt.shop_view(MEMBER)
    selects = selects_of(view)
    assert len(selects) == 1
    descs = {o.value: o.description for o in selects[0].options}
    assert descs["trap:go"].startswith("Bẫy săn • đang dùng")
    assert "3,000 $" in descs["trap:sat"]
    confirm = hunt.shop_confirm_view(MEMBER, None, "trap", "sat")
    assert [b.label for b in buttons_of(confirm)] == [
        "Mua ngay • 3,000 $", "Hủy"]
    inter = FakeInteraction()
    asyncio.run(hunt.handle(inter, 7, "buytrap", "sat"))
    assert store.user(7)["gold"] == 2_000
    assert "Shop Bẫy & Mồi" in text_of(inter.edited[-1]["view"])


def test_shop_board_custom_ids_unique():
    cog, store = make(PetLife)
    user = store.user(7)
    for key in cl.ITEMS:
        cl.inv_add(user, key, 1)
    user["titles_owned"] = list(cl.TITLES)
    user["frames_owned"] = list(cl.FRAMES)
    store.save_user(user)
    views = [cog.shop_view(MEMBER, page=tab)
             for tab, *_ in SHOP_TABS]
    views.append(cog.inv_view(MEMBER))
    views.append(cog.shop_confirm_view(MEMBER, None, "vatpham",
                                       "nhan_vang"))
    fish, _ = make(Fishing)
    hunt, _ = make(Hunt)
    views += [fish.shop_view(MEMBER), hunt.shop_view(MEMBER),
              fish.shop_confirm_view(MEMBER, None, "bait",
                                     "moi_thuong"),
              hunt.shop_confirm_view(MEMBER, None, "free", "")]
    for view in views:
        ids = custom_ids(view)
        assert len(ids) == len(set(ids)), ids


# -- /goiy: owner vô hạn, người khác 5 lần/ngày ------------------------
OWNER_ID = 1377196723998556271


def test_goiy_owner_unlimited_others_limit_5():
    cog, store = make(Neko)
    # Lỗi cú pháp + cụt đường không kích hoạt cooldown/trừ lượt.
    for uid in (OWNER_ID, 7):
        assert cog._goiy_use(uid, "hai từ", today="2026-12-25",
                             now=100)[2] == "syntax"
        assert cog._goiy_use(uid, "xyzabc", today="2026-12-25",
                             now=100)[2] == "noword"

    # Owner dữ liệu cũ đã dùng hết 5 hôm nay: dùng tiếp ngay,
    # count bị xóa, seen cũ vẫn giữ để tránh lặp từ.
    owner = store.user(OWNER_ID)
    owner["goiy"] = {"date": "2026-12-25", "count": 5,
                     "seen": {"cá": ["cá sộp"]}}
    store.save_user(owner)
    words = []
    for i in range(10):
        word, left, error = cog._goiy_use(
            OWNER_ID, "cá", today="2026-12-25", now=100 + i * 2.1)
        assert word and left is None and error is None
        words.append(word)
    assert len(set(words)) == 10 and "cá sộp" not in words
    state = store.user(OWNER_ID)["goiy"]
    assert "count" not in state and len(state["seen"]["cá"]) == 11
    # Owner vẫn cooldown chống spam 2 giây.
    word, wait, error = cog._goiy_use(
        OWNER_ID, "cá", today="2026-12-25", now=100 + 9 * 2.1 + 0.5)
    assert word is None and error == "cooldown" and 0 < wait <= 2

    # Người khác: đúng 5 lần, còn X/5 giảm dần, lần 6 chặn limit.
    lefts = []
    for i in range(5):
        word, left, error = cog._goiy_use(
            7, "cá", today="2026-12-25", now=200 + i * 2.1)
        assert word and error is None
        lefts.append(left)
    assert lefts == [4, 3, 2, 1, 0]
    assert cog._goiy_use(7, "cá", today="2026-12-25",
                         now=200 + 5 * 2.1) == (None, 0, "limit")
    assert store.user(7)["goiy"]["count"] == 5
    # Qua ngày người khác reset lượt + seen.
    word, left, error = cog._goiy_use(
        7, "cá", today="2026-12-26", now=300)
    assert word and left == 4 and error is None
    assert len(store.user(7)["goiy"]["seen"]["cá"]) == 1

    # Help công khai giữ 5 lần/ngày, không quảng bá owner vô hạn.
    from inky.bot import HELP_CATEGORIES
    help_text = "\n".join(body for *_x, body in HELP_CATEGORIES)
    assert "tối đa 5 lần/ngày" in help_text
    assert "không giới hạn" not in help_text
    assert "5 lần/ngày" in Neko.goiy.description
    assert "không giới hạn" not in Neko.goiy.description


def test_goiy_command_messages_owner_vs_others():
    cog, store = make(Neko)
    sent = []

    class Ctx:
        interaction = None

        def __init__(self, uid):
            self.author = SimpleNamespace(id=uid)

        async def send(self, msg, ephemeral=False):
            sent.append(msg)

    # Owner: không hiện còn lượt.
    asyncio.run(Neko.goiy.callback(cog, Ctx(OWNER_ID), "cá"))
    assert sent[-1].startswith("Âm **cá**:") and "/5" not in sent[-1]
    # Người khác: hiện Còn 4/5.
    asyncio.run(Neko.goiy.callback(cog, Ctx(7), "cá"))
    assert "Còn 4/5 lượt gợi ý hôm nay." in sent[-1]
    # Spam song song người khác: 1 qua (đã dùng 1, còn 3/5),
    # còn lại cooldown, không vượt trần/đếm đôi.
    sent.clear()
    cog._goiy_until.pop(7, None)

    async def run_all():
        await asyncio.gather(*[
            Neko.goiy.callback(cog, Ctx(7), "cá") for _ in range(10)])

    asyncio.run(run_all())
    ok = [m for m in sent if "Còn 3/5" in m]
    cooling = [m for m in sent if m.startswith("Chờ ")]
    assert len(ok) == 1 and len(cooling) == 9
    assert store.user(7)["goiy"]["count"] == 2
    # Hết lượt: tin báo reset rõ.
    user = store.user(7)
    user["goiy"]["count"] = 5
    store.save_user(user)
    cog._goiy_until.pop(7, None)
    asyncio.run(Neko.goiy.callback(cog, Ctx(7), "cá"))
    assert sent[-1].startswith("Hết 5 lượt gợi ý hôm nay rồi")


# -- Pet đổi qua lại giữ stats từng loài + migrate dữ liệu cũ ----------
def test_pet_switch_restores_per_species_state():
    cog, store = make(PetLife)
    user = store.user(7)
    user["gacha"] = {"collection": {"meo": 1, "kangaroo": 1},
                     "featured": "meo"}
    # Pet cũ kiểu legacy chỉ có user["pet"], chưa có pets/pet_active.
    user["pet"] = {"slug": "meo", "name": "Miu", "xp": 250,
                   "hunger": 33, "happy": 44, "health": 55,
                   "last_ts": 9999999999, "wins": 7, "losses": 2,
                   "last_play": 0, "food_date": "", "food_claimed": 0}
    store.save_user(user)

    # Migrate không mất stats, pet_state vẫn là Miu.
    migrated = store.user(7)
    pet = cl.pet_state(migrated)
    store.save_user(migrated)
    assert pet["name"] == "Miu" and pet["xp"] == 250
    assert store.user(7)["pets"]["meo"]["wins"] == 7

    # Đổi sang kangaroo nuôi mới, cho stats riêng.
    inter = FakeInteraction()
    asyncio.run(cog.handle_select(inter, 7, "petpick", "kangaroo"))
    user = store.user(7)
    assert user["pet_active"] == "kangaroo"
    user["pet"].update({"name": "Kanga", "xp": 40, "hunger": 90,
                        "happy": 91, "health": 92, "wins": 1,
                        "losses": 0})
    store.save_user(user)

    # Picker Đổi pet không xóa pet đang nuôi, option ghi stats đã lưu.
    view, _file = cog.pet_view(MEMBER, picker=True)
    assert "Đổi pet" in text_of(view)
    assert store.user(7)["pet_active"] == "kangaroo"
    descs = {o.value: o.description
             for o in selects_of(view)[0].options}
    assert "đã nuôi Lv3" in descs["meo"]
    assert "thắng 7/thua 2" in descs["meo"]
    assert "đang nuôi" in descs["kangaroo"]

    # Chọn lại mèo: khôi phục nguyên tên/XP/No/Vui/Khỏe/thắng-thua.
    inter = FakeInteraction()
    asyncio.run(cog.handle_select(inter, 7, "petpick", "meo"))
    pet = cl.pet_state(store.user(7))
    assert (pet["name"], pet["xp"], pet["hunger"], pet["happy"],
            pet["health"], pet["wins"], pet["losses"]) == \
        ("Miu", 250, 33, 44, 55, 7, 2)
    assert "khôi phục nguyên trạng" in text_of(inter.edited[-1]["view"])

    # Đổi lại kangaroo: stats riêng của kangaroo còn nguyên.
    inter = FakeInteraction()
    asyncio.run(cog.handle_select(inter, 7, "petpick", "kangaroo"))
    pet = cl.pet_state(store.user(7))
    assert (pet["name"], pet["xp"], pet["hunger"], pet["wins"]) == \
        ("Kanga", 40, 90, 1)
    # Board pet không ô unicode block.
    text = text_of(inter.edited[-1]["view"])
    for block in ("🟩", "🟨", "🟥", "⬛", "▓", "░"):
        assert block not in text


def test_profile_detail_dollar_order_no_unicode_bar():
    from inky.cogs_profile import Profile
    cog, store = make(Profile, gold=5_095)
    detail = cog.profile_text(MEMBER, guild=None)
    assert "**5,095 $**" in detail
    assert "$ **5,095**" not in detail
    for block in ("▓", "░", "✨"):
        assert block not in detail


# -- Shop cá/săn: giá một lần + icon riêng từng bậc -------------------
def test_fish_hunt_shop_price_once_distinct_icons():
    from inky import fishing_data as fd
    from inky import hunt_data as hd
    app = {name: f"<:{name}:1>" for name in
           [r["emoji"] for r in fd.RODS.values()]
           + [b["emoji"] for b in fd.BAITS.values()]
           + [t["emoji"] for t in hd.TRAPS.values()]
           + [b["emoji"] for b in hd.BAITS.values()]}
    # Asset yan35 cần/bẫy + yan34 mồi đủ file.
    from pathlib import Path
    emoji_dir = Path("inky/assets/emoji")
    for name in app:
        assert (emoji_dir / f"{name}.png").is_file(), name

    fish, _ = make(Fishing, emoji_app=app)
    opts = selects_of(fish.shop_view(MEMBER))[0].options
    descs = {o.value: o.description for o in opts}
    # Giá lặp kiểu '2,000 $ • 2,000 $' đã hết: mỗi desc 1 lần $.
    for value, desc in descs.items():
        assert desc.count("$") <= 1, (value, desc)
    assert descs["rod:go"].startswith("Cần câu • 2,000 $ • hiếm")
    icons = {o.value: str(o.emoji) for o in opts}
    rod_icons = [icons[f"rod:{k}"] for k in fd.RODS]
    bait_icons = [icons[f"bait:{k}"] for k in fd.BAITS]
    assert len(set(rod_icons)) == len(fd.RODS)
    assert len(set(bait_icons)) == len(fd.BAITS)
    assert icons["rod:vang"] == "<:yan35_rod_vang:1>"
    assert icons["bait:moi_tom"] == "<:yan34_bait_moi_tom:1>"
    # List + xác nhận dùng icon riêng của món.
    # Cần hiện trong thẻ ảnh + icon select, không còn list chữ
    assert icons["rod:carbon"] == "<:yan35_rod_carbon:1>"
    assert getattr(fish.shop_view(MEMBER), "fish_file",
                   None) is not None
    confirm = fish.shop_confirm_view(MEMBER, None, "rod", "vang")
    assert "<:yan35_rod_vang:1>" in text_of(confirm)
    assert str(buttons_of(confirm)[0].emoji) == \
        "<:yan35_rod_vang:1>"

    hunt, _ = make(Hunt, emoji_app=app)
    opts = selects_of(hunt.shop_view(MEMBER))[0].options
    descs = {o.value: o.description for o in opts}
    for value, desc in descs.items():
        assert desc.count("$") <= 1, (value, desc)
    assert descs["trap:sat"].startswith("Bẫy săn • 3,000 $ • bắt")
    icons = {o.value: str(o.emoji) for o in opts}
    trap_icons = [icons[f"trap:{k}"] for k in hd.TRAPS]
    hbait_icons = [icons[f"bait:{k}"] for k in hd.BAITS]
    assert len(set(trap_icons)) == len(hd.TRAPS)
    assert len(set(hbait_icons)) == len(hd.BAITS)
    assert icons["bait:mat_ong"] == "<:yan34_hbait_mat_ong:1>"
    assert "<:yan35_trap_pha_le:1>" in text_of(hunt.shop_view(MEMBER))
    confirm = hunt.shop_confirm_view(MEMBER, None, "bait", "linh_chi")
    assert "<:yan34_hbait_linh_chi:1>" in text_of(confirm)


# -- Goiy cùng người/âm/ngày không lặp từ ------------------------------
def test_goiy_same_syllable_no_repeat_words():
    cog, store = make(Neko)
    words = []
    for i in range(3):
        word, _wait, error = cog._goiy_use(
            7, "cá", today="2026-12-25", now=i * 2.1)
        assert error is None and word
        words.append(word)
    # 3 lần cùng âm cá ra 3 từ khác nhau, người thường còn 2/5.
    assert len(set(words)) == 3, words
    assert _wait == 2
    assert store.user(7)["goiy"]["seen"]["cá"] == words
    # Âm khác không bị seen của âm cá chặn; người khác riêng seen.
    word2, _l, error = cog._goiy_use(7, "bánh", today="2026-12-25",
                                     now=10)
    assert error is None and word2.startswith("bánh")
    word3, _l, error = cog._goiy_use(8, "cá", today="2026-12-25",
                                     now=10)
    assert error is None and word3
    # Qua ngày seen reset theo state mới.
    cog._goiy_use(7, "cá", today="2026-12-26", now=20)
    assert len(store.user(7)["goiy"]["seen"]["cá"]) == 1


# -- iyme Chi tiết nông trại chín: icon cây chín, không ✨ -------------
def test_profile_detail_ripe_farm_no_sparkles():
    import time
    from inky.cogs_profile import Profile
    cog, store = make(
        Profile, emoji_app={"yan35_ripe": "<:yan35_ripe:1>",
                            "yan20_ripe": "<a:yan20_ripe:9>",
                            "yan31_sparkles": "<:yan31_sparkles:2>"})
    user = store.user(7)
    user["farm"] = {"land": 3, "plots": [
        {"crop": "lua", "ready": time.time() - 60}]}
    store.save_user(user)
    detail = cog.profile_text(MEMBER, guild=None)
    assert "Sẵn sàng thu **1** cây" in detail
    # Bông lúa chín yan35_ripe thật, không sparkles yan20_ripe.
    assert "<:yan35_ripe:1>" in detail
    assert "yan20_ripe" not in detail
    assert "✨" not in detail
    assert "yan31_sparkles" not in detail


# -- Pet board/picker hiện XP số rõ ------------------------------------
def test_pet_board_shows_xp_numbers():
    cog, store = make(PetLife)
    user = store.user(7)
    user["gacha"] = {"collection": {"meo": 1}, "featured": "meo"}
    user["pet"] = {"slug": "meo", "name": "Miu", "xp": 15,
                   "hunger": 80, "happy": 80, "health": 100,
                   "last_ts": 9999999999, "wins": 0, "losses": 0,
                   "last_play": 0, "food_date": "", "food_claimed": 0}
    store.save_user(user)
    view, _file = cog.pet_view(MEMBER)
    assert "Lv1 • XP 15/100" in text_of(view)
    view, _file = cog.pet_view(MEMBER, picker=True)
    assert "Lv1 • XP 15/100" in text_of(view)
    descs = {o.value: o.description
             for o in selects_of(view)[0].options}
    assert "XP 15/100" in descs["meo"]


# -- Board chính cần/bẫy đang trang bị yan35, không unicode ----------
def test_home_boards_equipped_gear_no_unicode_fallback():
    from inky import fishing_data as fd
    from inky import hunt_data as hd
    from inky.cogs_neko import EMOJI_FALLBACK
    gear = ([r["emoji"] for r in fd.RODS.values()]
            + [b["emoji"] for b in fd.BAITS.values()]
            + [t["emoji"] for t in hd.TRAPS.values()]
            + [b["emoji"] for b in hd.BAITS.values()])
    # Fallback rỗng: chưa gắn thì trống icon, unicode không lọt.
    for name in gear + ["yan28_ui_rod", "yan28_ui_bait",
                        "yan29_ui_trap", "yan29_ui_bait"]:
        assert EMOJI_FALLBACK[name] == "", name
    assert all(n.startswith("yan35_rod_")
               for n in (r["emoji"] for r in fd.RODS.values()))
    assert all(n.startswith("yan35_trap_")
               for n in (t["emoji"] for t in hd.TRAPS.values()))
    from pathlib import Path
    for name in gear:
        assert (Path("inky/assets/emoji") / f"{name}.png").is_file()
    assert (Path("inky/assets/emoji") / "yan35_ripe.png").is_file()

    banned = "🎣🪱🦐🪤🍃🍯🥩🍄"
    app = {name: f"<:{name}:1>" for name in gear}
    fish, _ = make(Fishing, emoji_app=app)
    home = text_of(fish.home_view(MEMBER))
    # Tiêu đề + dòng Cần tre + mồi đều icon bậc đang trang bị.
    # Cần đang dùng hiện ở tiêu đề + thẻ ảnh board chính
    assert home.count("<:yan35_rod_tre:1>") >= 1, home
    assert "<:yan34_bait_moi_thuong:1>" in home
    assert not any(c in home for c in banned), home
    cast = [b for b in buttons_of(fish.home_view(MEMBER))
            if b.label == "Câu ngay"][0]
    assert str(cast.emoji) == "<:yan35_rod_tre:1>"
    # Chưa gắn custom: board vẫn sạch unicode.
    fish2, _ = make(Fishing)
    home2 = text_of(fish2.home_view(MEMBER))
    assert not any(c in home2 for c in banned), home2

    hunt, _ = make(Hunt, emoji_app=app)
    home = text_of(hunt.home_view(MEMBER))
    assert "<:yan35_trap_go:1>" in home
    assert "<:yan34_hbait_la_thom:1>" in home
    assert not any(c in home for c in banned), home
    shop_btn = [b for b in buttons_of(hunt.home_view(MEMBER))
                if b.label == "Shop"][0]
    assert str(shop_btn.emoji) == "<:yan35_trap_go:1>"
    hunt2, _ = make(Hunt)
    assert not any(c in text_of(hunt2.home_view(MEMBER))
                   for c in banned)
