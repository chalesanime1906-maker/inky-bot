"""Đua thú chung một trường: nhiều người, nhiều vé, một cuộc đua.

`iyduathu` mở trường 30 giây, `iyduathu 1000 3 5` vào vé 1.000/con.
Không có lệnh riêng cho trường chung — vẫn đúng một lệnh duathu.
"""
import asyncio
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky import cogs_minigames as cm
from inky import games_logic as gl
from inky import neko_logic as nk
from inky.bot import build_bot
from inky.store import MemoryStore


def _board_text(view):
    texts = []
    for comp in view.to_components():
        for child in comp.get("components", []):
            if child["type"] == 10:
                texts.append(child["content"])
    return "\n".join(texts)


def _harness():
    bot = build_bot()
    bot.store = MemoryStore()
    asyncio.run(bot.setup_hook())
    cog = bot.get_cog("Minigames")
    sent, edits = [], []

    class FakeMsg:
        def __init__(self, mid):
            self.id = mid

        async def edit(self, content=None, embed=None, view=None,
                       attachments=None):
            edits.append((_board_text(view) if view else content,
                          attachments))
            return self

    class FakeChannel:
        id = 777
        guild = None

        async def fetch_message(self, mid):
            return FakeMsg(mid)

    bot.get_channel = lambda cid: FakeChannel()
    real_sleep = asyncio.sleep

    class FastAsyncio:
        Lock = asyncio.Lock
        create_task = staticmethod(asyncio.create_task)
        to_thread = staticmethod(asyncio.to_thread)

        @staticmethod
        async def sleep(_s):
            await real_sleep(0)

    cm.asyncio = FastAsyncio

    def ctx(uid):
        async def send(content=None, view=None, file=None, **kw):
            sent.append((content, _board_text(view) if view else None,
                         file, kw))
            return FakeMsg(900 + len(sent))

        return SimpleNamespace(
            author=SimpleNamespace(id=uid, bot=False),
            channel=FakeChannel(), guild=None, interaction=None,
            send=send)

    def seed(uid, gold=100_000):
        user = bot.store.user(uid)
        nk.add_gold(user, gold - nk.gold_of(user))
        bot.store.save_user(user)

    return bot, cog, sent, edits, ctx, seed


def test_race_picks_parse_and_multi_payout():
    assert gl.parse_race_picks("3") == [2]
    assert gl.parse_race_picks("3 5") == [2, 4]
    assert gl.parse_race_picks("3,5,3") == [2, 4]  # trùng chỉ 1 vé
    assert gl.parse_race_picks("1/6") == [0, 5]
    assert gl.parse_race_picks("0") is None
    assert gl.parse_race_picks("7") is None
    assert gl.parse_race_picks("ngua") is None
    assert gl.parse_race_picks("") is None
    # 2 vé 1.000, trúng 1 vé nhận 4.500, vé kia mất
    assert gl.race_multi_payout(1000, [2, 4], 4) == 4500
    assert gl.race_multi_payout(1000, [2, 4], 0) == 0
    results = gl.race_room_results([
        {"user_id": 1, "pick": 0, "amount": 1000},
        {"user_id": 1, "pick": 3, "amount": 1000},
        {"user_id": 2, "pick": 0, "amount": 2000},
        {"user_id": 3, "pick": 5, "amount": 500},
    ], winner=0)
    assert results[1] == {"user_id": 1, "stake": 2000,
                          "payout": 4500, "net": 2500}
    assert results[2]["payout"] == 9000
    assert results[3] == {"user_id": 3, "stake": 500,
                          "payout": 0, "net": -500}


