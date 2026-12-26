"""Logic thuần game kiểu Neko: bầu cua, slot, cf, txx, farm, fish/army,
boss tuần, pvp elo, ma sói, spyfall, mine. Tách Discord để test offline.
Dữ liệu người chơi nằm trong store ``users`` (bền trên Pika)."""
import random
import re
import time
from math import comb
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
SLOT_SYMBOLS = BAUCUA  # slot dùng mặt bầu cua gốc như mẫu thật


def slot_spin(rng=None) -> tuple[list[str], int]:
    """(3 mặt bầu cua, hệ số nhận về gồm vốn): đôi x2, ba giống x10."""
    rng = rng or random
    reels = [rng.choice(SLOT_SYMBOLS) for _ in range(3)]
    if reels[0] == reels[1] == reels[2]:
        return reels, 10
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
        return None, None, "Nhập số $ nguyên lớn hơn 0 nhé."
    if amount > balance:
        return None, None, f"Không đủ $: cậu có {balance:,} $."
    return amount, choice, None


def txx_roll(guess: int, rng=None) -> tuple[int, bool]:
    """Đoán mặt 1 xúc xắc 1-6 như mẫu thật, trúng nhận x6 gồm vốn."""
    rng = rng or random
    face = rng.randint(1, 6)
    return face, face == guess


# -- Lì xì / Monopoly ---------------------------------------------------------
LIXI_MAX = 250_000
LIXI_SECONDS = 60
MONOPOLY_MIN, MONOPOLY_MAX = 100, 250_000


def lixi_share(remaining: int, claim_index: int, rng=None) -> int:
    """Phần lì xì cho người nhận thứ ``claim_index`` (0 = đầu tiên).

    Người đến sớm nhận nhiều hơn: tỉ lệ lấy từ phần còn lại giảm dần
    theo lượt nhận, tổng các phần không bao giờ vượt bao, dư không hoàn.
    """
    rng = rng or random
    remaining = int(remaining)
    if remaining <= 0:
        return 0
    fraction = rng.uniform(0.18, 0.35) / (1 + 0.35 * max(0, claim_index))
    return max(1, min(remaining, round(remaining * fraction)))


def monopoly_payout(bet: int, rng=None) -> int:
    """Tiền nhận Monopoly: quay 6 số, trọng số nhà cái (kỳ vọng ~0.79x
    cược), hiếm jackpot lớn. Trả số nguyên 0..999999."""
    rng = rng or random
    roll = rng.random()
    if roll < 0.45:
        mult = rng.uniform(0, 0.4)
    elif roll < 0.80:
        mult = rng.uniform(0.4, 0.9)
    elif roll < 0.94:
        mult = rng.uniform(0.9, 1.8)
    elif roll < 0.99:
        mult = rng.uniform(1.8, 4)
    elif roll < 0.999:
        mult = rng.uniform(4, 15)
    else:
        mult = rng.uniform(15, 80)
    return min(999_999, int(bet * mult))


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
# Tưới miễn phí 1 lần/cây: -10% thời gian còn lại. Phân bón mua
# 500 $/bao ở shop, bón 1 lần/cây: -20% còn lại, tối đa -2 giờ
# (chặn dùng phân rẻ rút ngắn cây 48h quá đà, không phá kinh tế).
WATER_CUT = 0.10
FERTILIZER_PRICE = 500
FERTILIZER_CUT = 0.20
FERTILIZER_CAP = 2 * 3600
WILT_AFTER = 24 * 3600    # chín quá 24h chưa thu -> héo, giảm sản lượng


def farm_of(user: dict) -> dict:
    farm = user.setdefault("farm", {"land": 3, "plots": [], "seeds": {},
                                    "crops": {}})
    # Dữ liệu cũ thiếu khóa mới: bổ sung tại chỗ, không phá save cũ.
    farm.setdefault("land", 3)
    farm.setdefault("plots", [])
    farm.setdefault("seeds", {})
    farm.setdefault("crops", {})
    farm.setdefault("fertilizer", 0)
    return farm


def plot_state(plot: dict, now: float) -> str:
    """growing / ripe / wilted theo mốc chín (plot cũ chỉ có ready)."""
    if now < plot["ready"]:
        return "growing"
    return "wilted" if now >= plot["ready"] + WILT_AFTER else "ripe"


def plot_progress(plot: dict, now: float) -> float:
    """Tiến trình lớn 0..1; plot cũ không có planted thì suy từ grow."""
    planted = plot.get("planted")
    if planted is None:
        planted = plot["ready"] - CROPS[plot["crop"]]["grow"]
    span = max(1.0, plot["ready"] - planted)
    return min(1.0, max(0.0, (now - planted) / span))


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
    farm["plots"].append({"crop": crop, "planted": now,
                          "ready": now + CROPS[crop]["grow"],
                          "watered": False, "fertilized": False})
    return None


def _tend(user: dict, index: int, now: float, kind: str):
    """Tưới/bón ô ``index``: trả (giây rút ngắn, lỗi|None)."""
    farm = farm_of(user)
    if not 0 <= index < len(farm["plots"]):
        return 0, "Ô này không có cây."
    plot = farm["plots"][index]
    label = CROPS[plot["crop"]]["label"]
    if plot_state(plot, now) != "growing":
        return 0, f"{label} chín rồi, thu hoạch thôi."
    if plot.get(kind):
        return 0, (f"{label} đã tưới rồi, mỗi cây tưới 1 lần thôi."
                   if kind == "watered" else
                   f"{label} đã bón phân rồi, mỗi cây bón 1 lần thôi.")
    if kind == "fertilized" and int(farm.get("fertilizer", 0)) <= 0:
        return 0, ("Hết phân bón, mua ở cửa hàng hạt giống "
                   f"({FERTILIZER_PRICE:,} $/bao).")
    remaining = plot["ready"] - now
    cut = remaining * (WATER_CUT if kind == "watered" else FERTILIZER_CUT)
    if kind == "fertilized":
        cut = min(cut, FERTILIZER_CAP)
        farm["fertilizer"] = int(farm["fertilizer"]) - 1
    plot["ready"] -= cut
    plot[kind] = True
    return cut, None


def water_plot(user: dict, index: int, now: float):
    """Tưới miễn phí 1 lần/cây, -10% thời gian còn lại."""
    return _tend(user, index, now, "watered")


def fertilize_plot(user: dict, index: int, now: float):
    """Bón 1 bao phân/cây, -20% còn lại (tối đa -2 giờ)."""
    return _tend(user, index, now, "fertilized")


def buy_fertilizer(user: dict, qty: int) -> str | None:
    """Mua phân bón bằng $ trong shop. None = thành công."""
    if qty <= 0:
        return "Số lượng phải lớn hơn 0."
    cost = FERTILIZER_PRICE * qty
    if gold_of(user) < cost:
        return f"Không đủ $: cần {cost:,}, cậu có {gold_of(user):,}."
    add_gold(user, -cost)
    farm = farm_of(user)
    farm["fertilizer"] = int(farm.get("fertilizer", 0)) + qty
    return None


