"""Săn thú 180 loài: 36 họ x 5 biến thể, 6 khu, emoji yan29_<slug>.

EV: lượt săn 30 phút. Khu đầu giá trung bình ~420 $/lượt bắt
thành công (tỉ lệ bắt ~88-97% theo lựa chọn/bẫy), khu cuối
~1.900. Cũ: 20% trắng, EV ~1.384/lượt. Mới người mới thấp hơn
chút nhưng chắc chắn có thú lần đầu + album/nhiệm vụ; cuối game
cao hơn có trần, mồi xịn tốn $.
"""
import random
from datetime import datetime, timedelta, timezone

RARITIES = [
    ("thuong", "Thường", 5), ("hiem", "Hiếm", 12),
    ("sieu_hiem", "Siêu hiếm", 28), ("huyen_thoai", "Huyền thoại", 70),
    ("than_thoai", "Thần thoại", 180),
]
RARITY_INDEX = {r[0]: i for i, r in enumerate(RARITIES)}
RARITY_LABEL = {r[0]: r[1] for r in RARITIES}
ZONES = {
    "rung_xanh": {"label": "Rừng Xanh", "level": 1, "caught": 0,
                  "desc": "Rừng hiền cho người mới tập săn.",
                  "weights": (74, 21, 4.4, 0.55, 0.05)},
    "dong_co": {"label": "Đồng Cỏ", "level": 2, "caught": 12,
                "desc": "Đồng cỏ rộng, thú nuôi và chim trời.",
                "weights": (66, 27, 6.2, 0.75, 0.05)},
    "nui_da": {"label": "Núi Đá", "level": 4, "caught": 45,
               "desc": "Núi cao gió lạnh, gấu sói và đại bàng.",
               "weights": (55, 32, 11, 1.8, 0.2)},
    "tuyet_trang": {"label": "Tuyết Trắng", "level": 6, "caught": 110,
                    "desc": "Băng tuyết trắng xóa, thú lông dày.",
                    "weights": (46, 35, 15.5, 3.1, 0.4)},
    "sa_mac": {"label": "Sa Mạc", "level": 8, "caught": 220,
               "desc": "Cát nóng mênh mông, thú lớn và bò sát.",
               "weights": (38, 36, 20, 5.2, 0.8)},
    "rung_than": {"label": "Rừng Thần Thoại", "level": 10,
                  "caught": 380,
                  "desc": "Rừng sương nơi rồng và kỳ lân trú ngụ.",
                  "weights": (30, 35, 24, 9.5, 1.5)},
}
ZONE_ORDER = list(ZONES)
# slug, tên, khu, họ emoji (file /tmp/animals), giá nền, kg min, kg max, bậc nền
BASES = [
    ("soc", "Sóc nâu", "rung_xanh", "chipmunk", 260, 0.2, 0.6, 0),
    ("tho_rung", "Thỏ rừng", "rung_xanh", "rabbit", 320, 1, 3, 0),
    ("cao_lua", "Cáo lửa", "rung_xanh", "fox", 620, 4, 9, 1),
    ("cu_meo", "Cú mèo", "rung_xanh", "owl", 540, 0.3, 1.2, 1),
    ("heo_rung", "Heo rừng", "rung_xanh", "boar", 700, 40, 110, 1),
    ("huou_sao", "Hươu sao", "rung_xanh", "deer", 850, 35, 90, 1),
    ("ngua_dong", "Ngựa đồng cỏ", "dong_co", "horse", 900, 300, 550, 1),
    ("bo_vang", "Bò vàng", "dong_co", "cow", 760, 350, 700, 0),
    ("de_nui", "Dê đồng", "dong_co", "goat", 480, 25, 60, 0),
    ("cuu_trang", "Cừu trắng", "dong_co", "ewe", 520, 35, 80, 0),
    ("ga_rung", "Gà rừng", "dong_co", "chicken", 300, 1, 3, 0),
    ("vit_troi", "Vịt trời", "dong_co", "duck", 360, 0.8, 2.5, 0),
    ("gau_nau", "Gấu nâu", "nui_da", "bear", 1800, 130, 350, 2),
    ("soi_xam", "Sói xám", "nui_da", "wolf", 1500, 30, 60, 2),
    ("dai_bang", "Đại bàng", "nui_da", "eagle", 1400, 3, 7, 2),
    ("cuu_sung", "Cừu sừng cong", "nui_da", "ram", 950, 50, 110, 1),
    ("bao_dom", "Báo đốm", "nui_da", "leopard", 2100, 35, 90, 2),
    ("khi_rung", "Khỉ rừng", "nui_da", "monkey", 800, 5, 15, 1),
    ("gau_trang", "Gấu trắng", "tuyet_trang", "polar_bear", 2600, 300, 700, 3),
    ("chim_canh_cut", "Chim cánh cụt", "tuyet_trang", "penguin", 1100, 5, 35, 1),
    ("hai_cau", "Hải cẩu", "tuyet_trang", "seal", 1300, 60, 180, 2),
    ("cao_tuyet", "Cáo tuyết", "tuyet_trang", "fox", 1600, 3, 8, 2),
    ("cu_tuyet", "Cú tuyết", "tuyet_trang", "owl", 1500, 1, 3, 2),
    ("tuan_loc", "Tuần lộc", "tuyet_trang", "deer", 1700, 90, 220, 2),
    ("lac_da", "Lạc đà", "sa_mac", "camel", 2200, 400, 700, 2),
    ("ran_sa_mac", "Rắn sa mạc", "sa_mac", "snake", 1200, 1, 6, 1),
    ("bo_cap", "Bọ cạp vàng", "sa_mac", "scorpion", 1400, 0.05, 0.3, 2),
    ("su_tu", "Sư tử", "sa_mac", "lion", 3200, 130, 250, 3),
    ("voi", "Voi đồng cỏ", "sa_mac", "elephant", 3800, 2500, 6000, 3),
    ("huou_cao_co", "Hươu cao cổ", "sa_mac", "giraffe", 3000, 800, 1400, 3),
    ("rong_con", "Rồng con", "rung_than", "dragon", 6500, 20, 120, 4),
    ("ky_lan", "Kỳ lân hồng", "rung_than", "unicorn", 6000, 250, 500, 4),
    ("phuong_hoang", "Phượng hoàng nhỏ", "rung_than", "bird", 4200, 2, 8, 3),
    ("ho_vang", "Hổ vàng", "rung_than", "tiger", 4500, 100, 300, 3),
    ("gau_truc", "Gấu trúc thần", "rung_than", "panda", 4000, 70, 160, 3),
    ("koala", "Koala sương", "rung_than", "koala", 2800, 5, 14, 2),
]
VARIANTS = [
    ("", "", 0, 1.0, 46), ("_dom", " đốm ngọc", 0, 1.35, 27),
    ("_van", " vằn sóng", 1, 2.1, 16), ("_kim", " ánh kim", 1, 3.2, 8),
    ("_huyen", " huyền ảo", 2, 5.5, 3),
]


