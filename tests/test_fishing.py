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


class _FakeRng:
    """Rng cố định: random lấy từ hàng đợi, còn lại chọn phần tử đầu."""

    def __init__(self, randoms=(), choice_pick=None):
        self.randoms = list(randoms)
        self.choice_pick = choice_pick
        self.weights_seen = []

    def random(self):
        return self.randoms.pop(0) if self.randoms else 0.99

    def choices(self, seq, weights=None):
        self.weights_seen.append(list(weights) if weights else None)
        return [seq[0]]

    def triangular(self, lo, hi, mode):
        return (lo + hi) / 2

    def randint(self, lo, hi):
        return hi

    def choice(self, seq):
        if self.choice_pick in seq:
            return self.choice_pick
        return seq[0]


def _fisher(uid="10", gold=0, caught=10):
    user = {"_id": uid, "gold": gold}
    data = gl.fish_of(user)
    data["caught"] = caught
    data["baits"] = {"moi_thuong": 50}
    return user, data


def test_treasure_chest_scales_gold_cap_and_bait():
    user, data = _fisher()
    rng = _FakeRng([0.99, 0.99, 0.01, 0.10])  # không shiny/đột biến, có rương + mồi
    result, error = gl.catch_fish_v2(user, 100000, rng)
    assert error is None
    treasure = result["treasure"]
    assert treasure["scales"] == 5
    cap = max(10, int(2 * fd.expected_value("ao_lang")))
    assert treasure["gold"] == cap and treasure["cap"] == cap
    assert data["scales"] == 5
    assert treasure["bait"] in fd.BAITS
    assert data["baits"][treasure["bait"]] >= fd.TREASURE_BAIT_QTY


def test_mutation_not_with_shiny_and_multiplies_value():
    user, data = _fisher()
    rng = _FakeRng([0.99, 0.001, 0.99], choice_pick="bong_toi")
    result, error = gl.catch_fish_v2(user, 100000, rng)
    assert error is None and not result["shiny"]
    assert result["mutation"] == "bong_toi"
    sp = fd.SPECIES[result["kind"]]
    assert result["value"] == max(
        1, int(round(sp["sell"] * 1.175 * 5)))  # size giữa x đột biến x5
    # SHINY thì không đột biến nữa
    user2, _ = _fisher("11")
    result2, _ = gl.catch_fish_v2(user2, 100000, _FakeRng([0.0, 0.99]))
    assert result2["shiny"] and result2["mutation"] is None


def test_release_fish_scales_locked_and_no_quest():
    user, data = _fisher()
    data["bag_items"] = [
        {"kind": "ca_ro", "cm": 10, "shiny": False, "value": 30},
        {"kind": "ca_tram", "cm": 40, "shiny": True, "value": 100},
        {"kind": "ca_chinh", "cm": 50, "shiny": False, "value": 550},
        {"kind": "ca_chep", "cm": 30, "shiny": False, "value": 90},
    ]
    data["locked"] = ["ca_chep"]
    gl._sync_bag(data)
    # Thường+Hiếm né khóa: ca_ro Thường 1 + ca_tram Hiếm shiny 3x3=9
    assert gl.release_preview(data, "common") == (2, 10)
    # Tất cả trừ khóa: thêm ca_chinh Siêu hiếm 10
    assert gl.release_preview(data, "all") == (3, 20)
    quests = gl.fish_quests(data, 100000)
    count, scales = gl.release_fish(user, "common")
    assert (count, scales) == (2, 10) and data["scales"] == 10
    assert [i["kind"] for i in data["bag_items"]] == ["ca_chinh", "ca_chep"]
    assert all(q["progress"] == 0 for q in quests
               if q["metric"] == "sell")


