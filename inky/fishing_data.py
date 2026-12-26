"""Catalog câu cá 320 loài: 64 họ/loài gốc x 5 biến thể màu-hoa văn.

Mỗi loài có slug/tên riêng và file emoji riêng ``yan28_<slug>.png``
(recolor từ 50+ emoji gốc ready-made đúng họ hình dáng, nguồn trong
assets/emoji/NOTICE.md). Giá/kích thước/sức mạnh suy từ bậc + khu +
biến thể để cân bằng nhất quán; vài loài cũ giữ đúng giá cũ
(ca_ro 30, ca_chep 90, ca_tram 220, ca_loc 550, ca_map 1800,
ca_vang 6000) tương thích túi/đội cá cũ.
"""

RARITIES = [
    # key, nhãn, xp, hệ số giá nền, sức mạnh nền
    ("thuong", "Thường", 4, 1.0, 2),
    ("hiem", "Hiếm", 10, 2.6, 7),
    ("sieu_hiem", "Siêu hiếm", 24, 7.0, 20),
    ("huyen_thoai", "Huyền thoại", 60, 20.0, 55),
    ("than_thoai", "Thần thoại", 160, 58.0, 150),
]
RARITY_INDEX = {r[0]: i for i, r in enumerate(RARITIES)}
RARITY_LABEL = {r[0]: r[1] for r in RARITIES}

ZONES = {
    "ao_lang": {"label": "Ao Làng", "level": 1, "caught": 0,
                "desc": "Nước lặng, cá hiền — chỗ tập câu cho người mới.",
                "weights": (78, 19, 2.7, 0.28, 0.02)},
    "song_que": {"label": "Sông Quê", "level": 2, "caught": 15,
                 "desc": "Dòng sông quê nhiều cá da trơn và lươn ếch.",
                 "weights": (68, 25, 6, 0.9, 0.1)},
    "bo_bien": {"label": "Bờ Biển", "level": 4, "caught": 60,
                "desc": "Cát trắng sóng vỗ, mực cua tôm và cá biển nhỏ.",
                "weights": (56, 30, 11.5, 2.3, 0.2)},
    "bien_sau": {"label": "Biển Sâu", "level": 7, "caught": 160,
                 "desc": "Nước sâu tối, cá kiếm cá đuối và sinh vật phát sáng.",
                 "weights": (50, 32, 14, 3.5, 0.5)},
    "dao_than": {"label": "Đảo Thần Thoại", "level": 10, "caught": 350,
                 "desc": "Đảo sương mù nơi cá voi vũ trụ và rồng biển trú ngụ.",
                 "weights": (42, 34, 17, 6, 1)},
}
ZONE_ORDER = list(ZONES)

