"""Bot dựng được, đủ cog/lệnh — không cần token thật, không đăng nhập."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky.bot import build_bot

EXPECTED_COMMANDS = {
    "help", "ping", "stats", "yt",
    "ytset", "noitu", "goiy", "confess", "birthday", "birthdays",
    "ticketpanel", "close", "giveaway", "reroll", "announce", "schedule",
    "schedules", "unschedule", "pickroles", "trigger", "tag", "snipe",
    "mute", "unmute", "clear", "lock", "unlock",
    "daily", "bal", "goldtop", "taixiu", "taixiustats", "vua",
}
REMOVED_COMMANDS = {"rank", "top", "quest", "topweek", "level"}


def _ready_bot():
    bot = build_bot()
    asyncio.run(bot.setup_hook())
    return bot


def test_bot_builds_with_all_commands():
    bot = _ready_bot()
    names = {c.name for c in bot.commands}
    assert EXPECTED_COMMANDS <= names, EXPECTED_COMMANDS - names
    assert set(bot.cogs) == {"Moderation", "Community", "Stats", "Neko"}
    assert not (REMOVED_COMMANDS & names)
    # Slash: mọi lệnh chính có mặt trong app command tree (guild sync khi chạy)
    import discord
    guild = discord.Object(id=1584611519042162832)
    slash = {c.name for c in bot.tree.get_commands(guild=guild)}
    assert EXPECTED_COMMANDS <= slash, EXPECTED_COMMANDS - slash
    assert not (REMOVED_COMMANDS & slash)


def test_prefix_is_iy():
    bot = _ready_bot()
    bot._connection.user = SimpleNamespace(id=1)
    prefixes = bot.command_prefix(bot, None)
    assert "iy " in prefixes
    assert "N" not in prefixes and "n" not in prefixes
    assert "N " not in prefixes and "n " not in prefixes
    # Game kiểu Inky: slash + iy, alias iy gold / iy vuatiengviet còn dùng được
    assert bot.get_command("gold") is bot.get_command("bal")
    assert bot.get_command("vuatiengviet") is bot.get_command("vua")
