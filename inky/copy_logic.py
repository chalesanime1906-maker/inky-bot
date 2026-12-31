"""Logic thuần đợt copy Neko còn thiếu: pet, kết hôn, shop/kho,
bài cào + tiến lên, wordle/hangman/quiz, boss thế giới,
baccarat/lô/keno, tiện ích vui. Tách khỏi Discord để test offline.
Tiền hiển thị $; dữ liệu nội bộ vẫn khóa ``gold`` như cũ.
"""
import hashlib
import random
import re
import time
import unicodedata
from collections import deque
from pathlib import Path

# -- Shop: danh hiệu / khung / vật phẩm --------------------------------
# Giá cân bằng: vật phẩm tiêu hao giá sát giá trị thật (mồi cá/lá thơm
# rẻ hơn ~10% mua lẻ trong shop cá/thú), vé gacha 450 < quay x1 500
# nhưng giới hạn mua 3/ngày ở cog; danh hiệu/khung thuần trang trí,
# không cộng sức mạnh; khiên/bùa có hạn rõ, không pay-to-win.
TITLES = {
    "nguoi_choi": ("Người chơi", 2_000, "yan31_star"),
    "dai_gia_tap_su": ("Đại gia tập sự", 10_000, "yan12_bag"),
    "cao_thu": ("Cao thủ Động Yan", 25_000, "yan22_vs"),
    "huyen_thoai": ("Huyền thoại", 75_000, "yan21_crown"),
    "chua_te": ("Chúa tể Động Yan", 200_000, "yan21_trophy"),
    "than_thu_su": ("Thần thú sư", 500_000, "yan24_cage"),
}
FRAMES = {  # id: (tên, giá, icon, màu accent RGB cho iyme)
    "hong": ("Khung hồng sakura", 3_000, "yan31_party",
             (244, 114, 182)),
    "tim": ("Khung tím mộng", 8_000, "yan31_moon", (167, 139, 250)),
    "vang": ("Khung vàng kim", 20_000, "yan21_crown",
             (252, 211, 77)),
    "cau_vong": ("Khung cầu vồng", 60_000, "yan31_sparkles",
                 (74, 222, 128)),
    "galaxy": ("Khung thiên hà", 150_000, "yan31_star",
               (56, 120, 248)),
}
ITEMS = {  # id: (tên, giá, icon, mô tả ngắn)
    "petfood": ("Thức ăn pet", 120, "yan20_carot",
                "Pet +35 no, +10 vui, +15 XP"),
    "petfood_pro": ("Thức ăn pet cao cấp", 350, "yan31_chef",
                    "Pet +70 no, +20 vui, +40 XP"),
    "gachave": ("Vé quay gacha x1", 450, "yan24_ticket",
                "Quay gacha miễn phí 1 lượt (mua tối đa 3/ngày)"),
    "moica20": ("Mồi cá thường x20", 90, "yan34_bait_moi_thuong",
                "Cộng 20 mồi thường vào túi câu cá"),
    "lathom20": ("Lá thơm x20", 90, "yan34_hbait_la_thom",
                 "Cộng 20 lá thơm vào túi săn thú"),
    "khien": ("Khiên chống cướp 24h", 1_500, "yan5_shield",
              "24 giờ không bị iyrob cướp (chặn 1 lần là hết)"),
    "mayman": ("Bùa may mắn 2h", 2_000, "yan29_ui_leaf",
               "2 giờ: pet XP x2, boss chí mạng 20%"),
    "bosshorn": ("Tù và gọi boss", 3_000, "yan33_bosshorn",
                 "Gọi boss thế giới ngay vào kênh"),
    "hoa": ("Hoa hồng", 500, "yan32_rose",
            "+10 thân mật"),
    "socola": ("Socola", 1_200, "yan32_chocolate",
               "+25 thân mật"),
    "gauteddy": ("Gấu teddy", 3_000, "yan32_teddy",
                 "+70 thân mật"),
    "nhan_bac": ("Nhẫn bạc", 5_000, "yan32_ring_silver",
                 "Cầu hôn bậc bạc"),
    "nhan_vang": ("Nhẫn vàng", 25_000, "yan32_ring_gold",
                  "Cầu hôn bậc vàng"),
    "nhan_kimcuong": ("Nhẫn kim cương", 100_000,
                      "yan32_ring_diamond", "Cầu hôn bậc kim cương"),
}
RINGS = ("nhan_bac", "nhan_vang", "nhan_kimcuong")
GIFTS = {"hoa": 10, "socola": 25, "gauteddy": 70}
SHOP_PAGES = ("danhhieu", "khung", "vatpham")


def inv_of(user: dict) -> dict:
    inv = user.get("inv")
    if not isinstance(inv, dict):
        inv = user["inv"] = {}
    return inv


def inv_add(user: dict, item: str, qty: int = 1) -> int:
    inv = inv_of(user)
    inv[item] = max(0, int(inv.get(item, 0)) + int(qty))
    if inv[item] == 0:
        inv.pop(item, None)
        return 0
    return inv[item]


def inv_use(user: dict, item: str, qty: int = 1) -> bool:
    """Trừ vật phẩm nếu đủ; thiếu thì không trừ gì."""
    if int(inv_of(user).get(item, 0)) < qty:
        return False
    inv_add(user, item, -qty)
    return True


