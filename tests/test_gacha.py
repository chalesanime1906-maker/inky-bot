"""Gacha động vật: tỉ lệ mô phỏng, pity SSR/SSS, x10/trùng mảnh/
đổi mảnh, thiếu tiền, zoo phân trang/lọc/tiến độ, trưng bày,
97 emoji file + SSS animated."""
import asyncio
import random
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from PIL import Image

from inky import gacha_data
from inky.bot import HELP_CATEGORIES
from inky.cogs_gacha import (ANIMAL, BY_RARITY, Gacha, SHARDS,
                             apply_pulls, collection_progress,
                             gacha_state, roll_rarity)
from inky.store import MemoryStore

ASSETS = Path(__file__).parent.parent / "inky" / "assets" / "emoji"


def test_200_animals_emoji_files_unique():
    assert len(gacha_data.ANIMALS) == 97  # loài cũ giữ nguyên
    assert len(gacha_data.ALL_ANIMALS) == 200
    assert len(gacha_data.REPLACED) == 51
    counts = Counter(r for _s, _n, r, _e in gacha_data.ALL_ANIMALS)
    assert counts == {"N": 65, "R": 55, "SR": 38, "SSR": 22,
                      "UR": 12, "SSS": 8}
    slugs = [s for s, _n, _r, _e in gacha_data.ALL_ANIMALS]
    assert len(set(slugs)) == 200
    import hashlib
    hashes = set()
    for slug, _name, rarity, ext in gacha_data.ALL_ANIMALS:
        name = gacha_data.emoji_name(slug)
        path = ASSETS / f"{name}.png"
        if not path.exists():
            path = ASSETS / f"{name}.{ext}"
        assert path.exists(), path
        assert path.stat().st_size <= 256_000, path
        hashes.add(hashlib.md5(path.read_bytes()).hexdigest())
    assert len(hashes) == 200
    # Kangaroo/Gà/cá Koi đã sửa sang yan30_ rõ chủ thể
    for slug in ("kangaroo", "ga", "koi"):
        assert gacha_data.emoji_name(slug) == f"yan30_{slug}"
        assert (ASSETS / f"yan30_{slug}.png").exists()


def test_gacha_animation_frames_and_skip():
    from inky.cogs_gacha import gacha_frame
    sss = [{"slug": "rong_than_thoai", "name": "Rồng thần thoại",
            "rarity": "SSS"}]
    for phase in ("egg", "glow", "reveal"):
        assert gacha_frame(sss, 1, phase)[:8] == b"\x89PNG\r\n\x1a\n"
    ten = [{"slug": s, "name": s, "rarity": r} for s, r in
           [("meo", "N"), ("kangaroo", "R"), ("ga", "N"),
            ("rong_tim", "SSR"), ("tho", "N"),
            ("ky_lan_than", "SSS"), ("cho", "N"), ("ho", "R"),
            ("cu", "N"), ("voi", "R")]]
    for revealed in (0, 5, 9, 10):
        assert gacha_frame(ten, revealed, "reveal")[:8] == \
            b"\x89PNG\r\n\x1a\n"


def test_rates_simulation():
    rng = random.Random(7)
    counts = Counter()
    pity_ssr = pity_sss = 0
    # Mô phỏng không pity để đo tỉ lệ gốc: reset pity mỗi lượt.
    for _ in range(200_000):
        counts[roll_rarity(rng, 0, 0)] += 1
    expected = {"N": 55, "R": 28, "SR": 11, "SSR": 4.5,
                "UR": 1.2, "SSS": 0.3}
    for rarity, pct in expected.items():
        got = counts[rarity] / 2000
        assert abs(got - pct) < 0.6, (rarity, got)


