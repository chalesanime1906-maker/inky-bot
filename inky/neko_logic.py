"""Logic thuần kiểu Neko: $, điểm danh, tài xỉu, nối từ EN, Vua Tiếng Việt.

Tách khỏi Discord để test offline. Dữ liệu người chơi lưu trong store
(collection ``users``) nên bền trên đĩa Pika / Mongo như phần quản lý.
"""
import gzip
import random
import re
from datetime import date, timedelta
from pathlib import Path

from . import noi_tu

MOVE_GOLD = 300           # mỗi từ nối đúng tiếng Việt
WIN_GOLD = 1300           # thưởng thắng tiếng Việt, cộng MOVE_GOLD -> từ thắng tổng 1.600
EN_MOVE_GOLD = 150        # Word Chain giảm một nửa: mỗi từ đúng +150
EN_WIN_GOLD = 650         # thưởng thắng Word Chain, cộng EN_MOVE_GOLD -> từ thắng tổng 800
COOLDOWN_GAMES = 20       # từ đã dùng ở ván G, tới ván G+20 mới dùng lại được
EN_RACE_TARGET = 10       # Word Chain: ai nối đúng 10 từ trong ván trước thì thắng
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


# -- $ / điểm danh ------------------------------------------------------

def gold_of(user: dict) -> int:
    return int(user.get("gold", 0))


def add_gold(user: dict, amount: int) -> int:
    user["gold"] = max(0, gold_of(user) + int(amount))
    return user["gold"]


RANKING_RESET_KEY = "ranking_guild_reset_v1"
_LEGACY_RANK_FIELDS = ("noitu_vn_wins", "noitu_vn_moves",
                       "wc_wins", "wc_moves")


def _guild_rank_stats(user: dict, guild_id) -> dict | None:
    """Stats ranking riêng một server trong user record.

    Cấu trúc: ``rank_stats[str(guild_id)] = {vn_wins, vn_moves,
    en_wins, en_moves, vua_wins, ladder_wins, ladder_moves}``. Không có guild (DM) thì None,
    không cộng ranking.
    """
    if guild_id is None:
        return None
    all_stats = user.get("rank_stats")
    if not isinstance(all_stats, dict):
        all_stats = user["rank_stats"] = {}
    stats = all_stats.get(str(guild_id))
    if not isinstance(stats, dict):
        stats = all_stats[str(guild_id)] = {}
    return stats


def migrate_ranking_reset(store) -> bool:
    """Reset Wins/Total ranking cũ về 0 đúng một lần, có cờ bền.

    Bảng rank từ nay tách theo guild nên dữ liệu gộp cũ không dùng nữa:
    xóa field ranking cũ + ``rank_stats`` hiện có. Giữ nguyên $,
    ticket, farm, goldtop và tổng cá nhân cho /me (``noitu_wins``,
    ``noitu_moves``, ``vua_round_wins``, ``vua_wins``). Cờ ghi sau
    cùng trong ``meta`` để restart không reset dữ liệu mới.
    Trả True nếu vừa chạy migration.
    """
    if store.get("meta", RANKING_RESET_KEY):
        return False
    for user in store.list_all("users"):
        changed = bool(user.get("rank_stats")) or any(
            field in user for field in _LEGACY_RANK_FIELDS)
        if not changed:
            continue
        for field in _LEGACY_RANK_FIELDS:
            user.pop(field, None)
        user["rank_stats"] = {}
        store.save_user(user)
    store.put("meta", RANKING_RESET_KEY, {"done": True})
    return True


