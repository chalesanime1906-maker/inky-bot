"""Bingo: thẻ đúng cột/FREE, mua vé/hoàn vé, quay không trùng,
hàng thắng, bấm hụt khóa, tự chốt, chia quỹ hòa, restart."""
import asyncio
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky.bot import HELP_CATEGORIES
from inky.cards import render_bingo_card
from inky.cogs_bingo import (Bingo, best_progress, letter_of,
                             make_card, winning_line)
from inky.store import MemoryStore


def test_card_columns_free_and_unique():
    rng = random.Random(42)
    cards = [make_card(rng) for _ in range(50)]
    ranges = [(1, 15), (16, 30), (31, 45), (46, 60), (61, 75)]
    for card in cards:
        assert card[2][2] == 0
        for c, (lo, hi) in enumerate(ranges):
            col = [card[r][c] for r in range(5) if card[r][c]]
            assert len(col) == len(set(col))
            assert all(lo <= n <= hi for n in col)
    assert len({tuple(tuple(r) for r in c) for c in cards}) == 50
    assert letter_of(7) == "B" and letter_of(75) == "O"


def test_winning_lines_all_directions():
    card = [[1, 16, 31, 46, 61],
            [2, 17, 32, 47, 62],
            [3, 18, 0, 48, 63],
            [4, 19, 34, 49, 64],
            [5, 20, 35, 50, 65]]
    assert winning_line(card, [1, 16, 31, 46, 61]) == \
        [(0, c) for c in range(5)]                    # ngang
    assert winning_line(card, [16, 17, 18, 19, 20]) == \
        [(r, 1) for r in range(5)]                    # dọc
    assert winning_line(card, [1, 17, 49, 65]) == \
        [(i, i) for i in range(5)]                    # chéo FREE
    assert winning_line(card, [61, 47, 19, 5]) == \
        [(i, 4 - i) for i in range(5)]                # chéo ngược
    assert winning_line(card, [1, 16, 31, 46]) is None
    assert best_progress(card, [1, 16, 31, 46]) == 4


class FakeResp:
    def __init__(self, sent):
        self.sent, self.done = sent, False

    def is_done(self):
        return self.done

    async def defer(self, ephemeral=False):
        self.done = True

    async def send_message(self, text=None, **kwargs):
        self.done = True
        self.sent.append((text, kwargs))


def _cog():
    store = MemoryStore()
    bot = SimpleNamespace(store=store, get_cog=lambda name: None,
                         get_channel=lambda cid: None)
    return Bingo(bot), store


def _room(store, players=None, status="waiting", drawn=None,
          price=1000):
    room = {"channel_id": 555, "guild_id": 1, "host_id": 99,
            "ticket_price": price, "status": status,
            "players": players or {}, "drawn": drawn or [],
            "deadline": time.time() + 60, "next_draw_at": None,
            "grace_deadline": None, "complete_since": {},
            "bingo_lock_until": {}, "winners": [],
            "winners_paid": [], "payout_each": 0, "settled": False,
            "summary_sent": False, "refunded": False,
            "message_id": 1}
    return store.put("bingo_rooms", "room1", room)


def _player(card=None):
    return {"card": card or make_card(random.Random(1)),
            "paid": True, "refunded": False}


def _interaction(uid, sent):
    return SimpleNamespace(
        user=SimpleNamespace(id=uid, display_name=f"Người {uid}",
                             mention=f"<@{uid}>"),
        guild=None, response=FakeResp(sent))


def _gold(store, uid):
    return int(store.user(uid).get("gold", 0) or 0)


def _set_gold(store, uid, amount):
    user = store.user(uid)
    user["gold"] = amount
    store.save_user(user)


