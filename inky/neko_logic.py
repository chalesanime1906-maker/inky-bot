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

WIN_GOLD = 850            # thưởng thắng ván nối từ (VN + EN)
DAILY_BASE = 1000         # điểm danh /daily
DAILY_STREAK_BONUS = 100  # cộng thêm mỗi ngày chuỗi, tối đa +1000
VUA_ROUNDS = 5
VUA_ROUND_GOLD = 200      # thắng 1 hiệp Vua Tiếng Việt
VUA_WIN_GOLD = 850        # thắng chung cuộc 5 hiệp

_EN_PATH = Path(__file__).parent / "assets" / "english_words.txt.gz"
_en_cache: set[str] | None = None
_en_starts: dict[str, int] | None = None


# -- Gold / điểm danh ------------------------------------------------------

def gold_of(user: dict) -> int:
    return int(user.get("gold", 0))


def add_gold(user: dict, amount: int) -> int:
    user["gold"] = max(0, gold_of(user) + int(amount))
    return user["gold"]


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


# -- Tài xỉu ---------------------------------------------------------------

def taixiu_side(dice: list[int]) -> str:
    """3 xúc xắc: tổng 4–10 Xỉu, 11–17 Tài; bộ ba (bão) nhà ăn cả hai."""
    if len(set(dice)) == 1:
        return "bao"
    return "tai" if sum(dice) >= 11 else "xiu"


def settle_taixiu(user: dict, bet: int, choice: str,
                  dice: list[int]) -> dict:
    """Trừ cược đã làm lúc đặt; ở đây cộng thưởng 2x nếu thắng, ghi lịch sử."""
    side = taixiu_side(dice)
    won = side == choice
    payout = bet * 2 if won else 0
    if payout:
        add_gold(user, payout)
    stats = user.setdefault("taixiu", {"plays": 0, "wins": 0, "net": 0,
                                       "history": []})
    stats["plays"] += 1
    stats["wins"] += int(won)
    stats["net"] += payout - bet
    stats["history"] = ([{"dice": dice, "choice": choice, "bet": bet,
                           "won": won, "side": side}]
                         + stats.get("history", []))[:10]
    return {"side": side, "won": won, "payout": payout, "net": payout - bet}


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
    """'ignore' | 'wrong' | 'ok' | 'win'. game sửa tại chỗ khi ok/win."""
    word = noi_tu.normalize(word)
    if len(word.split()) != 2 or not noi_tu.follows(word, game["waiting"]):
        return "ignore"  # chat thường, không phải nước nối
    if author_id == game.get("last") or word in game["used"] \
            or not noi_tu.is_valid(word, dictionary):
        return "wrong"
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
    if not re.fullmatch(r"[a-z]{3,}", word) or word[0] != game["waiting"]:
        return "ignore"
    if author_id == game.get("last") or word in game["used"] \
            or word not in words:
        return "wrong"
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
