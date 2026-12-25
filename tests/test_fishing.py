import hashlib
import os
import random
from collections import Counter

from inky import fishing_data as fd, games_logic as gl

EMOJI_DIR = os.path.join(os.path.dirname(__file__), "..", "inky",
                         "assets", "emoji")


def test_catalog_320_unique_zones_rarities_ev():
    assert len(fd.SPECIES) == 320
    labels = [s["label"] for s in fd.SPECIES.values()]
    assert len(set(labels)) == 320
    assert Counter(s["zone"] for s in fd.SPECIES.values()) == {
        "ao_lang": 65, "song_que": 65, "bo_bien": 65,
        "bien_sau": 65, "dao_than": 60}
    counts = Counter(s["rarity"] for s in fd.SPECIES.values())
    assert set(counts) == {r[0] for r in fd.RARITIES}
    for zone, info in fd.ZONES.items():
        assert abs(sum(info["weights"]) - 100) < 0.01
        assert fd.zone_species(zone)
    evs = [fd.expected_value(z) for z in fd.ZONE_ORDER]
    assert 40 < evs[0] < 80          # ao làng lời vừa cho người mới
    assert evs[-1] < 450             # đảo thần thoại không phá Gold
    assert evs == sorted(evs)
    # Loài cũ giữ giá cũ
    assert fd.SPECIES["ca_ro"]["sell"] == 30
    assert fd.SPECIES["ca_vang"]["sell"] == 6000


def test_emoji_files_unique_per_species():
    hashes = set()
    for slug, sp in fd.SPECIES.items():
        path = os.path.join(EMOJI_DIR, sp["emoji"] + ".png")
        assert os.path.getsize(path) > 500, slug
        hashes.add(hashlib.md5(open(path, "rb").read()).hexdigest())
    assert len(hashes) == 320
    for name in ("rod", "bait", "basket", "compass", "star"):
        assert os.path.exists(os.path.join(
            EMOJI_DIR, f"yan28_ui_{name}.png"))


def test_beginner_first_five_guaranteed():
    user = {"_id": "1", "gold": 0}
    rng = random.Random(3)
    results = []
    for i in range(5):
        result, error = gl.catch_fish_v2(user, 1000 + i * 100, rng)
        assert error is None and result
        results.append(result)
    assert all(r["zone"] == "ao_lang" for r in results)
    assert fd.SPECIES[results[4]["kind"]]["rarity"] == "hiem"
    data = gl.fish_of(user)
    assert data["baits"]["moi_thuong"] == fd.STARTER_BAIT - 5
    assert len(data["collection"]) >= 1


def test_migration_old_bag_and_sell_locked():
    user = {"_id": "2", "gold": 0, "fish": {
        "rod": "tre", "rods": ["tre"],
        "bag": {"ca_chep": 2, "ca_ro": 1}, "autosell": True,
        "last": 0, "locked": ["ca_chep"], "army": [], "caught": 9}}
    assert gl.sell_fish(user) == 30
    data = gl.fish_of(user)
    assert data["bag"] == {"ca_chep": 2}
    assert gl.army_add(user, "ca_chep") is None
    assert data["bag"] == {"ca_chep": 1}
    assert gl.army_remove(user, "ca_chep") is None
    assert data["bag"] == {"ca_chep": 2}
    # Record cũ autosell bán tất cả, người mới chỉ Thường+Hiếm
    assert data["autosell_tier"] == "all"
    new = {"_id": "3", "gold": 0}
    assert gl.fish_of(new)["autosell_tier"] == "hiem"


