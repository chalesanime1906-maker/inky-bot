"""Cấu hình qua biến môi trường — không hard-code secret."""
import json
import os

PREFIX = os.environ.get("BOT_PREFIX", "iy")
GUILD_ID = int(os.environ.get("GUILD_ID", "1584611519042162832"))  # Động Yan của Inky
TIMEZONE = os.environ.get("TIMEZONE", "Asia/Ho_Chi_Minh")
YOUTUBE_CHANNEL_ID = os.environ.get("YOUTUBE_CHANNEL_ID", "UC40WX8ysc_Szi-439c8poDw")


def env_id(name: str) -> int | None:
    raw = os.environ.get(name, "").strip()
    return int(raw) if raw.isdigit() else None


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Thiếu biến môi trường {name} (xem .env.example / README).")
    return value


# Role mốc level mặc định của Động Yan (tra theo tên; đổi qua LEVEL_ROLES_JSON
# dạng {"1": "Người lạ", ...} hoặc {"1": 123456789} nếu muốn dùng ID).
DEFAULT_LEVEL_ROLES = {
    1: "Người lạ", 5: "Khách quen", 10: "Người nhà",
    20: "Tri kỷ", 30: "Không thể rời đi",
}


def level_roles() -> dict[int, str | int]:
    raw = os.environ.get("LEVEL_ROLES_JSON", "").strip()
    if not raw:
        return dict(DEFAULT_LEVEL_ROLES)
    try:
        return {int(k): v for k, v in json.loads(raw).items()}
    except (ValueError, AttributeError):
        return dict(DEFAULT_LEVEL_ROLES)


# Kênh chức năng: ưu tiên ID trong env, không có thì tìm theo tên chứa từ khóa.
CHANNEL_ENV = {
    "welcome": "WELCOME_CHANNEL_ID", "level": "LEVEL_CHANNEL_ID",
    "log": "LOG_CHANNEL_ID", "confession": "CONFESSION_CHANNEL_ID",
    "ticket": "TICKET_CHANNEL_ID", "pickroles": "PICKROLES_CHANNEL_ID",
    "birthday": "BIRTHDAY_CHANNEL_ID", "announce": "ANNOUNCE_CHANNEL_ID",
    "noitu": "NOITU_CHANNEL_ID",
}
CHANNEL_NAME_HINTS = {
    "welcome": ("welcome",), "level": ("cấp", "level"),
    "log": ("nhật", "log"), "confession": ("confession",),
    "ticket": ("ticket",), "pickroles": ("pick",),
    "birthday": ("sinh", "birthday"), "announce": ("thông", "announce"),
    "noitu": ("nối", "noitu"),
}

SUPPORT_ROLE_NAMES = ("Ban kỷ luật", "Admin", "Mod", "Staff")
PICK_ROLE_NAMES = ("Ping Video", "Ping Event", "Ping Gaming", "Ping Giveaway")