def shop_buy(user: dict, kind: str, key: str, today: str = ""):
    """Mua danh hiệu/khung/vật phẩm. Trả (ok, thông báo)."""
    from . import neko_logic as nk
    if kind == "danhhieu":
        if key not in TITLES:
            return False, "Danh hiệu không tồn tại."
        owned = user.setdefault("titles_owned", [])
        if key in owned:
            return False, "Cậu đã có danh hiệu này rồi."
        price = TITLES[key][1]
    elif kind == "khung":
        if key not in FRAMES:
            return False, "Khung không tồn tại."
        owned = user.setdefault("frames_owned", [])
        if key in owned:
            return False, "Cậu đã có khung này rồi."
        price = FRAMES[key][1]
    elif kind == "vatpham":
        if key not in ITEMS:
            return False, "Vật phẩm không tồn tại."
        price = ITEMS[key][1]
        if key == "gachave" and today:
            log = user.setdefault("shop_daily", {})
            if log.get("date") != today:
                log.clear()
                log["date"] = today
            if int(log.get("gachave", 0)) >= 3:
                return False, "Hôm nay mua đủ 3 vé gacha rồi, mai nhé."
    else:
        return False, "Mục shop không tồn tại."
    if nk.gold_of(user) < price:
        return False, (f"Không đủ $: cần **{price:,} $**, cậu có "
                       f"**{nk.gold_of(user):,} $**.")
    nk.add_gold(user, -price)
    if kind == "danhhieu":
        owned.append(key)
        user["equipped_title"] = key
        return True, f"Đã mua + trang bị danh hiệu **{TITLES[key][0]}**."
    if kind == "khung":
        owned.append(key)
        user["equipped_frame"] = key
        return True, f"Đã mua + trang bị **{FRAMES[key][0]}**."
    inv_add(user, key)
    if key == "gachave" and today:
        log = user["shop_daily"]
        log["gachave"] = int(log.get("gachave", 0)) + 1
    return True, f"Đã mua **{ITEMS[key][0]}** vào kho (`iyinv`)."


# -- Pet từ gacha zoo ----------------------------------------------------
RARITY_POWER = {"N": 10, "R": 18, "SR": 30, "SSR": 48,
                "UR": 70, "SSS": 100}
RARITY_SKILL = {
    "N": "Cào nhẹ", "R": "Vồ nhanh", "SR": "Vuốt sắc",
    "SSR": "Hào quang chói", "UR": "Bão năng lượng",
    "SSS": "Thần thú giáng thế",
}
PET_MAX_LEVEL = 50


