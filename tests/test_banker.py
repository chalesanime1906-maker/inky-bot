"""Tài xỉu nhà cái người chơi: bảo chứng quỹ kịch bản xấu nhất,
từ chối vượt quỹ, tiền bảo toàn, đóng rút quỹ, restart không trả đôi."""
import asyncio
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky.bot import HELP_CATEGORIES
from inky.cogs_banker import (Banker, choice_wins_total,
                              max_additional_bet,
                              worst_net_obligation)
from inky.store import MemoryStore


def _bet(uid, choice, amount):
    return {"user_id": uid, "choice": choice, "amount": amount,
            "paid": False, "net": 0}


def test_worst_case_obligation_number_and_tai():
    # Số 11 x11 + Tài: tổng 11 trả 11.000+2.000, cược 2.000
    # -> nghĩa vụ ròng xấu nhất 11.000.
    bets = [_bet(1, "so11", 1000), _bet(2, "tai", 1000)]
    assert worst_net_obligation(bets) == 11_000
    # Cửa đối nghịch tự cân: Tài 1000 + Xỉu 1000, tổng nào cũng
    # trả đúng 2.000 (bão cả hai thua nhà cái lãi), nghĩa vụ ròng 0.
    bets = [_bet(1, "tai", 1000), _bet(2, "xiu", 1000)]
    assert worst_net_obligation(bets) == 0
    # Quỹ 10.000 bảo chứng thêm cửa số: x11 -> 10x <= 10.000.
    assert max_additional_bet([], 10_000, "so11") == 1000
    # Cửa Tài: x <= quỹ.
    assert max_additional_bet([], 10_000, "tai") == 10_000
    # Đã có Xỉu 1000, thêm Tài được quỹ + 1000 (đối nghịch cân).
    assert max_additional_bet([_bet(2, "xiu", 1000)], 10_000,
                              "tai") == 11_000
    assert choice_wins_total("tai", 18) is False   # bão
    assert choice_wins_total("xiu", 3) is False
    assert choice_wins_total("chan", 18) is True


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
    cog = Banker(bot)
    return cog, store


def _room(store, pool=10_000, bets=None, status="open"):
    room = {"channel_id": 555, "guild_id": 1, "banker_id": 99,
            "pool": pool, "initial_pool": pool, "max_bet": 5000,
            "round": 1, "status": status, "phase": status,
            "bets": bets or [], "deadline": time.time() + 45,
            "empty_streak": 0, "close_after": False, "dice": None,
            "pool_applied": False, "summary_sent": False,
            "refunded": False, "message_id": 1}
    return store.put("nhacai_rooms", "room1", room)


class FakeFollowup:
    def __init__(self, sent):
        self.sent = sent

    async def send(self, text=None, **kwargs):
        self.sent.append((text, kwargs))


def _interaction(uid, sent):
    return SimpleNamespace(user=SimpleNamespace(id=uid), guild=None,
                           response=FakeResp(sent),
                           followup=FakeFollowup(sent))


def _gold(store, uid):
    return int(store.user(uid).get("gold", 0) or 0)


def _set_gold(store, uid, amount):
    user = store.user(uid)
    user["gold"] = amount
    store.save_user(user)


def test_place_bet_rejects_over_cover_and_banker_self_bet():
    cog, store = _cog()
    _room(store, pool=10_000)
    _set_gold(store, 7, 50_000)
    sent = []
    # Cửa số bảo chứng tối đa 1.000, cược 2.000 bị từ chối.
    asyncio.run(cog.place_bet(_interaction(7, sent), "room1",
                              "so11", "2000"))
    assert "bảo chứng được **1,000**" in sent[-1][0]
    assert _gold(store, 7) == 50_000          # không trừ tiền
    assert store.get("nhacai_rooms", "room1")["bets"] == []
    # Nhà cái tự cược bị chặn.
    asyncio.run(cog.place_bet(_interaction(99, sent), "room1",
                              "tai", "100"))
    assert "không tự cược" in sent[-1][0]
    # Cược hợp lệ trừ tiền + gộp cùng cửa.
    async def no_edit(room, disabled=False):
        return None
    cog._edit_board = no_edit
    asyncio.run(cog.place_bet(_interaction(7, sent), "room1",
                              "so11", "600"))
    asyncio.run(cog.place_bet(_interaction(7, sent), "room1",
                              "so11", "400"))
    room = store.get("nhacai_rooms", "room1")
    assert room["bets"] == [{"user_id": 7, "choice": "so11",
                             "amount": 1000, "paid": False,
                             "net": 0}]
    assert _gold(store, 7) == 49_000