def test_pity_ssr_and_sss():
    rng = random.Random(1)
    assert roll_rarity(rng, 30, 0) in ("SSR", "UR", "SSS")
    assert roll_rarity(rng, 0, 90) == "SSS"
    assert roll_rarity(rng, 99, 99) == "SSS"
    # Qua apply_pulls: pity 30 -> lượt này SSR+, pity_ssr reset.
    user = {"_id": "7", "gold": 0}
    state = gacha_state(user)
    state["pity_ssr"] = 30
    results = apply_pulls(user, 1, random.Random(3))
    assert results[0]["rarity"] in ("SSR", "UR", "SSS")
    assert state["pity_ssr"] == 0
    # Pity SSS 90 -> chắc SSS, cả hai pity reset.
    state["pity_sss"] = 90
    state["pity_ssr"] = 12
    results = apply_pulls(user, 1, random.Random(3))
    assert results[0]["rarity"] == "SSS"
    assert state["pity_sss"] == 0 and state["pity_ssr"] == 0


def test_x10_duplicates_shards_and_progress():
    user = {"_id": "7", "gold": 0}
    state = gacha_state(user)
    # Sở hữu sẵn mọi con N: quay trúng N là trùng đổi 5 mảnh.
    for slug in BY_RARITY["N"]:
        state["collection"][slug] = 1
    results = apply_pulls(user, 10, random.Random(11))
    assert len(results) == 10
    for r in results:
        if r["dup"]:
            assert r["shards"] == SHARDS[r["rarity"]]
    assert state["shards"] == sum(r["shards"] for r in results)
    owned, total = collection_progress(user)
    assert total == 200 and owned >= 30
    assert state["pulls"] == 10


class FakeMsg:
    def __init__(self):
        self.edits = []
        self.channel = SimpleNamespace(
            send=lambda *a, **k: asyncio.sleep(0))

    async def edit(self, **kwargs):
        self.edits.append(kwargs)


def _cog():
    store = MemoryStore()
    bot = SimpleNamespace(store=store, get_cog=lambda name: None,
                         get_channel=lambda cid: None)
    return Gacha(bot), store


def _author(uid=7):
    return SimpleNamespace(id=uid, mention=f"<@{uid}>")


def test_roll_deducts_once_insufficient_and_shard_exchange():
    cog, store = _cog()
    user = store.user(7)
    user["gold"] = 400
    store.save_user(user)
    msg = FakeMsg()
    asyncio.run(cog._roll(msg, _author(), 1))
    assert store.user(7)["gold"] == 400       # thiếu tiền không trừ
    assert not gacha_state(store.user(7)).get("collection")
    user = store.user(7)
    user["gold"] = 5000
    store.save_user(user)
    msg = FakeMsg()
    asyncio.run(cog._roll(msg, _author(), 10))
    user = store.user(7)
    assert user["gold"] == 500                # x10 = 4.500 đúng 1 lần
    assert gacha_state(user)["pulls"] == 10
    # Đổi mảnh: đủ 300 -> quay miễn phí, trừ mảnh không trừ Gold.
    state = gacha_state(user)
    state["shards"] = 350
    store.save_user(user)
    asyncio.run(cog._roll(FakeMsg(), _author(), 1, free=True))
    user = store.user(7)
    assert user["gold"] == 500
    assert gacha_state(user)["pulls"] == 11
    assert gacha_state(user)["shards"] >= 50
    # Thiếu mảnh: không quay.
    state = gacha_state(user)
    state["shards"] = 10
    store.save_user(user)
    asyncio.run(cog._roll(FakeMsg(), _author(), 1, free=True))
    assert gacha_state(store.user(7))["pulls"] == 11


