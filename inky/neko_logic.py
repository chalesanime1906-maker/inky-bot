"""Logic thuần kiểu Neko: Gold, điểm danh, tài xỉu, nối từ EN, Vua Tiếng Việt.

Tách khỏi Discord để test offline. Dữ liệu người chơi lưu trong store
(collection ``users``) nên bền trên đĩa Pika / Mongo như phần quản lý.
"""
import gzip
import random
import re
from datetime import date, timedelta
from pathlib import Path

from . import noi_tu

MOVE_GOLD = 10            # mỗi từ nối đúng VN/EN
WIN_GOLD = 850            # thưởng thắng ván nối từ (VN + EN), cộng thêm MOVE_GOLD
DAILY_BASE = 1000         # điểm danh /daily
DAILY_STREAK_BONUS = 100  # cộng thêm mỗi ngày chuỗi, tối đa +1000
VUA_ROUNDS = 5
VUA_ROUND_GOLD = 500      # đúng 1 hiệp Vua Tiếng Việt
VUA_WIN_GOLD = 0          # không thưởng chung cuộc, chỉ +500/hiệp đúng
TAIXIU_SECONDS = 45       # phòng tài xỉu đếm ngược 45 giây
TAIXIU_MAX_BET = 250_000  # cược tối đa mỗi lần nhập modal

_EN_PATH = Path(__file__).parent / "assets" / "english_words.txt.gz"
_en_cache: set[str] | None = None
_en_starts: dict[str, int] | None = None


# -- Gold / điểm danh ------------------------------------------------------

def gold_of(user: dict) -> int:
    return int(user.get("gold", 0))


def add_gold(user: dict, amount: int) -> int:
    user["gold"] = max(0, gold_of(user) + int(amount))
    return user["gold"]


def reward_noitu_move(user: dict, won: bool = False) -> int:
    """Cộng xu cho một nước nối đã được chấm đúng; trả tổng xu nhận.

    Chỉ gọi sau khi vn_move/en_move trả ok/win: nước sai, lặp từ và tự nối
    liên tiếp đều wrong nên không farm được. Từ thắng nhận MOVE_GOLD của
    nước đúng cộng WIN_GOLD thắng ván.
    """
    reward = MOVE_GOLD + (WIN_GOLD if won else 0)
    add_gold(user, reward)
    user["noitu_moves"] = int(user.get("noitu_moves", 0)) + 1
    user["noitu_gold_earned"] = \
        int(user.get("noitu_gold_earned", 0)) + reward
    if won:
        user["noitu_wins"] = int(user.get("noitu_wins", 0)) + 1
    return reward


def parse_give_amount(text) -> int | None:
    """Số Gold cho /give: 2000, 2.000, 2,000 hoặc 2k; sai định dạng -> None."""
    raw = str(text or "").strip().lower().replace(",", "").replace(".", "")
    mult = 1000 if raw.endswith("k") else 1
    if mult > 1:
        raw = raw[:-1]
    if not raw.isdigit():
        return None
    return int(raw) * mult


def transfer_gold(sender: dict, receiver: dict,
                  amount: int) -> str | None:
    """Chuyển Gold người gửi -> người nhận; trả lỗi hoặc None nếu xong.

    Chặn số <= 0 và không đủ số dư, không sửa gì khi lỗi. Tự give / bot
    nhận do cog chặn theo ID trước khi gọi.
    """
    amount = int(amount)
    if amount <= 0:
        return "Số Gold tặng phải lớn hơn 0 nhé."
    if gold_of(sender) < amount:
        return (f"Không đủ Gold: cậu có {gold_of(sender):,}, "
                f"không tặng được {amount:,}.")
    add_gold(sender, -amount)
    add_gold(receiver, amount)
    return None


def claim_daily(user: dict, today: date) -> tuple[int, int] | None:
    """Điểm danh: (gold nhận, chuỗi ngày) hoặc None nếu hôm nay đã nhận."""
    last = user.get("daily_last")
    if last == today.isoformat():
        return None
    streak = int(user.get("daily_streak", 0))
    streak = streak + 1 if last == (today - timedelta(days=1)).isoformat() else 1
    reward = DAILY_BASE + min(streak - 1, 10) * DAILY_STREAK_BONUS
    user["daily_last"] = today.isoformat()
    user["daily_streak"] = streak
    add_gold(user, reward)
    return reward, streak