def test_settle_conserves_money_and_restart_no_double_pay():
    cog, store = _cog()
    bets = [_bet(7, "so11", 1000), _bet(8, "tai", 1000),
            _bet(9, "xiu", 2000)]
    room = _room(store, pool=20_000, bets=bets, status="locked")
    for uid in (7, 8, 9):
        _set_gold(store, uid, 0)
    # Dice 5+3+3=11: số 11 nhận 11.000, Tài nhận 2.000, Xỉu mất.
    stakes, payouts, net = cog.settle_bets(room, [5, 3, 3])
    assert (stakes, payouts, net) == (4000, 13_000, -9000)
    assert _gold(store, 7) == 11_000
    assert _gold(store, 8) == 2000
    assert _gold(store, 9) == 0
    room = store.get("nhacai_rooms", "room1")
    assert room["pool"] == 11_000
    # Bảo toàn: người chơi + quỹ = cược đã giữ + quỹ đầu.
    assert 11_000 + 2000 + room["pool"] == 4000 + 20_000
    # Restart chốt lại: không trả đôi, quỹ không đổi.
    cog.settle_bets(room, [5, 3, 3])
    assert _gold(store, 7) == 11_000
    assert store.get("nhacai_rooms", "room1")["pool"] == 11_000


def test_close_refunds_pool_with_session_pl():
    cog, store = _cog()
    room = _room(store, pool=13_500, status="between")
    room["initial_pool"] = 10_000
    room["round"] = 3
    store.put("nhacai_rooms", "room1", room)
    _set_gold(store, 99, 100)
    asyncio.run(cog._close_room("room1", reason="Nhà cái đóng sòng"))
    assert _gold(store, 99) == 13_600       # hoàn đủ quỹ còn
    assert store.get("nhacai_rooms", "room1") is None
    # Đóng lại lần hai không hoàn đôi (phòng đã xóa).
    asyncio.run(cog._close_room("room1", reason="lại"))
    assert _gold(store, 99) == 13_600


def test_after_round_next_close_and_afk():
    cog, store = _cog()
    _room(store, pool=10_000, status="locked")
    asyncio.run(cog._after_round("room1", empty=False))
    room = store.get("nhacai_rooms", "room1")
    assert room["status"] == "between"
    assert room["next_at"] > time.time()
    # Quỹ cạn dưới 1.000 -> tự đóng hoàn phần còn.
    room = _room(store, pool=500, status="locked")
    _set_gold(store, 99, 0)
    asyncio.run(cog._after_round("room1", empty=False))
    assert _gold(store, 99) == 500
    assert store.get("nhacai_rooms", "room1") is None
    # 2 ván trống liên tiếp -> đóng hoàn quỹ.
    room = _room(store, pool=10_000, status="locked")
    room["empty_streak"] = 2
    store.put("nhacai_rooms", "room1", room)
    _set_gold(store, 99, 0)
    asyncio.run(cog._after_round("room1", empty=True))
    assert _gold(store, 99) == 10_000


def test_board_layout_emoji_and_help():
    cog, store = _cog()
    room = _room(store)
    view = cog.board_view(room)
    items = view.items
    # 20 nút cược + Quay sớm/Đóng/Số dư/Chi tiết.
    assert len(items) == 24
    labels = [i.label for i in items]
    assert labels[:4] == ["Xỉu", "Tài", "Chẵn", "Lẻ"]
    assert "Số 18" in labels and "Quay sớm" in labels
    assert "Rút quỹ" in labels and "Số dư của tôi" in labels
    room["bets"] = [_bet(7, "tai", 100)]
    labels = [i.label for i in cog.board_view(room).items]
    assert "Đóng sòng sau ván này" in labels
    embed = cog.board_embed(room)
    assert "TÀI XỈU NHÀ CÁI" in embed.title
    assert "<@99>" in embed.description
    assert "10,000" in embed.description
    help_text = dict((c[0], c[3]) for c in HELP_CATEGORIES)
    assert "iynhacai" in help_text["minigame"]
    for name in ("yan23_dealer", "yan23_table", "yan23_chip",
                 "yan23_chipstack"):
        assert (Path(__file__).parent.parent / "inky" / "assets"
                / "emoji" / f"{name}.png").exists()