def test_join_deducts_and_insufficient_and_duplicate():
    cog, store = _cog()
    _room(store)
    cog._edit_board = lambda room: asyncio.sleep(0)
    _set_gold(store, 7, 500)
    sent = []
    asyncio.run(cog.action(_interaction(7, sent), "join", "room1"))
    assert "Không đủ Gold" in sent[-1][0]
    assert _gold(store, 7) == 500
    _set_gold(store, 7, 5000)
    asyncio.run(cog.action(_interaction(7, sent), "join", "room1"))
    assert _gold(store, 7) == 4000
    assert "7" in store.get("bingo_rooms", "room1")["players"]
    # Ephemeral mua vé kèm ẢNH thẻ, không lưới text ô vuông trắng.
    text, kwargs = sent[-1]
    assert "⬜" not in text and "FREE" not in text
    assert kwargs["file"].filename == "bingo-card.png"
    assert kwargs["file"].fp.read(8) == b"\x89PNG\r\n\x1a\n"
    asyncio.run(cog.action(_interaction(7, sent), "join", "room1"))
    assert _gold(store, 7) == 4000        # không mua vé hai lần


def test_refund_when_less_than_two_players():
    cog, store = _cog()
    _room(store, players={"7": _player()})
    _set_gold(store, 7, 0)
    asyncio.run(cog._refund_room("room1"))
    assert _gold(store, 7) == 1000        # hoàn vé 100%
    assert store.get("bingo_rooms", "room1") is None


def test_draw_no_duplicates_and_grace_auto_settle_order():
    cog, store = _cog()
    card_a = [[1, 16, 31, 46, 61], [2, 17, 32, 47, 62],
              [3, 18, 0, 48, 63], [4, 19, 34, 49, 64],
              [5, 20, 35, 50, 65]]
    card_b = [[6, 21, 36, 51, 66], [7, 22, 37, 52, 67],
              [8, 23, 0, 53, 68], [9, 24, 39, 54, 69],
              [10, 25, 40, 55, 70]]
    room = _room(store, status="drawing",
                 players={"7": _player(card_a), "8": _player(card_b)},
                 drawn=[1, 16, 31, 46])
    cog._edit_board = lambda room: asyncio.sleep(0)
    # Ép quay ra 61: còn lại chỉ... rút ngẫu nhiên nên quay tới khi
    # đủ hàng hoặc hết số, kiểm tra không trùng + grace bật.
    for _ in range(75):
        room = store.get("bingo_rooms", "room1")
        if room["status"] != "drawing":
            break
        asyncio.run(cog._draw("room1"))
    room = store.get("bingo_rooms", "room1")
    assert len(room["drawn"]) == len(set(room["drawn"]))
    assert room["status"] == "grace"
    assert room["complete_since"]
    winners = cog._complete_players(room)
    assert winners
    # Tự chốt sau grace: _watch với grace_deadline đã qua.
    room["grace_deadline"] = time.time() - 1
    store.put("bingo_rooms", "room1", room)
    _set_gold(store, 7, 0)
    _set_gold(store, 8, 0)
    asyncio.run(cog._watch("room1"))
    # Quỹ 2.000, thắng nhận 90% = 1.800 chia người đủ hàng đầu.
    total_paid = _gold(store, 7) + _gold(store, 8)
    assert total_paid == 1800
    assert store.get("bingo_rooms", "room1") is None


def test_false_bingo_locks_15s_and_tie_split_idempotent():
    cog, store = _cog()
    card = [[1, 16, 31, 46, 61], [2, 17, 32, 47, 62],
            [3, 18, 0, 48, 63], [4, 19, 34, 49, 64],
            [5, 20, 35, 50, 65]]
    room = _room(store, status="drawing",
                 players={"7": _player(card), "8": _player(card),
                          "9": _player(card)},
                 drawn=[1, 16])
    sent = []
    asyncio.run(cog.action(_interaction(7, sent), "bingo", "room1"))
    assert "Chưa đủ hàng" in sent[-1][0]
    room = store.get("bingo_rooms", "room1")
    assert room["bingo_lock_until"]["7"] > time.time() + 14
    asyncio.run(cog.action(_interaction(7, sent), "bingo", "room1"))
    assert "khóa thêm" in sent[-1][0]
    # Hòa 2 người: quỹ 3.000, 90% = 2.700, mỗi người 1.350.
    room["drawn"] = [1, 16, 31, 46, 61]
    store.put("bingo_rooms", "room1", room)
    for uid in (7, 8, 9):
        _set_gold(store, uid, 0)
    pot, each = cog.settle_money(room, [7, 8])
    assert (pot, each) == (3000, 1350)
    assert _gold(store, 7) == _gold(store, 8) == 1350
    # Restart chốt lại không trả đôi.
    room = store.get("bingo_rooms", "room1")
    cog.settle_money(room, [7, 8])
    assert _gold(store, 7) == 1350