def _build():
    species = {}
    for slug, label, zone, family, price, kg_lo, kg_hi, tier in BASES:
        for vi, (suffix, name_suffix, up, mult, weight) in \
                enumerate(VARIANTS):
            key = slug + suffix
            rarity_i = min(4, tier + up)
            species[key] = {
                "label": label + name_suffix, "base": slug,
                "variant": vi, "zone": zone, "family": family,
                "rarity": RARITIES[rarity_i][0],
                "sell": max(20, int(round(price * 0.95 * mult / 10) * 10)),
                "w": weight, "kg": (kg_lo, kg_hi),
                "emoji": f"yan29_{key}",
            }
    return species


SPECIES = _build()
FAMILY_FALLBACK = {}
for _k, _sp in SPECIES.items():
    if _sp["variant"] == 0:
        FAMILY_FALLBACK.setdefault(_sp["family"], _sp["emoji"])

TRAPS = {
    "go": {"label": "Bẫy gỗ", "emoji": "yan35_trap_go", "price": 0, "catch": 0, "rare": 1.0,
           "desc": "Bẫy khởi đầu miễn phí."},
    "sat": {"label": "Bẫy sắt", "emoji": "yan35_trap_sat", "price": 3000, "catch": 3, "rare": 1.4,
            "desc": "Bắt chắc hơn +3%, thú hiếm x1.4."},
    "thep": {"label": "Bẫy thép", "emoji": "yan35_trap_thep", "price": 12000, "catch": 5,
             "rare": 2.0, "desc": "Bắt chắc hơn +5%, thú hiếm x2."},
    "vang": {"label": "Bẫy vàng", "emoji": "yan35_trap_vang", "price": 40000, "catch": 7,
             "rare": 3.0, "desc": "Bắt chắc hơn +7%, thú hiếm x3."},
    "pha_le": {"label": "Bẫy pha lê", "emoji": "yan35_trap_pha_le", "price": 120000, "catch": 9,
               "rare": 4.5, "desc": "Bắt chắc hơn +9%, thú hiếm x4.5."},
}
BAITS = {
    "la_thom": {"label": "Lá thơm", "emoji": "yan34_hbait_la_thom", "price": 5, "rare": 1.0,
                "shiny": 1.0, "desc": "Rẻ, hợp tập săn rừng xanh."},
    "mat_ong": {"label": "Mật ong", "emoji": "yan34_hbait_mat_ong", "price": 30, "rare": 1.5,
                "shiny": 1.3, "desc": "Thú hiếm x1.5."},
    "thit_tuoi": {"label": "Thịt tươi", "emoji": "yan34_hbait_thit_tuoi", "price": 100, "rare": 2.2,
                  "shiny": 2.0, "desc": "Thú hiếm x2.2, shiny x2."},
    "linh_chi": {"label": "Linh chi", "emoji": "yan34_hbait_linh_chi", "price": 300, "rare": 3.5,
                 "shiny": 4.0, "desc": "Thú hiếm x3.5, shiny x4."},
}
FREE_BAIT, FREE_BAIT_QTY, FREE_BAIT_CD, STARTER_BAIT = \
    "la_thom", 5, 3600, 10