def test_zoo_pagination_filter_progress_featured():
    cog, store = _cog()
    user = store.user(7)
    state = gacha_state(user)
    state["collection"] = {"rongden": 2, "meo": 1, "cho": 3}
    state["featured"] = "rongden"
    state["shards"] = 123
    store.save_user(user)
    view = cog.zoo_view(_author(), "all", 0)
    text = view.children[0].children[0].content
    assert "3/200" in text
    assert "Rồng đen huyền thoại" in text      # SSS lên đầu trang 1
    assert "???** [SSS] chưa có" in text       # SSS chưa có bí ẩn
    assert "✨" not in text and "❓" not in text
    assert "iyzoo <tên>" in text
    labels = [i.label for i in view.items
              if getattr(i, "label", None)]
    assert "Sau" in labels and "Trước" in labels
    assert not any("◀" in l or "▶" in l for l in labels)
    # Lọc SSS: 8 con, 1 trang (8/trang), SSS chưa có vẫn ???.
    view = cog.zoo_view(_author(), "SSS", 0)
    text = view.children[0].children[0].content
    assert "Trang **1/1**" in text
    assert "???** [SSS] chưa có" in text
    # Tìm theo tên ra cả con chưa sở hữu, hiện tên thật + emoji
    # RIÊNG của loài (yan30_kangaroo), không icon sao yan20_ripe.
    from inky.cogs_neko import Emoji
    _emoji = Emoji(cog.bot)
    cog.bot.get_cog = lambda name: SimpleNamespace(emoji=_emoji)
    cog.emoji.app["yan30_kangaroo"] = "<:yan30_kangaroo:123>"
    cog.emoji.app["yan20_ripe"] = "<:yan20_ripe:456>"
    view = cog.zoo_view(_author(), "all", 0, query="kangaroo")
    text = view.children[0].children[0].content
    assert "Kangaroo" in text and "chưa có" in text
    kang_line = [l for l in text.splitlines()
                 if "Kangaroo [R]" in l][0]
    assert "<:yan30_kangaroo:123>" in kang_line
    assert "yan20_ripe" not in kang_line
    # SSS chưa có vẫn bí ẩn ??? kể cả tìm theo tên, không lộ emoji.
    sss_slug = [s for s in BY_RARITY["SSS"]
                if s not in state["collection"]][0]
    cog.emoji.app[gacha_data.emoji_name(sss_slug)] = "<:sss:789>"
    view = cog.zoo_view(_author(), "all", 0,
                        query=ANIMAL[sss_slug][0])
    text = view.children[0].children[0].content
    assert "???**" in text and "<:sss:789>" not in text
    # Trang cuối lọc all không vượt: 200 con / 8 = 25 trang.
    view = cog.zoo_view(_author(), "all", 99)
    text = view.children[0].children[0].content
    assert "Trang **25/25**" in text
    help_text = dict((c[0], c[3]) for c in HELP_CATEGORIES)
    assert "iygacha" in help_text["gacha"]
    assert "iyzoo" in help_text["gacha"]
    assert ANIMAL["rongden"][1] == "SSS"


def _custom_ids(view):
    out = []
    def walk(x):
        if isinstance(x, dict):
            if x.get("custom_id"):
                out.append(x["custom_id"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(view.to_components())
    return out


def test_zoo_custom_ids_unique_search_filter_pages():
    # Regression 2026-12-25: iyzoo kangaroo (1 trang) Trước/Sau
    # cùng custom_id inky_zoo:<uid>:all:0 -> Discord 50035.
    cog, store = _cog()
    user = store.user(7)
    state = gacha_state(user)
    state["collection"] = {"kangaroo": 1, "meo": 2}
    store.save_user(user)
    cases = [("all", 0, "kangaroo"), ("all", 0, "meo"),
             ("all", 0, "khong-co-con-nay"), ("all", 24, ""),
             ("all", 0, "")]
    cases += [(r, 0, "") for r, _w in
              __import__("inky.cogs_gacha", fromlist=["RATES"]).RATES]
    for filt, page, query in cases:
        ids = _custom_ids(cog.zoo_view(_author(), filt, page,
                                       query=query))
        assert len(ids) == len(set(ids)), (filt, page, query, ids)
    ids = _custom_ids(cog.zoo_view(_author(), "all", 0,
                                   query="kangaroo"))
    assert "inky_zoo:7:all:0:prev:kangaroo" in ids
    assert "inky_zoo:7:all:0:next:kangaroo" in ids
    assert "inky_zoo_sel:7:filter" in ids
    assert "inky_zoo_sel:7:featured" in ids  # trưng bày riêng id