# -- Tài xỉu (phòng cược nhiều người kiểu Neko) ---------------------------

TAIXIU_CHOICES = ("xiu", "tai", "chan", "le") + tuple(
    f"so{n}" for n in range(3, 19))
CHOICE_LABELS = {"xiu": "Xỉu", "tai": "Tài", "chan": "Chẵn", "le": "Lẻ",
                 **{f"so{n}": f"Số {n}" for n in range(3, 19)}}


def parse_bet(text, balance: int) -> tuple[int | None, str | None]:
    """Modal nhập Gold: số nguyên 1..250.000 và không quá số dư."""
    raw = str(text or "").replace(",", "").replace(".", "").strip()
    if not raw.isdigit():
        return None, "Nhập số Gold nguyên nhé, vd `10000`."
    amount = int(raw)
    if amount <= 0:
        return None, "Cược phải lớn hơn 0 Gold."
    if amount > TAIXIU_MAX_BET:
        return None, f"Cược tối đa {TAIXIU_MAX_BET:,} Gold thôi."
    if amount > balance:
        return None, f"Không đủ Gold: cậu có {balance:,} Gold."
    return amount, None


def taixiu_side(dice: list[int]) -> str:
    """Tổng 4–10 Xỉu, 11–17 Tài; 3/18 (bộ ba 1/6) không thuộc Tài/Xỉu."""
    total = sum(dice)
    if 4 <= total <= 10:
        return "xiu"
    if 11 <= total <= 17:
        return "tai"
    return "bao"


def choice_wins(choice: str, dice: list[int]) -> bool:
    total = sum(dice)
    if choice in ("tai", "xiu"):
        return taixiu_side(dice) == choice
    if choice == "chan":
        return total % 2 == 0
    if choice == "le":
        return total % 2 == 1
    if choice.startswith("so"):
        return total == int(choice[2:])
    return False


def payout_for(choice: str, amount: int, dice: list[int]) -> int:
    """Tiền nhận về (gồm vốn): Tài/Xỉu/Chẵn/Lẻ 1:1, số cụ thể 1:10."""
    if not choice_wins(choice, dice):
        return 0
    return amount * (11 if choice.startswith("so") else 2)


def settle_taixiu(user: dict, bet: int, choice: str,
                  dice: list[int]) -> dict:
    """Cược đã trừ lúc đặt modal; cộng tiền nhận về nếu thắng, ghi lịch sử."""
    won = choice_wins(choice, dice)
    payout = payout_for(choice, bet, dice)
    if payout:
        add_gold(user, payout)
    stats = user.setdefault("taixiu", {"plays": 0, "wins": 0, "net": 0,
                                       "history": []})
    stats["plays"] += 1
    stats["wins"] += int(won)
    stats["net"] += payout - bet
    stats["history"] = ([{"dice": dice, "choice": choice, "bet": bet,
                           "won": won, "side": taixiu_side(dice),
                           "total": sum(dice), "payout": payout}]
                         + stats.get("history", []))[:10]
    return {"side": taixiu_side(dice), "won": won, "payout": payout,
            "net": payout - bet, "total": sum(dice)}


# -- Nối từ tiếng Việt (người nối người, bot chỉ chấm) ----------------------

def vn_opening(dictionary=None, rng=None) -> str:
    """Từ mở ván: âm cuối phải có nhiều đường nối (>=8), tránh ván cụt sớm
    kiểu 'sạc pin' -> 'pin sạc' thắng ngay, và từ lạ kiểu 'mixi moi'."""
    dictionary = dictionary or noi_tu.load_dict()
    rng = rng or random
    pool = [w for words in dictionary.values() for w in words
            if len(dictionary.get(w.split()[1], [])) >= 8]
    return rng.choice(pool)


def vn_continuations(waiting: str, used: set[str], dictionary=None) -> int:
    dictionary = dictionary or noi_tu.load_dict()
    return sum(1 for w in dictionary.get(waiting, []) if w not in used)


