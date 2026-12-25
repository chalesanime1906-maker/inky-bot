"""iyaddmoney ẩn: chỉ ID chủ bot, không slash/help, người khác im lặng."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from discord.ext import commands

from inky import neko_logic as nk
from inky.bot import HELP_CATEGORIES, build_bot
from inky.cogs_neko import Neko
from inky.store import MemoryStore

OWNER = 1377196723998556271
TARGET = 1555254841822023720


class FakeAuthor:
    def __init__(self, uid, dm_fail=False):
        self.id = uid
        self.bot = False
        self.mention = f"<@{uid}>"
        self.dm_fail = dm_fail
        self.dms = []

    async def send(self, content=None, **kwargs):
        if self.dm_fail:
            raise RuntimeError("DM đóng")
        self.dms.append((content, kwargs))
        return SimpleNamespace()


class FakeMessage:
    def __init__(self, delete_fail=False):
        self.deleted = False
        self.delete_fail = delete_fail

    async def delete(self):
        if self.delete_fail:
            raise RuntimeError("không có quyền xóa")
        self.deleted = True


class FakeCtx:
    def __init__(self, uid, dm_fail=False, delete_fail=False):
        self.author = FakeAuthor(uid, dm_fail=dm_fail)
        self.message = FakeMessage(delete_fail=delete_fail)
        self.guild = None
        self.sent = []

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))
        return SimpleNamespace()


def make_cog():
    store = MemoryStore()
    bot = SimpleNamespace(store=store, get_cog=lambda name: None)
    return Neko(bot), store


def board_text(view):
    texts = []
    for comp in view.to_components():
        for child in comp.get("components", []):
            if child["type"] == 10:
                texts.append(child["content"])
    return "\n".join(texts)


def test_addmoney_parse_amounts_and_user_id():
    assert nk.BOT_OWNER_ID == OWNER
    assert nk.parse_add_money_amount("1000") == 1000
    assert nk.parse_add_money_amount("1.000") == 1000
    assert nk.parse_add_money_amount("1,000") == 1000
    assert nk.parse_add_money_amount("1k") == 1000
    assert nk.parse_add_money_amount("1.5k") == 1500
    assert nk.parse_add_money_amount("1m") == 1_000_000
    assert nk.parse_add_money_amount("-500") == -500
    assert nk.parse_add_money_amount("0") == 0
    assert nk.parse_add_money_amount("abc") is None
    assert nk.parse_user_id(f"<@{TARGET}>") == TARGET
    assert nk.parse_user_id(f"<@!{TARGET}>") == TARGET
    assert nk.parse_user_id(str(TARGET)) == TARGET
    assert nk.parse_user_id("@user") is None


def test_addmoney_owner_adds_new_record_and_1k():
    cog, store = make_cog()
    ctx = FakeCtx(OWNER)
    # ID số chưa có record: tạo mới, parse 1k, không đụng give cap
    # hay tổng Gold nối từ.
    asyncio.run(cog.addmoney.callback(cog, ctx, str(TARGET), "1k"))
    user = store.user(TARGET)
    assert nk.gold_of(user) == 1000
    assert "give_received_amount" not in user
    assert "noitu_gold_earned" not in user
    assert ctx.message.deleted is True  # tin lệnh bị xóa khỏi kênh
    assert ctx.sent == []  # không reply công khai
    text = board_text(ctx.author.dms[0][1]["view"])
    assert "Đã thêm **1,000**" in text and f"<@{TARGET}>" in text
    assert "Số dư mới: **1,000**" in text
    # Mention cũng nhận, cộng tiếp vào record cũ.
    asyncio.run(cog.addmoney.callback(cog, ctx, f"<@{TARGET}>", "2.000"))
    assert nk.gold_of(store.user(TARGET)) == 3000


def test_addmoney_other_id_silent_no_change():
    cog, store = make_cog()
    store.save_user({"_id": str(TARGET), "gold": 500})
    ctx = FakeCtx(999999999999999999)
    asyncio.run(cog.addmoney.callback(cog, ctx, str(TARGET), "1m"))
    assert ctx.sent == []  # im lặng hoàn toàn, không lộ lệnh
    assert ctx.author.dms == []
    assert ctx.message.deleted is False
    assert nk.gold_of(store.user(TARGET)) == 500


def test_addmoney_rejects_negative_zero_and_over_cap():
    cog, store = make_cog()
    store.save_user({"_id": str(TARGET), "gold": 500})
    for amount in ("-500", "0", "100000001", "101m", "abc"):
        ctx = FakeCtx(OWNER)
        asyncio.run(cog.addmoney.callback(cog, ctx, str(TARGET), amount))
        assert ctx.author.dms, amount  # lỗi báo qua DM, không hiện kênh
        assert ctx.sent == [], amount
        assert ctx.message.deleted is True, amount
        assert nk.gold_of(store.user(TARGET)) == 500, amount
    # Đúng trần 100.000.000 thì qua.
    ctx = FakeCtx(OWNER)
    asyncio.run(cog.addmoney.callback(cog, ctx, str(TARGET), "100m"))
    assert nk.gold_of(store.user(TARGET)) == 100_000_500


def test_addmoney_hidden_prefix_only_no_slash_no_help():
    cog, _store = make_cog()
    cmd = cog.addmoney
    assert cmd.hidden is True
    assert not isinstance(cmd, commands.HybridCommand)
    assert all("addmoney" not in body
               for _key, _label, _desc, body in HELP_CATEGORIES)
    bot = build_bot()
    asyncio.run(bot.setup_hook())
    assert bot.get_command("addmoney") is not None  # iyaddmoney chạy
    slash = {c.name for c in bot.tree.get_commands()}
    assert "addmoney" not in slash
    assert len(slash) == 91  # 78 cũ + 13 slash copy Neko (pet/marry/shop/inv/baicao/tienlen/wordle/hangman/quiz/worldboss/baccarat/lo/keno)


def test_addmoney_dm_closed_falls_back_channel_delete_5s():
    cog, store = make_cog()
    ctx = FakeCtx(OWNER, dm_fail=True)
    asyncio.run(cog.addmoney.callback(cog, ctx, str(TARGET), "1000"))
    assert nk.gold_of(store.user(TARGET)) == 1000
    assert ctx.message.deleted is True
    assert len(ctx.sent) == 1
    assert ctx.sent[0][1].get("delete_after") == 5
    text = board_text(ctx.sent[0][1]["view"])
    assert "Đã thêm **1,000**" in text


def test_addmoney_syntax_errors_dm_usage_not_channel():
    cog, store = make_cog()
    for args in [(), (str(TARGET),), (str(TARGET), "1000", "thừa"),
                 ("@user", "1000"), (str(TARGET), "abc")]:
        ctx = FakeCtx(OWNER)
        asyncio.run(cog.addmoney.callback(cog, ctx, *args))
        assert ctx.message.deleted is True, args
        assert ctx.sent == [], args
        assert len(ctx.author.dms) == 1, args
        assert "Cách dùng: `iyaddmoney @user <số>`" in ctx.author.dms[0][0]
    assert store.list_all("users") == []


def test_addmoney_delete_no_permission_still_works():
    cog, store = make_cog()
    ctx = FakeCtx(OWNER, delete_fail=True)
    asyncio.run(cog.addmoney.callback(cog, ctx, str(TARGET), "1000"))
    assert nk.gold_of(store.user(TARGET)) == 1000
    assert ctx.sent == [] and len(ctx.author.dms) == 1
