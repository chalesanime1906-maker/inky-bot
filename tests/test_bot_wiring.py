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
    "daily", "bal", "goldtop", "taixiu", "taixiustats", "vua", "me",
    "baucua", "slot", "cf", "txx", "farm", "fish", "craft", "army",
    "boss", "pvp", "pvptop", "pvpinfo", "masoi", "spyfall", "mine",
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
    assert set(bot.cogs) == {"Moderation", "Community", "Stats", "Neko", "Games"}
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


def test_taixiu_view_20_buttons_and_no_params():
    from inky.cogs_neko import TaiXiuView
    bot = _ready_bot()
    cog = bot.get_cog("Neko")
    view = TaiXiuView(cog)
    labels = [b.label for b in view.children]
    assert labels[:4] == ["Xỉu (3-10)", "Tài (11-18)", "Chẵn", "Lẻ"]
    assert labels[4:] == [f"Số {n}" for n in range(3, 19)]
    assert len(view.children) == 20
    assert all(not b.disabled for b in view.children)
    assert all(b.disabled for b in TaiXiuView(cog, disabled=True).children)
    # /taixiu không tham số
    import discord
    guild = discord.Object(id=1584611519042162832)
    cmd = next(c for c in bot.tree.get_commands(guild=guild)
               if c.name == "taixiu")
    assert cmd.parameters == []
    assert bot.get_command("profile") is bot.get_command("me")


def test_bet_buttons_open_modal_immediately():
    """Nút Tài/Cua phải mở modal ngay (view giữ cog, custom_id đúng)."""
    import time as _time
    from inky.cogs_games import BauCuaView
    from inky.cogs_neko import TaiXiuView
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    now = _time.time()
    bot.store.put("taixiu_rooms", "r1", {"channel_id": 1, "message_id": 111,
                                         "status": "open",
                                         "deadline": now + 45, "bets": []})
    bot.store.put("baucua_rooms", "r2", {"channel_id": 1, "message_id": 222,
                                         "status": "open",
                                         "deadline": now + 30, "bets": []})
    sent = {}

    class Resp:
        async def send_modal(self, modal):
            sent["modal"] = modal

        async def send_message(self, *a, **k):
            sent["msg"] = a

    for view, label, mid in ((TaiXiuView(neko), "Tài (11-18)", 111),
                             (BauCuaView(games), "Cua", 222)):
        sent.clear()
        button = next(b for b in view.children if b.label == label)
        assert button.custom_id.startswith(("inky_taixiu:", "yan2_baucua:"))
        interaction = SimpleNamespace(
            message=SimpleNamespace(id=mid), response=Resp())
        asyncio.run(button.callback(interaction))
        assert "modal" in sent, (label, sent)
        assert sent["modal"].choice in ("tai", "cua")


def test_animated_emoji_files_and_names():
    from pathlib import Path as _P
    from PIL import Image
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    d = _P("inky/assets/emoji")
    for name in ("yan2_roll", "yan2_shake", "yan2_spin"):
        assert name in ANIMATED_EMOJI and name in EMOJI_FALLBACK
        im = Image.open(d / f"{name}.gif")
        assert getattr(im, "n_frames", 1) > 5
        assert (d / f"{name}.gif").stat().st_size < 256_000
    assert not (d / "inky_loading.gif").exists()


def test_neko_layout_embeds_and_buttons():
    """Bố cục y hệt Neko: embed gọn, nút đúng màu/nhãn/emoji."""
    import discord
    from inky.cogs_games import BauCuaView
    from inky.cogs_neko import TaiXiuView
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    room = {"deadline": 9999999999, "bets": []}
    e = neko.taixiu_embed(room)
    assert e.title == "🎲 Tài Xỉu Inky - Nhà cái đến từ Châu Á! 🔥🔥🔥"
    assert not e.fields and not e.footer.text
    locked = neko.taixiu_embed(room, locked=True)
    assert locked.title == "🎲 Tài Xỉu Inky - Đã khóa cược!"
    be = games.baucua_embed(room)
    assert be.title.startswith("🦀 Bầu Cua Inky")
    assert not be.fields and not be.footer.text
    assert games.baucua_embed(room, locked=True).title == \
        "🦀 Bầu Cua Inky - Đã khóa cược!"
    styles = [b.style for b in TaiXiuView(neko).children]
    assert styles[:4] == [discord.ButtonStyle.success] * 2 + \
        [discord.ButtonStyle.danger] * 2
    assert all(s == discord.ButtonStyle.primary for s in styles[4:])
    rows = [b.row for b in TaiXiuView(neko).children]
    assert rows == [0]*4 + [1]*5 + [2]*5 + [3]*5 + [4]
    bc = BauCuaView(games).children
    assert [b.label for b in bc] == ["Nai", "Bầu", "Gà", "Cá", "Cua", "Tôm"]
    assert all(b.emoji for b in bc)
    assert all(b.style == discord.ButtonStyle.primary for b in bc)