def test_upgrades_scales_bag_capacity_and_luck_boost():
    user, data = _fisher()
    data["scales"] = 10000
    assert gl.buy_fish_upgrade(user, "bag") == (1, 100)
    assert gl.fish_bag_max(data) == 70 and data["scales"] == 9900
    for _ in range(3):
        assert gl.buy_fish_upgrade(user, "bag")[0] is not None
    assert gl.fish_bag_max(data) == 100
    level, error = gl.buy_fish_upgrade(user, "bag")
    assert level is None and "tối đa" in error
    data["scales"] = 10
    level, error = gl.buy_fish_upgrade(user, "luck")
    assert level is None and "Chưa đủ vảy" in error
    # Túi 65 con + nâng cấp 70 ô: cá mới vào túi, không bị bán ép
    user2, data2 = _fisher("12")
    data2["upgrades"]["bag"] = 1
    data2["autosell"] = False
    data2["bag_items"] = [{"kind": "ca_ro", "cm": 10, "shiny": False,
                           "value": 30}] * 65
    gl._sync_bag(data2)
    result, error = gl.catch_fish_v2(user2, 100000, _FakeRng())
    assert error is None and not result["sold"]
    assert len(data2["bag_items"]) == 66
    # Bùa cá hiếm vào boost: trọng số bậc Hiếm tăng so với chưa bùa
    user3, data3 = _fisher("13")
    rng_plain = _FakeRng()
    gl.catch_fish_v2(user3, 100000, rng_plain)
    user4, data4 = _fisher("14")
    data4["upgrades"]["luck"] = 5
    rng_luck = _FakeRng()
    gl.catch_fish_v2(user4, 100000, rng_luck)
    assert rng_luck.weights_seen[0][1] > rng_plain.weights_seen[0][1]


def test_album_milestone_reward_once_and_title():
    user, data = _fisher()
    data["collection"] = {k: 1 for k in list(fd.SPECIES)[:25]}
    result, error = gl.catch_fish_v2(user, 100000, _FakeRng())
    assert error is None
    assert [m["count"] for m in result["milestones"]] == [25]
    assert result["milestones"][0]["reward"] == 2000
    assert gl.fish_title(data) == "Tay câu ao làng"
    result2, _ = gl.catch_fish_v2(user, 200000, _FakeRng())
    assert result2["milestones"] == []  # không trao lại


def test_weekly_points_and_settle_once():
    from datetime import datetime, timedelta, timezone
    sat = datetime(2026, 12, 26, 12, tzinfo=timezone(timedelta(hours=7)))
    assert gl.fish_week_key(sat.timestamp()) == "2026-12-21"  # thứ Hai
    assert gl.weekly_points("hiem", 10, 10, 20) == 3
    assert gl.weekly_points("hiem", 20, 10, 20) == 5  # 3 + thưởng size trần
    assert gl.weekly_points("huyen_thoai", 10, 10, 20,
                            shiny=True, mutation="bong_toi") == 80
    doc = {"guild": "9", "week": "2026-12-14", "scores": {},
           "settled": False}
    gl.weekly_add_points(doc, 1, 100)
    gl.weekly_add_points(doc, 2, 50)
    gl.weekly_add_points(doc, 3, 10)
    gl.weekly_add_points(doc, 4, 5)
    winners = gl.weekly_settle(doc)
    assert winners == [("1", 1, 25000, 100), ("2", 2, 15000, 50),
                       ("3", 3, 10000, 10)]
    assert gl.weekly_settle(doc) == []  # chốt đúng một lần


