"""6 lệnh kiếm Gold: tiền, cooldown persistent, rob chặn, bảng/animation."""
import asyncio
import random
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky import cogs_earn as ce
from inky import neko_logic as nk
from inky.store import MemoryStore


class FakeMsg:
    def __init__(self):
        self.edits = []

    async def edit(self, **kwargs):
        self.edits.append(kwargs["view"])


class FakeCtx:
    def __init__(self, uid=111):
        self.author = SimpleNamespace(
            id=uid, bot=False, mention=f"<@{uid}>")
        self.guild = None
        self.sent = []

    async def send(self, content=None, **kwargs):
        msg = FakeMsg()
        self.sent.append((content, kwargs.get("view"), msg))
        return msg


def make_cog(store=None, seed=0):
    store = store or MemoryStore()
    bot = SimpleNamespace(store=store, get_cog=lambda name: None)
    cog = ce.Earn(bot)
    cog.rng = random.Random(seed)
    return cog, store


def board_text(view):
    texts = []
    for comp in view.to_components():
        for child in comp.get("components", []):
            if child["type"] == 10:
                texts.append(child["content"])
    return "\n".join(texts)


def run(coro):
    with patch.object(ce.asyncio, "sleep", new=AsyncMock()):
        return asyncio.run(coro)


def test_earn_roll_ranges_and_rates():
    rng = random.Random(7)
    for _ in range(500):
        assert 500 <= ce.roll_work(rng)["amount"] <= 1750
        c = ce.roll_crime(rng, 300)
        assert 1500 <= c["amount"] <= 5000 if c["ok"] \
            else -300 <= c["amount"] <= 0
        r = ce.roll_rob(rng, 100000, 500)
        assert 5000 <= r["amount"] <= 10000 if r["ok"] \
            else r["amount"] == -500
        h = ce.roll_hunt(rng)
        assert h["amount"] == 0 or 300 <= h["amount"] <= 8000
        d = ce.roll_dig(rng)
        assert d["amount"] == 0 or 200 <= d["amount"] <= 6000
        assert ce.roll_wheel(rng) in {p for p, _ in ce.WHEEL_PRIZES}
    # Tỉ lệ xấp xỉ spec trên mẫu lớn.
    rng = random.Random(11)
    n = 20000
    assert abs(sum(ce.roll_crime(rng, 99999)["ok"]
                   for _ in range(n)) / n - 0.65) < 0.02
    assert abs(sum(ce.roll_rob(rng, 99999, 99999)["ok"]
                   for _ in range(n)) / n - 0.55) < 0.02
    assert abs(sum(not ce.roll_hunt(rng)["ok"]
                   for _ in range(n)) / n - 0.20) < 0.02
    assert abs(sum(not ce.roll_dig(rng)["ok"]
                   for _ in range(n)) / n - 0.25) < 0.02
    ev = sum(p * w for p, w in ce.WHEEL_PRIZES) / \
        sum(w for _, w in ce.WHEEL_PRIZES)
    assert 600 < ev < 750  # ~670/12 giờ, không phá kinh tế


class FakeInteraction:
    def __init__(self, uid=111):
        self.user = SimpleNamespace(id=uid, bot=False,
                                    mention=f"<@{uid}>",
                                    display_name="Tester")
        self.guild = None
        self.channel_id = 555
        self.edits = []
        self.response = SimpleNamespace(
            is_done=lambda: True)
    async def edit_original_response(self, **kwargs):
        self.edits.append(kwargs)
    async def followup_send(self, *a, **k):
        pass


def test_earn_work_pays_once_then_cooldown_persistent():
    cog, store = make_cog()
    ctx = FakeCtx()
    run(cog.work.callback(cog, ctx))
    board = board_text(ctx.sent[0][1])
    # Board chính gọn: tên việc + lương + cấp nằm trên nút,
    # mô tả việc chỉ ở Chi tiết ephemeral.
    assert len(board.splitlines()) <= 3
    labels = [i.label for i in ctx.sent[0][1].items]
    assert any(l.startswith("Pha trà sữa") and "Lv1" in l
               for l in labels)
    assert any(l.startswith("Code thuê") for l in labels)
    assert "Chi tiết" in labels
    detail = board_text(cog.work_detail_view(ctx.author))
    assert "Pha từng ly" in detail and "Tăng ca" in detail
    assert nk.gold_of(store.user(111)) == 0  # chưa chọn việc chưa trả
    inter = FakeInteraction()
    run(cog._choose_job(inter, "coder"))
    user = store.user(111)
    assert user["work"]["pending"]["job"] == "coder"
    assert user["earn_cd_work"] > 0
    assert "Tăng ca" in board_text(inter.edits[-1]["view"])
    run(cog._resolve_work_event(inter, "rest"))
    paid = nk.gold_of(store.user(111))
    assert 900 <= paid <= 2100
    final = board_text(inter.edits[-1]["view"])
    assert "Thẻ Lương" in final and f"+{paid:,} $" in final
    assert len(final.splitlines()) <= 3
    # Chốt lần hai không trả đôi (pending đã xóa, restart cũng vậy)
    cog2, _ = make_cog(store)
    run(cog2._resolve_work_event(FakeInteraction(), "overtime"))
    assert nk.gold_of(store.user(111)) == paid
    assert ce.cooldown_left(store.user(111), "work") > 3500
    # Board khi hồi chiêu ghi giờ mở lại
    ctx2 = FakeCtx()
    run(cog.work.callback(cog, ctx2))
    assert "mở lại" in board_text(ctx2.sent[0][1])


