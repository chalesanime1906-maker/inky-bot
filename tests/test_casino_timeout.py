"""Regression tài xỉu/bầu cua/xóc đĩa/nhà cái timeout 25/12:
nút cược mở modal ngay không đọc store, modal submit ack trước
ghi store, nút tổng kết ack trước check phòng, dispatch đôi không
mở 2 modal/trừ đôi, board cũ persistent, restart giữa ván có cược
chốt đúng tiền, board chính rút gọn + nút Chi tiết."""
import asyncio
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky import cogs_neko
from inky.cogs_banker import Banker, BankerActionButton, BankerBetButton
from inky.cogs_games import BauCuaBetButton, BauCuaView, Games
from inky.cogs_minigames import Minigames, XocDiaBetButton, XocDiaView
from inky.cogs_neko import Neko, TaiXiuBetButton, TaiXiuView
from inky.common import CasinoDetailButton, CasinoNewButton
from inky.store import JsonFileStore, MemoryStore


class FakeResp:
    def __init__(self, log):
        self.log, self.done = log, False

    def is_done(self):
        return self.done

    async def defer(self, ephemeral=False):
        self.log.append("ack")
        self.done = True

    async def send_modal(self, modal):
        self.log.append(("modal", modal.room_id, modal.choice))
        self.done = True

    async def send_message(self, text=None, **kw):
        self.log.append(("msg", text))
        self.done = True


class FakeFollowup:
    def __init__(self, log):
        self.log = log

    async def send(self, text=None, **kw):
        self.log.append(("followup", text))
        return SimpleNamespace(id=1)


def _interaction(log, uid=7, cog=None, message_id=111):
    return SimpleNamespace(
        user=SimpleNamespace(id=uid, mention=f"<@{uid}>"),
        guild=None, channel=SimpleNamespace(id=555),
        message=SimpleNamespace(id=message_id),
        response=FakeResp(log), followup=FakeFollowup(log),
        client=SimpleNamespace(get_cog=lambda name: cog,
                               store=None))


class LoggingStore(MemoryStore):
    def __init__(self, log):
        super().__init__()
        self.log = log

    def get(self, coll, key):
        self.log.append(("store_get", coll))
        return super().get(coll, key)

    def put_many(self, docs):
        self.log.append(("put_many", [d[0] for d in docs]))
        return super().put_many(docs)


def _bare(cls, store):
    cog = object.__new__(cls)
    cog.store = store
    cog._bet_lock = asyncio.Lock()
    emoji = SimpleNamespace(get=lambda name, guild=None: "")
    try:
        cog.emoji = emoji
    except AttributeError:  # property qua bot.get_cog("Neko")
        cog.bot = SimpleNamespace(
            store=store, get_cog=lambda name: SimpleNamespace(
                emoji=emoji), get_channel=lambda cid: None)
    cog.em = lambda name, guild=None: ""
    cog.gold = lambda guild=None: ""
    return cog


def _seed_user(store, uid, gold):
    user = store.user(uid)
    user["gold"] = gold
    store.save_user(user)


def test_bet_buttons_open_modal_without_store_and_no_double():
    """Board mới: room_id trong custom_id, callback không chạm
    store; dispatch đôi cùng interaction chỉ mở 1 modal."""
    cases = [
        (TaiXiuBetButton("room1", "tai", "Tài", 3), "tai"),
        (BauCuaBetButton("room1", "cua", "Cua"), "cua"),
        (XocDiaBetButton("room1", "chan", "Chẵn", 3), "chan"),
        (BankerBetButton("room1", "le", "Lẻ", 4), "le"),
    ]
    for button, choice in cases:
        log = []
        cog = SimpleNamespace(store=LoggingStore(log))
        inter = _interaction(log, cog=cog)
        asyncio.run(_gather_same(button, inter))
        modals = [e for e in log if isinstance(e, tuple)
                  and e[0] == "modal"]
        assert modals == [("modal", "room1", choice)], (button, log)
        assert not [e for e in log if isinstance(e, tuple)
                    and e[0].startswith("store")], log


async def _gather_same(button, inter):
    await asyncio.gather(button.callback(inter),
                         button.callback(inter))