def reward_noitu_move(user: dict, won: bool = False, mode: str = "vn",
                      guild_id=None) -> int:
    """Cộng xu cho một nước nối đã được chấm đúng; trả tổng xu nhận.

    Chỉ gọi sau khi vn_move/en_move trả ok/win: nước sai, lặp từ và tự nối
    liên tiếp đều wrong nên không farm được. Tiếng Việt từ đúng
    +300, từ thắng tổng +1.600; Word Chain giảm một nửa, từ đúng
    +150, từ thắng tổng +800. Tổng cá nhân ``noitu_*`` cho /me
    cộng mọi server; ranking chỉ cộng vào ``rank_stats[guild_id]``.
    """
    move_gold = EN_MOVE_GOLD if mode == "en" else MOVE_GOLD
    win_gold = EN_WIN_GOLD if mode == "en" else WIN_GOLD
    reward = move_gold + (win_gold if won else 0)
    add_gold(user, reward)
    user["noitu_moves"] = int(user.get("noitu_moves", 0)) + 1
    user["noitu_gold_earned"] = \
        int(user.get("noitu_gold_earned", 0)) + reward
    if won:
        user["noitu_wins"] = int(user.get("noitu_wins", 0)) + 1
    stats = _guild_rank_stats(user, guild_id)
    if stats is not None:
        key = "en" if mode == "en" else "vn"
        stats[f"{key}_moves"] = int(stats.get(f"{key}_moves", 0)) + 1
        if won:
            stats[f"{key}_wins"] = int(stats.get(f"{key}_wins", 0)) + 1
    return reward


def record_vua_rank_win(user: dict, guild_id=None) -> None:
    """Cộng 1 hiệp Vua đúng vào ranking của đúng server."""
    stats = _guild_rank_stats(user, guild_id)
    if stats is not None:
        stats["vua_wins"] = int(stats.get("vua_wins", 0)) + 1


def record_ladder_move(user: dict, guild_id=None,
                       won: bool = False) -> None:
    """Cộng 1 nước Đổi Chữ đúng vào ranking của đúng server;
    ``won`` khi người này là người về đích chốt ván."""
    stats = _guild_rank_stats(user, guild_id)
    if stats is not None:
        stats["ladder_moves"] = \
            int(stats.get("ladder_moves", 0)) + 1
        if won:
            stats["ladder_wins"] = \
                int(stats.get("ladder_wins", 0)) + 1


def ranking_rows(users, game: str, guild_id=None, limit: int = 20,
                 exclude_ids=()):
    """Top người chơi một game trong một server, xếp theo Wins.

    Trả [(user_id, wins, total|None)]; game "vn"/"en"/"vua"/"ladder"
    (Vua chỉ
    Wins). Chỉ đọc ``rank_stats[str(guild_id)]`` nên mỗi server một
    bảng riêng; không guild thì rỗng. `exclude_ids` loại chính bot.
    """
    if guild_id is None:
        return []
    excluded = {str(i) for i in exclude_ids}
    rows = []
    for u in users:
        uid = str(u.get("_id", ""))
        if not uid.isdigit() or uid in excluded:
            continue
        all_stats = u.get("rank_stats")
        stats = all_stats.get(str(guild_id)) \
            if isinstance(all_stats, dict) else None
        if not isinstance(stats, dict):
            continue
        if game == "vua":
            wins = int(stats.get("vua_wins", 0))
            total = None
        elif game == "en":
            wins = int(stats.get("en_wins", 0))
            total = int(stats.get("en_moves", 0))
        elif game == "ladder":
            wins = int(stats.get("ladder_wins", 0))
            total = int(stats.get("ladder_moves", 0))
        else:
            wins = int(stats.get("vn_wins", 0))
            total = int(stats.get("vn_moves", 0))
        if wins > 0 or (total or 0) > 0:
            rows.append((uid, wins, total))
    rows.sort(key=lambda r: (-r[1], -(r[2] or 0)))
    return rows[:limit]


def parse_give_amount(text) -> int | None:
    """Số $ cho /give: 2000, 2.000, 2,000 hoặc 2k; sai định dạng -> None."""
    raw = str(text or "").strip().lower().replace(",", "").replace(".", "")
    mult = 1000 if raw.endswith("k") else 1
    if mult > 1:
        raw = raw[:-1]
    if not raw.isdigit():
        return None
    return int(raw) * mult


BOT_OWNER_ID = 1377196723998556271  # ID duy nhất dùng được iyaddmoney
ADD_MONEY_MAX = 100_000_000  # trần $ cộng một lần bằng iyaddmoney