def test_earn_wheel_image_and_spin_once():
    cog, store = make_cog(seed=9)
    ctx = FakeCtx(444)
    run(cog.wheel.callback(cog, ctx))
    labels = [i.label for i in ctx.sent[0][1].items]
    assert "Quay ngay" in labels  # lượt đầu không ghi Quay lại
    assert nk.gold_of(store.user(444)) == 0
    inter = FakeInteraction(444)
    run(cog._spin_wheel(inter))
    prize = nk.gold_of(store.user(444))
    assert prize in {p for p, _ in ce.WHEEL_PRIZES}
    assert len(inter.edits) >= 5  # animation chậm dần + chốt
    assert all(e.get("attachments") for e in inter.edits)
    final = board_text(inter.edits[-1]["view"])
    assert "Số dư" in final and "$" in final and "`" not in final
    spin = [i for i in inter.edits[-1]["view"].items
            if getattr(i, "label", "") == "Quay tiếp"]
    assert spin and spin[0].disabled
    # Quay lại ngay: cooldown, tiền không đổi
    run(cog._spin_wheel(FakeInteraction(444)))
    assert nk.gold_of(store.user(444)) == prize
    # Góc cuối đưa ô trúng lên kim
    for i in range(len(ce.WHEEL_PRIZES)):
        angle = ce.wheel_final_angle(i) % 360
        seg = 360 / len(ce.WHEEL_PRIZES)
        assert min((angle + i * seg + seg / 2) % 360, 360 - (angle + i * seg + seg / 2) % 360) < 1e-6
    assert ce.wheel_image(0)[:8] == b"\x89PNG\r\n\x1a\n"


def test_earn_crime_fine_never_negative_balance():
    for seed in range(30):
        cog, store = make_cog(seed=seed)
        user = store.user(111)
        user["gold"] = 300
        store.save_user(user)
        run(cog.crime.callback(cog, FakeCtx()))
        assert nk.gold_of(store.user(111)) >= 0


def test_earn_rob_blocks_and_transfers():
    cog, store = make_cog(seed=3)
    robber, victim = store.user(111), store.user(222)
    robber["gold"], victim["gold"] = 5000, 20000
    store.save_user(robber)
    store.save_user(victim)
    me = SimpleNamespace(id=111, bot=False, mention="<@111>")
    bot_user = SimpleNamespace(id=999, bot=True, mention="<@999>")
    poor = SimpleNamespace(id=333, bot=False, mention="<@333>")
    for target in (me, bot_user, poor):
        ctx = FakeCtx()
        run(cog.rob.callback(cog, ctx, target))
        assert ctx.sent[0][0]  # tin chặn text thường
    # Bị chặn không ăn cooldown, tiền nguyên.
    assert "earn_cd_rob" not in store.user(111)
    assert nk.gold_of(store.user(111)) == 5000
    # Cướp thật: tổng tiền hai người không đổi, cooldown ghi.
    target = SimpleNamespace(id=222, bot=False, mention="<@222>")
    ctx = FakeCtx()
    run(cog.rob.callback(cog, ctx, target))
    total = nk.gold_of(store.user(111)) + nk.gold_of(store.user(222))
    assert total == 25000
    assert store.user(111)["earn_cd_rob"] > 0
    final = board_text(ctx.sent[0][2].edits[-1])
    assert "<@222>" in final  # nạn nhân được báo trong bảng
    assert "Hồi chiêu: **4 giờ**" in final


def test_earn_hunt_dig_wheel_boards_and_cooldowns():
    cog, store = make_cog(seed=5)
    for name, cd in (("dig", "45 phút"),):
        ctx = FakeCtx()
        run(getattr(cog, name).callback(cog, ctx))
        _c, _v, msg = ctx.sent[0]
        assert len(msg.edits) >= 3  # animation sửa bảng nhiều nhịp
        final = board_text(msg.edits[-1])
        assert f"Hồi chiêu: **{cd}**" in final
        assert "Số dư mới:" in final
        assert store.user(111)[f"earn_cd_{name}"] > 0
def test_earn_yan19_emoji_registered_and_files_exist():
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    names = ["yan19_work", "yan19_thief", "yan19_police",
             "yan19_ninja", "yan19_deer", "yan19_rabbit",
             "yan19_pickaxe", "yan19_chest", "yan19_wheel"]
    emoji_dir = Path(__file__).parent.parent / "inky/assets/emoji"
    for name in names:
        assert name in EMOJI_FALLBACK and name in ANIMATED_EMOJI
        path = emoji_dir / f"{name}.gif"
        assert path.exists() and 0 < path.stat().st_size < 256 * 1024
        assert path.read_bytes()[:3] == b"GIF"
    notice = (emoji_dir / "NOTICE.md").read_text(encoding="utf-8")
    for name in names:
        assert name in notice


def test_earn_help_lists_new_commands():
    from inky.bot import HELP_CATEGORIES
    gold = next(body for key, _l, _d, body in HELP_CATEGORIES
                if key == "gold")
    for cmd in ("iywork", "iycrime", "iyrob", "iyhunt", "iydig",
                "iywheel"):
        assert cmd in gold