def vn_move(game: dict, word: str, author_id: int,
            dictionary=None) -> str:
    """'ignore' | 'wrong' | 'self' | 'ok' | 'win'. game sửa khi ok/win.

    Sai âm chờ, lặp từ đã dùng hay từ không có trong kho đều 'wrong'
    (bot thả X). Riêng từ hợp lệ đúng âm chờ nhưng cùng người vừa nối
    là 'self' — kiểu Neko: không X, bot nhắc đợi đối thủ. Cả hai đều
    giữ nguyên chain/waiting/last. Chỉ chat khác 2 âm tiết mới 'ignore'.
    """
    word = noi_tu.normalize(word)
    if len(word.split()) != 2:
        return "ignore"  # chat thường, không phải nước nối
    used = {noi_tu.normalize(w) for w in game["used"]}
    if not noi_tu.follows(word, game["waiting"]) or word in used \
            or not noi_tu.is_valid(word, dictionary):
        return "wrong"
    if author_id == game.get("last"):
        return "self"
    game["used"] = used
    game["used"].add(word)
    game["chain"] = game.get("chain", 0) + 1
    game["waiting"] = word.split()[1]
    game["last"] = author_id
    if vn_continuations(game["waiting"], game["used"], dictionary) == 0:
        return "win"
    return "ok"


# -- Nối từ tiếng Anh (nối chữ cái cuối) ------------------------------------

def load_english() -> set[str]:
    global _en_cache, _en_starts
    if _en_cache is None:
        with gzip.open(_EN_PATH, "rt", encoding="utf-8") as fh:
            _en_cache = {w.strip() for w in fh if w.strip()}
        _en_starts = {}
        for w in _en_cache:
            _en_starts[w[0]] = _en_starts.get(w[0], 0) + 1
    return _en_cache


def en_opening(words=None, rng=None) -> str:
    words = words or load_english()
    rng = rng or random
    pool = [w for w in words if 4 <= len(w) <= 7
            and sum(1 for x in words if x[0] == w[-1]) >= 50] \
        if len(words) < 5000 else None
    if pool is None:  # từ điển thật: dùng bảng đếm chữ đầu đã cache
        load_english()
        pool = [w for w in words if 4 <= len(w) <= 7
                and _en_starts.get(w[-1], 0) >= 500]
    return rng.choice(pool)


def en_move(game: dict, word: str, author_id: int, words=None) -> str:
    words = words or load_english()
    word = (word or "").strip().lower()
    if not re.fullmatch(r"[a-z]{3,}", word):
        return "ignore"  # chat thường, không phải nước nối
    used = {str(w).strip().lower() for w in game["used"]}
    if word[0] != game["waiting"] or word in used or word not in words:
        return "wrong"
    if author_id == game.get("last"):
        return "self"
    game["used"] = used
    game["used"].add(word)
    game["chain"] = game.get("chain", 0) + 1
    game["waiting"] = word[-1]
    game["last"] = author_id
    if len(words) > 5000:  # từ điển thật: còn nhiều từ bắt đầu bằng chữ này
        load_english()
        if _en_starts.get(game["waiting"], 0) > len(game["used"]):
            return "ok"
    if not any(w[0] == game["waiting"] and w not in game["used"]
               for w in words):
        return "win"
    return "ok"


# -- Vua Tiếng Việt ----------------------------------------------------------

def vua_word(dictionary=None, rng=None) -> str:
    """Từ 2 âm tiết vừa sức: tổng 5–9 chữ cái, không dấu lạ."""
    dictionary = dictionary or noi_tu.load_dict()
    rng = rng or random
    pool = [w for words in dictionary.values() for w in words
            if 5 <= len(w.replace(" ", "")) <= 9]
    return rng.choice(pool)


def scramble(word: str, rng=None) -> str:
    """Xáo trộn chữ cái (giữ nguyên dấu), đảm bảo khác đáp án."""
    rng = rng or random
    letters = list(word.replace(" ", ""))
    for _ in range(20):
        rng.shuffle(letters)
        shuffled = "".join(letters)
        if shuffled != word.replace(" ", ""):
            return shuffled
    return "".join(letters)