def test_prefix_nhacai_1000_opens_board_json_store(tmp_path):
    """Regression thật 24/12: iynhacai 1000 reply 'Mở sòng lỗi'
    vì room local thiếu _id khi dựng board (store.put trả bản có
    _id nhưng bị bỏ qua). Đi đúng đường prefix + JsonFileStore."""
    from inky.store import JsonFileStore
    store = JsonFileStore(tmp_path / "inky_store.json")
    bot = SimpleNamespace(store=store, get_cog=lambda name: None,
                          get_channel=lambda cid: None)
    cog = Banker(bot)
    cog._schedule = lambda room_id: None
    _set_gold(store, 99, 5000)
    sent = []

    class Chan:
        id = 555
        guild = None

        async def send(self, *args, **kwargs):
            sent.append((args, kwargs))
            return SimpleNamespace(id=1000 + len(sent))

    chan = Chan()
    ctx = SimpleNamespace(author=SimpleNamespace(id=99),
                          channel=chan, guild=None,
                          interaction=None, send=chan.send)
    asyncio.run(cog.nhacai.callback(cog, ctx, "1000"))
    texts = [a[0] for a, _k in sent if a]
    assert not any("Mở sòng lỗi" in str(t) for t in texts)
    view = sent[0][1]["view"]
    labels = [i.label for i in view.items]
    assert len(labels) == 24 and "Số 18" in labels \
        and "Chi tiết" in labels

    def count(comps):
        return sum(1 + count(c.get("components", []))
                   for c in comps)
    # Giới hạn Discord Components V2: tối đa 40 component/tin.
    assert count(view.to_components()) <= 40
    rooms = JsonFileStore(tmp_path / "inky_store.json") \
        .list_all("nhacai_rooms")
    assert len(rooms) == 1
    assert rooms[0]["_id"] and rooms[0]["message_id"]
    assert rooms[0]["pool"] == 1000
    assert all(rooms[0]["_id"] in i.custom_id
               for i in view.items if i.custom_id
               and i.custom_id.startswith("inky_nhacai"))
    assert _gold(store, 99) == 4000     # quỹ giữ đúng 1.000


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


def _view_text(view):
    return str(view.to_components())


def test_close_edits_original_board_buttons_gone():
    """Đóng sòng lúc board đang mở: sửa chính board gốc thành đã
    đóng, không gửi container mới, đếm ngược về 0."""
    cog, store = _cog()
    room = _room(store, pool=10_000, status="open")
    room["countdown_id"] = 2
    store.put("nhacai_rooms", "room1", room)
    board, countdown = _FakeMsg(1), _FakeMsg(2)
    chan = _FakeChan({1: board, 2: countdown})
    cog.bot = SimpleNamespace(store=store,
                              get_cog=lambda name: None,
                              get_channel=lambda cid: chan)
    _set_gold(store, 99, 0)
    asyncio.run(cog._close_room("room1", reason="Nhà cái đóng sòng"))
    assert chan.sent == []                    # không tin mới
    assert len(board.edits) == 1
    view = board.edits[0]["view"]
    assert "SÒNG NHÀ CÁI ĐÃ ĐÓNG" in _view_text(view)
    assert [i.label for i in view.items] == ["Số dư của tôi"]
    assert countdown.edits[-1]["content"].startswith(
        "Đếm ngược: 0 giây")
    assert _gold(store, 99) == 10_000


def test_empty_round_summary_edits_original_board():
    cog, store = _cog()
    _room(store, pool=10_000, status="locked")
    board = _FakeMsg(1)
    chan = _FakeChan({1: board})
    cog.bot = SimpleNamespace(store=store,
                              get_cog=lambda name: None,
                              get_channel=lambda cid: chan)
    asyncio.run(cog._settle_round("room1"))
    assert chan.sent == []
    view = board.edits[-1]["view"]
    assert "VÁN 1 TRỐNG" in _view_text(view)
    labels = [i.label for i in view.items]
    assert "Ván tiếp ngay" in labels and "Số dư của tôi" in labels
    assert store.get("nhacai_rooms", "room1")["status"] == "between"


def test_round_board_single_deadline_45s_countdown_matches():
    """Deadline tính từ lúc board lên kênh; board và tin đếm ngược
    cùng một timestamp, không còn lệch 35/40."""
    cog, store = _cog()
    room = _room(store)
    room["deadline"] = time.time() - 100      # deadline cũ lúc gõ lệnh
    store.put("nhacai_rooms", "room1", room)
    chan = _FakeChan()
    before = time.time()
    room = asyncio.run(cog._send_round_board(chan, room))
    after = time.time()
    assert before + 44 <= room["deadline"] <= after + 45
    ts = f"<t:{int(room['deadline'])}:R>"
    assert ts in cog.board_embed(room).description
    countdown_text = chan.sent[1][0][0]
    assert countdown_text == f"Đếm ngược: khóa cược {ts}"
    stored = store.get("nhacai_rooms", "room1")
    assert stored["deadline"] == room["deadline"]