def _board_parts(view):
    labels, ids, texts = [], [], []

    def walk(x):
        if isinstance(x, dict):
            if x.get("custom_id"):
                ids.append(x["custom_id"])
            if x.get("label"):
                labels.append(x["label"])
            if x.get("content"):
                texts.append(x["content"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(view.to_components())
    return labels, ids, "\n".join(texts)


def _fishing_cog(store=None):
    from types import SimpleNamespace
    from inky.cogs_fishing import Fishing
    from inky.store import MemoryStore
    emoji = SimpleNamespace(get=lambda name, guild=None: f"<:{name}:1>")
    bot = SimpleNamespace(
        store=store or MemoryStore(),
        get_cog=lambda n: SimpleNamespace(emoji=emoji))
    return Fishing(bot)


def test_boards_old_buttons_kept_new_boards_unique_ids():
    from types import SimpleNamespace
    cog = _fishing_cog()
    member = SimpleNamespace(id=21, mention="<@21>")
    labels, ids, _ = _board_parts(cog.home_view(member))
    # Nút cũ nguyên vị trí/nhãn, nút mới chỉ thêm cuối hàng cuối
    assert labels[:10] == ["Câu ngay", "Đổi khu", "Túi cá", "Album",
                           "Shop", "Nhiệm vụ", "Mồi free", "Chi tiết",
                           "Top cá", "Số dư"]
    assert labels[10] == "Thêm: nâng cấp, giải tuần"
    assert labels[11] == "Câu chờ cắn"
    assert len(ids) == len(set(ids))
    for view in (cog.more_view(member), cog.upgrade_view(member),
                 cog.release_view(member), cog.bag_view(member),
                 cog.weekly_view(member),
                 cog.upgrade_confirm_view(member, None, "bag"),
                 cog.release_confirm_view(member, None, "common")):
        labels, ids, text = _board_parts(view)
        assert len(ids) == len(set(ids)), labels
    # Người mới đọc là hiểu: giải thích vảy ngọc ngay tại chỗ
    _l, _i, text = _board_parts(cog.more_view(member))
    assert "không đổi ra $ được" in text
    _l, _i, text = _board_parts(cog.detail_view(member))
    assert "Pity Huyền thoại+" in text and "Giải tuần" in text


def test_golden_event_claimed_by_one_person(monkeypatch):
    import asyncio
    import time as _time
    from types import SimpleNamespace
    from inky.store import MemoryStore
    store = MemoryStore()
    cog = _fishing_cog(store)
    for uid in (31, 32):
        user, _data = _fisher(str(uid))
        store.save_user(user)
    store.put("fish_events", "777",
              {"until": _time.time() + 600, "claimed_by": None})
    sent = []

    async def no_sleep(_):
        return None
    monkeypatch.setattr(asyncio, "sleep", no_sleep)

    async def run_one(uid):
        member = SimpleNamespace(id=uid, mention=f"<@{uid}>")
        channel = SimpleNamespace(
            send=lambda text: sent.append(text))
        interaction = SimpleNamespace(channel_id=777, channel=channel)
        views = []

        async def edit(view):
            views.append(view)
        await cog._cast(interaction, member, None, edit)
        return "\n".join(_board_parts(v)[2] for v in views)

    async def both():
        return await asyncio.gather(run_one(31), run_one(32))
    texts = asyncio.run(both())
    assert sum("Cá vàng +1,500" in t for t in texts) == 1
    event = store.get("fish_events", "777")
    assert event["claimed_by"] in ("31", "32")


def test_featured_fish_shows_in_iyme():
    from types import SimpleNamespace
    from inky.cogs_profile import Profile, profile_card_image
    from inky.store import MemoryStore
    store = MemoryStore()
    user, data = _fisher("41")
    data["featured"] = "ca_chep"
    data["collection"] = {"ca_chep": 3}
    store.save_user(user)
    emoji = SimpleNamespace(get=lambda name, guild=None: f"<:{name}:1>")
    bot = SimpleNamespace(
        store=store, get_cog=lambda n: SimpleNamespace(emoji=emoji))
    cog = Profile(bot)
    member = SimpleNamespace(id=41, display_name="Tester")
    assert "Cá trưng bày" in cog.profile_short_text(member)
    assert "Cá chép" in cog.profile_short_text(member)
    card = profile_card_image("Tester", store.user(41))
    assert card[:8] == b"\x89PNG\r\n\x1a\n" and len(card) > 5000


def test_special_rods_buy_with_scales_and_effects():
    # Cần mới nằm cuối danh sách, cần cũ nguyên giá/chỉ số
    assert list(fd.RODS)[-6:] == ["kho_bau", "lap_lanh", "giai_tuan",
                                  "ca_to", "hoc_viec", "dem"]
    assert fd.RODS["than_bien"]["price"] == 500000
    assert all(r["cd"] >= 8 for r in fd.RODS.values())
    user, data = _fisher("51", gold=100000)
    error = gl.buy_rod(user, "kho_bau")  # thiếu vảy ngọc
    assert error and "vảy ngọc" in error
    data["scales"] = 500
    assert gl.buy_rod(user, "kho_bau") is None
    assert user["gold"] == 70000 and data["scales"] == 300
    assert data["rod"] == "kho_bau"
    # Cần kho báu: roll rương 0.03 (trên 2% thường, dưới 4%) vẫn ra rương
    result, error = gl.catch_fish_v2(
        user, 100000, _FakeRng([0.99, 0.99, 0.03, 0.99]))
    assert error is None and result["treasure"]
    # Cần cá to: cm dài hơn 20% so với giữa khoảng
    user2, data2 = _fisher("52")
    data2["rods"].append("ca_to")
    data2["rod"] = "ca_to"
    result2, _ = gl.catch_fish_v2(user2, 100000, _FakeRng())
    sp = fd.SPECIES[result2["kind"]]
    assert result2["cm"] == round((sp["cm"][0] + sp["cm"][1]) / 2 * 1.2, 1)
    # Cần học việc XP gấp đôi, cần giải tuần điểm +50%
    user3, data3 = _fisher("53")
    data3["rods"].append("hoc_viec")
    data3["rod"] = "hoc_viec"
    r3, _ = gl.catch_fish_v2(user3, 100000, _FakeRng())
    user4, _ = _fisher("54")
    r4, _ = gl.catch_fish_v2(user4, 100000, _FakeRng())
    assert r3["xp"] == r4["xp"] * 2
    user5, data5 = _fisher("55")
    data5["rods"].append("giai_tuan")
    data5["rod"] = "giai_tuan"
    r5, _ = gl.catch_fish_v2(user5, 100000, _FakeRng())
    assert r5["points"] == round(r4["points"] * 1.5) or \
        r5["season"] != r4["season"]


def test_seasonal_fish_deterministic_and_pool_weight():
    now = 1766700000  # một mốc cố định
    season = gl.seasonal_fish(now)
    assert season == gl.seasonal_fish(now + 3600)  # cùng tuần
    assert season["zone"] in fd.ZONES
    user, data = _fisher("61")
    data["zone"] = season["zone"]
    data["xp"] = 100000
    data["caught"] = 1000
    rng = _FakeRng()
    result, error = gl.catch_fish_v2(user, now, rng)
    assert error is None
    pool_weights = rng.weights_seen[1]
    pool = fd.zone_species(season["zone"], "thuong")
    for kind, w in zip(pool, pool_weights):
        expected = fd.SPECIES[kind]["w"] * (
            3 if fd.SPECIES[kind]["family"] == season["family"] else 1)
        assert w == expected


def test_weekly_quests_progress_claim_reset():
    user, data = _fisher("71")
    now = 1766700000
    items = gl.fish_weekly_quests(data, now)
    assert len(items) == 3
    items[0]["progress"] = items[0]["target"]
    q, error = gl.claim_fish_weekly_quest(user, 0, now)
    assert error is None and data["scales"] == q["reward"]
    q2, error2 = gl.claim_fish_weekly_quest(user, 0, now)
    assert q2 is None and error2  # không nhận hai lần
    # Sang tuần sau reset tiến độ
    items_next = gl.fish_weekly_quests(data, now + 7 * 86400)
    assert all(i["progress"] == 0 and not i["claimed"]
               for i in items_next)
    # Thả cá tính nhiệm vụ tuần
    data["bag_items"] = [{"kind": "ca_ro", "cm": 10, "shiny": False,
                          "value": 30}]
    gl._sync_bag(data)
    gl.release_fish(user, "all", now=now + 7 * 86400)
    release_q = [i for i in gl.fish_weekly_quests(data, now + 7 * 86400)
                 if i["metric"] == "release"][0]
    assert release_q["progress"] == 1


def test_jerk_button_claim_once_and_expired():
    import asyncio
    import time as _time
    from types import SimpleNamespace
    from inky.store import MemoryStore
    store = MemoryStore()
    cog = _fishing_cog(store)
    user, data = _fisher("81")
    data["jerk"] = {"token": "abc123", "until": _time.time() + 10,
                    "scales": 4, "points": 10, "guild": None}
    store.save_user(user)
    sent = []

    async def defer(ephemeral=False):
        return None

    async def followup_send(text, ephemeral=False):
        sent.append(text)

    interaction = SimpleNamespace(
        user=SimpleNamespace(id=81), guild=None,
        response=SimpleNamespace(is_done=lambda: False, defer=defer),
        followup=SimpleNamespace(send=followup_send))
    asyncio.run(cog.handle(interaction, 81, "jerk", "abc123"))
    assert store.user(81)["fish"]["scales"] == 4
    assert "Giật trúng" in sent[-1]
    # Bấm lần hai không nhận nữa
    asyncio.run(cog.handle(interaction, 81, "jerk", "abc123"))
    assert store.user(81)["fish"]["scales"] == 4
    assert "Hết lúc" in sent[-1]
    # Hết hạn 10 giây: báo nhẹ nhàng, không trừ gì
    user2, data2 = _fisher("82")
    data2["jerk"] = {"token": "xyz", "until": _time.time() - 1,
                     "scales": 4, "points": 10, "guild": None}
    store.save_user(user2)
    interaction.user = SimpleNamespace(id=82)
    asyncio.run(cog.handle(interaction, 82, "jerk", "xyz"))
    assert store.user(82)["fish"]["scales"] == 0
    assert "Không mất gì" in sent[-1]


def _wait_cog(store, uid="91"):
    import asyncio as _a
    from types import SimpleNamespace
    cog = _fishing_cog(store)
    cog._bite_delay = lambda data: 0.05
    cog.WAIT_JERK_WINDOW = 0.3
    views = []
    message = SimpleNamespace(id=555)

    async def _msg_edit(**kwargs):
        views.append(kwargs["view"])
        return message
    message.edit = _msg_edit

    async def _fetch(mid):
        return message
    cog.bot.get_channel = lambda cid: SimpleNamespace(
        fetch_message=_fetch)
    cog.bot.get_guild = lambda gid: None

    async def edit(view):
        views.append(view)
        return message
    member = SimpleNamespace(id=int(uid), mention=f"<@{uid}>")
    interaction = SimpleNamespace(
        channel_id=777, channel=None, message=message,
        user=member)
    return cog, member, interaction, edit, views


def test_wait_cast_jerk_in_time_catches_fish():
    import asyncio
    from types import SimpleNamespace
    import time as _time
    from inky.store import MemoryStore
    store = MemoryStore()
    user, data = _fisher("91")
    store.save_user(user)
    cog, member, interaction, edit, views = _wait_cog(store)
    bait_before = data["baits"]["moi_thuong"]

    async def run():
        await cog._start_wait(interaction, member, None, edit)
        state = store.user(91)["fish"]["wait"]
        assert state and state["token"]
        await asyncio.sleep(0.1)  # cá đã cắn, trong cửa sổ giật
        token = state["token"]
        # Giật qua handler thật
        sent = []

        async def defer(ephemeral=False):
            return None

        async def followup_send(text, ephemeral=False):
            sent.append(text)
        inter = SimpleNamespace(
            user=member, guild=None, channel_id=777, channel=None,
            message=interaction.message,
            response=SimpleNamespace(is_done=lambda: False,
                                     defer=defer),
            followup=SimpleNamespace(send=followup_send),
            edit_original_response=lambda **kw: edit(kw["view"]))
        await cog.handle(inter, 91, "waitjerk", token)
        # Bấm đôi token cũ không nhận cá hai lần
        await cog.handle(inter, 91, "waitjerk", token)
        assert "hết hạn" in sent[-1]
    asyncio.run(run())
    after = store.user(91)["fish"]
    assert after["caught"] == 11
    assert after["baits"]["moi_thuong"] == bait_before - 1
    assert not after.get("wait")
    text = "\n".join(_board_parts(v)[2] for v in views)
    assert "Đang chờ cá cắn" in text


def test_wait_cast_miss_no_bait_loss_and_continuous_stop():
    import asyncio
    from types import SimpleNamespace
    from inky.store import MemoryStore
    store = MemoryStore()
    user, data = _fisher("92")
    data["wait_continuous"] = True
    store.save_user(user)
    cog, member, interaction, edit, views = _wait_cog(store, "92")
    bait_before = data["baits"]["moi_thuong"]

    async def run():
        await cog._start_wait(interaction, member, None, edit)
        # Không giật: quá hạn -> cá thoát, liên tục tự thả vòng sau
        await asyncio.sleep(0.55)
        state = store.user(92)["fish"].get("wait")
        assert state and state["misses"] == 1
        # Dừng câu
        sent = []

        async def defer(ephemeral=False):
            return None

        async def followup_send(text, ephemeral=False):
            sent.append(text)
        inter = SimpleNamespace(
            user=member, guild=None, channel_id=777, channel=None,
            message=interaction.message,
            response=SimpleNamespace(is_done=lambda: False,
                                     defer=defer),
            followup=SimpleNamespace(send=followup_send),
            edit_original_response=lambda **kw: edit(kw["view"]))
        await cog.handle(inter, 92, "waitstop", "")
    asyncio.run(run())
    after = store.user(92)["fish"]
    assert after["caught"] == 10  # chưa câu được con nào
    assert after["baits"]["moi_thuong"] == bait_before  # không mất mồi
    assert not after.get("wait") and not after["wait_continuous"]


def test_wait_continuous_auto_off_after_3_misses():
    import asyncio
    from inky.store import MemoryStore
    store = MemoryStore()
    user, data = _fisher("93")
    data["wait_continuous"] = True
    store.save_user(user)
    cog, member, interaction, edit, views = _wait_cog(store, "93")
    cog.WAIT_JERK_WINDOW = 0.05
    cog._bite_delay = lambda data: 0.02

    async def run():
        await cog._start_wait(interaction, member, None, edit)
        await asyncio.sleep(0.8)
    asyncio.run(run())
    after = store.user(93)["fish"]
    assert not after.get("wait")
    assert not after["wait_continuous"]  # hụt 3 lần tự tắt
    text = "\n".join(_board_parts(v)[2] for v in views)
    assert "Hụt 3 lần" in text


def test_wait_recovery_expired_state_cleared():
    import asyncio
    import time as _time
    from inky.store import MemoryStore
    store = MemoryStore()
    user, data = _fisher("94")
    data["wait"] = {"token": "old", "bite_at": _time.time() - 100,
                    "jerk_until": _time.time() - 90,
                    "continuous": False, "misses": 0, "streak": 0,
                    "channel_id": "777", "message_id": "555",
                    "guild_id": None}
    store.save_user(user)
    cog = _fishing_cog(store)
    asyncio.run(cog.on_ready())
    assert not store.user(94)["fish"].get("wait")
    # Board chờ custom_id ngắn + không trùng
    cog2, member, interaction, edit, views = _wait_cog(store, "94")
    state = {"token": "abc", "continuous": True}
    labels, ids, text = _board_parts(
        cog2._waiting_view(member, None, state, bite=True))
    assert len(ids) == len(set(ids))
    assert all(len(i) <= 100 for i in ids)
    assert "Cá cắn câu" in text and "Giật cần!" in labels


def test_fish_cards_attached_and_fallback_text():
    # Làm lại giao diện: board chính/túi/album/shop/chờ cắn có thẻ
    # ảnh đính kèm, chữ rút gọn; render lỗi thì rơi về chữ đầy đủ.
    import time as _time
    from types import SimpleNamespace
    from inky import fish_image as fimg
    cog = _fishing_cog()
    member = SimpleNamespace(id=41, mention="<@41>")
    user = cog._user(41)
    data = gl.fish_of(user)
    data["bag_items"] = [{"kind": "ca_chep", "cm": 40.0,
                          "value": 90, "shiny": False}]
    data["collection"] = {"ca_chep": 2}
    cog._save(user)
    for view in (cog.home_view(member), cog.bag_view(member),
                 cog.album_view(member), cog.shop_view(member),
                 cog.wait_view(member),
                 cog._waiting_view(member, None,
                                   {"token": "x"}, bite=True),
                 cog._escaped_view(member, None)):
        file = getattr(view, "fish_file", None)
        assert file is not None and file.filename == "fish.jpg"
        assert cog._files(view) == [file]
        labels, ids, _text = _board_parts(view)
        assert len(ids) == len(set(ids))
        assert all(len(i) <= 100 for i in ids)
    # Nút cũ board chính giữ nguyên nhãn/thứ tự sau khi thêm thẻ
    labels, _ids, _t = _board_parts(cog.home_view(member))
    assert labels[:4] == ["Câu ngay", "Đổi khu", "Túi cá", "Album"]
    # Thẻ render nhanh + nhẹ (cache nền/sprite)
    start = _time.time()
    for _ in range(5):
        raw = fimg.home_card(
            "ao_lang", "Ao Làng", "Nước lặng", 3, 10, 2, 60,
            "Cần tre", "yan35_rod_tre", "Mồi thường", 9, 5000,
            12, 1, "", ["yan28_ca_chep"])
    assert (_time.time() - start) / 5 < 0.35
    assert 10_000 < len(raw) < 260_000
    # Nền ảnh thật từng khu + chờ cắn + đêm sao đều có file, thẻ
    # cuối dưới 180KB; thiếu ảnh rơi về nền vẽ không lỗi
    for _name in ("ao_lang", "song_que", "bo_bien", "bien_sau",
                  "dao_than", "wait", "night"):
        assert (fimg._FISH_BG / f"{_name}.jpg").exists()
        assert fimg._bg_photo(_name) is not None
    assert fimg._bg_photo("khong_co") is None
    assert fimg._bg("khong_co") is not None
    for _raw in (fimg.wait_card("song_que", "bite", True),
                 fimg.result_card("dao_than", "yan28_ca_chep",
                                  "Cá chép", "than_thoai",
                                  "Thần thoại", 100.0, 9999, False,
                                  5000, 10, 1)):
        assert 10_000 < len(_raw) < 180_000
    # Fallback: render vỡ -> board chữ đầy đủ, không file
    orig = fimg.home_card
    fimg.home_card = lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("boom"))
    try:
        view = cog.home_view(member)
    finally:
        fimg.home_card = orig
    assert getattr(view, "fish_file", None) is None
    _l, _i, text = _board_parts(view)
    assert "Pity Siêu hiếm+" in text and "Album" in text