SHINY_RATE = 0.004
PITY_RARE = 20


def zone_species(zone, rarity=None):
    return [k for k, sp in SPECIES.items() if sp["zone"] == zone
            and (rarity is None or sp["rarity"] == rarity)]


def hunt_level(xp):
    level, rest = 1, max(0, int(xp))
    while rest >= 60 * level:
        rest -= 60 * level
        level += 1
    return level, rest, 60 * level


def state_of(user):
    is_new = "hunt" not in user
    data = user.setdefault("hunt", {})
    data.setdefault("zone", "rung_xanh")
    data.setdefault("trap", "go")
    data.setdefault("traps", ["go"])
    data.setdefault("bait", FREE_BAIT)
    data.setdefault("baits", {FREE_BAIT: STARTER_BAIT} if is_new else {})
    data.setdefault("free_bait_at", 0)
    data.setdefault("caught", 0)
    data.setdefault("xp", 0)
    data.setdefault("collection", {})
    data.setdefault("records", {})
    data.setdefault("best", None)
    data.setdefault("featured", None)
    data.setdefault("pity", 0)
    data.setdefault("quest", {})
    data.setdefault("pending", None)
    if data["zone"] not in ZONES:
        data["zone"] = "rung_xanh"
    if data["trap"] not in TRAPS:
        data["trap"] = "go"
    if data["bait"] not in BAITS:
        data["bait"] = FREE_BAIT
    return data


def zone_unlocked(data, zone):
    info = ZONES[zone]
    level = hunt_level(int(data.get("xp", 0)))[0]
    caught = int(data.get("caught", 0))
    if level >= info["level"] and caught >= info["caught"]:
        return True, ""
    return False, (f"Cần cấp săn thú {info['level']} (đang {level}) "
                   f"và {info['caught']} lần bắt (đang {caught}).")


def daily_quests(data, now):
    day = datetime.fromtimestamp(
        now, timezone(timedelta(hours=7))).date().isoformat()
    quest = data.setdefault("quest", {})
    if quest.get("day") != day:
        seed = sum(day.encode())
        pool = [
            {"id": "catch3", "label": "Bắt 3 con thú", "target": 3,
             "metric": "catch", "reward": 400},
            {"id": "rare2", "label": "Bắt 2 thú Hiếm trở lên",
             "target": 2, "metric": "rare", "reward": 600},
            {"id": "species3", "label": "Bắt 3 loài khác nhau",
             "target": 3, "metric": "species", "reward": 550},
            {"id": "sell1500", "label": "Bán thú được 1.500 $",
             "target": 1500, "metric": "sell", "reward": 400},
        ]
        quest.clear()
        quest.update({"day": day, "items": [
            dict(pool[seed % 4], progress=0, claimed=False, species=[]),
            dict(pool[(seed + 1) % 4], progress=0, claimed=False,
                 species=[]),
            dict(pool[(seed + 2) % 4], progress=0, claimed=False,
                 species=[])]})
    return quest["items"]


def _quest_progress(data, now, metric, amount=1, kind=None):
    for q in daily_quests(data, now):
        if q["claimed"] or q["metric"] != metric:
            continue
        if metric == "species":
            if kind and kind not in q["species"]:
                q["species"].append(kind)
            q["progress"] = len(q["species"])
        else:
            q["progress"] = min(q["target"], q["progress"] + amount)


def expected_value(zone, rare_boost=1.0, catch_rate=0.92):
    import math
    weights = list(ZONES[zone]["weights"])
    factor = 1 + 0.35 * math.log2(max(1.0, rare_boost))
    weights = [weights[0] / factor] + [w * factor for w in weights[1:]]
    total = sum(weights)
    ev = 0.0
    for i, (key, _l, _x) in enumerate(RARITIES):
        pool = zone_species(zone, key)
        if pool:
            avg = sum(SPECIES[k]["sell"] * SPECIES[k]["w"]
                      for k in pool) / sum(SPECIES[k]["w"] for k in pool)
            ev += weights[i] / total * avg
    return ev * catch_rate