def test_board_layout_emoji_help():
    cog, store = _cog()
    room = _room(store)
    labels = [i.label for i in cog.board_view(room).items]
    assert any("Tham gia" in x for x in labels)
    assert "Xem thẻ của tôi" in labels
    room["status"] = "drawing"
    room["drawn"] = [61]
    labels = [i.label for i in cog.board_view(room).items]
    assert "BINGO!" in labels
    embed = cog.board_embed(room)
    assert "O-61" in embed.title
    help_text = dict((c[0], c[3]) for c in HELP_CATEGORIES)
    assert "iybingo" in help_text["minigame"]
    for name in ("yan24_cage", "yan24_ticket", "yan24_box"):
        assert (Path(__file__).parent.parent / "inky" / "assets"
                / "emoji" / f"{name}.gif").exists()


def test_prefix_bingo_100_opens_room_json_store(tmp_path):
    """Regression thật 24/12: iybingo 100 KeyError '_id' vì room
    local thiếu _id khi dựng board. Đi đúng đường prefix +
    JsonFileStore thật."""
    from inky.store import JsonFileStore
    store = JsonFileStore(tmp_path / "inky_store.json")
    bot = SimpleNamespace(store=store, get_cog=lambda name: None,
                          get_channel=lambda cid: None)
    cog = Bingo(bot)
    cog._schedule = lambda room_id: None
    sent = []

    class Chan:
        id = 555
        guild = None

        async def send(self, *args, **kwargs):
            sent.append((args, kwargs))
            return SimpleNamespace(id=2000 + len(sent))

    chan = Chan()
    ctx = SimpleNamespace(author=SimpleNamespace(id=99),
                          channel=chan, guild=None,
                          interaction=None, send=chan.send)
    asyncio.run(cog.bingo.callback(cog, ctx, "100"))
    assert len(sent) == 1
    view = sent[0][1]["view"]
    labels = [i.label for i in view.items]
    assert any("Tham gia (100)" in x for x in labels)
    rooms = JsonFileStore(tmp_path / "inky_store.json") \
        .list_all("bingo_rooms")
    assert len(rooms) == 1
    assert rooms[0]["_id"] and rooms[0]["message_id"]
    assert rooms[0]["status"] == "waiting"
    assert rooms[0]["ticket_price"] == 100
    assert all(rooms[0]["_id"] in i.custom_id
               for i in view.items if i.custom_id
               and "inky_bingo:" in i.custom_id)


class _FakeMsg:
    def __init__(self, mid):
        self.id = mid
        self.edits = []

    async def edit(self, **kwargs):
        self.edits.append(kwargs)
        return self


class _FakeChan:
    id = 555
    guild = None

    def __init__(self, msgs=None):
        self.msgs = msgs or {}
        self.sent = []

    async def fetch_message(self, mid):
        return self.msgs[mid]

    async def send(self, *args, **kwargs):
        self.sent.append((args, kwargs))
        msg = _FakeMsg(9000 + len(self.sent))
        self.msgs[msg.id] = msg
        return msg


def _with_chan(cog, store, chan):
    cog.bot = SimpleNamespace(store=store,
                              get_cog=lambda name: None,
                              get_channel=lambda cid: chan)


def test_refund_edits_original_board_no_new_message():
    """Thiếu người: sửa board phòng chờ thành THIẾU NGƯỜI, nút
    Tham gia biến mất, không gửi container mới."""
    cog, store = _cog()
    _room(store, players={"7": _player()})
    board = _FakeMsg(1)
    chan = _FakeChan({1: board})
    _with_chan(cog, store, chan)
    _set_gold(store, 7, 0)
    asyncio.run(cog._refund_room("room1"))
    assert chan.sent == []
    view = board.edits[-1]["view"]
    assert "THIẾU NGƯỜI" in str(view.to_components())
    labels = [i.label for i in view.items]
    assert not any("Tham gia" in x for x in labels)
    assert "Mở ván mới" in labels
    assert _gold(store, 7) == 1000


