"""Logic XP/level/quest thuần — test được không cần Discord."""
import math
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .config import TIMEZONE

CHAT_XP_MIN, CHAT_XP_MAX = 15, 25
CHAT_COOLDOWN_SECONDS = 60
VOICE_XP_PER_MINUTE = 10
QUEST_CHAT_TARGET = 20        # tin nhắn/ngày
QUEST_VOICE_TARGET = 30       # phút voice/ngày
QUEST_MULTIPLIER = 2          # hoàn thành quest -> x2 XP hết ngày


def xp_for_level(level: int) -> int:
    """Tổng XP tích lũy cần để đạt `level` (level bắt đầu từ 1 = 0 XP)."""
    if level <= 1:
        return 0
    return int(100 * (level - 1) ** 1.6)


def level_from_xp(xp: int) -> int:
    level = 1
    while xp_for_level(level + 1) <= xp:
        level += 1
    return level


def level_progress(xp: int) -> tuple[int, int, int, float]:
    """(level, xp trong level, xp cần cho level kế, tỉ lệ 0..1)."""
    level = level_from_xp(xp)
    base, nxt = xp_for_level(level), xp_for_level(level + 1)
    span = max(1, nxt - base)
    return level, xp - base, span, min(1.0, (xp - base) / span)


def today_key(now: datetime | None = None) -> str:
    now = now or datetime.now(ZoneInfo(TIMEZONE))
    return now.astimezone(ZoneInfo(TIMEZONE)).date().isoformat()


def week_key(day: date | None = None) -> str:
    day = day or datetime.now(ZoneInfo(TIMEZONE)).date()
    iso = day.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def quest_done(user: dict, day: str) -> bool:
    q = (user.get("quest") or {}).get(day) or {}
    return q.get("chat", 0) >= QUEST_CHAT_TARGET and q.get("voice", 0) >= QUEST_VOICE_TARGET


def xp_multiplier(user: dict, day: str) -> int:
    return QUEST_MULTIPLIER if quest_done(user, day) else 1


def apply_xp(user: dict, amount: int, day: str) -> tuple[int, int, bool]:
    """Cộng XP (đã nhân hệ số quest). Trả (xp_mới, level_mới, có_lên_cấp)."""
    old_level = level_from_xp(user.get("xp", 0))
    user["xp"] = user.get("xp", 0) + amount * xp_multiplier(user, day)
    new_level = level_from_xp(user["xp"])
    user["level"] = new_level
    return user["xp"], new_level, new_level > old_level


def bump_quest(user: dict, day: str, *, chat: int = 0, voice: int = 0) -> bool:
    """Tăng tiến độ quest; trả True nếu vừa hoàn thành ngay lần này."""
    before = quest_done(user, day)
    q = user.setdefault("quest", {}).setdefault(day, {"chat": 0, "voice": 0})
    q["chat"] = q.get("chat", 0) + chat
    q["voice"] = q.get("voice", 0) + voice
    # Chỉ giữ 14 ngày gần nhất cho nhẹ dữ liệu.
    for old in sorted(user["quest"])[:-14]:
        del user["quest"][old]
    return quest_done(user, day) and not before
