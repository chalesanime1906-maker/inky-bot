"""Hàm thuần dùng chung: sinh nhật, lịch, giveaway, trigger, thời lượng."""
import asyncio
import random
import re
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .config import TIMEZONE

TZ = ZoneInfo(TIMEZONE)


def parse_birthday(text: str) -> tuple[int, int] | None:
    """'DD/MM' hoặc 'DD-MM' -> (ngày, tháng). Năm nhuận 29/02 vẫn nhận."""
    m = re.fullmatch(r"\s*(\d{1,2})[/\-.](\d{1,2})\s*", text or "")
    if not m:
        return None
    day, month = int(m.group(1)), int(m.group(2))
    try:
        date(2024, month, day)  # 2024 nhuận nên 29/02 hợp lệ
    except ValueError:
        return None
    return day, month


def next_birthday(day: int, month: int, today: date | None = None) -> date:
    today = today or datetime.now(TZ).date()
    for year in (today.year, today.year + 1):
        try:
            candidate = date(year, month, day)
        except ValueError:  # 29/02 năm không nhuận -> mừng 28/02
            candidate = date(year, month, 28)
        if candidate >= today:
            return candidate
    raise AssertionError("unreachable")


def parse_schedule(text: str) -> datetime | None:
    """'YYYY-MM-DD HH:MM' hoặc 'DD/MM HH:MM' (giờ VN) -> datetime aware."""
    text = (text or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=TZ)
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})\s+(\d{1,2}):(\d{2})", text)
    if m:
        d, mo, h, mi = (int(x) for x in m.groups())
        now = datetime.now(TZ)
        try:
            when = datetime(now.year, mo, d, h, mi, tzinfo=TZ)
        except ValueError:
            return None
        return when if when > now else when.replace(year=now.year + 1)
    return None


def parse_duration(text: str) -> timedelta | None:
    """'30m', '2h', '1d', '90' (phút) -> timedelta."""
    m = re.fullmatch(r"\s*(\d+)\s*([mhd]?)\s*", (text or "").lower())
    if not m or int(m.group(1)) <= 0:
        return None
    n, unit = int(m.group(1)), m.group(2) or "m"
    return {"m": timedelta(minutes=n), "h": timedelta(hours=n),
            "d": timedelta(days=n)}[unit]


def today_key(now: datetime | None = None) -> str:
    now = now or datetime.now(TZ)
    return now.astimezone(TZ).date().isoformat()


def pick_winners(entrants: list[dict], count: int,
                 rng: random.Random | None = None) -> list[int]:
    """Chọn người trúng giveaway ngẫu nhiên, không trùng, không điều kiện."""
    rng = rng or random
    eligible = list(dict.fromkeys(e["user_id"] for e in entrants))
    rng.shuffle(eligible)
    return eligible[:max(0, count)]


def match_trigger(content: str, triggers: dict[str, str]) -> str | None:
    """Khớp trigger theo từ/cụm nguyên vẹn, không phân biệt hoa thường."""
    text = f" {(content or '').lower()} "
    for key in sorted(triggers, key=len, reverse=True):
        if f" {key.lower()} " in text or text.strip() == key.lower():
            return triggers[key]
    return None


YAN_TAG_REPLIES = (
    "Gọi Inky làm gì thế, nhớ người ta rồi à? ",
    "Đừng có chạy đi đâu đấy, ở lại Động với Inky đi.",
    "Hmm? Cậu vừa tag Inky đúng không, Inky nghe rõ lắm đó.",
    "Chỉ được nhìn Inky thôi, nghe chưa?",
    "Muốn gì thì nói đi, Inky đang nhìn cậu này.",
)


def reveal_frames(results, rolling, suffix=""):
    """Khung mở kết quả từng ô: [1,chạy,chạy] -> [1,2,chạy] -> [1,2,3]."""
    frames = []
    for shown in range(1, len(results) + 1):
        cells = list(results[:shown]) + [rolling] * (len(results) - shown)
        frame = " ".join(cells)
        if shown == len(results) and suffix:
            frame += suffix
        frames.append(frame)
    return frames


def countdown_marks(duration):
    """Mốc giây còn lại cần sửa tin đếm ngược.

    Trước 10 giây cuối sửa mỗi 5 giây; từ 10 xuống 1 sửa từng giây
    để người chơi thấy rõ 10, 9, 8, ..., 1. Mốc mở phòng (45/30)
    đã hiện sẵn trong tin đầu nên không lặp lại.
    """
    duration = int(duration)
    if duration <= 1:
        return []
    marks = [m for m in range(duration - 5, 10, -5) if m > 10]
    marks.extend(range(min(10, duration - 1), 0, -1))
    return marks


async def countdown_ticks(deadline, duration, on_tick, *,
                          now=time.time, sleep=asyncio.sleep):
    """Gọi ``on_tick(mark)`` đúng từng mốc của :func:`countdown_marks`.

    Chỉ một tin đếm ngược được sửa qua callback; tin GIF chạy không bị
    đụng vào. Mốc đã qua quá 0,5 giây (bot restart giữa ván, edit chậm)
    bị bỏ qua thay vì sửa dồn gây rate limit. Callback lỗi hoặc trả
    ``False`` thì bỏ nhịp/dừng hẳn, không làm sập vòng đếm.
    """
    for mark in countdown_marks(duration):
        wait = deadline - mark - now()
        if wait < -0.5:
            continue
        if wait > 0:
            await sleep(wait)
        if now() >= deadline:
            break
        try:
            keep_going = await on_tick(mark)
        except Exception:
            continue
        if keep_going is False:
            return False
    return True


async def reveal_steps(message, frames, delay=0.9):
    """Edit tin mở từng ô cách nhau ~0,9s; lỗi edit trả False để fallback.

    Frame là chuỗi thì sửa content, frame là Embed (có ``to_dict``)
    thì sửa embed tại chỗ, frame là LayoutView (bảng container
    Components V2) thì sửa view + gỡ content/embed cũ.
    """
    for i, frame in enumerate(frames):
        if i:
            await asyncio.sleep(delay)
        try:
            if isinstance(frame, str):
                await message.edit(content=frame)
            elif hasattr(frame, "to_components"):
                await message.edit(content=None, embed=None, view=frame)
            else:
                await message.edit(embed=frame)
        except Exception:
            return False
    return True