def test_place_bet_acks_before_store_all_games():
    """Submit modal: ack ephemeral trước mọi đọc/ghi store, cược
    ghi + trừ tiền một put_many, kết quả followup ephemeral."""
    now = time.time()
    scenarios = []
    # tài xỉu
    log = []
    store = LoggingStore(log)
    _seed_user(store, 7, 5000)
    store.put("taixiu_rooms", "r1", {"channel_id": 555,
              "status": "open", "deadline": now + 45, "bets": []})
    cog = _bare(Neko, store)
    log.clear()
    asyncio.run(cog.place_bet(_interaction(log), "r1", "tai", "1000"))
    scenarios.append((log, store, "taixiu_rooms", "r1"))
    # bầu cua
    log = []
    store = LoggingStore(log)
    _seed_user(store, 7, 5000)
    store.put("baucua_rooms", "r1", {"channel_id": 555,
              "status": "open", "deadline": now + 30, "bets": []})
    cog = _bare(Games, store)
    log.clear()
    asyncio.run(cog.place_baucua_bet(_interaction(log), "r1",
                                     "cua", "1000"))
    scenarios.append((log, store, "baucua_rooms", "r1"))
    # xóc đĩa
    log = []
    store = LoggingStore(log)
    _seed_user(store, 7, 5000)
    store.put("xocdia_rooms", "r1", {"channel_id": 555,
              "status": "open", "deadline": now + 30, "bets": []})
    cog = _bare(Minigames, store)
    log.clear()
    asyncio.run(cog.place_xocdia_bet(_interaction(log), "r1",
                                     "chan", "1000"))
    scenarios.append((log, store, "xocdia_rooms", "r1"))
    # nhà cái
    log = []
    store = LoggingStore(log)
    _seed_user(store, 7, 5000)
    store.put("nhacai_rooms", "r1", {
        "channel_id": 555, "banker_id": 99, "pool": 100000,
        "initial_pool": 100000, "max_bet": 5000, "round": 1,
        "status": "open", "bets": [], "deadline": now + 45})
    cog = _bare(Banker, store)

    async def no_edit(room, disabled=False):
        return None
    cog._edit_board = no_edit
    log.clear()
    asyncio.run(cog.place_bet(_interaction(log), "r1", "tai", "1000"))
    scenarios.append((log, store, "nhacai_rooms", "r1"))

    for log, store, coll, rid in scenarios:
        assert log[0] == "ack", (coll, log)
        assert ("put_many", ["users", coll]) in log, (coll, log)
        assert any(isinstance(e, tuple) and e[0] == "followup"
                   and "Đã cược **1,000**" in e[1] for e in log), log
        assert store.get(coll, rid)["bets"][0]["amount"] == 1000
        assert store.user(7)["gold"] == 4000


def test_place_bet_concurrent_no_lost_bet_and_locked_room_error():
    """Hai submit song song khác cửa: cả hai cược còn nguyên, trừ
    đúng tổng. Phòng khóa: lỗi ephemeral rõ, không trừ tiền."""
    log = []
    store = LoggingStore(log)
    _seed_user(store, 7, 5000)
    store.put("taixiu_rooms", "r1", {"channel_id": 555,
              "status": "open", "deadline": time.time() + 45,
              "bets": []})
    cog = _bare(Neko, store)

    async def both():
        await asyncio.gather(
            cog.place_bet(_interaction([]), "r1", "tai", "1000"),
            cog.place_bet(_interaction([]), "r1", "so11", "500"))
    asyncio.run(both())
    bets = {(b["choice"], b["amount"])
            for b in store.get("taixiu_rooms", "r1")["bets"]}
    assert bets == {("tai", 1000), ("so11", 500)}
    assert store.user(7)["gold"] == 3500

    store.put("taixiu_rooms", "r2", {"channel_id": 555,
              "status": "locked", "deadline": time.time() - 1,
              "bets": []})
    log.clear()
    asyncio.run(cog.place_bet(_interaction(log), "r2", "tai", "100"))
    assert log[0] == "ack"
    assert any("khóa cược rồi" in str(e) and "chưa trừ" in str(e)
               for e in log), log
    assert store.user(7)["gold"] == 3500


def test_summary_new_button_acks_first_and_no_double_reopen():
    log = []
    calls = []

    class Cog:
        async def casino_reopen(self, interaction, kind):
            calls.append(kind)
            log.append("reopen")
    inter = _interaction(log, cog=Cog())
    button = CasinoNewButton("taixiu")

    async def twice():
        await asyncio.gather(button.callback(inter),
                             button.callback(inter))
    asyncio.run(twice())
    assert log == ["ack", "reopen"], log
    assert calls == ["taixiu"]


def test_banker_action_acks_first_and_error_followup():
    log = []
    store = MemoryStore()
    cog = _bare(Banker, store)
    cog.bot = SimpleNamespace(get_cog=lambda name: cog)
    inter = _interaction(log, uid=99, cog=cog)
    button = BankerActionButton("close", "khongco", "Rút quỹ", 4)
    asyncio.run(button.callback(inter))
    assert log[0] == "ack", log
    assert any(isinstance(e, tuple) and e[0] == "followup"
               and "đóng rồi" in e[1] for e in log), log