# slug, tên, khu, họ emoji, giá nền, cm min, cm max, bậc nền (0-4)
BASES = [
    # Ao làng (13)
    ("ca_ro", "Cá rô", "ao_lang", "fish", 30, 8, 24, 0),
    ("ca_chep", "Cá chép", "ao_lang", "fish", 90, 18, 70, 0),
    ("ca_tram", "Cá trắm", "ao_lang", "fish", 220, 30, 95, 1),
    ("ca_diec", "Cá diếc", "ao_lang", "bluefish", 38, 10, 28, 0),
    ("ca_me", "Cá mè", "ao_lang", "fish", 55, 22, 80, 0),
    ("ca_basa", "Cá basa", "ao_lang", "catfish", 70, 25, 90, 0),
    ("ca_tre", "Cá trê", "ao_lang", "catfish", 65, 20, 75, 0),
    ("ca_loc", "Cá lóc", "ao_lang", "snake", 550, 30, 100, 1),
    ("oc_buou", "Ốc bươu", "ao_lang", "snail", 24, 3, 9, 0),
    ("cua_dong", "Cua đồng", "ao_lang", "crab", 42, 4, 12, 0),
    ("tom_song", "Tôm sông", "ao_lang", "shrimp", 48, 5, 16, 0),
    ("giay_rach", "Giày rách", "ao_lang", "boot", 8, 18, 32, 0),
    ("lon_nuoc", "Lon nước rỗng", "ao_lang", "can", 6, 9, 16, 0),
    # Sông quê (13)
    ("ca_thac_lac", "Cá thác lác", "song_que", "tropical", 95, 15, 45, 0),
    ("ca_keo", "Cá kèo", "song_que", "snake", 58, 10, 30, 0),
    ("ca_bong", "Cá bống", "song_que", "bluefish", 52, 6, 22, 0),
    ("ca_ro_phi", "Cá rô phi", "song_que", "fish", 62, 15, 50, 0),
    ("ca_dieu_hong", "Cá điêu hồng", "song_que", "redfish", 88, 18, 55, 0),
    ("ca_tra", "Cá tra", "song_que", "catfish", 92, 30, 120, 0),
    ("ca_hu", "Cá hú", "song_que", "catfish", 130, 35, 130, 1),
    ("ca_lang", "Cá lăng", "song_que", "catfish", 240, 40, 150, 1),
    ("ca_chien", "Cá chiên", "song_que", "catfish", 320, 45, 170, 1),
    ("luon_dong", "Lươn đồng", "song_que", "snake", 110, 25, 90, 0),
    ("ech_dong", "Ếch đồng", "song_que", "frog", 45, 6, 18, 0),
    ("rua_ao", "Rùa ao", "song_que", "turtle", 150, 12, 40, 1),
    ("ca_chinh", "Cá chình", "song_que", "snake", 420, 50, 180, 2),
    # Bờ biển (13)
    ("ca_thu", "Cá thu", "bo_bien", "bluefish", 150, 35, 110, 1),
    ("ca_nuc", "Cá nục", "bo_bien", "fish", 58, 12, 35, 0),
    ("ca_trich", "Cá trích", "bo_bien", "fish", 44, 10, 30, 0),
    ("ca_chim_trang", "Cá chim trắng", "bo_bien", "tropical", 170, 20, 60, 1),
    ("ca_hong", "Cá hồng", "bo_bien", "redfish", 190, 25, 80, 1),
    ("ca_mu", "Cá mú", "bo_bien", "blobfish", 360, 35, 120, 2),
    ("muc_ong", "Mực ống", "bo_bien", "squid", 140, 15, 55, 1),
    ("bach_tuoc", "Bạch tuộc", "bo_bien", "octopus", 230, 20, 90, 1),
    ("cua_bien", "Cua biển", "bo_bien", "crab", 180, 10, 28, 1),
    ("tom_su", "Tôm sú", "bo_bien", "shrimp", 160, 12, 32, 1),
    ("so_huyet", "Sò huyết", "bo_bien", "shell", 66, 3, 9, 0),
    ("chai_thuy_tinh", "Chai thủy tinh", "bo_bien", "bottle", 18, 18, 30, 0),
    ("vo_oc", "Vỏ ốc biển", "bo_bien", "shell", 36, 4, 15, 0),
    # Biển sâu (13)
    ("ca_ngu", "Cá ngừ", "bien_sau", "bluefish", 520, 60, 220, 2),
    ("ca_hoi", "Cá hồi", "bien_sau", "bluefish", 460, 45, 150, 2),
    ("ca_kiem", "Cá kiếm", "bien_sau", "swordfish", 980, 120, 340, 2),
    ("ca_duoi", "Cá đuối", "bien_sau", "stingray", 760, 60, 260, 2),
    ("ca_noc", "Cá nóc", "bien_sau", "puffer", 390, 15, 55, 1),
    ("ca_he", "Cá hề", "bien_sau", "clownfish", 310, 6, 16, 1),
    ("ca_than_tien", "Cá thần tiên", "bien_sau", "tropical", 440, 10, 32, 2),
    ("ca_ngua", "Cá ngựa", "bien_sau", "seahorse", 610, 8, 28, 2),
    ("sua_bien", "Sứa biển", "bien_sau", "jellyfish", 280, 12, 80, 1),
    ("sao_bien", "Sao biển", "bien_sau", "starfish", 240, 8, 35, 1),
    ("tom_hum", "Tôm hùm", "bien_sau", "lobster", 880, 20, 55, 2),
    ("rua_bien", "Rùa biển", "bien_sau", "turtle", 1250, 60, 160, 3),
    ("ca_map", "Cá mập", "bien_sau", "shark", 1800, 120, 420, 3),
    # Đảo thần thoại (12)
    ("ca_voi", "Cá voi", "dao_than", "whale", 2600, 500, 1600, 3),
    ("ca_heo", "Cá heo", "dao_than", "dolphin", 1500, 150, 380, 2),
    ("ca_voi_sat_thu", "Cá voi sát thủ", "dao_than", "orca", 3400, 450, 950, 3),
    ("muc_khong_lo", "Mực khổng lồ", "dao_than", "squidglow", 2900, 300, 1300, 3),
    ("ca_mat_trang", "Cá mặt trăng", "dao_than", "blobfish", 2100, 120, 330, 3),
    ("ca_rong", "Cá rồng", "dao_than", "gyarados", 3800, 60, 180, 3),
    ("ca_koi_than", "Cá Koi thần", "dao_than", "koi", 3200, 40, 130, 3),
    ("ca_vang", "Cá vàng thần", "dao_than", "goldfish", 6000, 12, 45, 4),
    ("rong_bien", "Rồng biển", "dao_than", "dragon", 7200, 300, 1200, 4),
    ("nguoi_ca", "Người cá", "dao_than", "mermaid", 6800, 140, 190, 4),
    ("rua_than", "Rùa thần", "dao_than", "turtle", 5600, 100, 320, 4),
    ("ruong_kho_bau", "Rương kho báu", "dao_than", "treasure", 9000, 35, 80, 4),
]