def hunt_once(user, now, choice, rng=None):
    """Chốt một lượt săn (cooldown caller ghi). choice:
    track = theo dấu (bắt 85%, hiếm x1.8), trap = đặt bẫy
    (bắt 97%). Trả (result|None, error|None). Thú bắt được nằm ở
    pending chờ Bán ngay/Giữ trưng bày, tiền chưa cộng."""
    rng = rng or random
    data = state_of(user)
    if data.get("pending"):
        return None, "Đang có thú chờ quyết định Bán/Giữ trước đã."
    bait_key = data["bait"]
    if int(data["baits"].get(bait_key, 0)) <= 0:
        if int(data["baits"].get(FREE_BAIT, 0)) > 0:
            bait_key = data["bait"] = FREE_BAIT
        else:
            return None, ("Hết mồi nhử rồi. Bấm **Nhận mồi miễn "
                          "phí** hoặc vào Shop nhé.")
    zone = data["zone"]
    if not zone_unlocked(data, zone)[0]:
        zone = data["zone"] = "rung_xanh"
    trap, bait = TRAPS[data["trap"]], BAITS[bait_key]
    beginner = int(data.get("caught", 0)) == 0
    catch_rate = 1.0 if beginner else min(
        0.99, (0.85 if choice == "track" else 0.97)
        + trap["catch"] / 100)
    data["baits"][bait_key] -= 1
    if rng.random() > catch_rate:
        data["pity"] = int(data.get("pity", 0)) + 1
        data["xp"] = int(data.get("xp", 0)) + 3
        return {"ok": False, "zone": zone, "choice": choice,
                "catch_rate": catch_rate}, None
    boost = trap["rare"] * bait["rare"] * (1.8 if choice == "track"
                                           else 1.0)
    import math
    weights = list(ZONES[zone]["weights"])
    factor = 1 + 0.35 * math.log2(max(1.0, boost))
    weights = [weights[0] / factor] + [w * factor for w in weights[1:]]
    if beginner:
        weights = [70, 30, 0, 0, 0]
    if int(data.get("pity", 0)) >= PITY_RARE:
        weights = [0, 0, 80, 17, 3]
    for i in range(5):
        if weights[i] and not zone_species(zone, RARITIES[i][0]):
            for j in range(i - 1, -1, -1):
                if zone_species(zone, RARITIES[j][0]):
                    weights[j] += weights[i]
                    break
            weights[i] = 0
    rarity_i = rng.choices(range(5), weights=weights)[0]
    pool = zone_species(zone, RARITIES[rarity_i][0])
    kind = rng.choices(pool, weights=[SPECIES[k]["w"] for k in pool])[0]
    sp = SPECIES[kind]
    kg_lo, kg_hi = sp["kg"]
    kg = round(rng.triangular(kg_lo, kg_hi, (kg_lo + kg_hi) / 2), 1)
    size_factor = 0.75 + 0.85 * ((kg - kg_lo) / max(0.01, kg_hi - kg_lo))
    shiny = rng.random() < SHINY_RATE * bait["shiny"]
    value = max(10, int(round(sp["sell"] * size_factor
                              * (5 if shiny else 1))))
    data["caught"] = int(data.get("caught", 0)) + 1
    xp_gain = RARITIES[rarity_i][2] + (20 if shiny else 0)
    old_level = hunt_level(int(data.get("xp", 0)))[0]
    data["xp"] = int(data.get("xp", 0)) + xp_gain
    new_level = hunt_level(data["xp"])[0]
    data["collection"][kind] = int(data["collection"].get(kind, 0)) + 1
    is_new = data["collection"][kind] == 1
    record = data["records"].get(kind)
    is_record = record is None or kg > float(record.get("kg", 0))
    if is_record:
        data["records"][kind] = {"kg": kg, "value": value,
                                 "shiny": bool(shiny)}
    if data.get("best") is None or \
            value > int(data["best"].get("value", 0)):
        data["best"] = {"kind": kind, "kg": kg, "value": value,
                        "shiny": bool(shiny)}
    data["pity"] = 0 if rarity_i >= 2 else int(data.get("pity", 0)) + 1
    pending = {"kind": kind, "kg": kg, "shiny": bool(shiny),
               "value": value, "at": now}
    data["pending"] = pending
    _quest_progress(data, now, "catch", 1)
    if rarity_i >= 1:
        _quest_progress(data, now, "rare", 1)
    _quest_progress(data, now, "species", 1, kind)
    return {"ok": True, "kind": kind, "kg": kg, "shiny": bool(shiny),
            "value": value, "zone": zone, "choice": choice,
            "xp": xp_gain, "level": new_level,
            "level_up": new_level > old_level, "is_new": is_new,
            "is_record": is_record, "beginner": beginner,
            "collection": len(data["collection"])}, None