def parse_add_money_amount(text) -> int | None:
    """Số $ cho iyaddmoney: 1000, 1.000, 1,000, 1k, 1.5k, 1m.

    Số âm/0 vẫn parse ra để cog báo lỗi rõ; sai định dạng -> None.
    Dấu chấm/phẩy không hậu tố là dấu phân cách nghìn (1.000), có
    hậu tố k/m thì một dấu thập phân được phép (1.5k = 1500).
    """
    raw = str(text or "").strip().lower().replace(" ", "")
    sign = -1 if raw.startswith("-") else 1
    raw = raw.lstrip("+-")
    mult = 1
    if raw.endswith("k"):
        mult, raw = 1_000, raw[:-1]
    elif raw.endswith("m"):
        mult, raw = 1_000_000, raw[:-1]
    if mult > 1 and raw.count(".") + raw.count(",") == 1:
        whole, _, frac = raw.replace(",", ".").partition(".")
        if not whole.isdigit() or not frac.isdigit():
            return None
        value = int(whole) * mult + int(frac) * mult // 10 ** len(frac)
        if int(frac) * mult % 10 ** len(frac):
            return None  # lẻ dưới 1 $, không làm tròn tiền
        return sign * value
    raw = raw.replace(",", "").replace(".", "")
    if not raw.isdigit():
        return None
    return sign * int(raw) * mult


def parse_user_id(text) -> int | None:
    """Mention <@id>/<@!id> hoặc ID số trần -> int; sai -> None."""
    raw = str(text or "").strip()
    if raw.startswith("<@") and raw.endswith(">"):
        raw = raw[2:-1].lstrip("!")
    return int(raw) if raw.isdigit() and int(raw) > 0 else None


def admin_add_gold(user: dict, amount: int):
    """Chủ bot cộng $: (số dư mới, None) hoặc (None, lỗi).

    Không tính trần give/ngày, không tính tổng $ nối từ; số
    <= 0 hoặc quá trần/lần bị chặn, không sửa record khi lỗi.
    """
    amount = int(amount)
    if amount <= 0:
        return None, "Số $ thêm phải lớn hơn 0 nhé."
    if amount > ADD_MONEY_MAX:
        return None, f"Thêm tối đa {ADD_MONEY_MAX:,} $ một lần thôi."
    return add_gold(user, amount), None


GIVE_RECEIVE_CAP = 100_000  # trần $ một người nhận được mỗi ngày


def give_received_today(receiver: dict, today=None) -> int:
    today = today or date.today()
    if receiver.get("give_received_date") != today.isoformat():
        return 0
    return int(receiver.get("give_received_amount", 0))


def transfer_gold(sender: dict, receiver: dict,
                  amount: int, today=None) -> str | None:
    """Chuyển $ người gửi -> người nhận; trả lỗi hoặc None nếu xong.

    Chặn số <= 0, không đủ số dư và trần nhận 100,000 $/ngày của
    người nhận (mẫu thật); không sửa gì khi lỗi. Tự give / bot nhận do
    cog chặn theo ID trước khi gọi.
    """
    amount = int(amount)
    if amount <= 0:
        return "Số $ tặng phải lớn hơn 0 nhé."
    if gold_of(sender) < amount:
        return (f"Không đủ $: cậu có {gold_of(sender):,}, "
                f"không tặng được {amount:,}.")
    today = today or date.today()
    received = give_received_today(receiver, today)
    left = GIVE_RECEIVE_CAP - received
    if amount > left:
        return (f"Người nhận hôm nay chỉ có thể nhận thêm "
                f"{max(0, left):,} $ nữa thôi (trần "
                f"{GIVE_RECEIVE_CAP:,}/ngày).")
    add_gold(sender, -amount)
    add_gold(receiver, amount)
    receiver["give_received_date"] = today.isoformat()
    receiver["give_received_amount"] = received + amount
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
    """Modal nhập $: số nguyên 1..250.000 và không quá số dư."""
    raw = str(text or "").replace(",", "").replace(".", "").strip()
    if not raw.isdigit():
        return None, "Nhập số $ nguyên nhé, vd `10000`."
    amount = int(raw)
    if amount <= 0:
        return None, "Cược phải lớn hơn 0 $."
    if amount > TAIXIU_MAX_BET:
        return None, f"Cược tối đa {TAIXIU_MAX_BET:,} $ thôi."
    if amount > balance:
        return None, f"Không đủ $: cậu có {balance:,} $."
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