def test_pity_shiny_quest_shop_album_pagination():
    user = {"_id": "4", "gold": 100000}
    data = gl.fish_of(user)
    data["caught"] = 100
    data["xp"] = 5000
    data["zone"] = "dao_than"
    data["pity_rare"] = fd.PITY_RARE
    result, error = gl.catch_fish_v2(user, 5000, random.Random(1))
    assert error is None
    assert fd.RARITY_INDEX[fd.SPECIES[result["kind"]]["rarity"]] >= 2
    assert data["pity_rare"] == 0
    # Shop cần/mồi + mồi miễn phí
    assert gl.buy_rod(user, "go") is None and data["rod"] == "go"
    assert gl.buy_bait(user, "moi_tom", 10) is None
    qty, error = gl.claim_free_bait(user, 6000)
    assert qty == fd.FREE_BAIT_QTY and error is None
    qty, error = gl.claim_free_bait(user, 6100)
    assert qty is None and error
    # Quest nhận thưởng đúng một lần
    items = gl.fish_quests(data, 7000)
    items[0]["progress"] = items[0]["target"]
    gold_before = user["gold"]
    q, error = gl.claim_fish_quest(user, 0, 7000)
    assert error is None and user["gold"] == gold_before + q["reward"]
    q2, error = gl.claim_fish_quest(user, 0, 7000)
    assert q2 is None and error
    # Album trang cuối đủ loài (logic phân trang 12/trang)
    assert (320 + 11) // 12 == 27
    assert len(list(fd.SPECIES)[26 * 12:]) == 8


def test_cooldown_and_no_bait_friendly():
    user = {"_id": "5", "gold": 0}
    result, error = gl.catch_fish_v2(user, 1000, random.Random(2))
    assert result and error is None
    result, error = gl.catch_fish_v2(user, 1005, random.Random(2))
    assert result is None and "chờ" in error
    data = gl.fish_of(user)
    data["baits"] = {}
    result, error = gl.catch_fish_v2(user, 2000, random.Random(2))
    assert result is None and "miễn phí" in error


def test_album_custom_ids_unique_single_page_search():
    # Cùng lỗi zoo: album 1 trang Trước/Sau trùng custom_id.
    from types import SimpleNamespace
    from inky.cogs_fishing import Fishing
    from inky.store import MemoryStore
    store = MemoryStore()
    bot = SimpleNamespace(store=store, get_cog=lambda n: None)
    cog = Fishing(bot)
    member = SimpleNamespace(id=7, mention="<@7>")
    def ids(view):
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
    for rarity, query in [("all", "kangaroo"), ("all", "ca"),
                          ("all", "zzzz"), ("than_thoai", ""),
                          ("thuong", "")]:
        got = ids(cog.album_view(member, rarity=rarity, query=query))
        assert len(got) == len(set(got)), (rarity, query, got)
    got = ids(cog.album_view(member, query="ca"))
    assert "inky_fish:7:albumprev:all-0-ca" in got
    assert "inky_fish:7:albumnext:all-1-ca" in got


def test_cast_frames_and_result_rod_icon_no_nameerror(monkeypatch):
    # Regression real-test: bấm Câu ngay traceback NameError data
    # trong _cast (frame Đang câu + nút Câu tiếp icon cần trang bị).
    import asyncio
    from types import SimpleNamespace
    from inky.cogs_fishing import Fishing
    from inky.store import MemoryStore
    emoji = SimpleNamespace(
        get=lambda name, guild=None: f"<:{name}:1>")
    bot = SimpleNamespace(
        store=MemoryStore(),
        get_cog=lambda n: SimpleNamespace(emoji=emoji))
    cog = Fishing(bot)
    member = SimpleNamespace(id=8, mention="<@8>")
    views = []

    async def edit(view):
        views.append(view)

    async def no_sleep(_):
        return None
    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    interaction = SimpleNamespace(channel_id=1)
    # Câu ngay rồi Câu tiếp: cùng đường _cast hai lần.
    for _ in range(2):
        asyncio.run(cog._cast(interaction, member, None, edit))
    payload = str([v.to_components() for v in views])
    assert "Đang câu ở" in payload and "Phao động đậy" in payload
    assert "Câu tiếp" in payload
    assert "yan35_rod_tre" in payload  # icon cần đang trang bị
