"""Đợt copy Neko còn thiếu: pet, kết hôn, shop/kho, bài cào +
tiến lên, wordle/hangman/quiz, boss, baccarat/lô/keno, tiện ích.
Logic thuần + board gọn nút icon + lệnh đăng ký trong bot."""
import asyncio
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky import copy_logic as cl
from inky.cogs_copygames import CopyGames, cards_image
from inky.cogs_neko import Emoji
from inky.cogs_pet import PetLife
from inky.store import MemoryStore

MEMBER = SimpleNamespace(id=7, mention="<@7>", display_name="Kou")


def make(cls):
    store = MemoryStore()
    user = store.user(7)
    user["gold"] = 100_000
    store.save_user(user)
    bot = SimpleNamespace(
        store=store, user=SimpleNamespace(id=999),
        get_user=lambda uid: None, get_channel=lambda cid: None)
    emoji = Emoji(bot)
    bot.get_cog = lambda name: SimpleNamespace(emoji=emoji)
    cog = cls.__new__(cls)
    cog.bot, cog.store = bot, store
    cog.rng = random.Random(3)
    cog._locks = {}
    cog._tasks = {}
    cog._boss_edit_at = {}
    return cog, store


def text_of(view):
    out = []
    for comp in view.to_components():
        for child in comp.get("components", []):
            if child["type"] == 10:
                out.append(child["content"])
    return "\n".join(out)