# -- Khóa từ đã dùng 20 ván (kiểu Neko) ------------------------------------
# history: {từ: số ván cuối được dùng hợp lệ}, lưu bền theo kênh + mode.
# Từ dùng ở ván G bị khóa ở các ván G..G+19 (còn G+20-hiện tại ván nữa),
# từ ván G+20 dùng lại bình thường.

def cooldown_remaining(history: dict, word: str, game_no: int) -> int:
    last = (history or {}).get(word)
    if last is None:
        return 0
    return max(0, int(last) + COOLDOWN_GAMES - int(game_no))


def locked_words(history: dict, game_no: int) -> set[str]:
    return {w for w in (history or {})
            if cooldown_remaining(history, w, game_no) > 0}


def record_word(history: dict, word: str, game_no: int) -> dict:
    """Ghi từ vừa dùng hợp lệ ở ván game_no; tỉa mục đã hết khóa."""
    history = {w: int(g) for w, g in (history or {}).items()
               if int(g) + COOLDOWN_GAMES > int(game_no)}
    history[word] = int(game_no)
    return history


# -- Nối từ tiếng Việt (người nối người, bot chỉ chấm) ----------------------

def vn_opening(dictionary=None, rng=None, exclude=None) -> str:
    """Từ mở ván: âm cuối phải có nhiều đường nối (>=8), tránh ván cụt sớm
    kiểu 'sạc pin' -> 'pin sạc' thắng ngay, và từ lạ kiểu 'mixi moi'.
    Không mở bằng từ đang khóa 20 ván, đường nối cũng không tính từ khóa."""
    dictionary = dictionary or noi_tu.load_dict()
    rng = rng or random
    exclude = exclude or set()
    counts = {s: sum(1 for w in words if w not in exclude)
              for s, words in dictionary.items()}
    pool = [w for words in dictionary.values() for w in words
            if w not in exclude and counts.get(w.split()[1], 0) >= 8]
    return rng.choice(pool)


def vn_continuations(waiting: str, used: set[str], dictionary=None,
                     locked=None) -> int:
    dictionary = dictionary or noi_tu.load_dict()
    blocked = set(used) | set(locked or ())
    return sum(1 for w in dictionary.get(waiting, []) if w not in blocked)


def vn_move(game: dict, word: str, author_id: int,
            dictionary=None, history=None) -> str:
    """'ignore'|'wrong_start'|'wrong'|'locked'|'self'|'ok'|'win'.

    game sửa khi ok/win. Sai âm đầu so với âm chờ: 'wrong_start' (bot
    thả X + nhắn 'Từ này không bắt đầu với tiếng: **<âm chờ>**' kiểu
    Neko). Đúng âm đầu nhưng từ không có trong kho: 'wrong' (chỉ X).
    Từ hợp lệ đúng âm chờ nhưng đã dùng trong 20 ván gần nhất (kể cả
    lặp ngay trong ván này): 'locked', game['locked_remaining'] = số
    ván còn phải đợi —
    kiểu Neko: không X, bot nhắn còn bao nhiêu ván nữa. Cùng người vừa
    nối: 'self', nhắc đợi đối thủ. Cả ba giữ nguyên chain/waiting/last,
    không cộng $. Chỉ chat khác 2 âm tiết mới 'ignore'.
    history {từ: ván cuối dùng} được cập nhật tại chỗ khi ok/win; thiếu
    history (ván cũ) thì coi các từ đã dùng là dùng ở ván hiện tại.
    """
    word = noi_tu.normalize(word)
    if len(word.split()) != 2:
        return "ignore"  # chat thường, không phải nước nối
    game_no = int(game.get("game_no", 1))
    used = {noi_tu.normalize(w) for w in game["used"]}
    if history is None:
        history = {w: game_no for w in used}
    else:
        history = {noi_tu.normalize(w): int(g) for w, g in history.items()}
    game["history"] = history
    if not noi_tu.follows(word, game["waiting"]):
        return "wrong_start"
    if not noi_tu.is_valid(word, dictionary):
        return "wrong"
    remaining = cooldown_remaining(history, word, game_no)
    if word in used:
        remaining = max(remaining, COOLDOWN_GAMES)
    if remaining > 0:
        game["locked_remaining"] = remaining
        return "locked"
    if author_id == game.get("last"):
        return "self"
    game["used"] = used
    game["used"].add(word)
    game["history"] = record_word(history, word, game_no)
    game["chain"] = game.get("chain", 0) + 1
    game["waiting"] = word.split()[1]
    game["last"] = author_id
    if vn_continuations(game["waiting"], game["used"], dictionary,
                        locked_words(game["history"], game_no)) == 0:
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