def test_old_board_buttons_still_open_modal_after_restart():
    """Board cũ custom_id không room_id: view persistent tìm phòng
    theo message_id, mở modal; phòng khóa báo ephemeral."""
    now = time.time()
    store = MemoryStore()
    store.put("taixiu_rooms", "r1", {"channel_id": 555,
              "message_id": 111, "status": "open",
              "deadline": now + 45, "bets": []})
    store.put("baucua_rooms", "r2", {"channel_id": 555,
              "message_id": 222, "status": "open",
              "deadline": now + 30, "bets": []})
    store.put("xocdia_rooms", "r3", {"channel_id": 555,
              "message_id": 333, "status": "open",
              "deadline": now + 30, "bets": []})
    neko = _bare(Neko, store)
    games = _bare(Games, store)
    mini = _bare(Minigames, store)
    for view, label, mid, room in (
            (TaiXiuView(neko), "Tài", 111, "r1"),
            (BauCuaView(games), "Cua", 222, "r2"),
            (XocDiaView(mini), "🔴⚪ Chẵn", 333, "r3")):
        log = []
        button = next(b for b in view.items if b.label == label)
        asyncio.run(button.callback(
            _interaction(log, message_id=mid)))
        assert any(isinstance(e, tuple) and e[0] == "modal"
                   and e[1] == room for e in log), (label, log)
    # Phòng đã khóa: báo rõ thay vì timeout.
    store.put("taixiu_rooms", "r1", {"channel_id": 555,
              "message_id": 111, "status": "locked",
              "deadline": now - 1, "bets": []})
    log = []
    button = next(b for b in TaiXiuView(neko).items
                  if b.label == "Tài")
    asyncio.run(button.callback(_interaction(log, message_id=111)))
    assert any("khóa cược rồi" in str(e) for e in log), log


def test_restart_mid_round_with_bet_settles_and_summary_buttons():
    """Restart giữa ván (deadline qua lúc offline, đã có cược trừ
    tiền): chốt theo dice đã lưu, trả đúng, tổng kết có nút
    Mở ván mới/Số dư, room dọn sạch, không 'không ai cược'."""
    store = MemoryStore()
    _seed_user(store, 7, 4000)  # đã trừ 1.000 cược Tài
    store.put("taixiu_rooms", "r1", {
        "channel_id": 555, "message_id": 111, "countdown_id": 112,
        "dice_id": 113, "status": "open",
        "deadline": time.time() - 5, "dice": [6, 6, 5],
        "bets": [{"user_id": 7, "choice": "tai", "amount": 1000}]})
    cog = _bare(Neko, store)
    cog._rooms, cog._settling = {}, set()
    sent = []

    class Msg:
        def __init__(self, mid):
            self.id = mid

        async def edit(self, **kw):
            sent.append(("edit", self.id))
            return self

    class Channel:
        id, guild = 555, None

        async def fetch_message(self, mid):
            return Msg(mid)

        async def send(self, content=None, **kw):
            sent.append(("send", kw.get("view")))
            return Msg(999)
    cog.bot = SimpleNamespace(get_channel=lambda cid: Channel())

    async def no_reveal(msg, frames):
        return True
    orig = cogs_neko.util.reveal_steps
    cogs_neko.util.reveal_steps = no_reveal
    try:
        asyncio.run(cog._lock_and_roll("r1"))
    finally:
        cogs_neko.util.reveal_steps = orig
    assert store.user(7)["gold"] == 6000  # nhận x2 = 2.000
    assert store.get("taixiu_rooms", "r1") is None
    views = [v for kind, v in sent if kind == "send" and v]
    assert views, sent
    ids = [b.custom_id for b in views[-1].items]
    assert ids == ["inky_casino_new:taixiu", "inky_casino_bal"], ids


def test_board_short_with_detail_button():
    store = MemoryStore()
    neko = _bare(Neko, store)
    e = neko.taixiu_embed({"bets": []})
    assert e.fields == []
    assert len(e.description.splitlines()) <= 2
    assert "250,000" in e.description
    view = TaiXiuView(neko, board=e, room_id="r1")
    labels = [b.label for b in view.items]
    assert labels[-1] == "Chi tiết" and len(labels) == 21
    assert view.items[1].custom_id == "inky_taixiu_bet:r1:tai"
    # Nút Chi tiết ack + ephemeral tỉ lệ đầy đủ.
    log = []
    asyncio.run(CasinoDetailButton("taixiu").callback(
        _interaction(log)))
    assert log[0] == "ack"
    assert any("x11" in str(e) for e in log), log


