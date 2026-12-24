"""Logic thuần game kiểu Neko: bầu cua, slot, cf, txx, farm, fish/army,
boss tuần, pvp elo, ma sói, spyfall, mine. Tách Discord để test offline.
Dữ liệu người chơi nằm trong store ``users`` (bền trên Pika)."""
import random
import time
from datetime import datetime, timedelta, timezone

from .neko_logic import add_gold, gold_of

# -- Bầu cua ----------------------------------------------------------------
BAUCUA = ("nai", "bau", "ga", "ca", "cua", "tom")
BAUCUA_LABELS = {"nai": "Nai", "bau": "Bầu", "ga": "Gà",
                 "ca": "Cá", "cua": "Cua", "tom": "Tôm"}
BAUCUA_SECONDS = 30
BAUCUA_MAX_BET = 250_000


def baucua_payout(choice: str, amount: int, dice: list[str]) -> int:
    """Nhận về gồm vốn: trúng k con -> vốn + k*lần cược."""
    hits = dice.count(choice)
    return amount * (1 + hits) if hits else 0


# -- Slot / coinflip / txx ---------------------------------------------------
SLOT_SYMBOLS = ("cherry", "lemon", "bell", "star", "gem", "seven")
SLOT_WEIGHTS = (30, 26, 20, 13, 8, 3)
SLOT_TRIPLE = {"cherry": 8, "lemon": 12, "bell": 20, "star": 40,
               "gem": 100, "seven": 250}


def slot_spin(rng=None) -> tuple[list[str], int]:
    """(3 biểu tượng, hệ số nhận về gồm vốn; 0 = thua)."""
    rng = rng or random
    reels = [rng.choices(SLOT_SYMBOLS, weights=SLOT_WEIGHTS)[0]
             for _ in range(3)]
    if reels[0] == reels[1] == reels[2]:
        return reels, SLOT_TRIPLE[reels[0]]
    if reels.count("cherry") == 2:
        return reels, 3
    if len(set(reels)) == 2:
        return reels, 2
    return reels, 0


def coinflip(choice: str, rng=None) -> tuple[str, bool]:
    """choice 'up' (úp/sấp) / 'ngua' (ngửa)."""
    rng = rng or random
    result = rng.choice(("up", "ngua"))
    return result, result == choice


CF_CHOICES = {
    "ngua": "ngua", "ngửa": "ngua", "heads": "ngua", "head": "ngua",
    "h": "ngua", "n": "ngua",
    "up": "up", "úp": "up", "sap": "up", "sấp": "up",
    "tails": "up", "tail": "up", "t": "up", "u": "up",
}


def parse_cf_args(args, balance: int):
    """Parse CF hai chiều: ``<số/all> [mặt]`` hoặc ``<mặt> <số/all>``.

    Không chọn mặt thì mặc định ngửa. Trả ``(amount, choice, error)``;
    amount luôn dương và không vượt số dư (``all`` = toàn bộ số dư).
    """
    tokens = [str(a).strip().lower() for a in args if str(a).strip()]
    choice, amount = "ngua", None
    for token in tokens:
        if token in CF_CHOICES:
            choice = CF_CHOICES[token]
        elif token == "all":
            amount = int(balance)
        else:
            text = token.replace(",", "").replace(".", "")
            if not text.isdigit():
                return None, None, "Cú pháp: `iy cf 1000 ngua` hoặc `iy cf up 1000`."
            amount = int(text)
    if amount is None:
        return None, None, "Cú pháp: `iy cf 1000 ngua` hoặc `iy cf up 1000`."
    if amount <= 0:
        return None, None, "Nhập số Gold nguyên lớn hơn 0 nhé."
    if amount > balance:
        return None, None, f"Không đủ Gold: cậu có {balance:,} Gold."
    return amount, choice, None