# hậu tố slug, hậu tố tên, cộng bậc, hệ số giá, trọng số trong cùng bậc
VARIANTS = [
    ("", "", 0, 1.0, 46),
    ("_dom", " đốm ngọc", 0, 1.35, 27),
    ("_van", " vằn sóng", 1, 2.1, 16),
    ("_kim", " ánh kim", 1, 3.2, 8),
    ("_huyen", " huyền ảo", 2, 5.5, 3),
]

_ZONE_MULT = {"ao_lang": 1.0, "song_que": 1.15, "bo_bien": 1.35,
              "bien_sau": 1.7, "dao_than": 2.2}


def _build_species() -> dict:
    species = {}
    for slug, label, zone, family, price, cm_min, cm_max, tier in BASES:
        for vi, (suffix, name_suffix, tier_up, mult, weight) in \
                enumerate(VARIANTS):
            key = slug + suffix
            rarity_i = min(4, tier + tier_up)
            rarity = RARITIES[rarity_i][0]
            # Giá nền đã gồm độ hiếm của loài gốc; biến thể nhân thêm,
            # khu xa nhân nhẹ. Làm tròn đẹp, tối thiểu 5.
            sell = max(5, int(round(
                price * 0.45 * mult * (1 + 0.12 * ZONE_ORDER.index(zone))
                / 5) * 5))
            power = max(1, int(round(
                RARITIES[rarity_i][4] * (0.7 + price / 900)
                * (1 + 0.35 * vi))))
            if vi == 0 and slug in ("ca_ro", "ca_chep", "ca_tram",
                                    "ca_loc", "ca_map", "ca_vang"):
                sell = price  # giữ nguyên giá loài cũ
                power = {"ca_ro": 1, "ca_chep": 3, "ca_tram": 7,
                         "ca_loc": 15, "ca_map": 40,
                         "ca_vang": 120}[slug]  # power đội cá cũ
            species[key] = {
                "label": label + name_suffix,
                "base": slug, "variant": vi, "zone": zone,
                "family": family, "rarity": rarity,
                "sell": sell,
                "power": power,
                "w": weight, "cm": (round(cm_min * (1 + 0.08 * vi)),
                                    round(cm_max * (1 + 0.12 * vi))),
                "emoji": f"yan28_{key}",
            }
    return species


SPECIES = _build_species()
# Đại diện họ để fallback khi emoji loài chưa gắn xong: loài biến thể 0
# đầu tiên của họ đó (cùng hình dáng).
FAMILY_FALLBACK = {}
for _key, _sp in SPECIES.items():
    if _sp["variant"] == 0:
        FAMILY_FALLBACK.setdefault(_sp["family"], _sp["emoji"])