def test_duathu_shared_room_multi_bet_and_settle_once():
    bot, cog, sent, edits, ctx, seed = _harness()
    seed(42)
    seed(43)
    seed(44)
    # Người đầu mở trường kèm vé 2 con: 1.000/con, trừ tổng 2.000
    asyncio.run(cog.duathu.callback(cog, ctx(42), 1000, con="1 4"))
    rooms = bot.store.list_all("race_rooms")
    assert len(rooms) == 1
    room = rooms[0]
    assert room["status"] == "open" and room["host_id"] == 42
    assert {(b["user_id"], b["pick"], b["amount"])
            for b in room["bets"]} == {(42, 0, 1000), (42, 3, 1000)}
    assert nk.gold_of(bot.store.user(42)) == 98_000
    # Board mở trường có ảnh sân đua + nút 6 thú
    board_text = sent[0][1]
    assert "TRƯỜNG ĐUA INKY" in board_text
    assert sent[0][2] is not None  # file ảnh race.jpg
    # Người thứ hai vào cùng trường, cược thêm con 1 + con 2
    asyncio.run(cog.duathu.callback(cog, ctx(43), 2000, con="1"))
    asyncio.run(cog.duathu.callback(cog, ctx(43), 500, con="2"))
    # Người thứ ba cược con 6
    asyncio.run(cog.duathu.callback(cog, ctx(44), 500, con="6"))
    rooms = bot.store.list_all("race_rooms")
    assert len(rooms) == 1  # vẫn một trường chung, không mở thêm
    room = rooms[0]
    assert len({b["user_id"] for b in room["bets"]}) == 3
    assert nk.gold_of(bot.store.user(43)) == 97_500
    # Cược vượt trần gộp 250k/con bị chặn, không trừ tiền
    asyncio.run(cog.duathu.callback(cog, ctx(43), 250_000, con="1"))
    assert nk.gold_of(bot.store.user(43)) == 97_500
    # Đua: ép Ngựa (con 1) về nhất ngay nhịp đầu
    room["status"] = "running"
    room["positions"] = [11, 0, 0, 0, 0, 0]
    bot.store.put("race_rooms", room["_id"], room)
    real_tick = gl.race_tick
    gl.race_tick = lambda positions, rng=None: 0
    try:
        asyncio.run(cog._race_room_run(room["_id"]))
    finally:
        gl.race_tick = real_tick
    # 42: vé Ngựa 1.000 -> 4.500, vé Cáo mất. 98.000 + 4.500
    assert nk.gold_of(bot.store.user(42)) == 102_500
    # 43: vé Ngựa 2.000 -> 9.000, vé Thỏ 500 mất. 97.500 + 9.000
    assert nk.gold_of(bot.store.user(43)) == 106_500
    # 44: vé Ếch mất trắng
    assert nk.gold_of(bot.store.user(44)) == 99_500
    assert bot.store.list_all("race_rooms") == []
    final_text, final_files = edits[-1]
    assert "Ngựa" in final_text and "về nhất" in final_text
    assert "<@42>" in final_text and "<@43>" in final_text
    assert final_files and final_files[0].filename == "race.jpg"


def test_duathu_open_only_and_no_bet_room_cancels():
    bot, cog, sent, edits, ctx, seed = _harness()
    seed(42)
    # Chỉ mở trường, chưa cược
    asyncio.run(cog.duathu.callback(cog, ctx(42)))
    room = bot.store.list_all("race_rooms")[0]
    assert room["bets"] == [] and room["status"] == "open"
    # Gõ lại khi trường đang mở: báo trường cũ, không mở trường thứ hai
    asyncio.run(cog.duathu.callback(cog, ctx(43)))
    assert len(bot.store.list_all("race_rooms")) == 1
    assert "đang nhận cược" in sent[-1][0]
    # Hết giờ không ai cược: hủy trường, không ai mất tiền
    room["deadline"] = time.time() - 1
    bot.store.put("race_rooms", room["_id"], room)
    asyncio.run(cog._race_room_countdown(room["_id"]))
    assert bot.store.list_all("race_rooms") == []
    assert "đã đóng" in edits[-1][0]
    assert nk.gold_of(bot.store.user(42)) == 100_000


def test_duathu_is_the_only_race_command():
    bot, cog, sent, edits, ctx, seed = _harness()
    names = {c.name for c in bot.commands}
    assert "duathu" in names
    assert "truongdua" not in names
    slash = {c.name for c in bot.tree.get_commands()}
    assert "duathu" in slash and "truongdua" not in slash
    assert len(slash) == 97  # + /wordladder


def test_race_image_renders_all_statuses():
    from inky.race_image import race_image
    bets = [{"user_id": 1, "pick": 3, "amount": 2000},
            {"user_id": 2, "pick": 1, "amount": 5000}]
    for status, kwargs in (
            ("open", {"countdown": 24}),
            ("running", {}),
            ("settled", {"winner": 1}),
            ("cancelled", {})):
        data = race_image([7, 12, 5, 9, 8, 6], bets,
                          status=status, **kwargs)
        assert data[:2] == b"\xff\xd8"  # JPEG
        assert 20_000 < len(data) < 250_000