def assert_board(view, max_lines=6):
    text = text_of(view)
    assert len(text.splitlines()) <= max_lines, text
    assert "Gold" not in text
    ids = []

    def walk(x):
        if isinstance(x, dict):
            if x.get("custom_id"):
                ids.append(x["custom_id"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(view.to_components())
    assert len(ids) == len(set(ids)), ids
    return text


# -- Pet -------------------------------------------------------------------
def test_pet_feed_evo_battle_no_loss():
    user = {"_id": "7", "gold": 1000}
    pet = cl.pet_new(user, "meo", "Mochi")
    assert cl.pet_level(0) == 1 and cl.pet_level(900) == 10
    assert cl.pet_evo(10)[0] == 1 and cl.pet_evo(40)[0] == 3
    cl.inv_add(user, "petfood", 2)
    pet["hunger"] = 10
    ok, _msg, level = cl.pet_feed(user, "petfood")
    assert ok and pet["hunger"] == 45 and pet["xp"] == 15
    ok, msg, _ = cl.pet_feed(user, "petfood_pro")
    assert not ok and "Hết" in msg
    # Decay không giết pet.
    pet["last_ts"] = time.time() - 100 * 3600
    cl.pet_decay(pet)
    assert pet["hunger"] == 0 and pet["health"] >= 10
    assert cl.pet_state(user)["slug"] == "meo"
    won, log = cl.pet_battle(200, 10, random.Random(1))
    assert won and 1 <= len(log) <= 3
    assert cl.pet_power(pet, "SSS") > cl.pet_power(pet, "N")


def test_pet_board_short_and_top():
    cog, store = make(PetLife)
    user = store.user(7)
    user["gacha"] = {"collection": {"meo": 1, "kangaroo": 1},
                     "featured": "meo"}
    store.save_user(user)
    view, file = cog.pet_view(MEMBER)
    assert file is None
    assert "Chọn 1 thú" in assert_board(view)
    cl.pet_new(user, "kangaroo", "Kanga")
    store.save_user(user)
    view, file = cog.pet_view(MEMBER)
    text = assert_board(view, max_lines=5)
    assert "Kanga" in text and "$" in text and file is not None
    assert "Top Pet" in assert_board(cog.pettop_view(MEMBER))


# -- Kết hôn -----------------------------------------------------------------
def test_marry_gift_milestone_divorce():
    a = {"_id": "7", "gold": 50_000}
    b = {"_id": "8", "gold": 0}
    cl.marry_apply(a, b, "nhan_vang", now=time.time() - 8 * 86400)
    assert cl.marry_state(a)["partner"] == "8"
    assert cl.marry_days(cl.marry_state(a)) == 8
    due = cl.marry_milestone_due(cl.marry_state(a))
    assert due == (7, 1000)
    cl.inv_add(a, "hoa")
    cog, _store = make(PetLife)
    ok, msg = cog._give_gift(a, "hoa")
    assert ok and cl.marry_state(a)["intimacy"] == 10
    ok, _ = cog._give_gift(a, "hoa")
    assert not ok  # hết hoa trong kho
    cl.marry_clear(a, b)
    assert cl.marry_state(a) is None and cl.marry_state(b) is None
    text = assert_board(cog.couple_view(MEMBER))
    assert "iymarry" in text


def test_ring_gift_emoji_dung_chu_the():
    expect = {"nhan_bac": "yan32_ring_silver",
              "nhan_vang": "yan32_ring_gold",
              "nhan_kimcuong": "yan32_ring_diamond",
              "hoa": "yan32_rose", "socola": "yan32_chocolate",
              "gauteddy": "yan32_teddy"}
    emoji_dir = Path(__file__).parent.parent / "inky/assets/emoji"
    for key, icon in expect.items():
        assert cl.ITEMS[key][2] == icon
        assert (emoji_dir / f"{icon}.png").is_file()
    cog, store = make(PetLife)
    text = assert_board(cog.couple_view(MEMBER))
    for bad in ("✨", "👑", "💎"):
        assert bad not in text
    ring_lines = [ln for ln in text.splitlines() if "Nhẫn" in ln]
    assert len(ring_lines) == 3  # mỗi nhẫn một dòng, không wrap lẻ
    assert "5,000 $" in ring_lines[0]
    assert "25,000 $" in ring_lines[1]
    assert "100,000 $" in ring_lines[2]
    shop = text_of(cog.shop_view(MEMBER, page="vatpham2"))
    for bad in ("✨", "👑", "💎"):
        assert bad not in shop
    # Tab Quà & Nhẫn cưới: 3 dòng nhẫn kèm giá (tiêu đề/mục
    # "Nhẫn cưới" không tính là dòng món).
    assert sum(ln.strip().startswith("**Nhẫn") and "$" in ln
               or "**Nhẫn" in ln and "$" in ln and "cưới" not in ln
               for ln in shop.splitlines()) == 3
    assert "**Quà tặng**" in shop and "**Nhẫn cưới**" in shop
    user = store.user(7)
    for key in expect:
        cl.inv_add(user, key)
    store.save_user(user)
    inv = text_of(cog.inv_view(MEMBER))
    for bad in ("✨", "👑", "💎"):
        assert bad not in inv


# -- Shop / kho ----------------------------------------------------------------
def test_shop_buy_title_frame_item_limits():
    user = {"_id": "7", "gold": 10_000}
    ok, _ = cl.shop_buy(user, "danhhieu", "nguoi_choi")
    assert ok and user["gold"] == 8000
    assert user["equipped_title"] == "nguoi_choi"
    ok, msg = cl.shop_buy(user, "danhhieu", "nguoi_choi")
    assert not ok and "đã có" in msg
    ok, _ = cl.shop_buy(user, "khung", "hong")
    assert ok and user["equipped_frame"] == "hong"
    ok, msg = cl.shop_buy(user, "vatpham", "nhan_kimcuong")
    assert not ok and "Không đủ $" in msg
    for _ in range(3):
        ok, _ = cl.shop_buy(user, "vatpham", "gachave",
                            today="2026-12-25")
        assert ok
    ok, msg = cl.shop_buy(user, "vatpham", "gachave",
                          today="2026-12-25")
    assert not ok and "3 vé" in msg
    assert cl.inv_of(user)["gachave"] == 3


def test_use_items_effects():
    cog, store = make(PetLife)
    user = store.user(7)
    cl.inv_add(user, "moica20")
    cl.inv_add(user, "lathom20")
    cl.inv_add(user, "khien")
    cl.inv_add(user, "mayman")
    cl.inv_add(user, "gachave")
    for item in ("moica20", "lathom20", "khien", "mayman",
                 "gachave"):
        ok, msg = asyncio.run(cog.use_item(user, item))
        assert ok, (item, msg)
    assert user["fish"]["baits"]["moi_thuong"] >= 20
    assert user["hunt"]["baits"]["la_thom"] >= 20
    assert user["shield_charges"] == 1
    assert user["luck_until"] > time.time()
    assert user["gacha"]["pulls"] == 1
    store.save_user(user)
    assert "Kho đồ" in assert_board(cog.inv_view(MEMBER),
                                    max_lines=14)
    for page in ("danhhieu", "khung", "vatpham", "vatpham2"):
        assert "# " in assert_board(
            cog.shop_view(MEMBER, page=page), max_lines=10)


# -- Bài cào / Tiến lên ---------------------------------------------------------
def test_baicao_points_and_deck_assets():
    assert cl.baicao_points([(11, 0), (12, 1), (13, 2)]) == 10.5
    assert cl.baicao_points([(14, 0), (9, 1), (15, 2)]) == 0
    assert cl.baicao_points([(9, 0), (9, 1), (9, 2)]) == 7
    deck = cl.new_deck(random.Random(1))
    assert len(deck) == len(set(deck)) == 52
    assert cards_image([deck[:3]], ["9đ"])[:8] == b"\x89PNG\r\n\x1a\n"
    from pathlib import Path as P
    cards_dir = P(__file__).parent.parent / "inky/assets/cards"
    for card in deck:
        assert (cards_dir / cl.card_asset(card)).exists()


def test_tienlen_combos_and_chop_heo():
    assert cl.combo_type([(3, 0)])[0] == "single"
    assert cl.combo_type([(3, 0), (3, 3)])[0] == "pair"
    assert cl.combo_type([(3, 0), (4, 1), (5, 2)])[0] == "straight"
    assert cl.combo_type([(12, 0), (13, 1), (14, 2)])[0] == "straight"
    assert cl.combo_type([(13, 0), (14, 1), (15, 2)]) is None  # sảnh có heo
    three_doi = [(3, 0), (3, 1), (4, 0), (4, 1), (5, 0), (5, 1)]
    assert cl.combo_type(three_doi)[2] == 1
    # 3 đôi thông chặt 1 heo; tứ quý chặt 3 đôi; 4 đôi chặt tứ quý + đôi heo.
    assert cl.combo_beats(three_doi, [(15, 3)])
    assert cl.combo_beats([(9, 0), (9, 1), (9, 2), (9, 3)], three_doi)
    four_doi = three_doi + [(6, 0), (6, 1)]
    assert cl.combo_beats(four_doi, [(15, 2), (15, 3)])
    assert not cl.combo_beats(three_doi, [(15, 2), (15, 3)])
    # Đè thường cùng loại cao hơn; khác loại không đè.
    assert cl.combo_beats([(5, 3)], [(5, 0)])
    assert not cl.combo_beats([(5, 0), (5, 1)], [(6, 0)])
    assert cl.combo_beats([(4, 0), (5, 1), (6, 2)],
                           [(3, 0), (4, 1), (5, 2)])
    # Tới trắng 6 đôi.
    hand = [(r, s) for r in range(3, 9) for s in (0, 1)] + [(15, 3)]
    assert cl.tienlen_white_win(hand) == "6 đôi"


def test_card_room_lobby_board():
    cog, _store = make(CopyGames)
    room = {"kind": "tienlen", "host": 7, "bet": 500,
            "players": [7, 8], "phase": "lobby",
            "channel_id": "123", "hands": {}, "ready": [],
            "table": [], "passed": [], "finished": []}
    view, _file = cog.room_view(room)
    text = assert_board(view, max_lines=4)
    assert "Tiến Lên" in text and "1,000 $" in text
    cog._deal(room)
    assert all(len(h) == 13 for h in room["hands"].values())
    view, file = cog.room_view(room)
    assert file is not None
    assert "lượt" in assert_board(view, max_lines=4).lower()


# -- Wordle / Hangman / Quiz -----------------------------------------------------
def test_wordle_hangman_quiz_data():
    assert len(cl.WORDLE_WORDS) >= 40
    assert all(len(w) == 5 and w.isalpha() and w.islower()
               for w in cl.WORDLE_WORDS)
    assert cl.wordle_feedback("thanh", "thanh") == ["dung"] * 5
    fb = cl.wordle_feedback("aabbb", "ababa")
    assert fb[0] == "dung" and fb[1] == "co"
    assert len(cl.HANGMAN_WORDS) >= 30
    assert len(cl.QUIZ_QUESTIONS) >= 36
    for q, options, answer, _topic in cl.QUIZ_QUESTIONS:
        assert len(options) == 4 and 0 <= answer < 4 and q
    cog, _store = make(CopyGames)
    room = {"kind": "wordle", "channel_id": "1", "answer": "thanh",
            "guesses": ["trang"], "deadline": time.time() + 600}
    view, file = cog.word_view(room)
    assert file is not None and file.filename == "wordle.png"
    text = assert_board(view, max_lines=5)
    assert "ô xanh đúng chỗ" in text and "ô vàng" in text
    assert "🟩" not in text and "🟨" not in text and "~~" not in text
    room = {"kind": "quiz", "channel_id": "1", "qidx": 0,
            "locked": [], "deadline": time.time() + 30}
    qview, qfile = cog.word_view(room)
    assert qfile is None
    assert "Quiz" in assert_board(qview, max_lines=5)


# -- Boss -------------------------------------------------------------------------
def test_boss_damage_split_board():
    dmg, crit = cl.boss_damage(50, random.Random(1), luck=True)
    assert dmg >= 70
    shares = cl.boss_split(10_000, {"7": 750, "8": 250})
    assert shares == {"7": 7500, "8": 2500}
    assert sum(cl.boss_split(999, {"7": 1, "8": 1, "9": 1})
               .values()) == 999
    cog, _store = make(CopyGames)
    boss = {"idx": 4, "hp": 12_345, "damage": {"7": 500},
            "channel_id": "1", "expires": time.time() + 3600}
    view, file = cog.boss_view(boss)
    text = assert_board(view, max_lines=6)
    assert "Rồng đen" in text and "55,000 $" in text
    assert file is not None


# -- Casino bổ sung ------------------------------------------------------------------
def test_baccarat_lo_keno_math():
    rng = random.Random(7)
    for _ in range(200):
        player, banker, winner = cl.baccarat_deal(rng)
        assert 2 <= len(player) <= 3 and 2 <= len(banker) <= 3
        p, b = cl.baccarat_value(player), cl.baccarat_value(banker)
        assert winner == ("player" if p > b else
                          "banker" if b > p else "tie")
    assert cl.BACCARAT_PAYOUT == {"player": 2.0, "banker": 1.95,
                                  "tie": 9.0}
    # EV lô: 27/100 nháy kỳ vọng x3.2 = 0.864 < 1 (nhà cái có lợi).
    assert cl.LO_DRAWS / 100 * cl.LO_HIT_PAYOUT < 1
    assert cl.keno_payout(5, 5, 100) == 40_000
    assert cl.keno_payout(10, 10, 100) == 2_000_000
    assert cl.keno_payout(3, 1, 100) == 0
    # EV keno chọn 5 xấp xỉ nhà cái giữ lợi thế.
    from math import comb
    ev = sum(comb(5, h) * comb(75, 20 - h) / comb(80, 20)
             * cl.KENO_PAYOUT[5].get(h, 0) for h in range(6))
    assert 0.5 < ev < 1.0, ev


# -- Tiện ích ---------------------------------------------------------------------------
def test_fun_util_logic():
    assert cl.ship_percent(7, 8) == cl.ship_percent(8, 7)
    assert 0 <= cl.ship_percent(7, 8) <= 100
    assert cl.parse_remind_duration("30s") == 30
    assert cl.parse_remind_duration("2h") == 7200
    assert cl.parse_remind_duration("90") == 5400
    assert cl.parse_remind_duration("31d") is None
    assert cl.parse_choose("trà sữa, cà phê hay nước ép") == [
        "trà sữa", "cà phê", "nước ép"]
    assert len(cl.TRUTHS) >= 10 and len(cl.DARES) >= 10


def test_commands_registered_and_help():
    from inky.bot import HELP_CATEGORIES
    names = set()
    for cls in (PetLife, CopyGames):
        cog, _store = make(cls)
        names |= {c.name for c in cog.__cog_commands__}
    for name in ("pet", "petbattle", "pettop", "marry", "couple",
                 "divorce", "gift", "shop", "inv", "use", "baicao",
                 "tienlen", "wordle", "hangman", "quiz", "worldboss",
                 "baccarat", "lo", "keno", "avatar", "banner",
                 "userinfo", "serverinfo", "afk", "nhac", "truth",
                 "dare", "ship", "choose"):
        assert name in names, name
    help_text = {c[0]: c[3] for c in HELP_CATEGORIES}
    assert "iypet" in help_text["pet"]
    assert "iytienlen" in help_text["copygame"]
    assert "iybaccarat" in help_text["copygame"]