def test_put_many_one_persist(tmp_path):
    path = tmp_path / "store.json"
    store = JsonFileStore(path)
    calls = []
    orig = store._persist
    store._persist = lambda: (calls.append(1), orig())
    store.put_many([("users", "7", {"gold": 1}),
                    ("taixiu_rooms", "r1", {"bets": []})])
    assert len(calls) == 1
    again = JsonFileStore(path)
    assert again.user(7)["gold"] == 1
    assert again.get("taixiu_rooms", "r1") is not None


def test_legacy_dynamic_buttons_ended_board_notice():
    """Board cũ vắt restart (custom_id không room_id): DynamicItem
    nhận, ván kết thúc báo ephemeral rõ, ván mở mở modal."""
    from inky.cogs_games import BauCuaLegacyBetButton
    from inky.cogs_minigames import XocDiaLegacyBetButton
    from inky.cogs_neko import TaiXiuLegacyBetButton
    store = MemoryStore()  # không phòng nào: ván đã kết thúc/xóa
    neko, games, mini = (_bare(Neko, store), _bare(Games, store),
                         _bare(Minigames, store))
    cogs = {"Neko": neko, "Games": games, "Minigames": mini}
    for button in (TaiXiuLegacyBetButton("tai", "Tài"),
                   BauCuaLegacyBetButton("cua", "Cua"),
                   XocDiaLegacyBetButton("chan", "Chẵn")):
        log = []
        inter = _interaction(log)
        inter.client = SimpleNamespace(
            get_cog=lambda name: cogs[name])
        asyncio.run(button.callback(inter))
        assert any("đã kết thúc/khóa cược rồi" in str(e)
                   and "Mở ván mới" in str(e) for e in log), log
        assert not any(isinstance(e, tuple) and e[0] == "modal"
                       for e in log)
    # Ván cũ còn mở sau restart: modal đúng room theo message_id.
    store.put("taixiu_rooms", "old1", {
        "channel_id": 555, "message_id": 111, "status": "open",
        "deadline": time.time() + 45, "bets": []})
    log = []
    inter = _interaction(log)
    inter.client = SimpleNamespace(get_cog=lambda name: cogs[name])
    asyncio.run(TaiXiuLegacyBetButton("tai", "Tài").callback(inter))
    assert ("modal", "old1", "tai") in log, log


def test_help_qr_cache_learned_from_edit_result():
    """Quay Trang chính upload QR xong học URL CDN từ resource/
    component của response edit, lần sau cdn-cache không upload.
    Callback đúng một request edit_message, không defer+edit."""
    import inky.bot as botmod
    from inky.bot import HelpView
    botmod._DONATE_CDN.update(url=None, expires=0.0)
    view = HelpView()
    select = view.items[0]
    events = []
    url = ("https://cdn.discordapp.com/attachments/1/2/"
           f"donate_card.png?ex={int(time.time()) + 3600:x}&hm=x")

    class Resp:
        def is_done(self):
            return any(isinstance(e, tuple) for e in events)

        async def edit_message(self, **kwargs):
            events.append(("edit", kwargs.get("attachments")))
            # Attachments rỗng như real-test Components V2: URL
            # chỉ nằm trong MediaGallery component media.
            media = SimpleNamespace(url=url, proxy_url=None)
            gallery = SimpleNamespace(
                items=[SimpleNamespace(media=media)])
            return SimpleNamespace(resource=SimpleNamespace(
                attachments=[],
                components=[SimpleNamespace(children=[gallery])]))

    def make_inter():
        return SimpleNamespace(
            data={"values": ["home"]}, response=Resp(),
            message=SimpleNamespace(
                id=777, attachments=[], components=[],
                flags=SimpleNamespace(
                    is_components_v2=lambda: True)),
            followup=SimpleNamespace(
                send=lambda *a, **k: asyncio.sleep(0)))

    async def run_once():
        await select.callback(make_inter())
        if botmod._DONATE_LEARN_TASKS:
            await asyncio.gather(*botmod._DONATE_LEARN_TASKS)

    asyncio.run(run_once())
    first = [e for e in events if isinstance(e, tuple)][0]
    assert first[1] and first[1][0].filename == "donate_card.png"
    assert botmod._DONATE_CDN["url"] == url
    assert botmod._DONATE_DIAG["learn"].startswith(
        "learned:component:donate_card.png")
    events.clear()
    asyncio.run(run_once())
    second = [e for e in events if isinstance(e, tuple)][0]
    # Cache CDN + tin không attachment cũ: không kèm attachments.
    assert second[1] is None, events
    botmod._DONATE_CDN.update(url=None, expires=0.0)