RODS = {
    "tre": {"label": "Cần tre", "emoji": "yan35_rod_tre", "price": 0, "rare": 1.0, "cd": 30,
            "desc": "Cần khởi đầu miễn phí, ai cũng câu được."},
    "go": {"label": "Cần gỗ lim", "emoji": "yan35_rod_go", "price": 2000, "rare": 1.5, "cd": 26,
           "desc": "Cá hiếm dễ cắn hơn x1.5, chờ ngắn hơn."},
    "carbon": {"label": "Cần carbon", "emoji": "yan35_rod_carbon", "price": 10000, "rare": 2.2,
               "cd": 20, "desc": "Nhẹ và nhạy: cá hiếm x2.2."},
    "vang": {"label": "Cần vàng", "emoji": "yan35_rod_vang", "price": 50000, "rare": 3.5, "cd": 15,
             "desc": "Cần xịn cho biển sâu: cá hiếm x3.5."},
    "pha_le": {"label": "Cần pha lê", "emoji": "yan35_rod_pha_le", "price": 150000, "rare": 5.0,
               "cd": 12, "desc": "Lấp lánh dưới trăng: cá hiếm x5."},
    "than_bien": {"label": "Cần thần biển", "emoji": "yan35_rod_than_bien", "price": 500000, "rare": 8.0,
                  "cd": 8, "desc": "Huyền thoại của đảo sương: cá hiếm x8."},
    # Cần chuyên biệt thêm cuối danh sách: không mạnh hơn cần cũ về
    # mọi mặt, mỗi cần một hiệu ứng riêng dễ hiểu. Giá $ + vảy ngọc.
    "kho_bau": {"label": "Cần kho báu", "emoji": "yan35_rod_kho_bau", "price": 30000,
                "scales": 200, "rare": 2.0, "cd": 18, "effect": "treasure",
                "desc": "Rương kho báu rơi thường gấp đôi (4% mỗi lượt)."},
    "lap_lanh": {"label": "Cần lấp lánh", "emoji": "yan35_rod_lap_lanh",
                 "price": 40000, "scales": 300, "rare": 2.0, "cd": 18,
                 "effect": "shiny",
                 "desc": "Cá SHINY dễ ra gấp đôi."},
    "giai_tuan": {"label": "Cần giải tuần", "emoji": "yan35_rod_giai_tuan",
                  "price": 25000, "scales": 150, "rare": 1.8, "cd": 18,
                  "effect": "points",
                  "desc": "Điểm giải câu cá tuần +50% mỗi lượt."},
    "ca_to": {"label": "Cần cá to", "emoji": "yan35_rod_ca_to",
              "price": 35000, "scales": 100, "rare": 1.8, "cd": 18,
              "effect": "size",
              "desc": "Cá câu được dài hơn 20%, bán đắt hơn chút."},
    "hoc_viec": {"label": "Cần học việc", "emoji": "yan35_rod_hoc_viec",
                 "price": 15000, "scales": 0, "rare": 1.5, "cd": 20,
                 "effect": "xp",
                 "desc": "XP câu cá gấp đôi, lên cấp mở khu nhanh hơn."},
    "dem": {"label": "Cần đêm", "emoji": "yan35_rod_dem", "price": 45000,
            "scales": 250, "rare": 2.2, "cd": 16, "effect": "night",
            "desc": "Giờ vàng 18-20h cá hiếm dễ cắn hơn hẳn."},
}

BAITS = {
    "moi_thuong": {"label": "Mồi thường", "emoji": "yan34_bait_moi_thuong", "price": 5, "rare": 1.0,
                   "shiny": 1.0, "desc": "Rẻ, hợp tập câu ao làng."},
    "moi_giun": {"label": "Mồi giun đất", "emoji": "yan34_bait_moi_giun", "price": 15, "rare": 1.4,
                 "shiny": 1.2, "desc": "Cá sông mê mùi giun: hiếm x1.4."},
    "moi_tom": {"label": "Mồi tôm tươi", "emoji": "yan34_bait_moi_tom", "price": 40, "rare": 2.0,
                "shiny": 1.6, "desc": "Cá biển khó cưỡng: hiếm x2."},
    "moi_phat_sang": {"label": "Mồi phát sáng", "emoji": "yan34_bait_moi_phat_sang", "price": 120,
                      "rare": 3.2, "shiny": 3.0,
                      "desc": "Sáng dưới biển sâu: hiếm x3.2, shiny x3."},
    "moi_than": {"label": "Mồi thần thoại", "emoji": "yan34_bait_moi_than", "price": 400, "rare": 5.0,
                 "shiny": 5.0, "desc": "Thơm mùi sương đảo: hiếm x5."},
}
FREE_BAIT = "moi_thuong"
FREE_BAIT_QTY = 10
FREE_BAIT_CD = 3600
STARTER_BAIT = 20
BAG_MAX = 60
SHINY_RATE = 0.004          # 0,4% nền, giá x5
PITY_RARE = 25              # 25 lần không Siêu hiếm+ -> chắc chắn
PITY_LEGEND = 90            # 90 lần không Huyền thoại+ -> chắc chắn
GOLDEN_EVENT_RATE = 0.02    # cá vàng xuất hiện cả kênh
GOLDEN_BONUS = 1500

