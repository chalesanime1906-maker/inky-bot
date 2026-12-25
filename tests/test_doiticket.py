"""iydoiticket một chiều $ -> ticket, mọi người đổi được,
chỉ chủ board bấm, không đường ticket -> $."""
import asyncio
import random
from types import SimpleNamespace

from inky.cogs_neko import Emoji
from inky.cogs_pet import (TICKET_PRICE, PetLife, buy_tickets,
                           tickets_of)
from inky.store import MemoryStore

MEMBER = SimpleNamespace(id=7, mention="<@7>", display_name="Kou")
OTHER = SimpleNamespace(id=8, mention="<@8>", display_name="Khác")


def make(gold=200_000, tickets=0):
    store = MemoryStore()
    user = store.user(7)
    user["gold"] = gold
    if tickets:
        user["ticket_neko"] = tickets
    store.save_user(user)
    bot = SimpleNamespace(store=store,
                          user=SimpleNamespace(id=999))
    emoji = Emoji(bot)
    bot.get_cog = lambda name: SimpleNamespace(emoji=emoji)
    cog = PetLife.__new__(PetLife)
    cog.bot, cog.store = bot, store
    cog.rng = random.Random(3)
    cog._locks = {}
    return cog, store


def text_of(view):
    return "\n".join(
        child["content"] for comp in view.to_components()
        for child in comp.get("components", [])
        if child["type"] == 10)


class FakeInteraction:
    def __init__(self, user=MEMBER):
        self.user = user
        self.guild = None
        self.channel = None
        self.edited = []
        self.sent = []
        self.modals = []
        outer = self

        class Resp:
            def __init__(self):
                self.done = False

            def is_done(self):
                return self.done

            async def defer(self, ephemeral=False):
                self.done = True

            async def send_message(self, msg, ephemeral=False):
                self.done = True
                outer.sent.append((msg, ephemeral))

            async def send_modal(self, modal):
                self.done = True
                outer.modals.append(modal)

        class Follow:
            async def send(self, msg=None, **kwargs):
                outer.sent.append((msg, kwargs.get("ephemeral")))

        self.response = Resp()
        self.followup = Follow()

    async def edit_original_response(self, **kwargs):
        self.edited.append(kwargs)


def arg_of(view, label_part):
    for item in view.items:
        if label_part in (getattr(item, "label", "") or ""):
            return item.custom_id.rsplit(":", 1)[-1]
    raise AssertionError(f"không thấy nút {label_part}")


def test_board_one_way_and_confirm_buy():
    cog, store = make(gold=200_000, tickets=2)
    view = cog.doiticket_view(MEMBER)
    text = text_of(view)
    assert "200,000 $" in text and "2 ticket" in text
    assert "20,000 $/ticket" in text
    assert "không đổi ngược" in text
    selects = [i for i in view.items if hasattr(i, "options")]
    assert len(selects) == 1
    assert [o.value for o in selects[0].options] == [
        "1", "5", "10", "20", "50", "custom"]
    assert not any("Bán" in (o.label or "")
                   for o in selects[0].options)

    # Chọn 5 -> xác nhận tổng + số dư sau, đổi ngay trừ đúng.
    inter = FakeInteraction()
    asyncio.run(cog.handle_select(inter, 7, "tkqty", "5"))
    confirm = inter.edited[-1]["view"]
    assert "100,000 $" in text_of(confirm)
    assert "100,000 $" in text_of(confirm)
    assert "7 ticket" in text_of(confirm)
    arg = arg_of(confirm, "Đổi ngay")
    inter = FakeInteraction()
    asyncio.run(cog.handle(inter, 7, "tkok", arg))
    user = store.user(7)
    assert user["gold"] == 100_000
    assert tickets_of(user) == 7
    assert "Đã đổi" in text_of(inter.edited[-1]["view"])

    # Bấm đôi cùng arg cũ: token một lần, không đổi thêm.
    inter = FakeInteraction()
    asyncio.run(cog.handle(inter, 7, "tkok", arg))
    user = store.user(7)
    assert user["gold"] == 100_000 and tickets_of(user) == 7
    assert "đã xử lý" in text_of(inter.edited[-1]["view"])


def test_cancel_and_insufficient():
    cog, store = make(gold=30_000)
    confirm = cog.doiticket_confirm_view(MEMBER, None, 5)
    assert "Thiếu **70,000 $**" in text_of(confirm)
    main = [i for i in confirm.items
            if "Đổi ngay" in (getattr(i, "label", "") or "")][0]
    assert main.disabled
    # Dù bấm arg thật khi thiếu $ cũng không âm số dư.
    arg = arg_of(confirm, "Đổi ngay")
    inter = FakeInteraction()
    asyncio.run(cog.handle(inter, 7, "tkok", arg))
    assert store.user(7)["gold"] == 30_000
    assert tickets_of(store.user(7)) == 0

    confirm = cog.doiticket_confirm_view(MEMBER, None, 1)
    inter = FakeInteraction()
    asyncio.run(cog.handle(inter, 7, "tkhome",
                           arg_of(confirm, "Hủy")))
    assert "Đã hủy" in text_of(inter.edited[-1]["view"])
    assert store.user(7)["gold"] == 30_000
    assert tickets_of(store.user(7)) == 0


def test_other_cannot_click_board_and_custom_modal():
    cog, store = make()
    # Người khác (không phải chủ board) bị chặn cả select lẫn nút,
    # nhưng tự mở board của mình thì đổi được (mọi người dùng).
    inter = FakeInteraction(user=OTHER)
    asyncio.run(cog.handle_select(inter, 7, "tkqty", "5"))
    assert inter.edited == [] and inter.sent[0][1] is True
    inter = FakeInteraction(user=OTHER)
    asyncio.run(cog.handle(inter, 7, "tkok", "5-abc"))
    assert inter.edited == [] and inter.sent[0][1] is True
    assert store.user(7)["gold"] == 200_000

    other_user = store.user(8)
    other_user["gold"] = 50_000
    store.save_user(other_user)
    confirm = cog.doiticket_confirm_view(OTHER, None, 2)
    inter = FakeInteraction(user=OTHER)
    asyncio.run(cog.handle(inter, 8, "tkok",
                           arg_of(confirm, "Đổi ngay")))
    assert store.user(8)["gold"] == 10_000
    assert tickets_of(store.user(8)) == 2

    # Nhập số khác -> mở modal, không defer trước.
    inter = FakeInteraction()
    asyncio.run(cog.handle_select(inter, 7, "tkqty", "custom"))
    assert len(inter.modals) == 1 and inter.edited == []


def test_no_reverse_path_in_logic():
    user = {"gold": 0, "ticket_neko": 10}
    ok, _msg = buy_tickets(user, 1)
    assert not ok and tickets_of(user) == 10 and user["gold"] == 0
    for bad in (0, -1, 1000, "x", None):
        ok, _ = buy_tickets({"gold": 10**9}, bad)
        assert not ok
    assert TICKET_PRICE == 20_000
    import inky.cogs_pet as mod
    src = open(mod.__file__, encoding="utf-8").read()
    assert "sell_ticket" not in src and "TICKET_SELL" not in src