def harvest(user: dict, now: float) -> dict:
    """Thu hoạch mọi ô đã chín -> {crop: số lượng}.

    Cây héo (chín quá 24h) sản lượng giảm còn một nửa, tối thiểu 1.
    """
    farm = farm_of(user)
    got, left = {}, []
    for plot in farm["plots"]:
        state = plot_state(plot, now)
        if state != "growing":
            qty = CROPS[plot["crop"]]["yield"]
            if state == "wilted":
                qty = max(1, qty // 2)
            got[plot["crop"]] = got.get(plot["crop"], 0) + qty
        else:
            left.append(plot)
    farm["plots"] = left
    for crop, qty in got.items():
        farm["crops"][crop] = int(farm["crops"].get(crop, 0)) + qty
    return got


def sell_value(user: dict) -> int:
    """Tổng $ bán hết kho nông sản hiện tại (chưa bán)."""
    farm = farm_of(user)
    return sum(CROPS[c]["sell"] * int(q)
               for c, q in farm["crops"].items() if c in CROPS)


def sell_crops(user: dict) -> int:
    farm = farm_of(user)
    total = sell_value(user)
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
    """Shop 4 món đổi mỗi giờ theo từng người; refresh tốn $ ở cog.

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

    Trả None nếu thành công (đã trừ $ + tồn kho), ngược lại là lỗi.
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
        return f"Không đủ $: cần {cost:,}, cậu có {gold_of(user):,}."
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
# -- Câu cá 320 loài ---------------------------------------------------------
# Catalog ở fishing_data: 64 họ x 5 biến thể, 5 khu, 5 bậc. Túi cũ
# {loài: số lượng} tự migrate sang bag_items (từng con có size/shiny/
# giá riêng) mà vẫn giữ bag đếm số lượng cho đội cá/army cũ.
from . import fishing_data as fd

FISH = fd.SPECIES
RODS = fd.RODS
BAITS = fd.BAITS
BAG_MAX = fd.BAG_MAX


def fish_level(xp: int) -> tuple[int, int, int]:
    """(cấp, xp trong cấp, xp cần lên cấp). Cấp n cần 60*n xp."""
    level, rest = 1, max(0, int(xp))
    while rest >= 60 * level:
        rest -= 60 * level
        level += 1
    return level, rest, 60 * level


def _sync_bag(data: dict):
    bag = {}
    for item in data.get("bag_items", []):
        bag[item["kind"]] = bag.get(item["kind"], 0) + 1
    data["bag"] = bag


def fish_of(user: dict) -> dict:
    is_new = "fish" not in user
    data = user.setdefault("fish", {})
    data.setdefault("rod", "tre")
    data.setdefault("rods", ["tre"])
    data.setdefault("bag", {})
    data.setdefault("autosell", True)
    # Người mới: tự bán Thường+Hiếm, giữ cá quý. Record cũ thiếu
    # autosell_tier thì giữ hành vi cũ bán tất cả.
    data.setdefault("autosell_tier", "hiem" if is_new else "all")
    data.setdefault("last", 0)
    data.setdefault("locked", [])
    data.setdefault("army", [])
    data.setdefault("caught", 0)
    data.setdefault("zone", "ao_lang")
    data.setdefault("bait", fd.FREE_BAIT)
    data.setdefault("baits", {fd.FREE_BAIT: fd.STARTER_BAIT})
    data.setdefault("free_bait_at", 0)
    data.setdefault("xp", 0)
    data.setdefault("collection", {})
    data.setdefault("records", {})       # loài -> {cm, value, shiny}
    data.setdefault("best", None)         # {kind, cm, value, shiny}
    data.setdefault("featured", None)
    data.setdefault("pity_rare", 0)
    data.setdefault("pity_legend", 0)
    data.setdefault("combo", 0)
    data.setdefault("combo_at", 0)
    data.setdefault("quest", {})
    data.setdefault("tutorial", 0)
    # Vảy ngọc (tiền riêng câu cá) + nâng cấp vĩnh viễn + mốc album
    # đã nhận thưởng. Record cũ thiếu field tự có mặc định 0.
    data.setdefault("scales", 0)
    upgrades = data.setdefault("upgrades", {})
    for _key in fd.UPGRADES:
        upgrades.setdefault(_key, 0)
    data.setdefault("milestones", [])
    data.setdefault("quest_week", {})
    if data["rod"] not in RODS:
        data["rod"] = "tre"
    if data["zone"] not in fd.ZONES:
        data["zone"] = "ao_lang"
    if data["bait"] not in BAITS:
        data["bait"] = fd.FREE_BAIT
    if "bag_items" not in data:
        items = []
        for kind, qty in list(data.get("bag", {}).items()):
            if kind in FISH:
                for _ in range(max(0, int(qty))):
                    items.append({"kind": kind, "cm": FISH[kind]["cm"][0],
                                  "shiny": False,
                                  "value": FISH[kind]["sell"]})
        data["bag_items"] = items
        _sync_bag(data)
    else:
        # Code/test cũ có thể ghi thẳng bag {loài: qty}: bù item thiếu
        # để bag_items luôn khớp số lượng bag.
        counts = {}
        for item in data["bag_items"]:
            counts[item["kind"]] = counts.get(item["kind"], 0) + 1
        for kind, qty in list(data.get("bag", {}).items()):
            if kind in FISH:
                for _ in range(max(0, int(qty) - counts.get(kind, 0))):
                    data["bag_items"].append(
                        {"kind": kind, "cm": FISH[kind]["cm"][0],
                         "shiny": False, "value": FISH[kind]["sell"]})
        _sync_bag(data)
    return data


def fish_bag_max(data: dict) -> int:
    """Sức chứa túi cá: 60 ô nền + 10 ô/cấp nâng cấp Túi cá."""
    level = int((data.get("upgrades") or {}).get("bag", 0))
    return fd.BAG_MAX + 10 * max(0, level)


def fish_title(data: dict) -> str | None:
    """Danh hiệu câu cá theo mốc album cao nhất đã đạt (None nếu
    chưa tới mốc 25 loài)."""
    owned = len(data.get("collection") or {})
    title = None
    for count, _reward, name in fd.MILESTONES:
        if owned >= count:
            title = name
    return title


def _release_eligible(data: dict, mode: str) -> list:
    """Cá thả được: luôn né cá khóa. mode 'common' chỉ Thường+Hiếm,
    mode 'all' mọi bậc còn lại."""
    locked = set(data.get("locked", []))
    out = []
    for item in data.get("bag_items", []):
        if item["kind"] in locked:
            continue
        if mode == "common" and fd.RARITY_INDEX[
                FISH[item["kind"]]["rarity"]] > 1:
            continue
        out.append(item)
    return out


def _item_scales(item: dict) -> int:
    value = fd.SCALE_VALUES[FISH[item["kind"]]["rarity"]]
    return value * 3 if item.get("shiny") else value


def release_preview(data: dict, mode: str) -> tuple[int, int]:
    """(số con thả được, số vảy ngọc nhận) cho màn xác nhận."""
    items = _release_eligible(data, mode)
    return len(items), sum(_item_scales(i) for i in items)


def release_fish(user: dict, mode: str, now: float = 0):
    """Thả cá đổi vảy ngọc. Trả (số con, số vảy) hoặc (0, lỗi).
    Không tính nhiệm vụ bán cá, cá khóa luôn được giữ lại."""
    data = fish_of(user)
    if mode not in ("common", "all"):
        return 0, "Chọn thả Thường+Hiếm hoặc thả hết trừ cá khóa nhé."
    items = _release_eligible(data, mode)
    if not items:
        return 0, "Không có cá nào thả được (túi trống hoặc cá đã khóa)."
    scales = sum(_item_scales(i) for i in items)
    drop = {id(i) for i in items}
    data["bag_items"] = [i for i in data["bag_items"]
                         if id(i) not in drop]
    _sync_bag(data)
    data["scales"] = int(data.get("scales", 0)) + scales
    if now:
        _weekly_quest_progress(data, now, "release", len(items))
    return len(items), scales


def buy_fish_upgrade(user: dict, key: str):
    """Mua 1 cấp nâng cấp bằng vảy ngọc. Trả (cấp mới, giá đã trả)
    hoặc (None, lỗi dễ hiểu)."""
    data = fish_of(user)
    info = fd.UPGRADES.get(key)
    if not info:
        return None, "Không có nâng cấp này."
    level = int(data["upgrades"].get(key, 0))
    if level >= len(info["prices"]):
        return None, f"{info['label']} đã cấp tối đa rồi."
    price = info["prices"][level]
    have = int(data.get("scales", 0))
    if have < price:
        return None, (f"Chưa đủ vảy ngọc: cần {price:,}, cậu có "
                      f"{have:,}. Thả cá trong Túi cá để lấy thêm nhé.")
    data["scales"] = have - price
    data["upgrades"][key] = level + 1
    return level + 1, price


def fish_week_key(now: float) -> str:
    """Tuần giải câu cá: ngày thứ Hai đầu tuần (giờ VN) dạng ISO."""
    from datetime import datetime, timezone, timedelta
    day = datetime.fromtimestamp(
        now, timezone(timedelta(hours=7))).date()
    return (day - timedelta(days=day.weekday())).isoformat()


def weekly_points(rarity: str, cm: float, cm_lo: float,
                  cm_hi: float, shiny: bool = False,
                  mutation: str | None = None) -> int:
    """Điểm giải tuần 1 con cá: điểm bậc + thưởng kích thước tối đa
    +50% điểm bậc; SHINY hoặc đột biến nhân đôi (không cộng dồn)."""
    base = fd.WEEKLY_POINTS[rarity]
    ratio = (cm - cm_lo) / max(1.0, cm_hi - cm_lo)
    points = base + round(base * 0.5 * min(1.0, max(0.0, ratio)))
    if shiny or mutation:
        points *= 2
    return points


def weekly_add_points(doc: dict, uid, points: int) -> dict:
    scores = doc.setdefault("scores", {})
    entry = scores.setdefault(str(uid), {"points": 0, "casts": 0})
    entry["points"] = int(entry.get("points", 0)) + int(points)
    entry["casts"] = int(entry.get("casts", 0)) + 1
    return doc


def weekly_ranking(doc: dict) -> list:
    """[(uid, điểm, số lượt)] điểm cao trước, hòa thì uid nhỏ trước
    cho ổn định."""
    rows = [(uid, int(v.get("points", 0)), int(v.get("casts", 0)))
            for uid, v in (doc.get("scores") or {}).items()]
    rows.sort(key=lambda r: (-r[1], int(r[0]) if str(r[0]).isdigit()
                             else 0))
    return rows


def weekly_settle(doc: dict) -> list:
    """Chốt tuần đúng một lần: trả [(uid, hạng, thưởng $, điểm)].
    Đã chốt rồi thì trả [] để không trả thưởng đôi."""
    if doc.get("settled"):
        return []
    doc["settled"] = True
    winners = []
    for rank, (uid, points, _casts) in enumerate(
            weekly_ranking(doc)[:3], 1):
        if points <= 0:
            continue
        winners.append((uid, rank, fd.WEEKLY_PRIZES[rank - 1], points))
    doc["winners"] = [{"uid": uid, "rank": rank, "prize": prize,
                       "points": points}
                      for uid, rank, prize, points in winners]
    return winners


def zone_unlocked(data: dict, zone: str) -> tuple[bool, str]:
    info = fd.ZONES[zone]
    level, _rest, _need = fish_level(int(data.get("xp", 0)))
    caught = int(data.get("caught", 0))
    if level >= info["level"] and caught >= info["caught"]:
        return True, ""
    return False, (f"Cần cấp câu cá {info['level']} (đang {level}) và "
                   f"{info['caught']} lần câu (đang {caught}).")


def fishing_weather(now: float) -> dict:
    """Thời tiết đổi mỗi 3 giờ (deterministic) + giờ vàng 18-20h VN."""
    from datetime import datetime, timezone, timedelta
    vn = datetime.fromtimestamp(now, timezone(timedelta(hours=7)))
    block = int(now // (3 * 3600))
    kinds = [
        ("nang", "Nắng đẹp", 1.0, 1.0),
        ("mua", "Mưa rào", 1.5, 1.2),
        ("suong", "Sương sớm", 1.3, 1.5),
        ("gio", "Gió biển", 1.2, 1.0),
        ("trang", "Trăng sáng", 1.6, 2.0),
        ("binh_thuong", "Trời yên", 1.0, 1.0),
    ]
    key, label, rare, shiny = kinds[block % len(kinds)]
    golden = 18 <= vn.hour < 20
    if golden:
        label += " • Giờ vàng"
        rare *= 1.8
        shiny *= 1.5
    return {"key": key, "label": label, "rare": rare,
            "shiny": shiny, "golden": golden}


def _daily_quests(day: str) -> list[dict]:
    """3 nhiệm vụ ngày dễ cho người mới, không bắt săn thần thoại."""
    seed = sum(day.encode())
    pool = [
        {"id": "catch10", "label": "Câu 10 lần", "target": 10,
         "metric": "catch", "reward": 300},
        {"id": "catch20", "label": "Câu 20 lần", "target": 20,
         "metric": "catch", "reward": 650},
        {"id": "rare3", "label": "Bắt 3 cá Hiếm trở lên", "target": 3,
         "metric": "rare", "reward": 500},
        {"id": "species5", "label": "Bắt 5 loài khác nhau", "target": 5,
         "metric": "species", "reward": 550},
        {"id": "sell500", "label": "Bán cá được 500 $", "target": 500,
         "metric": "sell", "reward": 350},
        {"id": "combo5", "label": "Đạt chuỗi câu x5", "target": 5,
         "metric": "combo", "reward": 450},
    ]
    picked = [pool[seed % len(pool)], pool[(seed + 2) % len(pool)],
              pool[(seed + 4) % len(pool)]]
    # Tránh trùng metric khó hiểu: giữ nguyên 3 cái, id duy nhất theo ngày.
    return [dict(q, progress=0, claimed=False, species=[])
            for q in picked]


def fish_quests(data: dict, now: float) -> list[dict]:
    from datetime import datetime, timezone, timedelta
    day = datetime.fromtimestamp(
        now, timezone(timedelta(hours=7))).date().isoformat()
    quest = data.setdefault("quest", {})
    if quest.get("day") != day:
        quest.clear()
        quest.update({"day": day, "items": _daily_quests(day)})
    return quest["items"]


def _quest_progress(data: dict, now: float, metric: str, amount=1,
                    kind=None):
    for q in fish_quests(data, now):
        if q["claimed"] or q["metric"] != metric:
            continue
        if metric == "species":
            if kind and kind not in q["species"]:
                q["species"].append(kind)
            q["progress"] = len(q["species"])
        elif metric == "combo":
            q["progress"] = max(q["progress"], amount)
        else:
            q["progress"] = min(q["target"], q["progress"] + amount)


def claim_fish_quest(user: dict, index: int, now: float):
    data = fish_of(user)
    items = fish_quests(data, now)
    if not (0 <= index < len(items)):
        return None, "Không có nhiệm vụ này."
    q = items[index]
    if q["claimed"]:
        return None, "Nhiệm vụ này nhận thưởng rồi."
    if q["progress"] < q["target"]:
        return None, (f"Chưa xong: {q['progress']}/{q['target']} — "
                      f"{q['label']}.")
    q["claimed"] = True
    add_gold(user, q["reward"])
    return q, None


def claim_free_bait(user: dict, now: float):
    data = fish_of(user)
    wait = fd.FREE_BAIT_CD - (now - float(data.get("free_bait_at", 0)))
    if wait > 0 and data.get("free_bait_at"):
        return None, f"Mồi miễn phí hồi sau {int(wait // 60) + 1} phút nữa."
    data["free_bait_at"] = now
    data["baits"][fd.FREE_BAIT] = \
        int(data["baits"].get(fd.FREE_BAIT, 0)) + fd.FREE_BAIT_QTY
    return fd.FREE_BAIT_QTY, None


def buy_bait(user: dict, bait: str, qty: int):
    data = fish_of(user)
    if bait not in BAITS or qty <= 0:
        return "Mồi không hợp lệ."
    cost = BAITS[bait]["price"] * qty
    if gold_of(user) < cost:
        return f"Không đủ $: cần {cost:,}, cậu có {gold_of(user):,}."
    add_gold(user, -cost)
    data["baits"][bait] = int(data["baits"].get(bait, 0)) + qty
    return None


def buy_rod(user: dict, rod: str):
    data = fish_of(user)
    if rod not in RODS:
        return "Không có cần này."
    if rod not in data["rods"]:
        price = RODS[rod]["price"]
        scales = int(RODS[rod].get("scales", 0))
        if gold_of(user) < price:
            return f"Không đủ $: cần {price:,}, cậu có {gold_of(user):,}."
        if int(data.get("scales", 0)) < scales:
            return (f"Chưa đủ vảy ngọc: cần {scales:,}, cậu có "
                    f"{int(data.get('scales', 0)):,}. Thả cá trong "
                    "Túi cá để lấy thêm nhé.")
        add_gold(user, -price)
        data["scales"] = int(data.get("scales", 0)) - scales
        data["rods"].append(rod)
    data["rod"] = rod
    return None


def seasonal_fish(now: float) -> dict:
    """Cá đang mùa tuần này: một họ cá ở một khu, chọn cố định theo
    tuần (thứ Hai giờ VN) nên cả server thấy giống nhau."""
    from datetime import date
    week = fish_week_key(now)
    pairs = []
    seen = set()
    for slug, label, zone, family, *_rest in fd.BASES:
        if (zone, family) not in seen:
            seen.add((zone, family))
            pairs.append((zone, family, label))
    zone, family, label = pairs[date.fromisoformat(week).toordinal()
                                % len(pairs)]
    return {"week": week, "zone": zone, "family": family,
            "label": label, "zone_label": fd.ZONES[zone]["label"]}


WEEKLY_QUESTS = [
    {"id": "wcatch100", "label": "Câu 100 lần trong tuần",
     "target": 100, "metric": "catch", "reward": 100},
    {"id": "wtreasure3", "label": "Mở 3 rương kho báu trong tuần",
     "target": 3, "metric": "treasure", "reward": 150},
    {"id": "wrelease20", "label": "Thả 20 cá lấy vảy trong tuần",
     "target": 20, "metric": "release", "reward": 100},
]


def fish_weekly_quests(data: dict, now: float) -> list[dict]:
    """3 nhiệm vụ tuần cố định, reset thứ Hai giờ VN, thưởng vảy
    ngọc. Không thay nhiệm vụ ngày."""
    week = fish_week_key(now)
    quest = data.setdefault("quest_week", {})
    if quest.get("week") != week:
        quest.clear()
        quest.update({"week": week, "items": [
            dict(q, progress=0, claimed=False)
            for q in WEEKLY_QUESTS[:3]]})
    return quest["items"]


def _weekly_quest_progress(data: dict, now: float, metric: str,
                           amount=1):
    for q in fish_weekly_quests(data, now):
        if not q["claimed"] and q["metric"] == metric:
            q["progress"] = min(q["target"], q["progress"] + amount)


def claim_fish_weekly_quest(user: dict, index: int, now: float):
    data = fish_of(user)
    items = fish_weekly_quests(data, now)
    if not (0 <= index < len(items)):
        return None, "Không có nhiệm vụ tuần này."
    q = items[index]
    if q["claimed"]:
        return None, "Nhiệm vụ tuần này nhận thưởng rồi."
    if q["progress"] < q["target"]:
        return None, (f"Chưa xong: {q['progress']}/{q['target']} — "
                      f"{q['label']}.")
    q["claimed"] = True
    data["scales"] = int(data.get("scales", 0)) + q["reward"]
    return q, None


def _pick_rarity(data, zone, boost, rng, beginner=False):
    weights = list(fd.ZONES[zone]["weights"])
    import math
    factor = 1 + 0.35 * math.log2(max(1.0, boost))
    weights = [weights[0] / factor] + [w * factor for w in weights[1:]]
    if beginner:
        # 5 lần đầu: không rác thần thoại khó hiểu, chủ yếu Thường/Hiếm,
        # lần 5 tặng một cá Hiếm cho vui.
        weights = [82, 17, 1, 0, 0]
    if int(data.get("pity_legend", 0)) >= fd.PITY_LEGEND:
        weights = [0, 0, 0, 82, 18]
    elif int(data.get("pity_rare", 0)) >= fd.PITY_RARE:
        weights = [0, 0, 78, 19, 3]
    # Bậc không có loài ở khu này thì dồn xuống bậc gần nhất có loài.
    for i in range(5):
        if weights[i] and not fd.zone_species(zone, fd.RARITIES[i][0]):
            for j in range(i - 1, -1, -1):
                if fd.zone_species(zone, fd.RARITIES[j][0]):
                    weights[j] += weights[i]
                    break
            weights[i] = 0
    return rng.choices(range(5), weights=weights)[0]


def catch_fish_v2(user: dict, now: float, rng=None,
                  golden_event: bool = False):
    """Câu một lần. Trả (kết quả dict | None, lỗi | None).

    Tiền/mồi/kết quả chốt ngay trong hàm này (caller lưu store trước
    animation) nên restart/bấm đôi không trả đôi. Người mới 5 lần đầu
    chắc chắn có cá, không mất gì ngoài 1 mồi thường rẻ/miễn phí.
    """
    rng = rng or random
    data = fish_of(user)
    zone = data["zone"]
    unlocked, why = zone_unlocked(data, zone)
    if not unlocked:
        data["zone"] = "ao_lang"
        zone = "ao_lang"
    rod = RODS[data["rod"]]
    wait = rod["cd"] - (now - float(data.get("last", 0)))
    if wait > 0 and data.get("last"):
        return None, f"Cần đang nghỉ, chờ {int(wait) + 1} giây nữa nhé."
    bait_key = data["bait"]
    if int(data["baits"].get(bait_key, 0)) <= 0:
        if int(data["baits"].get(fd.FREE_BAIT, 0)) > 0:
            bait_key = data["bait"] = fd.FREE_BAIT
        else:
            return None, ("Hết mồi rồi. Bấm **Nhận mồi miễn phí** "
                          "hoặc vào Shop mua mồi nhé.")
    bait = BAITS[bait_key]
    weather = fishing_weather(now)
    beginner = int(data.get("caught", 0)) < 5
    data["baits"][bait_key] -= 1
    data["last"] = now
    # Bùa cá hiếm: +3% tỉ lệ cá hiếm mỗi cấp, nhân vào boost sẵn có.
    luck = int(data["upgrades"].get("luck", 0))
    boost = rod["rare"] * bait["rare"] * weather["rare"] \
        * (1 + 0.03 * luck)
    if rod.get("effect") == "night" and weather["golden"]:
        boost *= 1.8  # Cần đêm: giờ vàng cá hiếm dễ cắn hơn hẳn
    rarity_i = _pick_rarity(data, zone, boost, rng, beginner)
    if beginner and int(data.get("caught", 0)) == 4:
        rarity_i = 1
    pool = fd.zone_species(zone, fd.RARITIES[rarity_i][0])
    season = seasonal_fish(now)
    in_season_zone = season["zone"] == zone
    # Cá đang mùa: họ cá của tuần dễ gặp gấp 3 trong khu của nó,
    # tỉ lệ bậc tổng thể giữ nguyên.
    pool_weights = [FISH[k]["w"] * (3 if in_season_zone
                                    and FISH[k]["family"]
                                    == season["family"] else 1)
                    for k in pool]
    kind = rng.choices(pool, weights=pool_weights)[0]
    sp = FISH[kind]
    is_season = in_season_zone and sp["family"] == season["family"]
    cm_lo, cm_hi = sp["cm"]
    cm = round(rng.triangular(cm_lo, cm_hi, (cm_lo + cm_hi) / 2), 1)
    if rod.get("effect") == "size":
        cm = round(cm * 1.2, 1)  # Cần cá to: dài hơn 20%
    size_factor = 0.75 + 0.85 * ((cm - cm_lo) / max(1, cm_hi - cm_lo))
    # Bùa SHINY: +10% tỉ lệ SHINY tương đối mỗi cấp.
    shiny_charm = int(data["upgrades"].get("shiny", 0))
    shiny = rng.random() < fd.SHINY_RATE * bait["shiny"] \
        * weather["shiny"] * (1 + 0.10 * shiny_charm) \
        * (2 if rod.get("effect") == "shiny" else 1)
    # Đột biến: cá đặc biệt bán đắt hơn, không đi cùng SHINY.
    mutation = None
    if not shiny and rng.random() < fd.MUTATION_RATE:
        mutation = rng.choice(list(fd.MUTATIONS))
    mut_mult = fd.MUTATIONS[mutation][1] if mutation else 1
    value = max(1, int(round(sp["sell"] * size_factor
                             * (5 if shiny else 1) * mut_mult)))
    # Combo: câu tiếp trong 2 phút thì chuỗi tăng, mỗi mốc 5 tặng
    # bonus nhỏ có trần, không farm vô hạn.
    if now - float(data.get("combo_at", 0)) <= 120:
        data["combo"] = int(data.get("combo", 0)) + 1
    else:
        data["combo"] = 1
    data["combo_at"] = now
    combo_bonus = 0
    if data["combo"] % 5 == 0:
        combo_bonus = min(250, 25 * data["combo"])
        add_gold(user, combo_bonus)
    data["caught"] = int(data.get("caught", 0)) + 1
    if beginner:
        data["tutorial"] = int(data.get("tutorial", 0)) + 1
    xp_gain = fd.RARITIES[rarity_i][2] + (20 if shiny else 0)
    if rod.get("effect") == "xp":
        xp_gain *= 2  # Cần học việc
    old_level = fish_level(int(data.get("xp", 0)))[0]
    data["xp"] = int(data.get("xp", 0)) + xp_gain
    new_level = fish_level(data["xp"])[0]
    data["collection"][kind] = int(data["collection"].get(kind, 0)) + 1
    is_new_species = data["collection"][kind] == 1
    record = data["records"].get(kind)
    is_record = record is None or cm > float(record.get("cm", 0))
    if is_record:
        data["records"][kind] = {"cm": cm, "value": value,
                                 "shiny": bool(shiny),
                                 "mutation": mutation}
    best = data.get("best")
    if best is None or value > int(best.get("value", 0)):
        data["best"] = {"kind": kind, "cm": cm, "value": value,
                        "shiny": bool(shiny), "mutation": mutation}
    # Mốc album: đạt mốc loài mới thì thưởng $ + danh hiệu đúng một
    # lần (người cũ đã nhiều loài nhận bù các mốc chưa nhận).
    milestones_hit = []
    claimed = set(data.get("milestones") or [])
    for count, reward, title in fd.MILESTONES:
        if len(data["collection"]) >= count and count not in claimed:
            claimed.add(count)
            add_gold(user, reward)
            milestones_hit.append({"count": count, "reward": reward,
                                   "title": title})
    data["milestones"] = sorted(claimed)
    if rarity_i >= 2:
        data["pity_rare"] = 0
    else:
        data["pity_rare"] = int(data.get("pity_rare", 0)) + 1
    if rarity_i >= 3:
        data["pity_legend"] = 0
    else:
        data["pity_legend"] = int(data.get("pity_legend", 0)) + 1
    # Tự bán theo bậc đã chọn; túi đầy thì bán luôn để không kẹt.
    tier = data.get("autosell_tier", "all")
    autosell = bool(data.get("autosell")) and (
        tier == "all" or rarity_i <= fd.RARITY_INDEX.get(tier, 0))
    bag_full = len(data["bag_items"]) >= fish_bag_max(data)
    sold = autosell or bag_full
    golden_bonus = 0
    if golden_event:
        golden_bonus = fd.GOLDEN_BONUS
        add_gold(user, golden_bonus)
    if sold:
        add_gold(user, value)
        _quest_progress(data, now, "sell", value)
    else:
        data["bag_items"].append({"kind": kind, "cm": cm,
                                  "shiny": bool(shiny), "value": value,
                                  "mutation": mutation})
        _sync_bag(data)
    # Rương kho báu 2%: vảy ngọc + $ nhỏ có trần ~2x EV khu đang câu
    # (trung bình ~1x EV nên chỉ cộng ~2% EV), 20% kèm gói mồi.
    treasure = None
    if rng.random() < fd.TREASURE_RATE * (
            2 if rod.get("effect") == "treasure" else 1):
        cap = max(10, int(2 * fd.expected_value(zone)))
        treasure = {"scales": rng.randint(1, 5),
                    "gold": rng.randint(1, cap), "cap": cap,
                    "bait": None, "bait_qty": 0}
        if rng.random() < fd.TREASURE_BAIT_RATE:
            treasure["bait"] = rng.choice(list(BAITS))
            treasure["bait_qty"] = fd.TREASURE_BAIT_QTY
            data["baits"][treasure["bait"]] = int(
                data["baits"].get(treasure["bait"], 0)) \
                + treasure["bait_qty"]
        data["scales"] = int(data.get("scales", 0)) \
            + treasure["scales"]
        add_gold(user, treasure["gold"])
    _quest_progress(data, now, "catch", 1)
    _weekly_quest_progress(data, now, "catch", 1)
    if treasure:
        _weekly_quest_progress(data, now, "treasure", 1)
    if rarity_i >= 1:
        _quest_progress(data, now, "rare", 1)
    _quest_progress(data, now, "species", 1, kind)
    _quest_progress(data, now, "combo", int(data["combo"]))
    return {
        "kind": kind, "cm": cm, "shiny": bool(shiny), "value": value,
        "mutation": mutation,
        "points": round(weekly_points(
            sp["rarity"], cm, cm_lo, cm_hi, bool(shiny), mutation)
            * (2 if is_season else 1)
            * (1.5 if rod.get("effect") == "points" else 1)),
        "season": is_season,
        "treasure": treasure, "milestones": milestones_hit,
        "scales": int(data.get("scales", 0)),
        "sold": sold, "bag_full": bag_full, "xp": xp_gain,
        "level": new_level, "level_up": new_level > old_level,
        "combo": int(data["combo"]), "combo_bonus": combo_bonus,
        "golden_bonus": golden_bonus, "weather": weather,
        "beginner": beginner, "is_new": is_new_species,
        "is_record": is_record, "zone": zone, "bait": bait_key,
        "collection": len(data["collection"]),
    }, None


def catch_fish(user: dict, now: float, rng=None):
    """Tương thích lệnh/test cũ: (loại cá, lỗi)."""
    result, error = catch_fish_v2(user, now, rng)
    return (result["kind"] if result else None), error


def sell_fish(user: dict, kind: str | None = None,
              max_rarity: str | None = None, now: float = 0) -> int:
    """Bán cá trong túi, né cá khóa. Lọc theo loài hoặc bậc tối đa."""
    data = fish_of(user)
    locked = set(data.get("locked", []))
    keep, total = [], 0
    for item in data["bag_items"]:
        k = item["kind"]
        sellable = k not in locked and (kind is None or k == kind) and (
            max_rarity is None
            or fd.RARITY_INDEX[FISH[k]["rarity"]]
            <= fd.RARITY_INDEX[max_rarity])
        if sellable:
            total += int(item.get("value", FISH[k]["sell"]))
        else:
            keep.append(item)
    data["bag_items"] = keep
    _sync_bag(data)
    if total:
        add_gold(user, total)
        if now:
            _quest_progress(data, now, "sell", total)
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
    # Lấy con rẻ nhất của loài vào đội, giữ con to/shiny trong túi.
    candidates = [i for i in data["bag_items"] if i["kind"] == kind]
    data["bag_items"].remove(min(candidates, key=lambda i: i["value"]))
    _sync_bag(data)
    data["army"].append(kind)
    return None


def army_remove(user: dict, kind: str) -> str | None:
    data = fish_of(user)
    if kind not in data["army"]:
        return "Cá này không ở trong đội."
    data["army"].remove(kind)
    data["bag_items"].append({"kind": kind, "cm": FISH[kind]["cm"][0],
                              "shiny": False, "value": FISH[kind]["sell"]})
    _sync_bag(data)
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
    element, weak, resist = rng.choice((
        ("Fire", "Water", "Fire"), ("Water", "Lightning", "Water"),
        ("Earth", "Wind", "Earth"), ("Wind", "Fire", "Wind")))
    return {"week": week_key(now), "name": rng.choice(BOSS_NAMES),
            "hp": hp, "max_hp": hp, "damage": {}, "killed_by": None,
            "atk": rng.randint(300, 600), "def": rng.randint(100, 250),
            "element": element, "weak": weak, "resist": resist,
            "reward_pool": rng.randint(1_000_000, 5_000_000)}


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
# CSBĐ1: dân nhận từ khóa chính, gián điệp nhận từ gần giống (kiểu
# "người lạ" cầm từ lệch) — thảo luận để tìm người cầm từ khác.
SPY_KEYWORD_PAIRS = (
    ("bãi biển", "bể bơi"), ("cà phê", "trà sữa"), ("máy bay", "tàu hỏa"),
    ("bệnh viện", "phòng khám"), ("trường học", "thư viện"),
    ("chợ đêm", "siêu thị"), ("rạp chiếu phim", "nhà hát"),
    ("khách sạn", "homestay"), ("sở thú", "công viên"),
    ("phòng gym", "sân bóng"), ("tàu ngầm", "thuyền buồm"),
    ("casino", "quán game"), ("nhà hàng", "quán ăn"),
    ("sân bay", "bến xe"), ("núi", "đồi"), ("sông", "hồ"),
    ("mèo", "hổ"), ("xe máy", "xe đạp"), ("điện thoại", "máy tính bảng"),
    ("bánh mì", "bánh bao"),
)
# 3 chế độ đúng mẫu Neko/Kitsune:
# - classic: tối đa 12, 1 gián điệp không biết địa điểm, hỏi 5p -> vote.
# - csbd1: từ khóa gần giống, 1 gián điệp, thảo luận 5p -> vote 1 vòng.
# - csbd2: tối đa 10, nhiều gián điệp theo số người, 7-8 vòng
#   (1p thảo luận + 1p vote loại 1 người mỗi vòng).
SPY_MODES = {
    "classic": {"label": "Cổ Điển", "min": 3, "max": 12,
                "discuss": 5 * 60, "vote": 60, "rounds": 1},
    "csbd1": {"label": "CSBĐ 1 (1 Vòng)", "min": 3, "max": 12,
              "discuss": 5 * 60, "vote": 60, "rounds": 1},
    "csbd2": {"label": "CSBĐ 2 (Nhiều Vòng)", "min": 4, "max": 10,
              "discuss": 60, "vote": 60, "rounds": 8},
}
SPY_SECONDS = SPY_MODES["classic"]["discuss"]


def spy_spy_count(mode: str, players: int) -> int:
    """Số gián điệp: CSBĐ2 4-5 người:1, 6-7:2, 8-10:3; còn lại 1."""
    if mode != "csbd2":
        return 1
    if players <= 5:
        return 1
    if players <= 7:
        return 2
    return 3


def spy_rounds(mode: str, players: int) -> int:
    """CSBĐ2 chơi 7 vòng khi ít người, 8 vòng khi từ 8 người."""
    if mode != "csbd2":
        return 1
    return 8 if players >= 8 else 7


def spy_assign(player_ids: list[int], rng=None) -> tuple[int, str]:
    rng = rng or random
    return rng.choice(player_ids), rng.choice(SPY_PLACES)


def spy_assign_mode(player_ids: list[int], mode: str = "classic",
                    rng=None) -> dict:
    """Chia vai theo chế độ. ``spies`` là danh sách gián điệp (``spy``
    giữ gián điệp đầu tiên cho code cũ); CSBĐ1 kèm cặp từ khóa."""
    rng = rng or random
    mode = mode if mode in SPY_MODES else "classic"
    cfg = SPY_MODES[mode]
    ids = list(player_ids)
    rng.shuffle(ids)
    spies = ids[:spy_spy_count(mode, len(ids))]
    keyword, spy_keyword = rng.choice(SPY_KEYWORD_PAIRS)
    return {"spy": spies[0], "spies": spies, "accomplice": None,
            "place": rng.choice(SPY_PLACES),
            "keyword": keyword, "spy_keyword": spy_keyword,
            "mode": mode, "seconds": cfg["discuss"],
            "discuss": cfg["discuss"], "vote_seconds": cfg["vote"],
            "rounds": spy_rounds(mode, len(ids)),
            "max_players": cfg["max"]}


def spy_tally(votes: dict, alive: list) -> int | None:
    """Người nhiều phiếu nhất trong vòng vote; hòa/không phiếu -> None."""
    counts: dict[int, int] = {}
    for voter, target in votes.items():
        if voter in alive and target in alive:
            counts[target] = counts.get(target, 0) + 1
    if not counts:
        return None
    top = max(counts.values())
    winners = [u for u, c in counts.items() if c == top]
    return winners[0] if len(winners) == 1 else None


# -- Mines kiểu OwO (lưới 3x3, cash out bất cứ lúc nào) ----------------------
MINE_SIZE = 3           # lưới 3x3 = 9 ô như OwO
MINE_CELLS = MINE_SIZE * MINE_SIZE
MINE_MAX = MINE_CELLS - 1
MINE_HOUSE_EDGE = 0.94  # nhà ăn 6%, khớp hệ số video OwO


def mine_new(bet: int, mines: int, rng=None) -> dict:
    rng = rng or random
    cells = rng.sample(range(MINE_CELLS), mines)
    return {"v": 2, "bet": bet, "mines": sorted(cells), "opened": [],
            "done": False, "result": None, "payout": 0}


def mine_multiplier(mines: int, opened: int) -> float:
    """Hệ số nhận về gồm vốn sau ``opened`` ô an toàn.

    C(9,k)/C(9-mines,k)*0.94 — 3 bom: k=1 -> 1.41x, k=2 -> 2.26x,
    k=3 -> 3.95x, k=4 -> 7.90x đúng video OwO. Chưa mở ô nào thì
    Cash Out = 0 (0.00x) như OwO.
    """
    if opened <= 0:
        return 0.0
    return comb(MINE_CELLS, opened) / comb(MINE_CELLS - mines,
                                           opened) * MINE_HOUSE_EDGE


def mine_payout(bet: int, mines: int, opened: int) -> int:
    """Tiền nhận khi cash out, làm tròn xuống (225,599 ở k=2 cược
    100k/3 bom như video, do float 225599.999...)."""
    return int(bet * mine_multiplier(mines, opened))


def mine_cashout(game: dict) -> int:
    return mine_payout(game["bet"], len(game["mines"]),
                       len(game["opened"]))


def mine_next(game: dict):
    """(tiền, hệ số) nếu mở thêm 1 ô an toàn; hết ô an toàn -> None."""
    opened = len(game["opened"])
    if opened >= MINE_CELLS - len(game["mines"]):
        return None
    return (mine_payout(game["bet"], len(game["mines"]), opened + 1),
            mine_multiplier(len(game["mines"]), opened + 1))


def mine_open(game: dict, cell: int) -> str:
    """'boom' | 'safe' | 'done'. Mở hết ô an toàn thì done=True
    (cog tự cash out); trúng bom done=True, payout 0."""
    if game["done"] or cell in game["opened"]:
        return "done"
    if cell in game["mines"]:
        game["done"] = True
        game["result"] = "boom"
        game["boom_cell"] = cell
        return "boom"
    game["opened"].append(cell)
    if len(game["opened"]) >= MINE_CELLS - len(game["mines"]):
        game["done"] = True
        game["result"] = "cashed"
        game["payout"] = mine_cashout(game)
    return "safe"


# -- Mèo Nổ (Exploding Kittens, kênh neko・bùm) --------------------------------
EK_MIN, EK_MAX, EK_LOBBY_SECONDS = 2, 10, 120
EK_TURN_SECONDS = 60        # mỗi lượt 60 giây, hết giờ tự rút (AFK)
EK_NOPE_SECONDS = 10        # cửa sổ chờ Nope sau khi đánh bài
EK_SURRENDER_PENALTY = 2_000
EK_BAN_SECONDS = 5 * 60     # bỏ cuộc cấm chơi 5 phút
EK_CARDS = {
    "meo_no": "Mèo Nổ",
    "go_bom": "Gỡ Bom",
    "xem_truoc": "Xem Trước (See the Future)",
    "bo_luot": "Bỏ Lượt (Skip)",
    "xao_bai": "Xáo Bài (Shuffle)",
    "tan_cong": "Tấn Công (Attack)",
    "favor": "Xin Lá (Favor)",
    "nope": "Chặn (Nope)",
    "meo_dua": "Mèo Dưa Hấu",
    "meo_taco": "Mèo Taco",
    "meo_khoai": "Mèo Khoai Tây",
    "meo_cau_vong": "Mèo Cầu Vồng",
    "meo_rieng": "Mèo Sầu Riêng",
    "meo": "Mèo Thường",  # ván cũ còn lá này thì vẫn hiển thị được
}
EK_CATS = ("meo_dua", "meo_taco", "meo_khoai", "meo_cau_vong", "meo_rieng")
EK_PLAYABLE = ("xem_truoc", "bo_luot", "xao_bai", "tan_cong", "favor")
EK_TARGETED = ("favor",)  # + combo 2 mèo giống nhau


def ek_new(player_ids: list[int], rng=None, now: float | None = None) -> dict:
    """Ván Mèo Nổ: mỗi người 4 bài + 1 Gỡ Bom, bộ bài có (n-1) Mèo Nổ.

    State thuần dict/list (id dạng str trong hands/stats) để test được.
    ``turn`` là index trong ``alive``, ``direction`` hướng vòng (+1),
    ``turns_left`` số lượt rút còn nợ (Tấn Công cộng dồn 2/4),
    ``pending`` là bài đang chờ cửa sổ Nope, ``log`` hành động gần đây,
    ``stats`` rút/lượt từng người cho bảng kết thúc.
    """
    rng = rng or random
    players = list(player_ids)
    deck = (["xem_truoc"] * 5 + ["bo_luot"] * 5 + ["xao_bai"] * 4
            + ["tan_cong"] * 4 + ["favor"] * 4 + ["nope"] * 5
            + [cat for cat in EK_CATS for _ in range(4)]
            + ["go_bom"] * 2)
    rng.shuffle(deck)
    hands = {}
    for uid in players:
        hands[str(uid)] = [deck.pop() for _ in range(4)] + ["go_bom"]
    deck += ["meo_no"] * (len(players) - 1)
    rng.shuffle(deck)
    return {"players": players, "alive": list(players), "hands": hands,
            "deck": deck, "discard": [], "turn": 0, "direction": 1,
            "turns_left": 1, "winner": None, "pending": None,
            "log": [], "surrendered": [], "afk": [],
            "started_at": now if now is not None else time.time(),
            "stats": {str(uid): {"draws": 0, "turns": 0}
                      for uid in players}}


def ek_current(state: dict):
    if state.get("winner") is not None or not state["alive"]:
        return None
    return state["alive"][state["turn"] % len(state["alive"])]


def _ek_log(state: dict, text: str) -> None:
    state.setdefault("log", []).append(text)
    del state["log"][:-8]


def _ek_next_index(state: dict, idx: int) -> int:
    return (idx + state.get("direction", 1)) % len(state["alive"])


def _ek_advance(state: dict, next_turns: int | None = None) -> None:
    """Kết thúc 1 lượt rút: còn nợ lượt thì cùng người đi tiếp, hết nợ
    thì chuyển người kế theo hướng vòng. ``next_turns`` ép số lượt rút
    người kế phải chịu (Tấn Công 2/4)."""
    if next_turns is None and state["turns_left"] > 1:
        state["turns_left"] -= 1
        return
    state["turn"] = _ek_next_index(state, state["turn"])
    state["turns_left"] = next_turns if next_turns is not None else 1
    current = ek_current(state)
    if current is not None:
        stats = state.setdefault("stats", {}).setdefault(
            str(current), {"draws": 0, "turns": 0})
        stats["turns"] += 1


def ek_declare(state: dict, uid, card: str, target=None):
    """Tuyên bố đánh bài -> vào cửa sổ chờ Nope, chưa áp hiệu ứng.

    ``card`` là lá hành động, hoặc 1 loại mèo khi đánh combo 2 lá giống
    nhau cướp lá ngẫu nhiên của ``target``. Trả lỗi hoặc None.
    """
    if state.get("winner") is not None:
        return "Ván kết thúc rồi."
    if state.get("pending"):
        return "Đang chờ Nope cho lá trước, chờ chút đã."
    if ek_current(state) != uid:
        return "Chưa tới lượt cậu."
    hand = state["hands"].get(str(uid), [])
    combo = card in EK_CATS
    if combo:
        if hand.count(card) < 2:
            return f"Cần 2 lá {EK_CARDS[card]} giống nhau mới cướp được."
        cards = [card, card]
    elif card in EK_PLAYABLE:
        if card not in hand:
            return f"Cậu không có lá {EK_CARDS[card]}."
        cards = [card]
    else:
        return "Lá này không đánh được."
    if combo or card in EK_TARGETED:
        if target is None or target == uid or target not in state["alive"]:
            return "Chọn một người còn sống khác để nhắm vào nhé."
        if not state["hands"].get(str(target)):
            return "Người đó hết bài rồi, chọn người khác nhé."
    for c in cards:
        hand.remove(c)
    state["pending"] = {"actor": uid, "card": card, "cards": cards,
                        "target": target, "combo": combo,
                        "nopes": 0, "last_nope_by": None}
    _ek_log(state, f"<@{uid}> đánh {EK_CARDS[card]}"
            + (" x2 (combo cướp lá)" if combo else "")
            + (f" → <@{target}>" if target else "")
            + ", chờ Nope...")
    return None


def ek_nope(state: dict, uid):
    """Đánh Nope chặn lá đang chờ; Nope chồng Nope thì hiệu ứng sống lại.

    Ai còn sống cũng Nope được trừ người vừa Nope ngay trước (không tự
    chồng lên chính mình). Trả lỗi hoặc None.
    """
    pending = state.get("pending")
    if not pending:
        return "Không có lá nào đang chờ để chặn."
    if uid not in state["alive"]:
        return "Cậu không còn trong ván."
    if pending.get("last_nope_by") == uid:
        return "Cậu vừa Nope rồi, chờ người khác chồng Nope đã."
    hand = state["hands"].get(str(uid), [])
    if "nope" not in hand:
        return "Cậu không có lá Chặn (Nope)."
    hand.remove("nope")
    state["discard"].append("nope")
    pending["nopes"] += 1
    pending["last_nope_by"] = uid
    _ek_log(state, f"<@{uid}> đánh Nope (x{pending['nopes']})!")
    return None


def ek_resolve_pending(state: dict, rng=None) -> dict | None:
    """Hết cửa sổ Nope: áp hiệu ứng nếu số Nope chẵn, lẻ thì bị chặn.

    Trả dict sự kiện {card, actor, target, blocked, info} — info là
    3 lá trên cùng với Xem Trước, lá cướp được với Favor/combo.
    """
    rng = rng or random
    pending = state.pop("pending", None)
    if not pending:
        return None
    actor, card, target = pending["actor"], pending["card"], pending["target"]
    state["discard"].extend(pending["cards"])
    event = {"card": card, "actor": actor, "target": target,
             "combo": pending["combo"], "blocked": pending["nopes"] % 2 == 1,
             "info": None}
    if event["blocked"]:
        _ek_log(state, f"{EK_CARDS[card]} của <@{actor}> bị Nope chặn!")
        return event
    if pending["combo"] or card == "favor":
        victim_hand = state["hands"].get(str(target), [])
        if victim_hand:
            stolen = victim_hand.pop(rng.randrange(len(victim_hand)))
            state["hands"].setdefault(str(actor), []).append(stolen)
            event["info"] = stolen
            _ek_log(state, f"<@{actor}> cướp 1 lá của <@{target}>.")
        return event
    if card == "xem_truoc":
        event["info"] = list(reversed(state["deck"][-3:]))
        _ek_log(state, f"<@{actor}> xem 3 lá trên cùng.")
    elif card == "xao_bai":
        rng.shuffle(state["deck"])
        _ek_log(state, f"<@{actor}> đã Xáo Bài.")
    elif card == "bo_luot":
        _ek_log(state, f"<@{actor}> Bỏ Lượt, không rút bài.")
        _ek_advance(state)
    elif card == "tan_cong":
        # Người kế chịu gấp đôi số lượt rút mình còn nợ: 1->2, 2->4.
        owed = state["turns_left"] * 2
        _ek_log(state, f"<@{actor}> Tấn Công! Người kế phải rút "
                       f"{owed} lượt.")
        _ek_advance(state, next_turns=owed)
    return event


def ek_play(state: dict, uid, card: str, rng=None, target=None):
    """Đánh bài áp ngay không chờ Nope (giữ cho test/caller cũ).

    Trả (lỗi, info): Xem Trước -> 3 lá trên cùng, Favor/combo -> lá
    cướp được, còn lại None.
    """
    error = ek_declare(state, uid, card, target=target)
    if error:
        return error, None
    event = ek_resolve_pending(state, rng)
    return None, event["info"] if event else None


def ek_draw(state: dict, uid, rng=None) -> tuple[str | None, str | None]:
    """Rút 1 lá kết thúc lượt. Trả (lỗi, sự kiện).

    Sự kiện: 'safe:<card>', 'defused' (gỡ bom, Mèo Nổ nhét lại bộ bài),
    'boom' bị loại, 'win' ván kết thúc sau cú nổ này.
    """
    rng = rng or random
    if state.get("winner") is not None:
        return "Ván kết thúc rồi.", None
    if state.get("pending"):
        return "Đang chờ Nope, chưa rút được.", None
    if ek_current(state) != uid:
        return "Chưa tới lượt cậu.", None
    if not state["deck"]:
        return "Bộ bài hết rồi.", None
    stats = state.setdefault("stats", {}).setdefault(
        str(uid), {"draws": 0, "turns": 0})
    stats["draws"] += 1
    if stats["turns"] == 0:
        stats["turns"] = 1
    card = state["deck"].pop()
    hand = state["hands"].setdefault(str(uid), [])
    if card != "meo_no":
        hand.append(card)
        _ek_log(state, f"<@{uid}> rút 1 lá.")
        _ek_advance(state)
        return None, f"safe:{card}"
    if "go_bom" in hand:
        hand.remove("go_bom")
        state["discard"].append("go_bom")
        state["deck"].insert(rng.randrange(len(state["deck"]) + 1), "meo_no")
        _ek_log(state, f"<@{uid}> rút Mèo Nổ nhưng Gỡ Bom kịp!")
        _ek_advance(state)
        return None, "defused"
    state["discard"].append("meo_no")
    state["discard"].extend(hand)
    state["hands"][str(uid)] = []
    idx = state["alive"].index(uid)
    state["alive"].remove(uid)
    _ek_log(state, f"💥 <@{uid}> rút phải Mèo Nổ, bị loại!")
    if len(state["alive"]) == 1:
        state["winner"] = state["alive"][0]
        return None, "win"
    state["turn"] = idx % len(state["alive"])
    state["turns_left"] = 1
    current = ek_current(state)
    state["stats"].setdefault(str(current),
                              {"draws": 0, "turns": 0})["turns"] += 1
    return None, "boom"


def ek_surrender(state: dict, uid) -> str | None:
    """Bỏ cuộc: rời ván, bài vào chồng bỏ. Phạt $/cấm chơi do cog lo.

    Trả lỗi hoặc None; còn 1 người thì người đó thắng (kể cả 1v1 —
    anti-abuse: không thưởng $, chỉ ghi thống kê).
    """
    if state.get("winner") is not None:
        return "Ván kết thúc rồi."
    if uid not in state["alive"]:
        return "Cậu không còn trong ván."
    pending = state.get("pending")
    if pending and pending["actor"] == uid:
        state["discard"].extend(pending["cards"])
        state["pending"] = None
    was_current = ek_current(state) == uid
    idx = state["alive"].index(uid)
    state["discard"].extend(state["hands"].get(str(uid), []))
    state["hands"][str(uid)] = []
    state["alive"].remove(uid)
    state.setdefault("surrendered", []).append(uid)
    _ek_log(state, f"🏳️ <@{uid}> bỏ cuộc.")
    if len(state["alive"]) == 1:
        state["winner"] = state["alive"][0]
    elif was_current:
        state["turn"] = idx % len(state["alive"])
        state["turns_left"] = 1
        current = ek_current(state)
        state["stats"].setdefault(str(current),
                                  {"draws": 0, "turns": 0})["turns"] += 1
    elif idx < state["turn"]:
        state["turn"] -= 1
    return None


def ek_ban_left(user: dict, now: float) -> int:
    """Giây cấm Mèo Nổ còn lại vì bỏ cuộc (0 = chơi được)."""
    return max(0, int(float(user.get("ek_ban_until", 0)) - now))


def ek_record_stats(user: dict, state: dict, uid) -> None:
    """Cộng thống kê ván vào hồ sơ: ván/thắng/rút/lượt/bỏ cuộc/AFK."""
    record = user.setdefault("ek_stats", {"games": 0, "wins": 0,
                                          "draws": 0, "turns": 0,
                                          "surrenders": 0, "afk": 0})
    mine = state.get("stats", {}).get(str(uid), {})
    record["games"] += 1
    record["wins"] += 1 if state.get("winner") == uid else 0
    record["draws"] += int(mine.get("draws", 0))
    record["turns"] += int(mine.get("turns", 0))
    record["surrenders"] += 1 if uid in state.get("surrendered", []) else 0
    record["afk"] += 1 if uid in state.get("afk", []) else 0


# -- Blackjack --------------------------------------------------------------------
BJ_RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10",
            "J", "Q", "K")
BJ_SUITS = ("♠", "♥", "♦", "♣")
BJ_MAX_BET = 250_000


def bj_deck(rng=None) -> list[str]:
    rng = rng or random
    deck = [f"{rank}{suit}" for suit in BJ_SUITS for rank in BJ_RANKS]
    rng.shuffle(deck)
    return deck


def bj_value(hand: list[str]) -> int:
    """Tổng điểm, Át tính 11 rồi hạ xuống 1 khi quá 21."""
    total, aces = 0, 0
    for card in hand:
        rank = card[:-1]
        if rank == "A":
            aces += 1
            total += 11
        elif rank in ("J", "Q", "K"):
            total += 10
        else:
            total += int(rank)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def bj_is_blackjack(hand: list[str]) -> bool:
    return len(hand) == 2 and bj_value(hand) == 21


def bj_new(bet: int, rng=None, deck: list[str] | None = None) -> dict:
    """Ván mới: chia xen kẽ người/dealer, dealer 1 lá úp (lá đầu)."""
    deck = list(deck) if deck is not None else bj_deck(rng)
    player = [deck.pop(), deck.pop()]
    dealer = [deck.pop(), deck.pop()]
    return {"bet": bet, "deck": deck, "player": player,
            "dealer": dealer, "done": False, "outcome": None}


def bj_hit(game: dict) -> str:
    """Người rút thêm 1 lá; trả 'bust' | '21' | 'ok'."""
    game["player"].append(game["deck"].pop())
    value = bj_value(game["player"])
    return "bust" if value > 21 else "21" if value == 21 else "ok"


def bj_dealer_play(game: dict) -> None:
    """Dealer mở bài, rút tới khi >= 17 (đứng cả soft 17)."""
    while bj_value(game["dealer"]) < 17:
        game["dealer"].append(game["deck"].pop())


def bj_outcome(game: dict) -> str:
    """'blackjack' | 'win' | 'push' | 'lose' theo góc nhìn người chơi.
    Gọi sau khi dealer đã rút xong (trừ blackjack tự nhiên 2 lá đầu)."""
    player, dealer = game["player"], game["dealer"]
    p_bj, d_bj = bj_is_blackjack(player), bj_is_blackjack(dealer)
    if p_bj and d_bj:
        return "push"
    if p_bj:
        return "blackjack"
    if d_bj:
        return "lose"
    p, d = bj_value(player), bj_value(dealer)
    if p > 21:
        return "lose"
    if d > 21 or p > d:
        return "win"
    return "push" if p == d else "lose"


def bj_payout(bet: int, outcome: str) -> int:
    """Nhận về gồm vốn: thắng x2, blackjack x2.5, hòa hoàn vốn."""
    if outcome == "blackjack":
        return bet * 5 // 2
    if outcome == "win":
        return bet * 2
    if outcome == "push":
        return bet
    return 0


# -- Minigame mới: crash / hi-lo / plinko / roulette / đua thú / xóc đĩa --
MINI_MAX_BET = 250_000
MINI_HOUSE_EDGE = 0.94

# Crash: hệ số nhân 1.03 mỗi nhịp 0,5s (x2 sau ~11,7s). Điểm nổ phân
# phối P(nổ >= m) = 0.60/m (qua 1.63x ~36,8%, 2x 30%, 5x 12%, 10x 6%;
# trung vị ~1.2x), giữ 4% nổ ngay ở 1.00x; rút ở m kỳ vọng nhận 0.60
# lần cược.
CRASH_TICK_SECONDS = 0.5
CRASH_GROWTH = 1.03
CRASH_MAX_MULT = 100.0


def crash_point(rng=None) -> float:
    rng = rng or random
    r = rng.random()
    if r < 0.04:
        return 1.0
    point = 0.60 / (1.0 - r)
    return min(CRASH_MAX_MULT, max(1.01, int(point * 100) / 100))


def crash_mult(elapsed: float) -> float:
    """Hệ số hiện tại sau ``elapsed`` giây kể từ lúc bắt đầu."""
    ticks = max(0.0, elapsed) / CRASH_TICK_SECONDS
    return CRASH_GROWTH ** ticks


def crash_payout(bet: int, mult: float) -> int:
    return int(bet * mult)


# Hi-Lo: một bộ bài thật 52 lá cho mỗi ván, lá đã ra không ra lại.
# Xác suất/hệ số tính theo lá còn lại trong bộ (thấy một lá 2 thì
# bằng hạng còn 3/51, không phải 1/13 như random hạng độc lập).
# Bằng hạng là thua; đoán đúng hệ số nhân 0.94 / xác suất thắng.
HILO_RANKS = tuple(range(2, 15))
HILO_SUITS = ("♠", "♥", "♦", "♣")
HILO_RANK_LABELS = {11: "J", 12: "Q", 13: "K", 14: "A"}


def hilo_label(rank: int, suit: str) -> str:
    return f"{HILO_RANK_LABELS.get(rank, rank)}{suit}"


def hilo_deck(rng=None) -> list:
    """Bộ 52 lá đã xáo, mỗi lá [rank, suit] (lưu JSON được)."""
    deck = [[rank, suit] for rank in HILO_RANKS
            for suit in HILO_SUITS]
    (rng or random).shuffle(deck)
    return deck


def hilo_remaining(game: dict) -> list:
    """Lá còn lại của ván. Ván cũ chưa có deck (trước bản 52 lá)
    thì dựng bộ còn lại loại lá hiện tại + lá trước, từ đó không
    trùng lá nữa."""
    deck = game.get("deck")
    if deck is None:
        seen = {(int(game["rank"]), game["suit"])}
        if game.get("prev_rank"):
            seen.add((int(game["prev_rank"]), game["prev_suit"]))
        deck = [[rank, suit] for rank in HILO_RANKS
                for suit in HILO_SUITS
                if (rank, suit) not in seen]
        game["deck"] = deck
    return deck


def hilo_prob(rank: int, choice: str, deck=None) -> float:
    """Xác suất lá sau cao/thấp hơn hẳn ``rank`` (bằng là thua).
    Có deck thì tính theo lá còn lại; không deck là công thức
    cũ /13 chỉ còn cho tương thích/test."""
    if deck is None:
        if choice == "cao":
            return (14 - rank) / 13
        return (rank - 2) / 13
    if not deck:
        return 0.0
    if choice == "cao":
        wins = sum(1 for card in deck if int(card[0]) > rank)
    else:
        wins = sum(1 for card in deck if int(card[0]) < rank)
    return wins / len(deck)


def hilo_step_mult(rank: int, choice: str, deck=None) -> float:
    prob = hilo_prob(rank, choice, deck)
    return MINI_HOUSE_EDGE / prob if prob > 0 else 0.0


def hilo_draw(rng=None, deck=None) -> tuple[int, str]:
    """Rút một lá khỏi deck (không hoàn lại). Không deck thì
    random hạng độc lập kiểu cũ, chỉ dùng tương thích."""
    rng = rng or random
    if deck is not None:
        card = rng.choice(deck)
        deck.remove(card)
        return int(card[0]), card[1]
    return rng.choice(HILO_RANKS), rng.choice(HILO_SUITS)


def hilo_guess(game: dict, choice: str, rng=None) -> bool:
    """Đoán một lượt, sửa game tại chỗ. Hệ số tính theo bộ bài
    còn lại TRƯỚC khi rút; đúng nhân dồn, sai/bằng mất cược."""
    deck = hilo_remaining(game)
    old = int(game["rank"])
    step = hilo_step_mult(old, choice, deck)
    rank, suit = hilo_draw(rng, deck)
    won = rank > old if choice == "cao" else rank < old
    game["prev_rank"], game["prev_suit"] = old, game["suit"]
    game["rank"], game["suit"] = rank, suit
    if not won:
        game["done"] = True
        game["result"] = "lose"
        game["payout"] = 0
        return False
    game["mult"] = min(500.0, game["mult"] * step)
    game["streak"] += 1
    return True


def hilo_payout(game: dict) -> int:
    return int(game["bet"] * game["mult"])


# Plinko: 8 hàng đinh, bóng rẽ trái/phải đều, ô cuối 0..8 hệ số
# kiểu Stake theo spec Kou (kỳ vọng ~0.79).
PLINKO_ROWS = 8
PLINKO_MULTS = (5.6, 2.1, 1.1, 0.6, 0.4, 0.6, 1.1, 2.1, 5.6)


def plinko_path(rng=None) -> list[int]:
    """8 bước 0=trái/1=phải; ô cuối = tổng bước phải."""
    rng = rng or random
    return [rng.randrange(2) for _ in range(PLINKO_ROWS)]


def plinko_payout(bet: int, slot: int) -> int:
    return int(bet * PLINKO_MULTS[slot])


# Roulette châu Âu: 0 xanh, 18 đỏ, 18 đen.
ROULETTE_RED = frozenset(
    (1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36))


def roulette_color(number: int) -> str:
    if number == 0:
        return "xanh"
    return "do" if number in ROULETTE_RED else "den"


def roulette_parse(raw) -> tuple[str, int | None] | None:
    """'đỏ/do/red' -> ('do',None); 'đen' -> ('den',None);
    'xanh/green' -> ('xanh',None) ăn x14; số 0-36 -> ('so', n)
    ăn x36 (kể cả số 0 cược đích danh). Sai -> None."""
    text = str(raw or "").strip().lower()
    if text in ("đỏ", "do", "red", "đo"):
        return "do", None
    if text in ("đen", "den", "black"):
        return "den", None
    if text in ("xanh", "green", "xanh lá"):
        return "xanh", None
    if text.isdigit() and 0 <= int(text) <= 36:
        return "so", int(text)
    return None


def roulette_payout(bet: int, choice: str, pick, number: int) -> int:
    """Nhận về gồm vốn: đỏ/đen x2, xanh (0) x14, số đích danh x36."""
    if choice == "so":
        return bet * 36 if number == pick else 0
    if roulette_color(number) != choice:
        return 0
    return bet * 14 if choice == "xanh" else bet * 2


# Đua thú: 6 con, đường đua 12 ô, mỗi nhịp tiến 0-2 ô đều nhau.
RACE_ANIMALS = ("🐎", "🐇", "🐢", "🦊", "🐼", "🐸")
RACE_NAMES = ("Ngựa", "Thỏ", "Rùa", "Cáo", "Gấu trúc", "Ếch")
RACE_TRACK = 12
RACE_PAYOUT_MULT = 4.5  # 6 con đều nhau, EV 75% (Kou chốt giảm từ x5.4: cược 200k thắng nhận 900k)
RACE_ROOM_SECONDS = 30  # trường đua chung: thời gian nhận cược
RACE_EMOJI_NAMES = ("yan18_horse", "yan19_rabbit", "yan25_rua",
                    "yan25_cao", "yan29_gau_truc", "yan25_ech")


def parse_race_picks(raw):
    """'3', '3 5', '3,5', '3/5' -> [2, 4] (chỉ số 0-based).

    Cược nhiều con cùng lúc như ngoài đời: mỗi số là một vé riêng,
    trùng số chỉ tính một vé. Sai/thiếu/trong ngoài 1-6 -> None.
    """
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)):
        raw = " ".join(str(x) for x in raw)
    tokens = [t for t in re.split(r"[\s,;/+]+",
                                                str(raw).strip()) if t]
    if not tokens:
        return None
    picks = []
    for token in tokens:
        if not token.isdigit():
            return None
        pick = int(token) - 1
        if not 0 <= pick < len(RACE_NAMES):
            return None
        if pick not in picks:
            picks.append(pick)
    return picks


def race_multi_payout(bet_per: int, picks, winner: int) -> int:
    """Nhiều vé cùng một người: chỉ vé con thắng được trả x4.5,
    các vé còn lại mất như thường (mỗi vé EV 75% độc lập)."""
    return int(bet_per * RACE_PAYOUT_MULT) if winner in (picks or ()) else 0


def race_room_results(bets, winner: int) -> dict:
    """Vé trường đua chung -> {user_id: {stake, payout, net}}."""
    results = {}
    for bet in bets or ():
        uid = bet["user_id"]
        amount = int(bet.get("amount", 0) or 0)
        row = results.setdefault(
            uid, {"user_id": uid, "stake": 0, "payout": 0, "net": 0})
        row["stake"] += amount
        if int(bet.get("pick", -1)) == winner:
            row["payout"] += int(amount * RACE_PAYOUT_MULT)
    for row in results.values():
        row["net"] = row["payout"] - row["stake"]
    return results


def race_tick(positions: list[int], rng=None) -> int | None:
    """Một nhịp đua sửa ``positions`` tại chỗ; trả chỉ số con về
    đích (xa nhất, hòa bốc thăm) hoặc None nếu chưa ai tới."""
    rng = rng or random
    for i in range(len(positions)):
        positions[i] += rng.randrange(3)
    best = max(positions)
    if best < RACE_TRACK:
        return None
    return rng.choice([i for i, p in enumerate(positions) if p == best])


def race_payout(bet: int, pick: int, winner: int) -> int:
    return int(bet * RACE_PAYOUT_MULT) if pick == winner else 0


# Xóc đĩa: 4 đồng xu đỏ/trắng. Chẵn/Lẻ 1:1 (nhận x2), 3-1 nhận x3,
# 4-0 nhận x15 theo đúng spec Kou chốt.
XOCDIA_SECONDS = 30
XOCDIA_CHOICES = ("chan", "le", "do3", "trang3", "do4", "trang4")
XOCDIA_LABELS = {"chan": "Chẵn", "le": "Lẻ", "do3": "3 Đỏ",
                 "trang3": "3 Trắng", "do4": "4 Đỏ", "trang4": "4 Trắng"}


def xocdia_payout(choice: str, amount: int, reds: int) -> int:
    """Nhận về gồm vốn theo số đồng đỏ ``reds`` (0..4)."""
    if choice == "chan":
        return amount * 2 if reds % 2 == 0 else 0
    if choice == "le":
        return amount * 2 if reds % 2 == 1 else 0
    if choice == "do3":
        return amount * 3 if reds == 3 else 0
    if choice == "trang3":
        return amount * 3 if reds == 1 else 0
    if choice == "do4":
        return amount * 15 if reds == 4 else 0
    if choice == "trang4":
        return amount * 15 if reds == 0 else 0
    return 0


# Caro PvP/đấu bot: bàn 5x5, 4 quân liên tiếp ngang/dọc/chéo là thắng.
# Cược tùy chọn 0 hoặc 30..250k; PvP thắng nhận tổng 2 cược x0.95
# (nhà ăn 5%), đấu bot thắng nhận x1.9 cược — cùng công thức bet*1.9.
CARO_SIZE = 5
CARO_WIN = 4
CARO_MIN_BET = 30
CARO_CHALLENGE_SECONDS = 60
CARO_TURN_SECONDS = 90


def caro_lines():
    """Mọi dãy 4 ô thắng được trên bàn 5x5 (chỉ số ô 0..24)."""
    lines = []
    for r in range(CARO_SIZE):
        for c in range(CARO_SIZE):
            for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                cells = [(r + dr * i, c + dc * i)
                         for i in range(CARO_WIN)]
                if all(0 <= x < CARO_SIZE and 0 <= y < CARO_SIZE
                       for x, y in cells):
                    lines.append([x * CARO_SIZE + y for x, y in cells])
    return lines


CARO_LINES = caro_lines()


def caro_winner(board):
    """(quân thắng, [4 ô thắng]) hoặc None. board: list 25 ''/'X'/'O'."""
    for line in CARO_LINES:
        mark = board[line[0]]
        if mark and all(board[i] == mark for i in line):
            return mark, list(line)
    return None


def caro_payout(bet: int) -> int:
    """Tiền người thắng nhận về (gồm vốn): PvP tổng cược x0.95,
    đấu bot x1.9 cược — cả hai đều bet*1.9, làm tròn xuống."""
    return int(bet * 19 // 10)


# -- AI Caro: negamax alpha-beta + iterative deepening + transposition --
# Bitboard 25 bit. Đánh giá mọi cửa sổ 4 ô + ô thắng ngay/fork (một
# nước tạo >=2 ô thắng, vd 3 quân hở hai đầu) nên bot chặn từ lúc đối
# thủ mới có 2 quân hở, không đợi thành 3 hở hai đầu rồi mới thua.
_CARO_LINE_MASKS = tuple(
    sum(1 << i for i in line) for line in CARO_LINES)
_CARO_MASKS_THROUGH = tuple(
    tuple(mask for mask in _CARO_LINE_MASKS if mask >> cell & 1)
    for cell in range(CARO_SIZE * CARO_SIZE))
_CARO_POS = tuple(
    len(_CARO_MASKS_THROUGH[r * CARO_SIZE + c]) * 2
    + (2 - abs(r - 2)) + (2 - abs(c - 2))
    for r in range(CARO_SIZE) for c in range(CARO_SIZE))
_CARO_FULL = (1 << (CARO_SIZE * CARO_SIZE)) - 1
_CARO_WIN_SCORE = 10_000_000
_CARO_WINDOW = (0, 12, 220, 30_000)       # điểm cửa sổ theo số quân mình
_CARO_WINDOW_FOE = (0, 14, 260, 36_000)   # đối thủ nặng hơn: ưu tiên chặn


class _CaroTimeout(Exception):
    pass


def _caro_won_bits(bits, last_cell):
    return any(bits & mask == mask
               for mask in _CARO_MASKS_THROUGH[last_cell])


def _caro_winning_cells(bits, occupied):
    """Ô trống mà ``bits`` đánh vào là thắng ngay."""
    cells = set()
    for mask in _CARO_LINE_MASKS:
        mine = mask & bits
        if mine.bit_count() == CARO_WIN - 1:
            missing = mask ^ mine
            if not missing & occupied:
                cells.add(missing.bit_length() - 1)
    return cells


def _caro_eval(mine, theirs, ai_turn):
    """Điểm tĩnh theo góc nhìn người sắp đi (negamax)."""
    score = 0
    my_twos = foe_twos = 0
    for mask in _CARO_LINE_MASKS:
        m = (mask & mine).bit_count()
        t = (mask & theirs).bit_count()
        if m and t:
            continue
        if m:
            score += _CARO_WINDOW[m]
            my_twos += m == 2
        elif t:
            score -= _CARO_WINDOW_FOE[t]
            foe_twos += t == 2
    # Nhiều cửa sổ 2 quân = mầm fork/3 hở, thưởng thêm ngoài điểm cửa sổ.
    if my_twos > 1:
        score += (my_twos - 1) * 900
    if foe_twos > 1:
        score -= (foe_twos - 1) * 1_100
    occupied = mine | theirs
    my_wins = len(_caro_winning_cells(mine, occupied))
    foe_wins = len(_caro_winning_cells(theirs, occupied))
    # Ai sắp đi thì ô thắng của người đó gần như đã thắng; phía còn lại
    # có >=2 ô thắng là fork không chặn hết được (3 hở hai đầu).
    if ai_turn:
        if my_wins:
            score += 900_000
        if foe_wins >= 2:
            score -= 450_000
        elif foe_wins:
            score -= 70_000
    else:
        if foe_wins:
            score -= 900_000
        if my_wins >= 2:
            score += 450_000
        elif my_wins:
            score += 70_000
    bits = mine
    while bits:
        low = bits & -bits
        score += _CARO_POS[low.bit_length() - 1] * 3
        bits ^= low
    bits = theirs
    while bits:
        low = bits & -bits
        score -= _CARO_POS[low.bit_length() - 1] * 3
        bits ^= low
    return score if ai_turn else -score


def _caro_candidates(mine, theirs):
    """Ô trống chung cửa sổ thắng với quân đã đánh (ô xa tít không bao
    giờ tốt hơn ô giao nhiều đường); bàn trống lấy trung tâm."""
    occupied = mine | theirs
    if not occupied:
        return [12]
    near = 0
    bits = occupied
    while bits:
        low = bits & -bits
        for mask in _CARO_MASKS_THROUGH[low.bit_length() - 1]:
            near |= mask
        bits ^= low
    cells = []
    bits = near & ~occupied & _CARO_FULL
    while bits:
        low = bits & -bits
        cells.append(low.bit_length() - 1)
        bits ^= low
    return cells or [i for i in range(25) if not occupied >> i & 1]


def _caro_order(mine, theirs, ai_turn, cells):
    """Sắp nước: thắng ngay > chặn thắng > tạo fork/3 hở > chặn fork
    đối thủ > tạo/chặn 3 một đầu > giao nhiều cửa sổ 2 > trung tâm."""
    me, foe = (mine, theirs) if ai_turn else (theirs, mine)
    occupied = mine | theirs
    foe_win_cells = _caro_winning_cells(foe, occupied)

    def key(cell):
        bit = 1 << cell
        my_new_wins, foe_new_wins = set(), set()
        my_twos = foe_twos = 0
        for mask in _CARO_MASKS_THROUGH[cell]:
            m = (mask & me).bit_count()
            t = (mask & foe).bit_count()
            if t == 0:
                if m == CARO_WIN - 1:
                    return (10_000_000, _CARO_POS[cell], -cell)
                if m == 2:  # đánh vào thành 3: ô còn lại là ô thắng
                    rest = mask & ~occupied & ~bit
                    my_new_wins.add(rest.bit_length() - 1)
                elif m == 1:
                    my_twos += 1
            if m == 0:
                if t == 2:  # đối thủ đánh vào đây sẽ thành 3
                    rest = mask & ~occupied & ~bit
                    foe_new_wins.add(rest.bit_length() - 1)
                elif t == 1:
                    foe_twos += 1
        if cell in foe_win_cells:
            rank = 9_000_000
        elif len(my_new_wins) >= 2:       # fork / 3 hở hai đầu
            rank = 8_000_000
        elif len(foe_new_wins) >= 2:      # chặn fork ở ô giao
            rank = 7_500_000
        elif my_new_wins:
            rank = 6_000_000
        elif foe_new_wins:
            rank = 5_500_000
        else:
            rank = 0
        rank += (my_twos * 2 + foe_twos) * 1_000
        return (rank, _CARO_POS[cell], -cell)

    return sorted(cells, key=key, reverse=True)


def caro_ai_move(board, ai="O", human="X", rng=None, time_budget=0.75):
    """Nước đi của bot: negamax alpha-beta, iterative deepening trong
    ``time_budget`` giây, transposition table, deterministic.
    Thắng ngay/chặn thắng ngay trả lời tức thì. None khi bàn đầy."""
    mine = theirs = 0
    for i, v in enumerate(board):
        if v == ai:
            mine |= 1 << i
        elif v == human:
            theirs |= 1 << i
    occupied = mine | theirs
    if occupied == _CARO_FULL:
        return None
    if not occupied:
        return 12
    my_wins = _caro_winning_cells(mine, occupied)
    if my_wins:
        return max(my_wins, key=lambda c: (_CARO_POS[c], -c))
    foe_wins = _caro_winning_cells(theirs, occupied)
    if len(foe_wins) == 1:
        return next(iter(foe_wins))  # không chặn là thua ngay nước sau

    deadline = time.monotonic() + max(0.01, time_budget)
    table = {}
    nodes = [0]
    empties = 25 - occupied.bit_count()
    root_cells = _caro_order(mine, theirs, True,
                              _caro_candidates(mine, theirs))
    best_cell = root_cells[0]  # fallback nếu hết giờ ngay tầng đầu

    def search(my_bits, foe_bits, ai_turn, depth, alpha, beta,
               ply, last_cell):
        nodes[0] += 1
        if nodes[0] & 511 == 0 and time.monotonic() >= deadline:
            raise _CaroTimeout
        if last_cell is not None:
            prev = foe_bits if ai_turn else my_bits
            if _caro_won_bits(prev, last_cell):
                return -(_CARO_WIN_SCORE - ply * 1_000)
        if depth == 0 or (my_bits | foe_bits) == _CARO_FULL:
            return _caro_eval(my_bits, foe_bits, ai_turn)
        key = (my_bits, foe_bits, ai_turn, depth)
        hit = table.get(key)
        alpha0 = alpha
        tt_cell = None
        if hit is not None:
            value, flag, tt_cell = hit
            if flag == 0:
                return value
            if flag == 1:
                alpha = max(alpha, value)
            else:
                beta = min(beta, value)
            if alpha >= beta:
                return value
        cells = _caro_order(my_bits, foe_bits, ai_turn,
                            _caro_candidates(my_bits, foe_bits))
        if tt_cell in cells:
            cells.remove(tt_cell)
            cells.insert(0, tt_cell)
        best, best_move = -10**18, cells[0]
        for cell in cells:
            bit = 1 << cell
            if ai_turn:
                value = -search(my_bits | bit, foe_bits, False,
                                depth - 1, -beta, -alpha, ply + 1, cell)
            else:
                value = -search(my_bits, foe_bits | bit, True,
                                depth - 1, -beta, -alpha, ply + 1, cell)
            if value > best:
                best, best_move = value, cell
            alpha = max(alpha, value)
            if alpha >= beta:
                break
        flag = 2 if best <= alpha0 else 1 if best >= beta else 0
        table[key] = (best, flag, best_move)
        return best

    depth = 4
    while depth <= min(empties, 11):
        try:
            alpha, scored = -10**18, []
            cells = list(root_cells)
            if best_cell in cells:  # nước tốt tầng trước đi đầu
                cells.remove(best_cell)
                cells.insert(0, best_cell)
            for cell in cells:
                value = -search(mine | (1 << cell), theirs, False,
                                depth - 1, -10**18, -alpha, 1, cell)
                scored.append((value, cell))
                alpha = max(alpha, value)
                if time.monotonic() >= deadline:
                    raise _CaroTimeout
            best_value = max(v for v, _ in scored)
            # Hòa điểm: giữ thứ tự ordering (fork/trung tâm) đã sắp.
            best_cell = next(c for v, c in scored if v == best_value)
            root_cells = [c for _v, c in
                          sorted(scored, key=lambda x: -x[0])]
            if best_value > _CARO_WIN_SCORE - 100_000:
                break  # đã thấy đường thắng cưỡng bức
        except _CaroTimeout:
            break
        depth += 1
    return best_cell