def txx_roll(guess: int, rng=None) -> tuple[list[int], bool]:
    """Đoán tổng 3 xúc xắc 3-18, trúng nhận 1:10 (gồm vốn x11)."""
    rng = rng or random
    dice = [rng.randint(1, 6) for _ in range(3)]
    return dice, sum(dice) == guess


# -- Xù xì (kéo búa bao) -------------------------------------------------------
XUXI = ("bua", "keo", "bao")
XUXI_LABELS = {"bua": "BÚA", "keo": "KÉO", "bao": "BAO"}
XUXI_EMOJI = {"bua": "✊", "keo": "✌", "bao": "✋"}
XUXI_MIN, XUXI_MAX, XUXI_SECONDS = 30, 250_000, 30
_XUXI_BEATS = {"bua": "keo", "keo": "bao", "bao": "bua"}


def xuxi_outcome(mine: str, theirs: str) -> str:
    """'win' | 'draw' | 'lose' theo góc nhìn người chọn ``mine``."""
    if mine == theirs:
        return "draw"
    return "win" if _XUXI_BEATS[mine] == theirs else "lose"


def xuxi_payout(amount: int, outcome: str) -> int:
    """Nhận về gồm vốn: thắng x2, hòa hoàn vốn, thua 0."""
    return amount * 2 if outcome == "win" else amount if outcome == "draw" else 0


# -- Farm ---------------------------------------------------------------------
# hạt: giá mua, giây chín, giá bán, sản lượng
CROPS = {
    "lua": {"label": "Lúa", "seed": 50, "grow": 300, "sell": 90, "yield": 2},
    "carot": {"label": "Cà rốt", "seed": 150, "grow": 900, "sell": 260,
              "yield": 2},
    "ngo": {"label": "Ngô", "seed": 400, "grow": 1800, "sell": 750,
            "yield": 2},
    "bi": {"label": "Bí ngô", "seed": 1000, "grow": 3600, "sell": 2000,
           "yield": 2},
    "go_thuong": {"label": "Gỗ thường", "seed": 500, "grow": 1800,
                  "sell": 900, "yield": 1},
    "go_soi": {"label": "Gỗ sồi", "seed": 3000, "grow": 4 * 3600,
               "sell": 5600, "yield": 1},
    "carot_vang": {"label": "Cà rốt vàng", "seed": 2000, "grow": 6 * 3600,
                   "sell": 4200, "yield": 1},
    "go_than": {"label": "Gỗ thần", "seed": 50_000, "grow": 48 * 3600,
                "sell": 120_000, "yield": 1},
}
LAND_BASE = 1000          # giá cũ, đất nay mua bằng 1 ticket như Neko
MAX_LAND = 10
FARM_REFRESH_COST = 10_000
FARM_SHOP_SIZE = 4


def farm_of(user: dict) -> dict:
    return user.setdefault("farm", {"land": 3, "plots": [], "seeds": {},
                                    "crops": {}})


def land_price(land: int) -> int:
    return LAND_BASE * (land - 2) if land >= 3 else LAND_BASE


def plant(user: dict, crop: str, now: float) -> str | None:
    farm = farm_of(user)
    if crop not in CROPS:
        return "Không có hạt này."
    if int(farm["seeds"].get(crop, 0)) <= 0:
        return f"Hết hạt {CROPS[crop]['label']}, mua ở `iy farm shop`."
    if len(farm["plots"]) >= int(farm["land"]):
        return "Hết ô đất trống."
    farm["seeds"][crop] -= 1
    farm["plots"].append({"crop": crop,
                          "ready": now + CROPS[crop]["grow"]})
    return None


def harvest(user: dict, now: float) -> dict:
    """Thu hoạch ô đã chín -> {crop: số lượng}."""
    farm = farm_of(user)
    got, left = {}, []
    for plot in farm["plots"]:
        if plot["ready"] <= now:
            got[plot["crop"]] = got.get(plot["crop"], 0) + \
                CROPS[plot["crop"]]["yield"]
        else:
            left.append(plot)
    farm["plots"] = left
    for crop, qty in got.items():
        farm["crops"][crop] = int(farm["crops"].get(crop, 0)) + qty
    return got