# -- Vảy ngọc / rương / đột biến / nâng cấp / mốc album / giải tuần ----
# Vảy ngọc là tiền riêng của câu cá (không đổi ngược ra $): nguồn từ
# rương kho báu + thả cá, tiêu vào nâng cấp vĩnh viễn. Thưởng $ mới
# đều có trần để EV $/giờ không phình quá ~10%.
TREASURE_RATE = 0.02        # 2% mỗi lượt câu vớt được rương
TREASURE_BAIT_RATE = 0.20   # rương kèm gói mồi ngẫu nhiên
TREASURE_BAIT_QTY = 3
SCALE_VALUES = {"thuong": 1, "hiem": 3, "sieu_hiem": 10,
                "huyen_thoai": 40, "than_thoai": 150}
MUTATION_RATE = 0.015       # 1,5% cá đột biến (không đi cùng SHINY)
MUTATIONS = {  # key -> (nhãn dễ hiểu, hệ số giá, icon custom sẵn có)
    "khong_lo": ("Khổng lồ", 3, "yan28_ui_anchor"),
    "phat_sang": ("Phát sáng", 4, "yan28_ui_sparkles"),
    "bong_toi": ("Bóng tối", 5, "yan31_moon"),
}
UPGRADES = {  # key -> nhãn, icon, giá từng cấp (vảy ngọc), mô tả ngắn
    "bag": {"label": "Túi cá to hơn", "icon": "yan28_ui_basket",
            "prices": [100, 200, 400, 800]},
    "luck": {"label": "Bùa cá hiếm", "icon": "yan28_ui_star",
             "prices": [150, 300, 600, 1200, 2400]},
    "shiny": {"label": "Bùa SHINY", "icon": "yan28_ui_sparkles",
              "prices": [300, 600, 1200]},
}
# Mốc album: (số loài, thưởng $ một lần, danh hiệu câu cá)
MILESTONES = [
    (25, 2000, "Tay câu ao làng"),
    (50, 5000, "Người quen sông nước"),
    (100, 15000, "Thợ câu bờ biển"),
    (150, 30000, "Kẻ săn biển sâu"),
    (200, 60000, "Bậc thầy cần câu"),
    (250, 120000, "Huyền thoại đại dương"),
    (320, 300000, "Chúa tể 320 loài"),
]
WEEKLY_POINTS = dict(SCALE_VALUES)   # điểm giải tuần theo bậc cá
WEEKLY_PRIZES = [25000, 15000, 10000]  # hạng 1/2/3 mỗi tuần/server


def zone_species(zone: str, rarity: str | None = None) -> list[str]:
    return [k for k, sp in SPECIES.items()
            if sp["zone"] == zone
            and (rarity is None or sp["rarity"] == rarity)]


def expected_value(zone: str, rod_rare: float = 1.0,
                   bait_rare: float = 1.0) -> float:
    """EV $/lần câu (chưa trừ mồi, chưa shiny/pity/combo)."""
    weights = list(ZONES[zone]["weights"])
    import math
    boost = 1 + 0.35 * math.log2(max(1.0, rod_rare * bait_rare))
    # Cần/mồi xịn dồn trọng số từ Thường sang các bậc trên (log,
    # không nhân thẳng kẻo EV nổ).
    weights = [weights[0] / boost] + [w * boost for w in weights[1:]]
    total_w = sum(weights)
    ev = 0.0
    for i, (_key, _label, _xp, _m, _p) in enumerate(RARITIES):
        pool = zone_species(zone, _key)
        if not pool:
            continue
        avg = sum(SPECIES[k]["sell"] * SPECIES[k]["w"]
                  for k in pool) / sum(SPECIES[k]["w"] for k in pool)
        ev += weights[i] / total_w * avg
    return ev
