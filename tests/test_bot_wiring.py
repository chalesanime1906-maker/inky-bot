"""Bot dựng được, đủ cog/lệnh — không cần token thật, không đăng nhập."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky.bot import build_bot

EXPECTED_COMMANDS = {
    "help", "ping", "rank", "top", "quest", "stats", "topweek", "yt",
    "ytset", "noitu", "goiy", "confess", "birthday", "birthdays",
    "ticketpanel", "close", "giveaway", "reroll", "announce", "schedule",
    "schedules", "unschedule", "pickroles", "trigger", "tag", "snipe",
    "mute", "unmute", "clear", "lock", "unlock",
}


def _ready_bot():
    bot = build_bot()
    asyncio.run(bot.setup_hook())
    return bot


def test_bot_builds_with_all_commands():
    bot = _ready_bot()
    names = {c.name for c in bot.commands}
    assert EXPECTED_COMMANDS <= names, EXPECTED_COMMANDS - names
    assert set(bot.cogs) == {"Leveling", "Moderation", "Community", "Stats"}


def test_prefix_is_iy():
    bot = _ready_bot()
    bot._connection.user = SimpleNamespace(id=1)
    prefixes = bot.command_prefix(bot, None)
    assert "iy " in prefixes