def sell_crops(user: dict) -> int:
    farm = farm_of(user)
    total = sum(CROPS[c]["sell"] * int(q)
                for c, q in farm["crops"].items() if c in CROPS)
    farm["crops"] = {}
    if total:
        add_gold(user, total)
    return total


def uproot(user: dict, index: int = 0) -> str | None:
    """Nhổ cây ở ô ``index`` (0-based), không hoàn hạt. Trả key cây."""
    farm = farm_of(user)
    if not 0 <= index < len(farm["plots"]):
        return None
    return farm["plots"].pop(index)["crop"]


def _shop_stock(key: str, rng) -> int:
    if key == "go_than":
        return 1
    if key in ("go_soi", "carot_vang"):
        return rng.randint(1, 2)
    return rng.randint(2, 5)


def farm_shop(user: dict, now: float, rng=None, refresh: bool = False) -> list:
    """Shop 4 món đổi mỗi giờ theo từng người; refresh tốn Gold ở cog.

    Lưu trong farm dict cũ (thêm khóa mới, không phá dữ liệu cũ):
    ``shop_hour``/``shop_items`` = [{key, stock, price}]. Hết giờ tự
    sinh shop mới; ``refresh=True`` sinh lại ngay trong cùng giờ.
    """
    farm = farm_of(user)
    hour = int(now // 3600)
    if not refresh and farm.get("shop_hour") == hour \
            and isinstance(farm.get("shop_items"), list) \
            and farm["shop_items"]:
        return farm["shop_items"]
    rng = rng or random.Random(f"{user.get('_id')}:{hour}:"
                               f"{farm.get('shop_refreshes', 0)}")
    keys = rng.sample(list(CROPS), FARM_SHOP_SIZE)
    farm["shop_hour"] = hour
    farm["shop_items"] = [
        {"key": k, "stock": _shop_stock(k, rng), "price": CROPS[k]["seed"]}
        for k in keys]
    return farm["shop_items"]


def farm_shop_buy(user: dict, slot, qty: int, now: float) -> str | None:
    """Mua theo số thứ tự 1-4 trong shop giờ này hoặc theo key hạt.

    Trả None nếu thành công (đã trừ Gold + tồn kho), ngược lại là lỗi.
    """
    items = farm_shop(user, now)
    item = None
    if str(slot).isdigit() and 1 <= int(slot) <= len(items):
        item = items[int(slot) - 1]
    else:
        item = next((i for i in items if i["key"] == slot), None)
    if item is None:
        return "Món này không có trong shop giờ này, xem `iy farm shop`."
    if qty <= 0:
        return "Số lượng phải lớn hơn 0."
    if qty > int(item["stock"]):
        return (f"Shop chỉ còn {item['stock']} hạt "
                f"{CROPS[item['key']]['label']}.")
    cost = int(item["price"]) * qty
    if gold_of(user) < cost:
        return f"Không đủ Gold: cần {cost:,}, cậu có {gold_of(user):,}."
    add_gold(user, -cost)
    item["stock"] = int(item["stock"]) - qty
    farm = farm_of(user)
    farm["seeds"][item["key"]] = int(farm["seeds"].get(item["key"], 0)) + qty
    return None


def buy_land_ticket(user: dict) -> str | None:
    """Mua 1 ô đất bằng 1 ticket như Neko. None = thành công."""
    farm = farm_of(user)
    if int(farm["land"]) >= MAX_LAND:
        return f"Đất tối đa {MAX_LAND} ô rồi."
    tickets = int(user.get("ticket_neko", user.get("tickets", 0)) or 0)
    if tickets < 1:
        return "Mua đất cần **1 ticket**, cậu chưa có ticket nào."
    if "ticket_neko" in user or "tickets" not in user:
        user["ticket_neko"] = tickets - 1
    else:
        user["tickets"] = tickets - 1
    farm["land"] = int(farm["land"]) + 1
    return None


# -- Fish / army ---------------------------------------------------------------
# cá: tên, giá bán, sức mạnh đội, trọng số câu được theo cần
FISH = {
    "ca_ro": {"label": "Cá rô", "sell": 30, "power": 1, "w": 40},
    "ca_chep": {"label": "Cá chép", "sell": 90, "power": 3, "w": 28},
    "ca_tram": {"label": "Cá trắm", "sell": 220, "power": 7, "w": 16},
    "ca_loc": {"label": "Cá lóc", "sell": 550, "power": 15, "w": 9},
    "ca_map": {"label": "Cá mập", "sell": 1800, "power": 40, "w": 4},
    "ca_vang": {"label": "Cá vàng thần", "sell": 6000, "power": 120, "w": 1},
}
RODS = {  # cần câu: giá craft/mua, hệ số cá hiếm, cooldown giây
    "tre": {"label": "Cần tre", "price": 0, "rare": 1, "cd": 30},
    "go": {"label": "Cần gỗ lim", "price": 2000, "rare": 2, "cd": 25},
    "carbon": {"label": "Cần carbon", "price": 10000, "rare": 4, "cd": 15},
    "vang": {"label": "Cần vàng", "price": 50000, "rare": 8, "cd": 8},
}
BAG_MAX = 20


def fish_of(user: dict) -> dict:
    return user.setdefault("fish", {"rod": "tre", "rods": ["tre"], "bag": {},
                                    "autosell": False, "last": 0,
                                    "army": [], "caught": 0})


def catch_fish(user: dict, now: float, rng=None) -> tuple[str | None, str | None]:
    """(loại cá, lỗi). Tự bán nếu autosell bật hoặc túi đầy."""
    rng = rng or random
    data = fish_of(user)
    rod = RODS[data["rod"]]
    wait = rod["cd"] - (now - float(data.get("last", 0)))
    if wait > 0:
        return None, f"Cần đang nghỉ, chờ {int(wait) + 1} giây nữa."
    data["last"] = now
    weights = [FISH[k]["w"] * (rod["rare"] if FISH[k]["power"] >= 15 else 1)
               for k in FISH]
    kind = rng.choices(list(FISH), weights=weights)[0]
    data["caught"] = int(data.get("caught", 0)) + 1
    bag_qty = sum(int(q) for q in data["bag"].values())
    if data.get("autosell") or bag_qty >= BAG_MAX:
        add_gold(user, FISH[kind]["sell"])
    else:
        data["bag"][kind] = int(data["bag"].get(kind, 0)) + 1
    return kind, None


def sell_fish(user: dict) -> int:
    data = fish_of(user)
    total = sum(FISH[k]["sell"] * int(q) for k, q in data["bag"].items()
                if k in FISH)
    data["bag"] = {}
    if total:
        add_gold(user, total)
    return total


def army_power(user: dict) -> int:
    data = fish_of(user)
    return sum(FISH[k]["power"] for k in data.get("army", []) if k in FISH)


def army_add(user: dict, kind: str) -> str | None:
    data = fish_of(user)
    if kind not in FISH:
        return "Không có cá này."
    if int(data["bag"].get(kind, 0)) <= 0:
        return f"Trong túi không có {FISH[kind]['label']}."
    if len(data["army"]) >= 5:
        return "Đội cá đủ 5 con rồi, gỡ bớt bằng `iy army remove <cá>`."
    data["bag"][kind] -= 1
    if data["bag"][kind] <= 0:
        del data["bag"][kind]
    data["army"].append(kind)
    return None


def army_remove(user: dict, kind: str) -> str | None:
    data = fish_of(user)
    if kind not in data["army"]:
        return "Cá này không ở trong đội."
    data["army"].remove(kind)
    data["bag"][kind] = int(data["bag"].get(kind, 0)) + 1
    return None


# -- Boss tuần ------------------------------------------------------------------
BOSS_NAMES = ("Thuồng Luồng", "Cá Kình Chúa", "Rồng Sông Hồng",
              "Quái Ngư Hồ Tây", "Thủy Quái Cửu Long")


def week_key(now: datetime) -> str:
    iso = now.isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def new_boss(now: datetime, rng=None) -> dict:
    rng = rng or random
    hp = rng.randint(8000, 15000)
    return {"week": week_key(now), "name": rng.choice(BOSS_NAMES),
            "hp": hp, "max_hp": hp, "damage": {}, "killed_by": None,
            "reward_pool": 200_000}


def boss_hit(boss: dict, user: dict, now: float, rng=None) -> tuple[int, str | None]:
    """Đánh boss: sát thương theo sức đội cá + ngẫu nhiên, cd 60s/người."""
    rng = rng or random
    if boss.get("killed_by"):
        return 0, "Boss tuần này bị hạ rồi, tuần sau quay lại."
    last = float(user.get("boss_last", 0))
    if now - last < 60:
        return 0, f"Chờ {int(60 - (now - last)) + 1} giây nữa mới đánh tiếp."
    user["boss_last"] = now
    dmg = 20 + army_power(user) * rng.randint(2, 5) + rng.randint(0, 30)
    dmg = min(dmg, boss["hp"])
    boss["hp"] -= dmg
    uid = str(user["_id"])
    boss["damage"][uid] = int(boss["damage"].get(uid, 0)) + dmg
    if boss["hp"] <= 0:
        boss["killed_by"] = uid
    return dmg, None


def boss_rewards(boss: dict) -> dict[str, int]:
    """Chia quỹ thưởng theo % sát thương khi boss chết."""
    total = sum(int(v) for v in boss["damage"].values())
    if not total or not boss.get("killed_by"):
        return {}
    return {uid: boss["reward_pool"] * int(dmg) // total
            for uid, dmg in boss["damage"].items()}


# -- PvP elo ---------------------------------------------------------------------
def pvp_of(user: dict) -> dict:
    return user.setdefault("pvp", {"elo": 1000, "wins": 0, "losses": 0})


def elo_expected(a: int, b: int) -> float:
    return 1 / (1 + 10 ** ((b - a) / 400))


def pvp_fight(a: dict, b: dict, rng=None) -> tuple[bool, int]:
    """Đội cá + elo quyết định; trả (a thắng, elo trao đổi)."""
    rng = rng or random
    pa, pb = pvp_of(a), pvp_of(b)
    power_a = army_power(a) + pa["elo"] / 20
    power_b = army_power(b) + pb["elo"] / 20
    a_wins = rng.random() < power_a / max(1, power_a + power_b)
    delta = max(1, round(32 * (1 - elo_expected(
        pa["elo"] if a_wins else pb["elo"],
        pb["elo"] if a_wins else pa["elo"]))))
    if a_wins:
        pa["elo"] += delta; pb["elo"] -= delta
        pa["wins"] += 1; pb["losses"] += 1
    else:
        pb["elo"] += delta; pa["elo"] -= delta
        pb["wins"] += 1; pa["losses"] += 1
    return a_wins, delta


# -- Ma sói ------------------------------------------------------------------------
WW_ROLES = ("soi", "tien_tri", "bao_ve", "dan")
WW_LABELS = {"soi": "Ma Sói", "tien_tri": "Tiên Tri",
             "bao_ve": "Bảo Vệ", "dan": "Dân Làng"}


def ww_assign(player_ids: list[int], rng=None) -> dict[int, str]:
    """1 sói/4 người (tối thiểu 1), 1 tiên tri, 1 bảo vệ nếu >=6 người."""
    rng = rng or random
    ids = list(player_ids)
    rng.shuffle(ids)
    wolves = max(1, len(ids) // 4)
    roles = {}
    for i, uid in enumerate(ids):
        if i < wolves:
            roles[uid] = "soi"
        elif i == wolves:
            roles[uid] = "tien_tri"
        elif i == wolves + 1 and len(ids) >= 6:
            roles[uid] = "bao_ve"
        else:
            roles[uid] = "dan"
    return roles


def ww_assign_prefs(player_ids: list[int], prefs: dict, rng=None) -> dict[int, str]:
    """Chia vai tôn trọng lựa chọn tự chọn role, vẫn cân bằng:
    ít nhất 1 sói, 1 dân thường; tiên tri/bảo vệ như ``ww_assign``."""
    rng = rng or random
    ids = list(player_ids)
    wolves_n = max(1, len(ids) // 4)
    roles: dict[int, str] = {}
    order = ids[:]
    rng.shuffle(order)
    # Ưu tiên người chọn sói trước, đủ số sói thì thôi.
    for uid in order:
        if prefs.get(uid) == "soi" and \
                sum(r == "soi" for r in roles.values()) < wolves_n:
            roles[uid] = "soi"
    for uid in order:
        if uid not in roles and sum(r == "soi" for r in roles.values()) < wolves_n \
                and prefs.get(uid) not in ("tien_tri", "bao_ve", "dan"):
            roles[uid] = "soi"
    for uid in order:  # còn thiếu sói thì lấy bất kỳ ai chưa có vai
        if sum(r == "soi" for r in roles.values()) >= wolves_n:
            break
        roles.setdefault(uid, "soi")
    for want in ("tien_tri", "bao_ve"):
        if want == "bao_ve" and len(ids) < 6:
            continue
        pick = next((u for u in order
                     if u not in roles and prefs.get(u) == want), None) \
            or next((u for u in order if u not in roles), None)
        if pick is not None:
            roles[pick] = want
    for uid in ids:
        roles.setdefault(uid, "dan")
    if "dan" not in roles.values():  # đảm bảo ít nhất 1 dân thường
        swap = next(u for u in order if roles[u] in ("tien_tri", "bao_ve"))
        roles[swap] = "dan"
    return roles


def ww_winner(roles: dict, alive: set) -> str | None:
    wolves = sum(1 for u in alive if roles.get(u) == "soi")
    others = len(alive) - wolves
    if wolves == 0:
        return "dan"
    if wolves >= others:
        return "soi"
    return None


def ww_night_kill(votes: dict, protected) -> int | None:
    """Sói chọn nạn nhân nhiều phiếu nhất; bảo vệ đúng người thì sống."""
    if not votes:
        return None
    counts: dict[int, int] = {}
    for target in votes.values():
        counts[target] = counts.get(target, 0) + 1
    victim = max(counts, key=counts.get)
    return None if victim == protected else victim


def ww_day_vote(votes: dict) -> int | None:
    """Vote treo cổ: nhiều phiếu nhất, hòa thì không ai chết."""
    if not votes:
        return None
    counts: dict[int, int] = {}
    for target in votes.values():
        counts[target] = counts.get(target, 0) + 1
    top = max(counts.values())
    winners = [u for u, c in counts.items() if c == top]
    return winners[0] if len(winners) == 1 else None


# -- Spyfall ------------------------------------------------------------------------
SPY_PLACES = ("Bệnh viện", "Trường học", "Sân bay", "Nhà hàng", "Bãi biển",
              "Rạp chiếu phim", "Chợ đêm", "Thư viện", "Khách sạn",
              "Trạm vũ trụ", "Tàu ngầm", "Casino", "Sở thú", "Nhà thờ",
              "Phòng gym", "Quán cà phê", "Động Yan của Inky")
SPY_SECONDS = 8 * 60
# 3 chế độ như Neko: cổ điển / CSBĐ 1 (1 vòng, có đồng phạm) /
# CSBĐ 2 (nhiều vòng, có đồng phạm).
SPY_MODES = {
    "classic": {"label": "Cổ Điển", "seconds": 8 * 60,
                "accomplice": False, "rounds": 1},
    "csbd1": {"label": "CSBĐ 1 (1 Vòng)", "seconds": 8 * 60,
              "accomplice": True, "rounds": 1},
    "csbd2": {"label": "CSBĐ 2 (Nhiều Vòng)", "seconds": 10 * 60,
              "accomplice": True, "rounds": 0},  # 0 = nhiều vòng
}


def spy_assign(player_ids: list[int], rng=None) -> tuple[int, str]:
    rng = rng or random
    return rng.choice(player_ids), rng.choice(SPY_PLACES)


def spy_assign_mode(player_ids: list[int], mode: str = "classic",
                    rng=None) -> dict:
    """{spy, accomplice|None, place, mode, seconds} theo chế độ."""
    rng = rng or random
    cfg = SPY_MODES.get(mode, SPY_MODES["classic"])
    ids = list(player_ids)
    rng.shuffle(ids)
    return {"spy": ids[0],
            "accomplice": ids[1] if cfg["accomplice"] and len(ids) > 2
            else None,
            "place": rng.choice(SPY_PLACES),
            "mode": mode if mode in SPY_MODES else "classic",
            "seconds": cfg["seconds"]}


# -- Mine (dò mìn cược Gold) ---------------------------------------------------------
MINE_SIZE = 5           # lưới 5x5
MINE_MAX = 10


def mine_new(bet: int, mines: int, rng=None) -> dict:
    rng = rng or random
    cells = rng.sample(range(MINE_SIZE * MINE_SIZE), mines)
    return {"bet": bet, "mines": sorted(cells), "opened": [], "done": False}


def mine_multiplier(mines: int, opened: int) -> float:
    """Hệ số nhận về: càng mở nhiều ô an toàn càng cao (nhà ăn ~5%)."""
    total = MINE_SIZE * MINE_SIZE
    mult = 1.0
    for i in range(opened):
        mult *= (total - i) / (total - mines - i)
    return round(mult * 0.95, 2)


def mine_open(game: dict, cell: int) -> str:
    """'boom' | 'safe' | 'done'."""
    if game["done"] or cell in game["opened"]:
        return "done"
    if cell in game["mines"]:
        game["done"] = True
        return "boom"
    game["opened"].append(cell)
    if len(game["opened"]) >= MINE_SIZE * MINE_SIZE - len(game["mines"]):
        game["done"] = True
    return "safe"


def mine_cashout(game: dict) -> int:
    if not game["opened"]:
        return game["bet"]
    return int(game["bet"] * mine_multiplier(len(game["mines"]),
                                              len(game["opened"])))


# -- Mèo Nổ (Exploding Kittens, kênh neko・bùm) --------------------------------
EK_MIN, EK_MAX, EK_LOBBY_SECONDS = 2, 10, 120
EK_CARDS = {
    "meo_no": "Mèo Nổ",
    "go_bom": "Gỡ Bom",
    "xem_truoc": "Xem Trước",
    "bo_luot": "Bỏ Lượt",
    "xao_bai": "Xáo Bài",
    "tan_cong": "Tấn Công",
    "meo": "Mèo Thường",
}
EK_PLAYABLE = ("xem_truoc", "bo_luot", "xao_bai", "tan_cong")


def ek_new(player_ids: list[int], rng=None) -> dict:
    """Ván Mèo Nổ: mỗi người 4 bài + 1 Gỡ Bom, bộ bài có (n-1) Mèo Nổ.

    State thuần dict/list (id dạng str trong hands) để test/lưu được.
    ``turn`` là index trong ``alive``; ``turns_left`` >1 khi bị Tấn Công.
    """
    rng = rng or random
    players = list(player_ids)
    deck = (["xem_truoc"] * 5 + ["bo_luot"] * 5 + ["xao_bai"] * 4
            + ["tan_cong"] * 4 + ["meo"] * 12 + ["go_bom"] * 2)
    rng.shuffle(deck)
    hands = {}
    for uid in players:
        hands[str(uid)] = [deck.pop() for _ in range(4)] + ["go_bom"]
    deck += ["meo_no"] * (len(players) - 1)
    rng.shuffle(deck)
    return {"players": players, "alive": list(players), "hands": hands,
            "deck": deck, "discard": [], "turn": 0, "turns_left": 1,
            "winner": None}


def ek_current(state: dict):
    if state.get("winner") is not None or not state["alive"]:
        return None
    return state["alive"][state["turn"] % len(state["alive"])]


def _ek_advance(state: dict, extra_turns: int = 0) -> None:
    """Kết thúc 1 lượt: còn turns_left thì cùng người đi tiếp."""
    if state["turns_left"] > 1 and not extra_turns:
        state["turns_left"] -= 1
        return
    state["turn"] = (state["turn"] + 1) % len(state["alive"])
    state["turns_left"] = 1 + extra_turns


def ek_play(state: dict, uid, card: str, rng=None) -> tuple[str | None, object]:
    """Đánh 1 lá bài hành động. Trả (lỗi, thông tin phụ).

    xem_truoc -> list 3 lá trên cùng; xao_bai/bo_luot/tan_cong -> None.
    Bỏ Lượt/Tấn Công kết thúc lượt không rút bài; Tấn Công bắt người
    kế tiếp đi 2 lượt.
    """
    rng = rng or random
    if state.get("winner") is not None:
        return "Ván kết thúc rồi.", None
    if ek_current(state) != uid:
        return "Chưa tới lượt cậu.", None
    if card not in EK_PLAYABLE:
        return "Lá này không đánh được.", None
    hand = state["hands"].get(str(uid), [])
    if card not in hand:
        return f"Cậu không có lá {EK_CARDS[card]}.", None
    hand.remove(card)
    state["discard"].append(card)
    if card == "xem_truoc":
        return None, list(reversed(state["deck"][-3:]))
    if card == "xao_bai":
        rng.shuffle(state["deck"])
        return None, None
    if card == "bo_luot":
        _ek_advance(state)
        return None, None
    # tan_cong: bỏ hết lượt còn lại của mình, người sau đi thêm 1 lượt
    state["turns_left"] = 1
    _ek_advance(state, extra_turns=1)
    return None, None


def ek_draw(state: dict, uid, rng=None) -> tuple[str | None, str | None]:
    """Rút 1 lá kết thúc lượt. Trả (lỗi, sự kiện).

    Sự kiện: 'safe:<card>' rút thường, 'defused' gỡ bom thành công
    (Mèo Nổ nhét lại ngẫu nhiên vào bộ bài), 'boom' bị loại,
    'win' người rút là người sống sót cuối cùng sau sự kiện này.
    """
    rng = rng or random
    if state.get("winner") is not None:
        return "Ván kết thúc rồi.", None
    if ek_current(state) != uid:
        return "Chưa tới lượt cậu.", None
    if not state["deck"]:
        return "Bộ bài hết rồi.", None
    card = state["deck"].pop()
    hand = state["hands"].setdefault(str(uid), [])
    if card != "meo_no":
        hand.append(card)
        _ek_advance(state)
        return None, f"safe:{card}"
    if "go_bom" in hand:
        hand.remove("go_bom")
        state["discard"].append("go_bom")
        state["deck"].insert(rng.randrange(len(state["deck"]) + 1), "meo_no")
        _ek_advance(state)
        return None, "defused"
    state["discard"].append("meo_no")
    idx = state["alive"].index(uid)
    state["alive"].remove(uid)
    if len(state["alive"]) == 1:
        state["winner"] = state["alive"][0]
        return None, "win"
    state["turn"] = idx % len(state["alive"])
    state["turns_left"] = 1
    return None, "boom"