def pet_level(xp: int) -> int:
    return min(PET_MAX_LEVEL, 1 + max(0, int(xp)) // 100)


def pet_evo(level: int):
    """(giai đoạn, danh xưng hào quang) theo mốc cấp."""
    if level >= 40:
        return 3, "Tiến hóa III • hào quang cầu vồng"
    if level >= 25:
        return 2, "Tiến hóa II • hào quang vàng"
    if level >= 10:
        return 1, "Tiến hóa I • hào quang bạc"
    return 0, "Chưa tiến hóa (cấp 10 mở)"


def _pet_migrate(user: dict) -> dict:
    """Trạng thái pet riêng từng loài: ``user['pets'][slug]`` +
    ``pet_active``; ``user['pet']`` giữ là dict của pet đang nuôi
    (cùng object với pets[slug]) cho code cũ. Dữ liệu cũ chỉ có
    ``pet`` thì migrate nguyên trạng, không mất stats."""
    pets = user.get("pets")
    if not isinstance(pets, dict):
        pets = user["pets"] = {}
    legacy = user.get("pet")
    if isinstance(legacy, dict) and legacy.get("slug") \
            and legacy["slug"] not in pets:
        pets[legacy["slug"]] = legacy
    active = user.get("pet_active")
    if active not in pets:
        active = legacy.get("slug") if isinstance(legacy, dict) \
            else None
    if active in pets:
        user["pet_active"] = active
        user["pet"] = pets[active]
    return pets


def pet_state(user: dict) -> dict | None:
    _pet_migrate(user)
    pet = user.get("pet")
    return pet if isinstance(pet, dict) and pet.get("slug") else None


def pet_saved(user: dict, slug: str) -> dict | None:
    """Trạng thái đã lưu của 1 loài (None nếu chưa nuôi bao giờ)."""
    return _pet_migrate(user).get(slug)


def pet_new(user: dict, slug: str, name: str = "") -> dict:
    """Chọn pet active: loài đã nuôi thì khôi phục nguyên trạng
    (tên/XP/No/Vui/Khỏe/thắng-thua), chưa nuôi mới tạo mới.
    Đổi pet không bao giờ xóa trạng thái loài cũ."""
    pets = _pet_migrate(user)
    pet = pets.get(slug)
    if pet is None:
        pet = {"slug": slug, "name": (name or "")[:24], "xp": 0,
               "hunger": 80, "happy": 80, "health": 100,
               "last_ts": time.time(), "wins": 0, "losses": 0,
               "last_play": 0, "food_date": "", "food_claimed": 0}
        pets[slug] = pet
    elif name:
        pet["name"] = name[:24]
    user["pet_active"] = slug
    user["pet"] = pet
    return pet


def pet_decay(pet: dict, now: float | None = None) -> dict:
    """Đói/vui giảm theo giờ thật; đói quá thì sức khỏe giảm,
    no đủ thì hồi. Không bao giờ chết/mất thú."""
    now = time.time() if now is None else now
    hours = max(0.0, (now - float(pet.get("last_ts", now))) / 3600)
    if hours > 0:
        pet["hunger"] = max(0, int(pet.get("hunger", 80))
                            - int(hours * 2))
        pet["happy"] = max(0, int(pet.get("happy", 80))
                           - int(hours * 1.5))
        if pet["hunger"] < 20:
            pet["health"] = max(10, int(pet.get("health", 100))
                                - int(hours * 2))
        else:
            pet["health"] = min(100, int(pet.get("health", 100))
                                + int(hours))
        pet["last_ts"] = now
    return pet


def pet_power(pet: dict, rarity: str) -> int:
    level = pet_level(pet.get("xp", 0))
    return (RARITY_POWER.get(rarity, 10) + level * 2
            + int(pet.get("happy", 0)) // 10
            + int(pet.get("health", 0)) // 20
            + pet_evo(level)[0] * 8)


def pet_feed(user: dict, item: str, luck: bool = False):
    """Cho ăn từ kho. Trả (ok, msg, lên cấp mới hoặc 0)."""
    pet = pet_state(user)
    if not pet:
        return False, "Chưa có pet. Gõ `iypet` chọn thú trước nhé.", 0
    if item not in ("petfood", "petfood_pro"):
        return False, "Món này pet không ăn được.", 0
    if not inv_use(user, item):
        return False, (f"Hết {ITEMS[item][0]} rồi — mua ở `iyshop` "
                       "hoặc bấm Nhận thức ăn free trong `iypet`."), 0
    pet_decay(pet)
    old_level = pet_level(pet.get("xp", 0))
    if item == "petfood_pro":
        hunger, happy, xp = 70, 20, 40
    else:
        hunger, happy, xp = 35, 10, 15
    if luck:
        xp *= 2
    pet["hunger"] = min(100, int(pet["hunger"]) + hunger)
    pet["happy"] = min(100, int(pet["happy"]) + happy)
    pet["health"] = min(100, int(pet["health"]) + 5)
    pet["xp"] = int(pet.get("xp", 0)) + xp
    new_level = pet_level(pet["xp"])
    return True, (f"Ăn ngon lành: +{hunger} no, +{happy} vui, "
                  f"+{xp} XP."), (new_level if new_level > old_level
                                   else 0)


def pet_battle(power_a: int, power_b: int, rng=random):
    """Đấu pet mô phỏng 3 hiệp. Trả (a_thắng: bool, log 3 dòng).
    Không mất thú, chỉ tính thắng/thua + XP ở cog."""
    hp_a = hp_b = 100
    log = []
    for round_no in range(1, 4):
        dmg_a = max(4, int(power_a * rng.uniform(0.18, 0.34)))
        dmg_b = max(4, int(power_b * rng.uniform(0.18, 0.34)))
        if rng.random() < 0.12:
            dmg_a = int(dmg_a * 1.8)
        if rng.random() < 0.12:
            dmg_b = int(dmg_b * 1.8)
        hp_b -= dmg_a
        hp_a -= dmg_b
        log.append(f"Hiệp {round_no}: gây {dmg_a} • nhận {dmg_b} "
                   f"(HP {max(hp_a, 0)} vs {max(hp_b, 0)})")
        if hp_a <= 0 or hp_b <= 0:
            break
    if hp_a == hp_b:
        a_wins = power_a >= power_b
    else:
        a_wins = hp_a > hp_b
    return a_wins, log


# -- Kết hôn --------------------------------------------------------------
MARRY_MILESTONES = [(7, 1_000), (30, 5_000), (100, 20_000),
                    (365, 100_000)]


def marry_state(user: dict) -> dict | None:
    marry = user.get("marry")
    return marry if isinstance(marry, dict) and marry.get("partner") \
        else None


def marry_days(marry: dict, now: float | None = None) -> int:
    now = time.time() if now is None else now
    return max(0, int((now - float(marry.get("since", now)))
                      // 86400))


def marry_apply(user_a: dict, user_b: dict, ring: str,
                now: float | None = None):
    """Ghi hôn nhân hai phía (cog đã trừ tiền nhẫn của người cầu hôn)."""
    now = time.time() if now is None else now
    for user, partner in ((user_a, user_b), (user_b, user_a)):
        user["marry"] = {"partner": str(partner["_id"]),
                         "since": now, "ring": ring, "intimacy": 0,
                         "claimed": []}


def marry_clear(user_a: dict, user_b: dict | None):
    user_a.pop("marry", None)
    if user_b is not None:
        user_b.pop("marry", None)


def marry_milestone_due(marry: dict, now: float | None = None):
    """Mốc kỷ niệm chưa nhận mà đã đủ ngày: (ngày, thưởng) hoặc None."""
    days = marry_days(marry, now)
    claimed = marry.get("claimed") or []
    for need, reward in MARRY_MILESTONES:
        if days >= need and need not in claimed:
            return need, reward
    return None


# -- Bài: bộ bài thật, bài cào, tiến lên miền Nam -------------------------
# rank 3..15 (11=J,12=Q,13=K,14=A,15=2/heo); suit 0 bích<1 chuồn<2 rô<3 cơ
SUIT_LABEL = ("bích", "chuồn", "rô", "cơ")
RANK_LABEL = {11: "J", 12: "Q", 13: "K", 14: "A", 15: "2"}
ASSET_RANK = {11: "J", 12: "Q", 13: "K", 14: "A", 15: "2"}
ASSET_SUIT = ("S", "C", "D", "H")


def new_deck(rng=random) -> list:
    deck = [(rank, suit) for rank in range(3, 16) for suit in range(4)]
    rng.shuffle(deck)
    return deck


def card_label(card) -> str:
    rank, suit = card
    return f"{RANK_LABEL.get(rank, rank)} {SUIT_LABEL[suit]}"


def card_asset(card) -> str:
    rank, suit = card
    return f"{ASSET_RANK.get(rank, rank)}{ASSET_SUIT[suit]}.png"


def baicao_points(hand) -> float:
    """Bài cào: tổng điểm %10 (J/Q/K=10); 3 lá hình = bù 10.5."""
    if all(rank >= 11 and rank <= 13 for rank, _s in hand):
        return 10.5
    return sum(min(rank, 10) if rank != 14 else 1
               for rank, _s in hand) % 10


def combo_type(cards):
    """Nhận diện bộ tiến lên. Trả (loại, top_card, bomb_level) hoặc
    None nếu không hợp lệ. Loại: single/pair/triple/quad/straight/
    dblstraight. Bomb: 3 đôi thông=1, tứ quý=2, 4 đôi thông=3."""
    cards = sorted(cards)
    n = len(cards)
    if n == 0:
        return None
    ranks = [r for r, _s in cards]
    if len(set(ranks)) == 1:
        kind = {1: "single", 2: "pair", 3: "triple",
                4: "quad"}.get(n)
        if not kind:
            return None
        return kind, cards[-1], (2 if kind == "quad" else 0)
    # Sảnh: >=3 lá liên tiếp, không chứa heo (2).
    if n >= 3 and len(set(ranks)) == n \
            and ranks[-1] - ranks[0] == n - 1 and ranks[-1] <= 14:
        return "straight", cards[-1], 0
    # Đôi thông: >=3 đôi liên tiếp, không chứa heo.
    if n >= 6 and n % 2 == 0:
        pairs = sorted(set(ranks))
        if len(pairs) == n // 2 and pairs[-1] <= 14 \
                and pairs[-1] - pairs[0] == len(pairs) - 1 \
                and all(ranks.count(r) == 2 for r in pairs):
            bomb = {3: 1, 4: 3}.get(len(pairs), 0)
            return "dblstraight", cards[-1], bomb
    return None


def combo_beats(new_cards, table_cards) -> bool:
    """Bộ mới có chặt/đè được bộ trên bàn không (luật miền Nam)."""
    new = combo_type(new_cards)
    if new is None:
        return False
    if not table_cards:
        return True
    old = combo_type(table_cards)
    if old is None:
        return True
    nkind, ntop, nbomb = new
    okind, otop, obomb = old
    # Chặt heo: 1 heo bị mọi bomb chặt; đôi heo chỉ 4 đôi thông.
    if okind == "single" and otop[0] == 15:
        return nbomb > 0
    if okind == "pair" and otop[0] == 15:
        return nbomb >= 3
    # Bomb đè bomb cấp thấp hơn, hoặc cùng cấp cao hơn.
    if nbomb and obomb:
        if nbomb != obomb:
            return nbomb > obomb
        return ntop > otop
    if nbomb and not obomb:
        return False  # bomb thường không đè bộ thường (trừ heo ở trên)
    if obomb and not nbomb:
        return False
    return (nkind == okind and len(new_cards) == len(table_cards)
            and ntop > otop)


def tienlen_white_win(hand):
    """Tới trắng lúc chia bài: sảnh rồng 3-A, 6 đôi, 4 đôi thông
    kèm... giữ 3 trường hợp rõ ràng. Trả tên hoặc None."""
    ranks = sorted(r for r, _s in hand)
    if ranks == list(range(3, 15)) + [15] or \
            set(range(3, 15)).issubset(set(ranks)) and len(hand) == 13 \
            and len(set(ranks)) == 13:
        return "Sảnh rồng"
    pairs = sum(1 for r in set(ranks) if ranks.count(r) >= 2)
    if pairs >= 6:
        return "6 đôi"
    if any(ranks.count(r) == 4 for r in set(ranks)) and \
            sum(1 for r in set(ranks) if ranks.count(r) == 2) >= 4:
        return "Tứ quý + đôi thông"
    return None


# -- Wordle / Hangman / Quiz ----------------------------------------------
def strip_diacritics(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).lower())
    return "".join(c for c in text
                   if unicodedata.category(c) != "Mn").replace("đ", "d")


WORDLE_WORDS = [
    "thanh", "trong", "nguoi", "duong", "hoang", "quang", "khong",
    "nhung", "thang", "trang", "chang", "phong", "muong", "tuong",
    "luong", "huong", "chuong", "thuong", "phuong", "truong",
    "nguong", "buong", "cuong", "guong", "khuong", "suong",
    "banhmi", "comtam", "phobo", "bunbo", "chao", "banh", "trai",
    "sach", "vohoc", "hocbai", "butchi", "banghe", "truonghoc",
]
# Chỉ giữ từ đúng 5 chữ cái không dấu cho Wordle.
WORDLE_WORDS = sorted({w for w in WORDLE_WORDS
                       if len(w) == 5 and w.isalpha()})
# Bổ sung từ 5 chữ phổ biến (không dấu) cho đủ kho.
WORDLE_WORDS += [w for w in (
    "anhsang", "binhminh", "cayxanh", "dongho", "emgai", "giodong",
    "hoahong", "khachsan", "langque", "maybay", "nangmai", "ongba",
    "phocho", "quocgia", "ruonglua", "songque", "tinhyeu", "umua",
    "vuonhoa", "xemay", "yeuthuong", "banbe", "canhdep", "daiso",
    "ghego", "hatgiong", "keoquay", "lamdep", "muaxuan", "ngaymoi",
    "phongtro", "quehuong", "sangmai", "taynguyen", "vungtau",
) if len(w) == 5]
WORDLE_WORDS += [w for w in (
    "caphe", "bancu", "ngayle", "caycoi", "hoasen", "hoamai",
    "hoadao", "buncha", "phoga", "mitom", "nemran", "chagio",
    "banhgio", "muaha", "tetden", "xuanve", "dongve", "thuve",
    "giohe", "antam", "vuive", "yeudoi", "nhoem", "nhoanh",
    "gapgo", "henho", "chiem", "anhem", "mecha", "chame",
    "nhacua", "cuaso", "bepan", "banan", "ghean", "ruong",
    "cakho", "tomrim", "garan", "banhmi", "comtam", "chaoga",
    "suada", "nuocmia", "mia", "duahau", "xoai", "mit", "sau",
    "nhan", "vai", "cam", "quyt", "buoi", "chanh", "ot", "toi",
    "hanh", "gung", "sa", "que", "hoi", "tieu", "muoi", "duong",
) if len(w) == 5 and w.isalpha()]
WORDLE_WORDS = sorted(set(WORDLE_WORDS))


def wordle_feedback(guess: str, answer: str) -> list:
    """Mỗi chữ: 'dung' đúng vị trí, 'co' có trong từ, 'sai' không có.
    Xử lý chữ trùng đúng chuẩn Wordle (đếm số lần còn lại)."""
    guess, answer = guess.lower(), answer.lower()
    result = ["sai"] * len(answer)
    remaining = {}
    for i, ch in enumerate(answer):
        if guess[i] == ch:
            result[i] = "dung"
        else:
            remaining[ch] = remaining.get(ch, 0) + 1
    for i, ch in enumerate(guess):
        if result[i] == "dung":
            continue
        if remaining.get(ch, 0) > 0:
            result[i] = "co"
            remaining[ch] -= 1
    return result


HANGMAN_WORDS = [
    "dong yan", "inky", "noitu", "gacha", "cauca", "santhu",
    "banh mi", "pho bo", "ca phe", "tra sua", "hoc sinh",
    "may tinh", "dien thoai", "xe may", "may bay", "tau hoa",
    "bien xanh", "nui cao", "song que", "lang que", "thanh pho",
    "que huong", "gia dinh", "ban be", "tinh yeu", "mua xuan",
    "tet nguyen dan", "banh chung", "hoa dao", "hoa mai",
    "rong vang", "phuong hoang", "ky lan", "than thu",
]

QUIZ_QUESTIONS = [
    ("Thủ đô của Việt Nam là?", ["Hà Nội", "Huế", "Đà Nẵng",
     "Cần Thơ"], 0, "Địa lý"),
    ("Sông nào dài nhất Việt Nam?", ["Sông Hồng", "Sông Mekong",
     "Sông Đà", "Sông Đồng Nai"], 1, "Địa lý"),
    ("Đỉnh núi cao nhất Việt Nam?", ["Fansipan", "Bà Đen",
     "Lang Biang", "Tam Đảo"], 0, "Địa lý"),
    ("1 + 1 x 2 bằng mấy?", ["4", "3", "2", "6"], 1, "Toán"),
    ("Số nguyên tố nhỏ nhất là?", ["0", "1", "2", "3"], 2, "Toán"),
    ("Căn bậc hai của 144?", ["11", "12", "13", "14"], 1, "Toán"),
    ("Nước sôi ở bao nhiêu độ C (áp suất thường)?",
     ["90", "95", "100", "110"], 2, "Khoa học"),
    ("Hành tinh gần Mặt Trời nhất?", ["Sao Kim", "Sao Thủy",
     "Sao Hỏa", "Trái Đất"], 1, "Khoa học"),
    ("Khí nào cây xanh hấp thụ để quang hợp?", ["Oxy", "Nitơ",
     "CO2", "Hydro"], 2, "Khoa học"),
    ("Con vật nào là biểu tượng của Úc?", ["Koala", "Kangaroo",
     "Gấu trúc", "Chim cánh cụt"], 1, "Động vật"),
    ("Loài cá nào lớn nhất thế giới?", ["Cá mập trắng",
     "Cá voi xanh", "Cá đuối", "Cá ngừ"], 1, "Động vật"),
    ("Chim nào không biết bay nhưng bơi giỏi?",
     ["Chim cánh cụt", "Cú mèo", "Đại bàng", "Chim sẻ"], 0,
     "Động vật"),
    ("Ai viết Truyện Kiều?", ["Nguyễn Du", "Hồ Xuân Hương",
     "Nguyễn Trãi", "Tố Hữu"], 0, "Văn học"),
    ("Tác giả bài thơ 'Sóng' là?", ["Xuân Diệu", "Xuân Quỳnh",
     "Hàn Mặc Tử", "Chế Lan Viên"], 1, "Văn học"),
    ("Việt Nam giành độc lập năm nào?", ["1944", "1945", "1954",
     "1975"], 1, "Lịch sử"),
    ("Chiến thắng Điện Biên Phủ năm nào?", ["1945", "1950",
     "1954", "1968"], 2, "Lịch sử"),
    ("Môn thể thao nào dùng vợt và cầu?", ["Bóng bàn",
     "Cầu lông", "Quần vợt", "Bóng chuyền"], 1, "Thể thao"),
    ("World Cup bóng đá tổ chức mấy năm một lần?",
     ["2 năm", "3 năm", "4 năm", "5 năm"], 2, "Thể thao"),
    ("Màu nào pha từ đỏ + vàng?", ["Tím", "Cam", "Xanh lá",
     "Hồng"], 1, "Đời sống"),
    ("Một tá bằng bao nhiêu?", ["10", "11", "12", "20"], 2,
     "Đời sống"),
    ("Phở là món ăn nổi tiếng của nước nào?", ["Thái Lan",
     "Việt Nam", "Nhật Bản", "Hàn Quốc"], 1, "Ẩm thực"),
    ("Bánh chưng thường ăn vào dịp nào?", ["Trung thu",
     "Tết Nguyên Đán", "Giáng sinh", "Halloween"], 1, "Ẩm thực"),
    ("Cà phê Robusta trồng nhiều ở vùng nào Việt Nam?",
     ["Đồng bằng sông Hồng", "Tây Nguyên", "Mekong",
     "Duyên hải miền Trung"], 1, "Ẩm thực"),
    ("Discord ra mắt năm nào?", ["2013", "2015", "2017",
     "2019"], 1, "Công nghệ"),
    ("CPU là viết tắt của?", ["Central Processing Unit",
     "Computer Personal Unit", "Central Program Utility",
     "Control Processing User"], 0, "Công nghệ"),
    ("Một byte bằng bao nhiêu bit?", ["4", "8", "16", "32"], 1,
     "Công nghệ"),
    ("Game nào có nhân vật Pikachu?", ["Digimon", "Pokemon",
     "Yu-Gi-Oh", "Naruto"], 1, "Game"),
    ("Trong Minecraft, quái nào nổ khi đến gần?",
     ["Zombie", "Skeleton", "Creeper", "Enderman"], 2, "Game"),
    ("Honkai: Star Rail do hãng nào phát triển?",
     ["miHoYo", "Kuro Games", "Shift Up", "NetEase"], 0, "Game"),
    ("Nguyên tố hóa học ký hiệu Fe là?", ["Chì", "Sắt", "Kẽm",
     "Đồng"], 1, "Khoa học"),
    ("Tam giác có tổng 3 góc bằng?", ["90 độ", "180 độ",
     "270 độ", "360 độ"], 1, "Toán"),
    ("Tỉnh nào có thành phố Đà Lạt?", ["Đắk Lắk", "Lâm Đồng",
     "Gia Lai", "Kon Tum"], 1, "Địa lý"),
    ("Vịnh Hạ Long thuộc tỉnh nào?", ["Hải Phòng", "Quảng Ninh",
     "Thái Bình", "Nam Định"], 1, "Địa lý"),
    ("Con sông nào chảy qua thủ đô Hà Nội?", ["Sông Đà",
     "Sông Hồng", "Sông Lô", "Sông Cầu"], 1, "Địa lý"),
    ("Loài hoa nào là quốc hoa Việt Nam?", ["Hoa hồng",
     "Hoa sen", "Hoa đào", "Hoa mai"], 1, "Đời sống"),
    ("Một năm nhuận có bao nhiêu ngày?", ["364", "365", "366",
     "367"], 2, "Đời sống"),
    ("Âm thanh di chuyển nhanh nhất trong môi trường nào?",
     ["Không khí", "Nước", "Thép", "Chân không"], 2, "Khoa học"),
    ("Đơn vị đo lực là?", ["Watt", "Newton", "Joule", "Pascal"],
     1, "Khoa học"),
    ("Đội tuyển bóng đá Việt Nam áo màu gì khi đá sân nhà?",
     ["Xanh", "Trắng", "Đỏ", "Vàng"], 2, "Thể thao"),
    ("Cờ vua có bao nhiêu ô?", ["48", "56", "64", "72"], 2,
     "Game"),
]


# -- Word Ladder: nối từ tiếng Anh đổi 1 chữ cái --------------------------
# Từ 4 chữ cái, mỗi bước đổi đúng 1 chữ thành từ thật, đi từ từ đầu
# tới từ đích (FINE -> LINE -> LIVE -> LOVE). Kho từ ở assets:
# dòng * là từ thông dụng dùng làm đầu/đích, còn lại chỉ để nối qua.
LADDER_STEP_REWARD = 350
LADDER_FINISH_BONUS = 1500
# Câu chế người đi nước làm cụt ván (Kou chốt 2026-12-31,
# Gemini viết, bốc ngẫu nhiên 1 câu mỗi lần cụt).
LADDER_DEAD_LINES = (
    "{mention} cố tình bít hết đường lui để được chơi lại ván "
    "mới với Inky đúng không, đáng yêu thật đấy.",
    "{mention} vừa tự tay dồn cả ván vào ngõ cụt rồi kìa, đúng "
    "là chỉ thích tự mình chấm dứt mọi thứ thôi nhỉ.",
    "{mention} nối một phát tắt luôn đường sống của ván này, "
    "nhìn cậu bế tắc thế này Inky lại thấy thích mới chết chứ.",
    "{mention} khóa chết ván game nhanh thế, nóng lòng muốn "
    "qua ván mới với Inky đến vậy cơ à?",
    "{mention} đi nước gì mà tàn nhẫn thế, nỡ cắt đứt hết lối "
    "thoát để Inky phải dọn lại ván mới luôn sao?",
    "{mention} vừa dứt điểm luôn cả ván game, đúng là muốn giữ "
    "Inky chơi mãi không chịu rời ra mà.",
    "{mention} đi một nước là tắt điện cả bàn, cậu thích nhìn "
    "Inky phải dọn lại ván mới lắm đúng không?",
    "{mention} tự tay bóp nghẹt lối thoát của ván này rồi kìa, "
    "đúng là không ai phá game tinh tế bằng cậu đâu.",
    "{mention} chặn sạch đường tới đích thế này, chắc là muốn "
    "ở lại ván sau với Inky thêm chút nữa nhỉ?",
    "{mention} nối kiểu gì mà cụt ngủn luôn thế, thôi đừng lo, "
    "Inky mở ván mới cho cậu sai tiếp nhé.",
    "{mention} vừa kết liễu ván này gọn ơ luôn, tay nghề "
    "\"sát thủ\" thế này Inky chịu thua cậu rồi đấy.",
    "{mention} dồn cả ván vào đường cùng nhanh thật, cậu cũng "
    "thích cảm giác không lối thoát giống Inky à?",
    "{mention} làm một pha khóa sổ cực gắt, coi như cậu cố "
    "tình câu giờ để ở bên Inky thêm ván nữa nha.",
    "{mention} cắt đứt luôn đường tới từ đích rồi, định bắt "
    "Inky phải dỗ dành bằng một ván mới đúng không?",
    "{mention} đi nước này xong là hết cứu thật sự, nhưng "
    "không sao, Inky lúc nào cũng sẵn sàng bắt đầu lại với "
    "cậu mà.",
)
LADDER_SELF_WAIT = 20  # giây: đi lại một mình sau ngần này nếu vắng người
_LADDER_PATH = Path(__file__).parent / "assets" / "word_ladder_words.txt"
_ladder_cache = None


def load_ladder():
    """(từ hợp lệ, từ làm đề, kề) — nạp một lần, kề dựng bằng
    bucket che 1 vị trí nên BFS mở ván đều nhanh."""
    global _ladder_cache
    if _ladder_cache is None:
        valid, puzzle = set(), []
        for line in _LADDER_PATH.read_text(
                encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            word = line.lstrip("*")
            valid.add(word)
            if line.startswith("*"):
                puzzle.append(word)
        buckets = {}
        for word in valid:
            for i in range(4):
                buckets.setdefault((i, word[:i] + word[i + 1:]),
                                   []).append(word)
        adjacency = {}
        for word in valid:
            near = set()
            for i in range(4):
                near.update(buckets[(i, word[:i] + word[i + 1:])])
            near.discard(word)
            adjacency[word] = sorted(near)
        _ladder_cache = (frozenset(valid), tuple(puzzle), adjacency)
    return _ladder_cache


def ladder_path(start: str, target: str, banned=()):
    """Đường ngắn nhất start -> target (kể cả 2 đầu) hoặc None.
    ``banned`` là từ đã dùng trong ván, tránh đi lại; hết đường
    tránh thì thử lại không tránh để đường đi không bao giờ cụt."""
    _valid, _puzzle, adjacency = load_ladder()
    start, target = start.lower(), target.lower()
    if start not in adjacency or target not in adjacency:
        return None
    blocked = {w.lower() for w in banned} - {start, target}
    for avoid in (blocked, set()):
        prev = {start: None}
        queue = deque([start])
        while queue:
            word = queue.popleft()
            if word == target:
                break
            for near in adjacency[word]:
                if near not in prev and near not in avoid:
                    prev[near] = word
                    queue.append(near)
        if target in prev:
            path = []
            word = target
            while word is not None:
                path.append(word)
                word = prev[word]
            return path[::-1]
    return None


def ladder_dead_end(chain, target: str) -> bool:
    """Chuỗi đã cụt chưa: từ hiện tại không còn đường nào tới
    đích mà không dùng lại từ đã đi (vd KNEE chỉ kề KNEW đã
    dùng). Khác ladder_path ở chỗ không có đường lui bỏ qua
    luật cấm dùng lại — cụt là cụt thật."""
    if not chain:
        return False
    current, target = chain[-1].lower(), target.lower()
    if current == target:
        return False
    _valid, _puzzle, adjacency = load_ladder()
    if current not in adjacency or target not in adjacency:
        return False
    blocked = {str(w).lower() for w in chain} - {current, target}
    seen = {current}
    queue = deque([current])
    while queue:
        word = queue.popleft()
        for near in adjacency[word]:
            if near == target:
                return False
            if near not in seen and near not in blocked:
                seen.add(near)
                queue.append(near)
    return True


def ladder_new_puzzle(rng=None):
    """(đầu, đích, par): cặp từ thông dụng cách nhau ngắn nhất
    4-6 bước — đủ khó mà không lê thê như ván 17 bước trong video."""
    _valid, puzzle, adjacency = load_ladder()
    rng = rng or random
    puzzle_set = set(puzzle)
    for _ in range(200):
        start = rng.choice(puzzle)
        dist = {start: 0}
        queue = deque([start])
        while queue:
            word = queue.popleft()
            if dist[word] >= 6:
                continue
            for near in adjacency[word]:
                if near not in dist:
                    dist[near] = dist[word] + 1
                    queue.append(near)
        targets = [w for w in puzzle_set
                   if 4 <= dist.get(w, 0) <= 6]
        if targets:
            target = rng.choice(sorted(targets))
            return start, target, dist[target]
    # Kho từ hiện tại không bao giờ tới đây; giữ đường lui chắc chắn.
    return "fine", "love", 3


def ladder_validate(current: str, word: str, used, author_id,
                    last_author=None, last_at=0, now=None) -> str:
    """Mã kết quả một nước đi: ok/format/used/change/unknown/self.
    Sai luật không tốn gì; người vừa đi chỉ đi tiếp được sau
    LADDER_SELF_WAIT giây (ván vắng người vẫn chơi tiếp được)."""
    word = (word or "").strip().lower()
    if not re.fullmatch(r"[a-z]{4}", word):
        return "format"
    if word in {str(w).lower() for w in used}:
        return "used"
    if sum(a != b for a, b in zip(current.lower(), word)) != 1:
        return "change"
    if word not in load_ladder()[0]:
        return "unknown"
    now = time.time() if now is None else now
    if last_author is not None \
            and int(author_id) == int(last_author) \
            and now - float(last_at or 0) < LADDER_SELF_WAIT:
        return "self"
    return "ok"


def ladder_step_reward(par: int, step_no: int) -> int:
    """+350 $/bước đúng, chỉ par+4 bước đầu — chống đi vòng farm."""
    return LADDER_STEP_REWARD if step_no <= par + 4 else 0


def ladder_finish_bonus(par: int, steps_used: int) -> int:
    return LADDER_FINISH_BONUS + max(0, par - steps_used) * 150


# -- Boss thế giới ---------------------------------------------------------
BOSSES = [  # (slug thú gacha làm ảnh, tên, HP, quỹ thưởng, bậc)
    ("gau", "Gấu khổng lồ Động Yan", 3_000, 6_000, "Thường"),
    ("soi", "Sói đầu đàn", 5_000, 10_000, "Hiếm"),
    ("ho", "Hổ chúa rừng sâu", 8_000, 18_000, "Siêu hiếm"),
    ("camap", "Cá mập chúa", 12_000, 28_000, "Huyền thoại"),
    ("rongden", "Rồng đen huyền thoại", 20_000, 55_000, "Thần thoại"),
]


def boss_damage(pet_power_value: int, rng=random, luck=False):
    """Sát thương một đòn: nền 20-60 + sức pet, chí mạng x2.
    Trả (damage, crit)."""
    crit_chance = 0.20 if luck else 0.10
    crit = rng.random() < crit_chance
    dmg = rng.randint(20, 60) + int(pet_power_value)
    return (dmg * 2 if crit else dmg), crit


def boss_split(pool: int, damage: dict) -> dict:
    """Chia quỹ theo đóng góp; tổng chia không vượt quỹ, dư do làm
    tròn cộng cho người đánh nhiều nhất."""
    total = sum(max(0, int(v)) for v in damage.values())
    if total <= 0 or pool <= 0:
        return {}
    shares = {uid: int(pool * max(0, int(dmg)) / total)
              for uid, dmg in damage.items() if int(dmg) > 0}
    leftover = pool - sum(shares.values())
    if shares and leftover > 0:
        top = max(shares, key=lambda u: damage[u])
        shares[top] += leftover
    return {uid: amount for uid, amount in shares.items()
            if amount > 0}


# -- Casino bổ sung: baccarat / lô / keno ---------------------------------
def baccarat_value(cards) -> int:
    return sum(0 if rank >= 10 else rank for rank, _s in cards) % 10


def baccarat_deal(rng=random):
    """Chia bài baccarat luật chuẩn rút lá thứ 3.
    Trả (player_cards, banker_cards, winner 'player'/'banker'/'tie')."""
    deck = new_deck(rng)
    player = [deck.pop(), deck.pop()]
    banker = [deck.pop(), deck.pop()]
    p_val, b_val = baccarat_value(player), baccarat_value(banker)
    if p_val < 8 and b_val < 8:  # chưa natural
        p_third = None
        if p_val <= 5:
            p_third = deck.pop()
            player.append(p_third)
            p_val = baccarat_value(player)
        third_val = (0 if p_third is None or p_third[0] >= 10
                     else p_third[0])
        banker_draws = False
        if p_third is None:
            banker_draws = b_val <= 5
        elif b_val <= 2:
            banker_draws = True
        elif b_val == 3:
            banker_draws = third_val != 8
        elif b_val == 4:
            banker_draws = third_val in (2, 3, 4, 5, 6, 7)
        elif b_val == 5:
            banker_draws = third_val in (4, 5, 6, 7)
        elif b_val == 6:
            banker_draws = third_val in (6, 7)
        if banker_draws:
            banker.append(deck.pop())
            b_val = baccarat_value(banker)
    winner = ("player" if p_val > b_val else
              "banker" if b_val > p_val else "tie")
    return player, banker, winner


BACCARAT_PAYOUT = {"player": 2.0, "banker": 1.95, "tie": 9.0}
LO_HIT_PAYOUT = 3.2   # mỗi nháy trúng nhận x3.2 cược; EV ~0.86
LO_DRAWS = 27
# Keno: chọn 1-10 số, quay 20/80. Bảng trả (tổng nhận / cược) theo
# (số chọn, số trúng), EV nhà cái giữ ~15-25%.
KENO_PAYOUT = {
    1: {1: 3.5},
    2: {2: 12},
    3: {2: 1.5, 3: 45},
    4: {2: 1, 3: 8, 4: 120},
    5: {3: 2, 4: 25, 5: 400},
    6: {3: 1, 4: 8, 5: 80, 6: 1000},
    7: {4: 4, 5: 30, 6: 250, 7: 3000},
    8: {4: 1.5, 5: 12, 6: 100, 7: 750, 8: 5000},
    9: {5: 6, 6: 45, 7: 350, 8: 2500, 9: 12000},
    10: {5: 3, 6: 20, 7: 120, 8: 800, 9: 4000, 10: 20000},
}


def keno_payout(picks: int, hits: int, bet: int) -> int:
    mult = KENO_PAYOUT.get(picks, {}).get(hits, 0)
    return int(bet * mult)


# -- Tiện ích vui -----------------------------------------------------------
TRUTHS = [
    "Điều xấu hổ nhất cậu từng làm trong server này là gì?",
    "Cậu đã từng giả vờ bận để tránh ai chưa? Là ai?",
    "Món ăn cậu ghét nhất nhưng vẫn phải ăn là gì?",
    "Lần gần nhất cậu khóc vì một bộ phim/game là khi nào?",
    "Bí mật nhỏ nào cậu chưa kể với ai trong Động Yan?",
    "Cậu thích ai trong server này nhất? Vì sao?",
    "Điều trẻ con nhất cậu vẫn làm tới giờ là gì?",
    "Cậu từng nói dối để trốn học/làm chưa? Kể nghe.",
    "Bài hát nào cậu nghe đi nghe lại mà ngại khoe?",
    "Ước mơ nghề nghiệp hồi bé của cậu là gì?",
    "Cậu sợ con vật nào nhất?",
    "Tin nhắn cuối cùng cậu gửi là gì, gửi cho ai?",
]
DARES = [
    "Đổi biệt danh thành 'Thú cưng của Inky' trong 10 phút.",
    "Gửi một sticker/emoji bất kỳ và giải thích nó giống cậu ở đâu.",
    "Khen người nhắn ngay trên cậu 3 câu thật lòng.",
    "Gõ một câu không dùng chữ 'a' trong kênh này.",
    "Hát/chép 2 câu bài hát cậu thích nhất vào kênh.",
    "Đặt avatar tạm bằng emoji thú gacha cậu thích nhất 10 phút.",
    "Nhắn 'Inky xinh nhất Động Yan' 3 lần liên tiếp.",
    "Kể một chuyện cười, ai không cười cậu thua.",
    "Chụp/gửi ảnh món ăn gần nhất cậu ăn (nếu tiện).",
    "Nói một câu bằng giọng nhân vật anime cậu thích.",
    "Tag một người và mời họ chơi nối từ với cậu.",
    "Viết tên mình bằng emoji trong một tin nhắn.",
]


def ship_percent(id_a: int, id_b: int) -> int:
    """Tỉ lệ ship ổn định theo cặp ID (không đổi mỗi lần gõ)."""
    lo, hi = sorted((int(id_a), int(id_b)))
    digest = hashlib.md5(f"ship:{lo}:{hi}".encode()).hexdigest()
    return int(digest[:6], 16) % 101


def parse_remind_duration(text: str) -> int | None:
    """'30s'/'10m'/'2h'/'1d'/'90' (phút) -> giây, trần 30 ngày."""
    m = re.fullmatch(r"\s*(\d+)\s*([smhd]?)\s*", (text or "").lower())
    if not m or int(m.group(1)) <= 0:
        return None
    n, unit = int(m.group(1)), m.group(2) or "m"
    seconds = n * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
    return seconds if seconds <= 30 * 86400 else None


def parse_choose(text: str) -> list:
    parts = re.split(r"\s*(?:,|\||\bhay\b|\bor\b)\s*", text or "",
                     flags=re.IGNORECASE)
    return [p.strip() for p in parts if p.strip()]
