"""Dữ liệu việc làm iywork: 8 việc, icon yan31_* riêng từng việc.

Cân bằng: lương gốc trung bình ~1.050 Gold/ca. Nghỉ ngơi +15% chắc
chắn (EV ~1.208), tăng ca 60% +50% / 40% +10% (EV hệ số 1,34 ->
~1.407). Cấp nghề +2%/cấp trần +30%, chuỗi ngày +25/ngày trần
+250. So với cũ 600-2.000 (EV 1.300) thì người mới gần như cũ,
người chăm/cấp cao hơn tối đa ~+35% có trần rõ ràng.
"""
ICONS = [
    "tea", "delivery", "mechanic", "streamer", "chef", "artist",
    "drink", "coder", "wheel", "trophy", "medal1", "medal2",
    "medal3", "bag", "clock", "calendar", "star", "sparkles",
    "party", "briefcase", "moon", "fire", "check", "refresh",
]

# key, tên, icon, lương min, lương max, mô tả ngắn
JOBS = [
    ("tea", "Pha trà sữa", "tea", 700, 1250,
     "Pha từng ly, trân châu dai vừa tới"),
    ("delivery", "Giao hàng", "delivery", 750, 1400,
     "Phi xe giao đơn khắp phố, không trễ phút nào"),
    ("mechanic", "Sửa xe", "mechanic", 800, 1450,
     "Vặn từng con ốc, máy nổ êm ru"),
    ("streamer", "Streamer", "streamer", 500, 1750,
     "Live chém gió, khán giả donate lia lịa"),
    ("chef", "Đầu bếp", "chef", 850, 1500,
     "Đứng bếp xào nấu, khách khen nức nở"),
    ("artist", "Vẽ commission", "artist", 650, 1600,
     "Cày tranh đặt hàng, nét nào ra nét đó"),
    ("drink", "Bán nước vỉa hè", "drink", 700, 1300,
     "Pha chế mỏi tay, khách xếp hàng dài"),
    ("coder", "Code thuê", "coder", 900, 1650,
     "Fix bug xuyên đêm, khách trả tiền tươi"),
]
JOB = {j[0]: j for j in JOBS}
XP_PER_SHIFT = 10
LEVEL_BONUS_CAP = 0.30
STREAK_BONUS_PER_DAY = 25
STREAK_BONUS_CAP = 250


def job_level(xp: int) -> tuple[int, int, int]:
    """(cấp nghề, xp trong cấp, xp cần lên cấp). Cấp n cần 30*n xp."""
    level, rest = 1, max(0, int(xp))
    while rest >= 30 * level:
        rest -= 30 * level
        level += 1
    return level, rest, 30 * level


def level_bonus(level: int) -> float:
    return min(LEVEL_BONUS_CAP, 0.02 * (level - 1))