def test_settle_summary_edits_original_board():
    cog, store = _cog()
    card = [[1, 16, 31, 46, 61], [2, 17, 32, 47, 62],
            [3, 18, 0, 48, 63], [4, 19, 34, 49, 64],
            [5, 20, 35, 50, 65]]
    _room(store, status="grace",
          players={"7": _player(card), "8": _player()},
          drawn=[1, 16, 31, 46, 61])
    board = _FakeMsg(1)
    chan = _FakeChan({1: board})
    _with_chan(cog, store, chan)
    _set_gold(store, 7, 0)
    asyncio.run(cog._settle("room1", [7], reason="<@7> hô BINGO"))
    assert chan.sent == []
    view = board.edits[-1]["view"]
    assert "BINGO!" in str(view.to_components())
    assert "attachment://bingo-win-7.png" in \
        str(view.to_components())
    assert "⬜" not in str(view.to_components())
    files = board.edits[-1]["attachments"]
    assert [f.filename for f in files] == ["bingo-win-7.png"]
    assert files[0].fp.read(8) == b"\x89PNG\r\n\x1a\n"
    labels = [i.label for i in view.items]
    assert "Mở ván mới" in labels and "BINGO!" not in labels
    assert _gold(store, 7) == 1800


def test_render_bingo_card_image_states_and_cache():
    """Ảnh thẻ: chưa quay / đã quay vài số / hàng thắng đều PNG
    760px, khác nhau từng trạng thái, cache trả cùng bytes."""
    import io as _io
    from PIL import Image
    card = [[7, 24, 40, 46, 71], [12, 16, 41, 50, 67],
            [1, 21, 0, 57, 63], [13, 29, 44, 47, 62],
            [9, 28, 35, 53, 73]]
    fresh = render_bingo_card(card, [], player_name="Senti Đại Đế",
                              ticket=1000, pot=2000)
    drawn = render_bingo_card(card, [7, 24, 41, 57],
                              player_name="Senti Đại Đế",
                              ticket=1000, pot=2000)
    win = render_bingo_card(
        card, [1, 21, 57, 63],
        win_line=[(2, c) for c in range(5)],
        player_name="Senti Đại Đế", ticket=1000, pot=2000)
    for png in (fresh, drawn, win):
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        img = Image.open(_io.BytesIO(png))
        assert img.size == (760, 1084)
    assert len({fresh, drawn, win}) == 3
    # Cache: cùng trạng thái không render lại.
    assert render_bingo_card(card, [57, 41, 24, 7],
                             player_name="Senti Đại Đế",
                             ticket=1000, pot=2000) is drawn
    # Ô FREE giữa thẻ tím, ô chưa quay sáng, ô đã quay màu cột đỏ.
    img = Image.open(_io.BytesIO(drawn)).convert("RGB")
    assert img.getpixel((36 + 2 * 140 + 10,
                         184 + 118 + 2 * 140 + 10)) == \
        (124, 58, 237)                       # FREE tím
    assert img.getpixel((36 + 8, 184 + 118 + 8)) == (239, 68, 68)
    assert img.getpixel((36 + 2 * 140 + 8,
                         184 + 118 + 8)) == (250, 248, 255)


def test_view_card_sends_image_ephemeral():
    cog, store = _cog()
    card = [[1, 16, 31, 46, 61], [2, 17, 32, 47, 62],
            [3, 18, 0, 48, 63], [4, 19, 34, 49, 64],
            [5, 20, 35, 50, 65]]
    _room(store, status="drawing", players={"7": _player(card)},
          drawn=[1, 16, 31, 46])
    sent = []
    asyncio.run(cog.action(_interaction(7, sent), "view", "room1"))
    _text, kwargs = sent[-1]
    assert kwargs["ephemeral"] is True
    assert kwargs["file"].filename == "bingo-card.png"
    assert "attachment://bingo-card.png" in \
        str(kwargs["view"].to_components())
    assert "4/5" in str(kwargs["view"].to_components())
    assert "⬜" not in str(kwargs["view"].to_components())
