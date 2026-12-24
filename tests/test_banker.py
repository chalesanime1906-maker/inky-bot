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


def _interaction(uid, sent):
    return SimpleNamespace(user=SimpleNamespace(id=uid), guild=None,
                           response=FakeResp(sent))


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
    # 20 nút cược + Quay sớm/Đóng/Số dư.
    assert len(items) == 23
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
