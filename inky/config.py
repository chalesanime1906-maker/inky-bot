"""Cấu hình qua biến môi trường — không hard-code secret."""
import os

PREFIX = os.environ.get("BOT_PREFIX", "iy")
# Prefix song song: iy và ly đều gọi được mọi lệnh (cách/dính,
# không phân biệt hoa thường); ly chỉ nhận khi khớp lệnh thật.
ALT_PREFIX = "ly"
PREFIXES = (PREFIX, ALT_PREFIX)
GUILD_ID = int(os.environ.get("GUILD_ID", "1584611519042162832"))  # Động Yan của Inky
INVITE_URL = ("https://discord.com/oauth2/authorize"
              "?client_id=1585208511174938647"
              "&scope=bot+applications.commands&permissions=379968")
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




# Kênh chức năng: ưu tiên ID trong env, không có thì tìm theo tên chứa từ khóa.
CHANNEL_ENV = {
    "welcome": "WELCOME_CHANNEL_ID",
    "log": "LOG_CHANNEL_ID", "confession": "CONFESSION_CHANNEL_ID",
    "ticket": "TICKET_CHANNEL_ID", "pickroles": "PICKROLES_CHANNEL_ID",
    "birthday": "BIRTHDAY_CHANNEL_ID", "announce": "ANNOUNCE_CHANNEL_ID",
    "noitu": "NOITU_CHANNEL_ID",
}
CHANNEL_NAME_HINTS = {
    "welcome": ("welcome",),
    "log": ("nhật", "log"), "confession": ("confession",),
    "ticket": ("ticket",), "pickroles": ("pick",),
    "birthday": ("sinh", "birthday"), "announce": ("thông", "announce"),
    "noitu": ("nối", "noitu"),
}

SUPPORT_ROLE_NAMES = ("Ban kỷ luật", "Admin", "Mod", "Staff")
PICK_ROLE_NAMES = ("Ping Video", "Ping Event", "Ping Gaming", "Ping Giveaway")