def en_opening(words=None, rng=None, exclude=None) -> str:
    words = words or load_english()
    rng = rng or random
    exclude = exclude or set()
    pool = [w for w in words if w not in exclude and 4 <= len(w) <= 7
            and sum(1 for x in words if x[0] == w[-1]) >= 50] \
        if len(words) < 5000 else None
    if pool is None:  # từ điển thật: dùng bảng đếm chữ đầu đã cache
        load_english()
        pool = [w for w in words if w not in exclude and 4 <= len(w) <= 7
                and _en_starts.get(w[-1], 0) >= 500]
    return rng.choice(pool)


def en_move(game: dict, word: str, author_id: int, words=None,
            history=None) -> str:
    """Như vn_move: từ đã dùng trong 20 ván gần nhất -> 'locked' kèm
    game['locked_remaining'], không X, âm chờ giữ nguyên.

    Word Chain còn là cuộc đua trong từng ván: mỗi người tích điểm
    riêng trong game['scores'], ai nối đúng EN_RACE_TARGET từ trước
    thì thắng ngay (game['win_reason']='race'), kể cả khi chữ cuối
    vẫn còn đường nối. Hết sạch đường nối trước mốc đó vẫn thắng
    kiểu cũ (win_reason='dead_end')."""
    words = words or load_english()
    word = (word or "").strip().lower()
    if not re.fullmatch(r"[a-z]{3,}", word):
        return "ignore"  # chat thường, không phải nước nối
    game_no = int(game.get("game_no", 1))
    used = {str(w).strip().lower() for w in game["used"]}
    if history is None:
        history = {w: game_no for w in used}
    else:
        history = {str(w).strip().lower(): int(g)
                   for w, g in history.items()}
    game["history"] = history
    if word[0] != game["waiting"] or word not in words:
        return "wrong"
    remaining = cooldown_remaining(history, word, game_no)
    if word in used:
        remaining = max(remaining, COOLDOWN_GAMES)
    if remaining > 0:
        game["locked_remaining"] = remaining
        return "locked"
    if author_id == game.get("last"):
        return "self"
    game["used"] = used
    game["used"].add(word)
    game["history"] = record_word(history, word, game_no)
    game["chain"] = game.get("chain", 0) + 1
    game["waiting"] = word[-1]
    game["last"] = author_id
    scores = {str(uid): int(score or 0)
              for uid, score in (game.get("scores") or {}).items()}
    scores[str(author_id)] = scores.get(str(author_id), 0) + 1
    game["scores"] = scores
    game["score"] = scores[str(author_id)]
    if game["score"] >= EN_RACE_TARGET:
        game["win_reason"] = "race"
        return "win"
    locked = locked_words(game["history"], game_no)
    if len(words) > 5000:  # từ điển thật: còn nhiều từ bắt đầu bằng chữ này
        load_english()
        blocked = sum(1 for w in game["used"] | locked
                      if w[0] == game["waiting"])
        if _en_starts.get(game["waiting"], 0) > blocked:
            return "ok"
    if not any(w[0] == game["waiting"] and w not in game["used"]
               and w not in locked for w in words):
        game["win_reason"] = "dead_end"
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
