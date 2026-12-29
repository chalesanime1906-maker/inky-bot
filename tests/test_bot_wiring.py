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
    "mute", "unmute", "clear", "lock", "unlock", "lichsu",
    "daily", "bal", "give", "goldtop", "taixiu", "taixiustats", "vua", "me",
    "baucua", "slot", "cf", "txx", "farm", "fish", "craft", "army",
    "boss", "pvp", "pvptop", "pvpinfo", "masoi", "spyfall", "mines",
    "xu-xi", "meono", "bj", "rank", "lixi", "monopoly", "anxin",
    "report", "them-tu", "check-var", "rmbg",
    "crash", "hilo", "plinko", "roulette", "duathu", "xocdia", "caro",
    "work", "crime", "rob", "hunt", "dig", "wheel", "wordladder",
}
REMOVED_COMMANDS = {"top", "quest", "topweek", "level"}


def _board_text(view):
    """Chữ trong Container (Components V2) của một BoardView."""
    texts = []
    for comp in view.to_components():
        for child in comp.get("components", []):
            if child["type"] == 10:  # TextDisplay
                texts.append(child["content"])
    return "\n".join(texts)


def _ready_bot():
    bot = build_bot()
    asyncio.run(bot.setup_hook())
    return bot


def test_bot_builds_with_all_commands():
    bot = _ready_bot()
    names = {c.name for c in bot.commands}
    assert EXPECTED_COMMANDS <= names, EXPECTED_COMMANDS - names
    assert set(bot.cogs) == {"Moderation", "Community", "Stats",
                             "Neko", "Games", "Extra", "Minigames", "Earn",
                             "Banker", "Bingo", "Gacha", "Profile", "Fishing", "Hunt",
                             "PetLife", "CopyGames", "Admin"}
    assert not (REMOVED_COMMANDS & names)
    # Slash toàn cục: mọi server dùng được, không còn bản riêng guild (tránh trùng)
    import discord
    slash = {c.name for c in bot.tree.get_commands()}
    assert EXPECTED_COMMANDS <= slash, EXPECTED_COMMANDS - slash
    assert not (REMOVED_COMMANDS & slash)
    guild = discord.Object(id=1584611519042162832)
    assert bot.tree.get_commands(guild=guild) == []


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
    labels = [b.label for b in view.items]
    # Khoảng Tài/Xỉu ghi trong nội dung bảng, nút rút gọn vừa mobile.
    assert labels[:4] == ["Xỉu", "Tài", "Chẵn", "Lẻ"]
    assert labels[4:20] == [f"Số {n}" for n in range(3, 19)]
    assert labels[20] == "Chi tiết"
    assert [b.row for b in view.items[:20]] == [0] * 4 + [1] * 4 + \
        [2] * 4 + [3] * 4 + [4] * 4
    assert len(view.items) == 21  # 20 cược + Chi tiết
    assert all(not b.disabled for b in view.items)
    assert all(b.disabled for b in TaiXiuView(cog, disabled=True).items)
    # /taixiu không tham số
    cmd = next(c for c in bot.tree.get_commands() if c.name == "taixiu")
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
        def is_done(self):
            return "modal" in sent or "msg" in sent

        async def send_modal(self, modal):
            sent["modal"] = modal

        async def send_message(self, *a, **k):
            sent["msg"] = a

    for view, label, mid in ((TaiXiuView(neko), "Tài", 111),
                             (BauCuaView(games), "Cua", 222)):
        sent.clear()
        button = next(b for b in view.items if b.label == label)
        assert button.custom_id.startswith(("inky_taixiu:", "yan5_baucua:"))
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
    for name in ("yan8_gold", "yan12_loading", "yan13_dice", "yan12_cua", "yan12_ga"):
        assert name in ANIMATED_EMOJI and name in EMOJI_FALLBACK
        im = Image.open(d / f"{name}.gif")
        assert getattr(im, "n_frames", 1) > 5
        assert (d / f"{name}.gif").stat().st_size < 256_000
    assert Image.open(d / "yan8_gold.gif").size == (128, 128)
    assert not (d / "yan7_gold.png").exists()
    assert not (d / "inky_loading.gif").exists()
    # Đếm ngược tài xỉu: 3 xúc xắc lăn gốc Neko, không vòng loading;
    # bầu cua đếm ngược không loading; kết quả xù xì không dòng Số dư.
    neko_src = _P("inky/cogs_neko.py").read_text()
    games_src = _P("inky/cogs_games.py").read_text()
    assert neko_src.count('get("yan13_dice"') >= 2
    assert "yan12_loading" not in games_src
    assert "_baucua_shake" in games_src
    xuxi_src = games_src.split("async def xuxi_pick")[1].split(
        "# -- Blackjack")[0]
    assert "Số dư" not in xuxi_src


def test_neko_layout_embeds_and_buttons():
    """Bố cục y hệt Neko: embed gọn, nút đúng màu/nhãn/emoji."""
    import discord
    from inky.cogs_games import BauCuaView
    from inky.cogs_neko import TaiXiuView
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    room = {"deadline": 9999999999, "bets": []}
    e = neko.taixiu_embed(room)
    assert e.title == "# 🎲 Tài Xỉu Inky - Nhà cái Châu Á"
    # Đếm ngược + xúc xắc ở tin riêng NGOÀI container như Neko gốc:
    # bảng chỉ có cách cược/trả thưởng, không field đếm ngược.
    # Board rút 3 dòng, tỉ lệ đầy đủ ở nút Chi tiết ephemeral.
    assert e.fields == []
    assert "x2" in e.description and "x11" in e.description
    assert "x150" not in e.description
    assert "250,000" in e.description
    assert not e.footer.text  # không dòng footer mờ cuối bảng
    locked = neko.taixiu_embed(room, locked=True)
    assert locked.title == "# 🎲 Tài Xỉu Inky - Đã khóa cược!"
    assert "Đã hết 45 giây đặt cược" in locked.description
    be = games.baucua_embed(room)
    assert be.title.endswith("Bầu Cua Inky - Nhà cái Việt Nam")
    assert be.fields == []  # board gọn, chi tiết ở nút Chi tiết
    assert not be.footer.text
    assert games.baucua_embed(room, locked=True).title.endswith(
        "Bầu Cua Inky - Đã khóa cược!")
    styles = [b.style for b in TaiXiuView(neko).items]
    assert styles[:4] == [discord.ButtonStyle.success] * 2 + \
        [discord.ButtonStyle.danger] * 2
    assert all(s == discord.ButtonStyle.primary for s in styles[4:20])
    tx = TaiXiuView(neko).items[:20]
    rows = [b.row for b in tx]
    assert rows == [0]*4 + [1]*4 + [2]*4 + [3]*4 + [4]*4
    by_row = [[b.label for b in tx if b.row == r] for r in range(5)]
    assert by_row == [["Xỉu", "Tài", "Chẵn", "Lẻ"],
                      [f"Số {n}" for n in range(3, 7)],
                      [f"Số {n}" for n in range(7, 11)],
                      [f"Số {n}" for n in range(11, 15)],
                      [f"Số {n}" for n in range(15, 19)]]
    # Khoảng Tài/Xỉu vẫn ghi trong nội dung bảng.
    assert "Tài** 11-18" in e.description
    assert "Xỉu** 3-10" in e.description
    bc = BauCuaView(games).items
    assert [b.label for b in bc] == ["Nai", "Bầu", "Gà", "Cá",
                                     "Cua", "Tôm", "Chi tiết"]
    assert [b.row for b in bc] == [0, 0, 0, 1, 1, 1, 2]
    assert all(b.emoji for b in bc[:6])
    assert all(b.style == discord.ButtonStyle.primary for b in bc[:6])


def test_noitu_reaction_custom_tick_cross_retry_no_unicode():
    """Reaction nối từ: tick/X custom động, retry, không unicode mặc định."""
    import asyncio as _a
    from pathlib import Path as _P
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    assert EMOJI_FALLBACK["yan10_tick"] == EMOJI_FALLBACK["yan10_cross"] == ""
    assert {"yan10_tick", "yan10_cross"} <= ANIMATED_EMOJI
    from PIL import Image as _Im
    for _n in ("yan10_tick", "yan10_cross"):
        _p = _P(f"inky/assets/emoji/{_n}.gif")
        assert _p.stat().st_size < 256 * 1024
        _im = _Im.open(_p)
        assert _im.size == (128, 128) and _im.n_frames > 1
    assert not _P("inky/assets/emoji/yan9_tick.gif").exists()
    assert not _P("inky/assets/emoji/yan9_cross.gif").exists()
    src = _P("inky/cogs_neko.py").read_text()
    # ❌ chỉ được ở fallback quân X Caro (yan22_x), reaction nối từ
    # vẫn cấm unicode tick/X mặc định.
    src = src.replace('"yan22_x": "❌"', "")
    assert "✅" not in src and "❌" not in src
    bot = _ready_bot(); neko = bot.get_cog("Neko")
    neko.emoji.app["yan10_tick"] = "<a:yan10_tick:111>"
    neko.emoji.app["yan10_cross"] = "<a:yan10_cross:222>"
    seen = []
    class Msg:
        guild = None
        async def add_reaction(self, emoji):
            seen.append(str(emoji))
            if len(seen) == 1:
                raise RuntimeError("rate limited")
    _a.run(neko._react_mark(Msg(), ok=True))
    _a.run(neko._react_mark(Msg(), ok=False))
    assert seen == ["<a:yan10_tick:111>", "<a:yan10_tick:111>",
                    "<a:yan10_cross:222>"]


def test_noitu_each_correct_move_rewards_gold_no_self_farm():
    """VN từ đúng +300, EN giảm nửa +150; tự nối/lặp/sai không cộng."""
    from inky.store import MemoryStore
    bot = _ready_bot(); neko = bot.get_cog("Neko")
    bot.store = neko.store = MemoryStore()  # cách ly dữ liệu local/Pika
    marks, sent, scores = [], [], []

    async def fake_mark(message, ok):
        marks.append(ok)
    neko._react_mark = fake_mark

    async def fake_en_score(message, score):
        scores.append(score)
    neko._react_en_score = fake_en_score

    def msg(channel_id, author_id, content):
        async def send(text, **kwargs):
            sent.append(text)
        return SimpleNamespace(
            author=SimpleNamespace(id=author_id, bot=False,
                                   mention=f"<@{author_id}>"),
            guild=SimpleNamespace(emojis=[]),
            channel=SimpleNamespace(id=channel_id, send=send),
            content=content)

    bot.store.put("games", "910101", {
        "mode": "vn", "waiting": "loài", "used": ["chủng loài"],
        "last": None, "chain": 0})
    asyncio.run(neko.on_message(msg(910101, 910001, "loài người")))   # đúng +300
    asyncio.run(neko.on_message(msg(910101, 910001, "người nhà")))   # tự nối, 0
    asyncio.run(neko.on_message(msg(910101, 910002, "người nhà")))   # đúng +300
    asyncio.run(neko.on_message(msg(910101, 910001, "nhà zzz")))      # từ lạ, 0
    assert bot.store.user(910001)["gold"] == 300
    assert bot.store.user(910002)["gold"] == 300
    assert bot.store.user(910001)["noitu_moves"] == 1
    assert bot.store.user(910001)["noitu_gold_earned"] == 300

    bot.store.put("games", "910102", {
        "mode": "en", "waiting": "e", "used": ["apple"],
        "last": None, "chain": 0})
    asyncio.run(neko.on_message(msg(910102, 910003, "egg")))         # đúng +150
    asyncio.run(neko.on_message(msg(910102, 910003, "grape")))       # tự nối, 0
    asyncio.run(neko.on_message(msg(910102, 910004, "grape")))       # đúng +150
    assert bot.store.user(910003)["gold"] == 150
    assert bot.store.user(910004)["gold"] == 150
    # Tick EN kèm emoji số điểm đua của từng người, đều là từ đúng đầu.
    assert scores == [1, 1]
    assert bot.store.get("games", "910102")["scores"] == {
        "910003": 1, "910004": 1}
    # Tự nối (VN+EN): không X, bot nhắc đợi đối thủ đúng câu Neko;
    # chỉ từ lạ mới X. Âm chờ giữ nguyên nên người sau nối tiếp được.
    assert marks == [True, True, False, True, True]
    assert sent == ["Bạn đã trả lời lượt trước rồi, hãy đợi đối thủ!"] * 2


def test_setup_hook_syncs_global_and_clears_old_guild_commands():
    """setup_hook: sync() toàn cục trước, rồi sync guild rỗng xoá bản cũ."""
    bot = build_bot()
    calls = []

    async def fake_sync(guild=None):
        calls.append(guild.id if guild else None)
        return bot.tree.get_commands(guild=guild)

    bot.tree.sync = fake_sync
    asyncio.run(bot.setup_hook())
    assert calls == [None, 1584611519042162832]
    assert {c.name for c in bot.tree.get_commands()} >= EXPECTED_COMMANDS


def test_noitu_locked_word_message_no_cross_no_gold():
    """Từ khóa 20 ván: bot nhắn còn mấy ván, không X, không Gold, âm chờ
    giữ nguyên; đủ 20 ván sau dùng lại được. Ván cũ chưa lịch sử migrate."""
    from inky.store import MemoryStore
    bot = _ready_bot(); neko = bot.get_cog("Neko")
    bot.store = neko.store = MemoryStore()
    marks, sent = [], []

    async def fake_mark(message, ok):
        marks.append(ok)
    neko._react_mark = fake_mark

    def msg(channel_id, author_id, content):
        async def send(text, **kwargs):
            sent.append(text)
        return SimpleNamespace(
            author=SimpleNamespace(id=author_id, bot=False,
                                   mention=f"<@{author_id}>"),
            guild=SimpleNamespace(emojis=[]),
            channel=SimpleNamespace(id=channel_id, send=send),
            content=content)

    # loài người dùng ở ván 1, nay ván 20: còn đợi 1 ván.
    bot.store.put("games", "910201", {
        "mode": "vn", "game_no": 20, "waiting": "loài",
        "used": ["chủng loài"], "last": None, "chain": 0})
    bot.store.put("noitu_history", "910201:vn", {
        "game_no": 20, "active": True, "last_used": {"loài người": 1}})
    asyncio.run(neko.on_message(msg(910201, 910011, "loài người")))
    assert sent == ["Từ **loài người** đã dùng rồi, đợi thêm **1 ván** "
                    "nữa mới dùng lại được!"]
    assert marks == []  # không X, không tick
    assert bot.store.user(910011).get("gold", 0) == 0
    assert bot.store.get("games", "910201")["waiting"] == "loài"
    # Ván 21 (đủ 20 ván sau): dùng lại được, +300 $, lịch sử cập nhật.
    doc = bot.store.get("games", "910201"); doc["game_no"] = 21
    bot.store.put("games", "910201", doc)
    asyncio.run(neko.on_message(msg(910201, 910011, "loài người")))
    assert marks == [True]
    assert bot.store.user(910011)["gold"] == 300
    hist = bot.store.get("noitu_history", "910201:vn")
    assert hist["last_used"]["loài người"] == 21
    # Ván cũ không game_no/lịch sử: lặp từ đã dùng -> locked 20, không X.
    bot.store.put("games", "910202", {
        "mode": "vn", "waiting": "loài", "used": ["loài người"],
        "last": 910012, "chain": 1})
    asyncio.run(neko.on_message(msg(910202, 910013, "loài người")))
    assert sent[-1] == ("Từ **loài người** đã dùng rồi, đợi thêm "
                        "**20 ván** nữa mới dùng lại được!")
    assert marks == [True]


def test_noitu_exact_lock_history_merge_and_start_spam():
    """Exact mật ong: history thiếu entry vẫn lấy từ used để khóa qua
    ván mới; spam start đồng thời không nhảy số ván mở khóa sớm.
    Cặp đảo ong mật là từ khác, vẫn nối được trong cùng ván."""
    from inky.store import MemoryStore
    bot = _ready_bot(); neko = bot.get_cog("Neko")
    bot.store = neko.store = MemoryStore()
    marks, sent = [], []

    async def fake_mark(message, ok):
        marks.append(ok)
    neko._react_mark = fake_mark

    def msg(channel_id, author_id, content):
        async def send(text, **kwargs):
            sent.append(text)
        return SimpleNamespace(
            author=SimpleNamespace(id=author_id, bot=False,
                                   mention=f"<@{author_id}>"),
            guild=SimpleNamespace(emojis=[]),
            channel=SimpleNamespace(id=channel_id, send=send),
            content=content)

    # Ong mật không bị chặn chỉ vì mật ong đã dùng trong cùng ván.
    bot.store.put("games", "910211", {
        "mode": "vn", "game_no": 5, "waiting": "ong",
        "used": ["mật ong"], "last": 910031, "chain": 1})
    bot.store.put("noitu_history", "910211:vn", {
        "game_no": 5, "active": True, "last_used": {"mật ong": 5}})
    asyncio.run(neko.on_message(msg(910211, 910032, "ong mật")))
    assert marks == [True]
    assert bot.store.user(910032)["gold"] == 300

    # History ghi thiếu mật ong nhưng used còn: mở ván mới vẫn khóa
    # exact còn 19 ván, không tick/Gold, âm chờ giữ nguyên.
    bot.store.put("games", "910212", {
        "mode": "vn", "game_no": 5, "waiting": "ong",
        "used": ["mật ong"], "last": 910031, "chain": 1})
    bot.store.put("noitu_history", "910212:vn", {
        "game_no": 5, "active": True, "last_used": {}})
    neko._begin_game(910212, "vn")
    hist = bot.store.get("noitu_history", "910212:vn")
    assert hist["game_no"] == 6
    assert hist["last_used"]["mật ong"] == 5
    doc = bot.store.get("games", "910212")
    doc["waiting"] = "mật"; doc["last"] = 910031
    bot.store.put("games", "910212", doc)
    asyncio.run(neko.on_message(msg(910212, 910033, "mật ong")))
    assert sent[-1] == ("Từ **mật ong** đã dùng rồi, đợi thêm "
                        "**19 ván** nữa mới dùng lại được!")
    assert marks == [True]
    assert bot.store.user(910033).get("gold", 0) == 0
    assert bot.store.get("games", "910212")["waiting"] == "mật"

    # Spam start/english đồng thời: chỉ một lần đổi ván trong 10 giây,
    # không thể nhảy từ ván 5 qua mốc mở khóa exact.
    async def spam_start():
        return await asyncio.gather(*[
            neko._try_begin_game(910212, "vn" if i % 2 == 0 else "en")
            for i in range(25)])
    results = asyncio.run(spam_start())
    assert sum(result is not None for result in results) == 1
    assert bot.store.get("games", "910212")["game_no"] == 7
    hist = bot.store.get("noitu_history", "910212:vn")
    assert hist["last_used"]["mật ong"] == 5


def test_noitu_wrong_start_cross_and_neko_reminder():
    """Sai âm đầu: X + nhắn 'Từ này không bắt đầu với tiếng: **ngùng**'
    kiểu Neko, âm chờ giữ nguyên, không Gold; nhắc trùng cùng người/
    cùng âm trong vài giây bị chặn, người khác vẫn được nhắc. Đúng âm
    đầu nhưng từ không có trong kho: chỉ X, không nhắn."""
    from inky.store import MemoryStore
    bot = _ready_bot(); neko = bot.get_cog("Neko")
    bot.store = neko.store = MemoryStore()
    marks, sent = [], []

    async def fake_mark(message, ok):
        marks.append(ok)
    neko._react_mark = fake_mark

    def msg(author_id, content):
        async def send(text, **kwargs):
            sent.append(text)
        return SimpleNamespace(
            author=SimpleNamespace(id=author_id, bot=False,
                                   mention=f"<@{author_id}>"),
            guild=SimpleNamespace(emojis=[]),
            channel=SimpleNamespace(id=910401, send=send),
            content=content)

    bot.store.put("games", "910401", {
        "mode": "vn", "game_no": 3, "waiting": "ngùng",
        "used": ["ngại ngùng"], "last": 910031, "chain": 1})
    asyncio.run(neko.on_message(msg(910032, "Ám ảnh")))    # sai âm đầu
    asyncio.run(neko.on_message(msg(910032, "Ám ảnh")))    # nhắc trùng: chặn
    asyncio.run(neko.on_message(msg(910033, "ám ảnh")))    # người khác: nhắc
    asyncio.run(neko.on_message(msg(910032, "ngùng zzz")))  # từ lạ: chỉ X
    assert marks == [False] * 4
    assert sent == ["Từ này không bắt đầu với tiếng: **ngùng**"] * 2
    assert bot.store.get("games", "910401")["waiting"] == "ngùng"
    assert bot.store.user(910032).get("gold", 0) == 0
    assert bot.store.user(910033).get("gold", 0) == 0


def test_stop_bang_opens_new_noitu_game_and_stops_vua():
    """stop!: kênh nối từ -> ván mới ngay (số ván +1, tránh từ khóa,
    chống spam); kênh Vua đang chạy -> dừng Vua, không đụng nối từ."""
    from inky.store import MemoryStore
    import inky.cogs_neko as cn
    bot = _ready_bot(); neko = bot.get_cog("Neko")
    bot.store = neko.store = MemoryStore()
    sent = []

    def msg(channel_id, author_id, content):
        async def send(text, **kwargs):
            sent.append(text)
        return SimpleNamespace(
            author=SimpleNamespace(id=author_id, bot=False,
                                   mention=f"<@{author_id}>"),
            guild=SimpleNamespace(emojis=[]),
            channel=SimpleNamespace(id=channel_id, send=send),
            content=content)

    seen_exclude = []
    real_opening = cn.nk.vn_opening
    cn.nk.vn_opening = lambda exclude=None: (
        seen_exclude.append(set(exclude or ())) or "mở đầu")
    try:
        bot.store.put("games", "910301", {
            "mode": "vn", "game_no": 5, "waiting": "loài",
            "used": ["chủng loài"], "last": 910021, "chain": 3})
        bot.store.put("noitu_history", "910301:vn", {
            "game_no": 5, "active": True,
            "last_used": {"từ khóa": 5, "chủng loài": 5}})
        asyncio.run(neko.on_message(msg(910301, 910021, "stop!")))
        assert sent == ["Lượt mới: **mở đầu** — nối **đầu**"]
        doc = bot.store.get("games", "910301")
        assert doc["game_no"] == 6 and doc["waiting"] == "đầu"
        assert doc["used"] == ["mở đầu"] and doc["last"] is None
        assert "từ khóa" in seen_exclude[0]  # từ mở tránh khóa 20 ván
        hist = bot.store.get("noitu_history", "910301:vn")
        assert hist["game_no"] == 6 and hist["active"] is True
        assert hist["last_used"]["mở đầu"] == 6
        # Spam stop! ngay sau: bỏ qua, không đổi ván tiếp, không nhắn thêm.
        asyncio.run(neko.on_message(msg(910301, 910022, "stop!")))
        assert len(sent) == 1
        assert bot.store.get("games", "910301")["game_no"] == 6
        # Kênh không có ván: stop! im lặng, không tự mở ván.
        asyncio.run(neko.on_message(msg(910302, 910021, "stop!")))
        assert len(sent) == 1
        assert bot.store.get("games", "910302") is None
        # Vua đang chạy (kể cả kênh cũng có nối từ): stop! dừng Vua trước,
        # ván nối từ giữ nguyên; stop! lần nữa mới đổi ván nối từ.
        neko._vua[910301] = {"round": 1, "scores": {}, "answer": "loài người"}
        asyncio.run(neko.on_message(msg(910301, 910021, "stop!")))
        assert sent[-1] == "Đã dừng Vua Tiếng Việt."
        assert 910301 not in neko._vua
        assert bot.store.get("games", "910301")["game_no"] == 6
    finally:
        cn.nk.vn_opening = real_opening


def test_bal_neko_template_with_pink_ticket_emoji():
    """iy bal đúng mẫu Neko: bag | @user, bạn hiện có **350** gold
    và **0** vé hồng trong tài khoản của mình; bỏ nối từ đã kiếm."""
    from pathlib import Path as _P
    from PIL import Image
    from inky.cogs_neko import EMOJI_FALLBACK
    from inky.store import MemoryStore
    assert "yan12_ticket" in EMOJI_FALLBACK
    ticket = _P("inky/assets/emoji/yan12_ticket.png")
    assert Image.open(ticket).size == (128, 128)
    assert ticket.stat().st_size < 256 * 1024
    bot = _ready_bot(); neko = bot.get_cog("Neko")
    bot.store = neko.store = MemoryStore()
    user = bot.store.user(910501)
    user.update(gold=350, ticket_neko=0, noitu_gold_earned=9999)
    bot.store.save_user(user)
    neko.emoji.app.update({
        "yan12_bag": "<:yan12_bag:1>",
        "yan8_gold": "<a:yan8_gold:2>",
        "yan12_ticket": "<:yan12_ticket:3>"})
    sent = []

    async def send(text, **kwargs):
        sent.append(text)
    member = SimpleNamespace(id=910501, mention="<@910501>")
    ctx = SimpleNamespace(author=member, guild=None, send=send)
    asyncio.run(neko.bal.callback(neko, ctx))
    assert sent == ["<:yan12_bag:1> | <@910501>, bạn hiện có **350 $** "
                    "<a:yan8_gold:2> và **0** <:yan12_ticket:3> "
                    "trong tài khoản của mình."]


def test_prefix_iy_replies_to_command_message_slash_unchanged():
    """Mọi lệnh iy: tin trả lời đầu reply vào tin lệnh (kể cả lỗi qua
    on_command_error dùng cùng ctx.send); slash không gắn reference."""
    import inspect
    from discord.ext import commands as _commands
    from inky.bot import InkyBot
    from inky.common import InkyContext
    assert inspect.signature(
        InkyBot.get_context).parameters["cls"].default is InkyContext
    calls = []

    async def fake_send(self, content=None, **kwargs):
        calls.append((content, kwargs))
        return SimpleNamespace(id=len(calls))
    real_send = _commands.Context.send
    _commands.Context.send = fake_send
    try:
        ref = SimpleNamespace(message_id=123)
        message = SimpleNamespace(
            id=123, to_reference=lambda fail_if_not_exists=True: ref)
        ctx = object.__new__(InkyContext)
        ctx.interaction = None
        ctx.message = message
        ctx._replied_to_command = False
        asyncio.run(ctx.send("kết quả"))
        asyncio.run(ctx.send("tin phụ"))
        assert calls[0][1]["reference"] is ref
        assert calls[0][1]["mention_author"] is False
        assert "reference" not in calls[1][1]
        # Slash: giữ interaction, không reference tin lệnh.
        calls.clear()
        ctx.interaction = SimpleNamespace()
        ctx._replied_to_command = False
        asyncio.run(ctx.send("slash"))
        assert "reference" not in calls[0][1]
        assert ctx.reply_reference() is None
    finally:
        _commands.Context.send = real_send


def test_party_lobby_xuxi_farm_views_layout():
    """Lobby/xù xì/farm nút gọn hàng đúng mẫu Neko."""
    import discord
    from inky.cogs_games import (EkView, FarmShopView, FarmView,
                                 LobbyView, XuxiView)
    from inky import games_logic as gl
    bot = _ready_bot()
    games = bot.get_cog("Games")
    # Xù xì: 3 nút một hàng.
    xx = XuxiView(games, 1, 1000).items
    assert [b.row for b in xx] == [0, 0, 0]
    assert [b.label.split()[-1] for b in xx] == ["Búa", "Kéo", "Bao"]
    assert all(b.style == discord.ButtonStyle.primary for b in xx)
    # Lobby nút 2 cột kiểu Kitsune, start khóa khi chưa đủ người.
    ww = LobbyView(games, "ww", {"host": 1, "players": [1]}).items
    assert [b.row for b in ww] == [0, 0, 1, 1, 2, 2, 3, 3]
    assert ww[2].disabled and "1/8" in ww[2].label
    ww8 = LobbyView(games, "ww",
                    {"host": 1, "players": list(range(8))}).items
    assert not ww8[2].disabled
    # Lobby spyfall: hàng chế độ, chế độ đang chọn blurple có ✓.
    spy = LobbyView(games, "spy",
                    {"host": 1, "players": [1, 2, 3],
                     "mode": "csbd2"}).items
    assert [b.row for b in spy] == [0, 0, 1, 1, 2, 2, 2]
    assert spy[6].label.startswith("✓")
    assert spy[6].style == discord.ButtonStyle.primary
    assert [b.label for b in spy[:4]] == [
        "🎮 Tham Gia", "🚪 Rời Phòng", "▶️ Bắt Đầu", "❌ Hủy Phòng"]
    assert spy[0].style == discord.ButtonStyle.primary
    assert spy[1].style == discord.ButtonStyle.secondary
    assert spy[2].style == discord.ButtonStyle.success
    assert spy[3].style == discord.ButtonStyle.danger
    assert not spy[2].disabled  # đủ 3 người
    # Lobby mèo nổ: start khóa khi 1 người, mở khi 2.
    ek1 = LobbyView(games, "ek", {"host": 1, "players": [1]}).items
    ek2 = LobbyView(games, "ek", {"host": 1, "players": [1, 2]}).items
    assert ek1[2].disabled and not ek2[2].disabled
    assert [b.label for b in ek2] == ["🎮 Tham Gia", "🚪 Rời Phòng",
                                      "▶️ Bắt Đầu", "❌ Hủy Phòng"]
    assert [b.row for b in ek2] == [0, 0, 1, 1]
    # Bàn mèo nổ nút 2 cột: Xem|Đánh / Rút|Nope / Bỏ cuộc.
    assert [b.row for b in EkView(games, 1).items] == [0, 0, 1, 1, 2]
    # Farm: bảng container, 9 nút 3 hàng đều trong khung, owner
    # trong custom_id (bền qua restart), disabled đúng trạng thái.
    import time as _time
    user = {"_id": "1", "gold": 0}
    farm_view = FarmView(games, 1, user)
    farm_btns = farm_view.items
    assert [b.label for b in farm_btns] == [
        "Trồng cây", "Trồng tùy chọn", "Thu hoạch", "Tưới cây",
        "Bón phân (0)", "Nhổ cây", "Bán hết", "Cửa hàng",
        "Mua đất · 1 ticket"]
    assert all(b.custom_id.startswith("inky_farm:1:")
               for b in farm_btns)
    # Vườn trống: chỉ Cửa hàng + Mua đất bấm được.
    assert [b.disabled for b in farm_btns] == [
        True, True, True, True, True, True, True, False, False]
    # Có hạt + cây chín + nông sản: trồng/thu/bán mở, tưới/bón khóa
    # (cây chín không tưới/bón được nữa).
    farm = gl.farm_of(user)
    farm["seeds"]["lua"] = 1
    farm["plots"].append({"crop": "lua", "planted": _time.time() - 400,
                          "ready": _time.time() - 10})
    farm["crops"]["lua"] = 2
    btns2 = FarmView(games, 1, user).items
    assert [b.disabled for b in btns2] == [
        False, False, False, True, True, False, False, False, False]
    assert btns2[6].label == "Bán hết · 180"
    # Shop container: Mua[1-4] hàng đầu, phân/refresh/về vườn hàng sau.
    shop_user = {"_id": "1", "gold": 0}
    gl.farm_shop(shop_user, _time.time())
    shop_btns = FarmShopView(games, 1, shop_user).items
    assert [b.label for b in shop_btns[:4]] == \
        ["Mua [1]", "Mua [2]", "Mua [3]", "Mua [4]"]
    assert shop_btns[4].label.startswith("Mua phân")
    assert "10,000" in shop_btns[5].label
    assert shop_btns[6].label == "Về nông trại"
    assert all(b.custom_id.startswith("inky_farmshop:1:")
               for b in shop_btns)
    assert gl.FARM_REFRESH_COST == 10_000
    # Emoji Farm yan20: đủ cây + trạng thái, file có thật, fallback
    # unicode, animated đúng bộ gif.
    from pathlib import Path as _P
    from inky.cogs_games import FARM_CROP_EMOJI
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    assert set(FARM_CROP_EMOJI) == set(gl.CROPS)
    emoji_dir = _P("inky/assets/emoji")
    for name in list(FARM_CROP_EMOJI.values()) + [
            "yan20_soil", "yan20_sprout", "yan20_ripe", "yan20_wilt",
            "yan20_seed", "yan20_sow", "yan20_basket", "yan20_water",
            "yan20_fert", "yan20_shop", "yan20_ticket"]:
        assert EMOJI_FALLBACK[name]  # fallback unicode không rỗng
        files = list(emoji_dir.glob(name + ".*"))
        assert len(files) == 1 and files[0].stat().st_size > 0, name
        assert (files[0].suffix == ".gif") == (name in ANIMATED_EMOJI), name


def test_reveal_frames_one_by_one_and_roll_gif():
    """Bầu cua/tài xỉu mở từng ô 1-2-3, ô chưa mở vẫn chạy."""
    import asyncio as _a
    from pathlib import Path as _P
    from PIL import Image
    from inky import util
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    assert util.reveal_frames(["A", "B", "C"], "R") == [
        "A R R", "A B R", "A B C"]
    assert util.reveal_frames(["1", "2", "3"], "R", " = **6**") == [
        "1 R R", "1 2 R", "1 2 3 = **6**"]
    edits = []

    class Msg:
        async def edit(self, content):
            edits.append(content)
    assert _a.run(util.reveal_steps(Msg(), ["a", "b"], delay=0))
    assert edits == ["a", "b"]

    class Bad:
        async def edit(self, content):
            raise RuntimeError("rate limit")
    assert not _a.run(util.reveal_steps(Bad(), ["a"], delay=0))
    assert "yan14_baucua_roll" in ANIMATED_EMOJI
    assert "yan14_baucua_roll" in EMOJI_FALLBACK
    gif = _P("inky/assets/emoji/yan14_baucua_roll.gif")
    im = Image.open(gif)
    assert im.size == (128, 128) and im.n_frames == 12
    assert gif.stat().st_size < 256_000
    games_src = _P("inky/cogs_games.py").read_text()
    neko_src = _P("inky/cogs_neko.py").read_text()
    assert games_src.count("reveal_steps") == 1
    assert neko_src.count("reveal_steps") == 1
    assert "yan14_baucua_roll" in games_src


def test_countdown_last_10_seconds_every_second():
    """Tài xỉu 45s/bầu cua 30s: 5s/mốc, 10 giây cuối đếm từng số."""
    import asyncio as _a
    from pathlib import Path as _P
    from inky import util
    assert util.countdown_marks(45) == [
        40, 35, 30, 25, 20, 15, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]
    assert util.countdown_marks(30) == [
        25, 20, 15, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]

    # Đồng hồ giả: nhịp ngủ 5s tới mốc 15, rồi đúng 1s cho 10..1.
    clock = {"t": 0.0}
    sleeps, ticks = [], []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        clock["t"] += seconds

    async def tick(mark):
        if mark == 9:
            raise RuntimeError("rate limit")  # lỗi một nhịp không sập
        ticks.append(mark)
        return True

    assert _a.run(util.countdown_ticks(
        45, 45, tick, now=lambda: clock["t"], sleep=fake_sleep))
    assert ticks == [40, 35, 30, 25, 20, 15, 10,
                     8, 7, 6, 5, 4, 3, 2, 1]  # thiếu 9 do lỗi edit
    # 40..10 cách nhau 5s (7 nhịp), 9..1 cách nhau 1s (9 nhịp).
    assert sleeps == [5] * 7 + [1] * 9
    assert clock["t"] == 44

    # Restart giữa ván (còn 12s): mốc cũ bị bỏ, không sửa dồn;
    # vẫn đếm đủ 10..1.
    clock["t"] = 33.0
    sleeps.clear()
    ticks.clear()
    assert _a.run(util.countdown_ticks(
        45, 45, tick, now=lambda: clock["t"], sleep=fake_sleep))
    assert ticks == [10, 8, 7, 6, 5, 4, 3, 2, 1]
    assert sleeps == [2] + [1] * 9

    # Cả hai cog dùng chung mốc đếm, reveal 1-2-3 giữ nguyên.
    games_src = _P("inky/cogs_games.py").read_text()
    neko_src = _P("inky/cogs_neko.py").read_text()
    assert "countdown_ticks(room[\"deadline\"], gl.BAUCUA_SECONDS" \
        in games_src
    assert "countdown_ticks(room[\"deadline\"], nk.TAIXIU_SECONDS" \
        in neko_src
    assert games_src.count("reveal_steps") == 1
    assert neko_src.count("reveal_steps") == 1


def test_room_summary_replies_to_room_embed():
    """Tổng kết bầu cua/tài xỉu reply vào tin embed phòng, không ping bot;
    tin phòng bị xóa (fail_if_not_exists) thì fallback gửi thường."""
    import asyncio as _a
    from pathlib import Path as _P
    from types import SimpleNamespace as _NS
    import discord
    from inky.common import send_room_summary

    sent = []

    class Channel:
        id = 111
        guild = _NS(id=222)

        async def send(self, content, **kwargs):
            sent.append((content, kwargs))
            return _NS(content=content)

    _a.run(send_room_summary(Channel(), 333, "**Tổng kết:**"))
    content, kwargs = sent[0]
    assert content == "**Tổng kết:**"
    assert kwargs["mention_author"] is False
    ref = kwargs["reference"]
    assert (ref.message_id, ref.channel_id, ref.guild_id) == (333, 111, 222)
    assert ref.fail_if_not_exists is True

    # Tin phòng đã bị xóa: lần gửi reply lỗi HTTP, gửi lại thường.
    sent.clear()

    class DeletedRoomChannel(Channel):
        async def send(self, content, **kwargs):
            sent.append((content, kwargs))
            if "reference" in kwargs:
                raise discord.HTTPException(
                    _NS(status=400, reason="Bad Request"), "unknown message")
            return _NS(content=content)

    _a.run(send_room_summary(DeletedRoomChannel(), 333, "**Tổng kết:**"))
    assert len(sent) == 2
    assert "reference" in sent[0][1]
    assert sent[1] == ("**Tổng kết:**", {})

    # Không có ID tin phòng thì gửi thường ngay.
    sent.clear()
    _a.run(send_room_summary(Channel(), None, "**Tổng kết:**"))
    assert sent == [("**Tổng kết:**", {})]

    # Cả bầu cua lẫn tài xỉu đều gửi tổng kết qua helper này, một
    # đường duy nhất có cờ summary_sent (reveal hỏng thì gửi đủ
    # result), reveal giữ nguyên.
    games_src = _P("inky/cogs_games.py").read_text()
    neko_src = _P("inky/cogs_neko.py").read_text()
    assert games_src.count("await send_room_summary(") == 1
    assert neko_src.count("await send_room_summary(") == 1
    assert "summary_sent" in games_src and "summary_sent" in neko_src
    assert games_src.count("reveal_steps") == 1
    assert neko_src.count("reveal_steps") == 1


def test_noitu_warnings_and_win_reply_to_player_message():
    """Sai âm đầu/tự nối/từ khóa/thắng: bot reply thẳng vào tin của
    người chơi (reference đúng tin đó, mention_author=False); ba cảnh
    báo tự xóa sau 5 giây, tin thắng/lượt mới không xóa."""
    from inky.store import MemoryStore
    import inky.cogs_neko as cn
    bot = _ready_bot(); neko = bot.get_cog("Neko")
    bot.store = neko.store = MemoryStore()
    sent = []

    reactions = []

    async def fake_mark(message, ok):
        reactions.append(("tick" if ok else "cross", message.id))
    neko._react_mark = fake_mark

    async def fake_en_score(message, score):
        reactions.append((f"score{score}", message.id))
    neko._react_en_score = fake_en_score

    def msg(channel_id, author_id, content, mid):
        async def send(text, **kwargs):
            sent.append((text, kwargs))
        return SimpleNamespace(
            id=mid,
            author=SimpleNamespace(id=author_id, bot=False,
                                   name=f"user{author_id}",
                                   mention=f"<@{author_id}>"),
            guild=SimpleNamespace(emojis=[]),
            channel=SimpleNamespace(id=channel_id, send=send),
            content=content,
            to_reference=lambda fail_if_not_exists=True:
                ("ref", mid, fail_if_not_exists))

    def assert_reply(index, mid, delete_after=5):
        kwargs = sent[index][1]
        assert kwargs["reference"] == ("ref", mid, False)
        assert kwargs["mention_author"] is False
        # Cảnh báo tự xóa sau 5 giây; tin thắng/lượt mới ở lại.
        assert kwargs["delete_after"] == delete_after

    # Sai âm đầu.
    bot.store.put("games", "920101", {
        "mode": "vn", "game_no": 3, "waiting": "mịt",
        "used": ["mờ mịt"], "last": 920001, "chain": 1})
    asyncio.run(neko.on_message(msg(920101, 920002, "mờ mịt", 5001)))
    assert sent[-1][0] == "Từ này không bắt đầu với tiếng: **mịt**"
    assert_reply(-1, 5001)
    # Tự nối từ hợp lệ.
    bot.store.put("games", "920102", {
        "mode": "vn", "game_no": 3, "waiting": "người",
        "used": ["loài người"], "last": 920003, "chain": 1})
    asyncio.run(neko.on_message(msg(920102, 920003, "người nhà", 5002)))
    assert sent[-1][0] == "Bạn đã trả lời lượt trước rồi, hãy đợi đối thủ!"
    assert_reply(-1, 5002)
    # Từ khóa 20 ván.
    bot.store.put("games", "920103", {
        "mode": "vn", "game_no": 20, "waiting": "loài",
        "used": ["chủng loài"], "last": None, "chain": 0})
    bot.store.put("noitu_history", "920103:vn", {
        "game_no": 20, "active": True, "last_used": {"loài người": 1}})
    asyncio.run(neko.on_message(msg(920103, 920004, "loài người", 5003)))
    assert "đã dùng rồi" in sent[-1][0]
    assert_reply(-1, 5003)
    # Thắng: tin thắng + lượt mới reply vào từ thắng.
    bot.store.put("games", "920104", {
        "mode": "vn", "game_no": 3, "waiting": "loài",
        "used": ["chủng loài"], "last": 920005, "chain": 1})
    real_move = cn.nk.vn_move

    def fake_win(game, content, author_id, history=None):
        game["history"] = dict(history or {}, **{"loài người": 3})
        return "win"
    cn.nk.vn_move = fake_win
    try:
        asyncio.run(neko.on_message(msg(920104, 920006, "loài người", 5004)))
    finally:
        cn.nk.vn_move = real_move
    # Tin thắng thường đúng mẫu Neko: username plain không mention,
    # ngăn nghìn dấu phẩy, không embed/số dư/breakdown.
    win_text = sent[-1][0]
    assert sent[-1][1].get("embed") is None
    assert win_text.startswith(
        "Không còn từ để nối tiếp. **user920006** thắng và nhận "
        "**1,600** ")
    assert "<@920006>" not in win_text
    assert "số dư" not in win_text
    assert "+300" not in win_text and "1,300" not in win_text
    assert bot.store.user(920006)["gold"] == 1600
    assert "\nLượt mới bắt đầu với từ: **" in win_text
    assert_reply(-1, 5004, delete_after=None)
    # Thắng EN kiểu đua 10 từ: tin thường, tick rồi emoji số 10 cạnh
    # nhau trên từ thắng, ván mới reset điểm đua về rỗng.
    bot.store.put("games", "920105", {
        "mode": "en", "game_no": 3, "waiting": "e",
        "used": ["apple"], "last": 920007, "chain": 18,
        "scores": {"920008": 9, "920007": 9}})
    real_en_move = cn.nk.en_move

    def fake_en_win(game, content, author_id, history=None):
        game["history"] = dict(history or {}, **{"echo": 3})
        game["scores"] = {"920008": 10, "920007": 9}
        game["score"] = 10
        game["win_reason"] = "race"
        return "win"
    cn.nk.en_move = fake_en_win
    try:
        asyncio.run(neko.on_message(msg(920105, 920008, "echo", 5005)))
    finally:
        cn.nk.en_move = real_en_move
    en_text = sent[-1][0]
    assert sent[-1][1].get("embed") is None
    assert en_text.startswith(
        "Đủ 10 từ đúng. **user920008** thắng và nhận "
        "**800** ")
    assert "<@920008>" not in en_text
    assert "số dư" not in en_text
    assert "\nLượt mới bắt đầu với từ: **" in en_text
    assert reactions[-2:] == [("tick", 5005), ("score10", 5005)]
    assert bot.store.get("games", "920105")["scores"] == {}
    assert_reply(-1, 5005, delete_after=None)


def test_cf_owo_spin_message_edited_to_result():
    """CF kiểu OwO: tin xu quay (GIF lật head/tail) sửa tại chỗ thành
    mặt kết quả + thắng 2X/mất hết; all = toàn bộ số dư, không cược
    quá số dư; cú pháp hai chiều."""
    from pathlib import Path as _P
    from PIL import Image as _Im
    from inky.store import MemoryStore
    import inky.cogs_games as cg
    # Asset: head/tail 128, GIF quay nhiều frame <256KB.
    for name in ("yan15_coin_head", "yan15_coin_tail"):
        assert _Im.open(_P(f"inky/assets/emoji/{name}.png")).size == (128, 128)
    spin = _Im.open(_P("inky/assets/emoji/yan15_coin_spin.gif"))
    assert spin.size == (128, 128) and spin.n_frames > 8
    assert _P("inky/assets/emoji/yan15_coin_spin.gif").stat().st_size < 256 * 1024

    bot = _ready_bot(); games = bot.get_cog("Games"); neko = bot.get_cog("Neko")
    bot.store = games.store = neko.store = MemoryStore()
    neko.emoji.app.update({
        "yan8_gold": "<a:yan8_gold:1>", "yan15_coin_spin": "<a:spin:2>",
        "yan15_coin_head": "<:head:3>", "yan15_coin_tail": "<:tail:4>"})
    user = bot.store.user(930001); user["gold"] = 1000
    bot.store.save_user(user)
    sent, edits = [], []

    class FakeMessage:
        async def edit(self, content=None, **kwargs):
            edits.append(content)

    def ctx():
        async def send(text, **kwargs):
            sent.append(text)
            return FakeMessage()
        return SimpleNamespace(
            author=SimpleNamespace(id=930001, mention="<@930001>"),
            guild=SimpleNamespace(emojis=[]), send=send)

    real_flip, real_sleep = cg.gl.coinflip, cg.CF_SPIN_SECONDS
    assert real_sleep == 10  # OwO: xu quay đủ 10 giây mới ra kết quả
    cg.CF_SPIN_SECONDS = 0
    try:
        # iy cf up 400 -> ra Úp (tail) thắng 800.
        cg.gl.coinflip = lambda choice: ("up", choice == "up")
        asyncio.run(games.cf.callback(games, ctx(), "up", "400"))
        assert sent[-1] == ("<@930001> đã cược **400** <a:yan8_gold:1> "
                            "và chọn **Úp**\nXu đang quay... <a:spin:2>")
        assert edits[-1] == ("<@930001> đã cược **400** <a:yan8_gold:1> "
                             "và chọn **Úp**\n<:tail:4> và thắng **800** "
                             "<a:yan8_gold:1>!")
        assert bot.store.user(930001)["gold"] == 1400
        # iy cf all (mặc định ngửa) -> ra Úp, mất hết.
        asyncio.run(games.cf.callback(games, ctx(), "all", ""))
        assert "chọn **Ngửa**" in sent[-1] and "Xu đang quay..." in sent[-1]
        assert edits[-1].endswith("<:tail:4> và mất hết... :c")
        assert bot.store.user(930001)["gold"] == 0
        # Cược quá số dư: báo lỗi, không gửi tin quay, không trừ.
        asyncio.run(games.cf.callback(games, ctx(), "100", "heads"))
        assert "Không đủ $" in sent[-1]
        assert bot.store.user(930001)["gold"] == 0
    finally:
        cg.gl.coinflip, cg.CF_SPIN_SECONDS = real_flip, real_sleep


def test_meono_board_blackjack_spy_views():
    from inky import games_logic as gl
    from inky.cogs_games import BlackjackView, EkView, SpyView
    import random
    bot = _ready_bot()
    games = bot.get_cog("Games")
    # /meono gọi thẳng mở lobby (không phải group), iy meono stop dừng khẩn.
    meono = bot.get_command("meono")
    assert meono is not None
    slash_meono = next(c for c in bot.tree.get_commands()
                       if c.name == "meono")
    assert [p.name for p in slash_meono.parameters] == ["hanh_dong"]
    assert bot.get_command("blackjack") is bot.get_command("bj")
    # Bàn Mèo Nổ: nút Xem/Đánh/Rút (số lượt)/Nope/Bỏ cuộc.
    state = gl.ek_new([1, 2, 3], random.Random(5))
    state["turns_left"] = 2
    games._ek[4242] = state
    labels = [b.label for b in EkView(games, 4242, state).items]
    assert labels == ["🎴 Xem bài", "🃏 Đánh bài",
                      "⬇️ Rút bài (còn 2 lượt)", "🚫 Nope", "🏳️ Bỏ cuộc"]
    embed = games.ek_embed(4242)
    assert embed.title.startswith("💣 Mèo Nổ - Lượt của")
    field_text = "\n".join(f"{f.name}\n{f.value}" for f in embed.fields)
    assert [f.name for f in embed.fields][:3] == [
        "🃏 Bộ bài", "🎯 Lượt rút", "👥 Người chơi"]
    assert "Còn **" in field_text and "Hướng vòng" in field_text
    assert "Chồng bỏ" in field_text and "Gỡ Bom x1" in field_text
    assert "nmn stop" not in field_text
    assert not embed.footer.text
    # Đang chờ Nope: nút Nope bật, Đánh/Rút tắt.
    state["hands"]["1"] = ["bo_luot"]
    assert gl.ek_declare(state, 1, "bo_luot") is None
    view = EkView(games, 4242, state)
    disabled = {b.label: b.disabled for b in view.items}
    assert disabled["🚫 Nope"] is False
    assert disabled["🃏 Đánh bài"] is True
    assert any(f.name.startswith("⏳ Chờ Nope")
               for f in games.ek_embed(4242).fields)
    games._ek.pop(4242, None)
    # Blackjack: bàn ảnh PNG + nút một hàng emoji custom, không unicode.
    game = gl.bj_new(1000, deck=["5♠", "9♥", "6♦", "7♣", "10♠", "2♥"])
    bj_labels = [b.label for b in BlackjackView(games, 1, game).items]
    assert bj_labels == ["Rút", "Dằn", "Số dư"]
    board, file = games._bj_board(1, "Zi_K", game)
    comps = board.to_components()[0]["components"]
    kinds = [c["type"] for c in comps]
    assert 12 in kinds  # MediaGallery ảnh bàn
    assert [len(c["components"]) for c in comps if c["type"] == 1] == [3]
    text = "\n".join(c.get("content", "") for c in comps)
    assert "Blackjack Inky" in text and "**1,000**" in text
    assert not any(ch in text for ch in "🂡🃏✋🎩💰🏆")
    assert file.filename == "blackjack.png"
    from PIL import Image as _Im
    import io as _io
    png = file.fp.read()
    assert _Im.open(_io.BytesIO(png)).size == (760, 632)
    # Xong ván: Chơi lại cùng cược + Số dư, accent theo kết quả.
    done, _f = games._bj_board(1, "Zi_K", game, reveal=True,
                               outcome="win", payout=2000, balance=3000)
    assert [b.label for b in done.items] == ["Chơi lại 1,000", "Số dư"]
    assert done.items[0].custom_id == "inky_bj:again:1:1000"
    # Render 4 trạng thái + cache trả cùng bytes.
    from inky.cards import render_blackjack_table
    for kw in (dict(dealer=["6♦", "9♥"], player=["7♦", "3♠"]),
               dict(dealer=["8♦", "9♥"], player=["10♠", "8♥"],
                    reveal=True, outcome="win"),
               dict(dealer=["10♣", "6♠"], player=["10♥", "9♦", "5♣"],
                    reveal=True, outcome="lose"),
               dict(dealer=["9♣", "7♠"], player=["A♠", "K♥"],
                    reveal=True, outcome="blackjack")):
        img = render_blackjack_table(player_name="Zi_K", **kw)
        assert _Im.open(_io.BytesIO(img)).size == (760, 632)
    assert render_blackjack_table(["6♦", "9♥"], ["7♦", "3♠"]) == \
        render_blackjack_table(["6♦", "9♥"], ["7♦", "3♠"])
    # Spyfall CSBĐ1 không có nút đoán địa điểm, Cổ Điển có.
    spy_labels = [b.label for b in SpyView(games, 1, [1, 2, 3],
                                           show_guess=False).items]
    assert not any("Đoán địa điểm" in label for label in spy_labels)
    spy_labels = [b.label for b in SpyView(games, 1, [1, 2, 3]).items]
    assert any("Đoán địa điểm" in label for label in spy_labels)


def test_help_board_neko_style():
    import discord
    from inky.bot import (HELP_CATEGORIES, HelpView, help_category_embed,
                          help_home_embed)
    home = help_home_embed()
    assert home.color == discord.Color.red()
    assert home.description.startswith("# Hướng dẫn sử dụng BOT")
    assert "🔮" not in home.description
    assert [(f.name, f.inline) for f in home.fields] == [
        ("Invite", False), ("Hỗ trợ", False), ("Donate", False)]
    assert "Chưa mở donate" not in home.fields[2].value
    assert "VietQR/Napas 247" in home.fields[2].value
    assert "client_id=1585208511174938647" in home.fields[0].value
    assert "scope=bot+applications.commands" in home.fields[0].value
    view = HelpView()
    assert view.timeout is None  # persistent qua restart
    select = view.items[0]
    assert select.custom_id == "inky_help_category"
    assert select.placeholder == "Chọn mục trợ giúp"
    # Người khác bấm được; đúng một request edit_message
    # (ack+edit) thay defer -> edit_original_response.
    events = []

    class Resp:
        def is_done(self):
            return bool(events)

        async def edit_message(self, **kwargs):
            assert kwargs["content"] is None and kwargs["embed"] is None
            assert kwargs["attachments"] == []
            events.append(
                ("edit", _board_text(kwargs["view"]).splitlines()[0]))
            return SimpleNamespace(resource=None)

    interaction = SimpleNamespace(
        user=SimpleNamespace(id=999), data={"values": ["gold"]},
        response=Resp(),
        message=SimpleNamespace(id=777, attachments=[],
                                components=[]),
        followup=SimpleNamespace(
            send=lambda *a, **k: asyncio.sleep(0)))
    asyncio.run(select.callback(interaction))
    assert events == [("edit", "# Hướng dẫn kiếm Đô")]
    assert [o.label for o in select.options] == [
        "Trang chính • Donate", "Minigame & Casino", "Gacha động vật", "Câu cá 320 loài",
        "Săn thú 180 loài", "Chơi nối từ",
        "Vua Tiếng Việt",
        "Nối từ tiếng anh", "Kiếm Đô", "Game Bầu Cua", "Game Xù xi",
        "Tính năng khác", "Pet, kết hôn, shop",
        "Bài, Wordle, Boss, Casino mới", "Thông tin BOT"]
    assert all(o.emoji is None and o.description for o in select.options)
    bodies = {k: help_category_embed(k).description
              for k, _l, _d, _b in HELP_CATEGORIES}
    # Heading chính đổi theo mục kiểu Neko, không giữ heading trang đầu
    headings = {k: b.splitlines()[0] for k, b in bodies.items()}
    # Heading icon custom theo mục; chưa gắn emoji thì bỏ icon,
    # không unicode mặc định (🔮/🎮/🎰/🎣/🦌 đều hết).
    assert headings == {
        "minigame": "# Các Game Minigame & Casino",
        "gacha": "# Gacha Động Vật",
        "cauca": "# Câu Cá 320 Loài",
        "santhu": "# Săn Thú 180 Loài",
        "noitu": "# Hướng dẫn chơi nối từ",
        "vua": "# Vua Tiếng Việt",
        "wordchain": "# Hướng dẫn chơi Nối từ tiếng Anh (Word Chain)",
        "gold": "# Hướng dẫn kiếm Đô",
        "baucua": "# Game Bầu Cua",
        "xuxi": "# Game Xù xi",
        "khac": "# Tính năng khác",
        "pet": "# Pet, Kết Hôn & Shop",
        "copygame": "# Bài, Wordle, Boss & Casino Mới",
        "bot": "# Thông tin BOT"}
    assert all("🔮" not in b for b in bodies.values())
    # Có emoji custom thật thì heading hiện markup <:tên:id>.
    custom = help_category_embed(
        "gold", emoji=lambda name: f"<:{name}:123>").description
    assert custom.splitlines()[0] == \
        "# <:yan12_bag:123> Hướng dẫn kiếm Đô"
    assert all("Hướng dẫn sử dụng BOT" not in b for b in bodies.values())
    assert "+300 $" in bodies["noitu"] and "1.600" in bodies["noitu"]
    assert "+150 $" in bodies["wordchain"] and "+800 $" in bodies["wordchain"]
    assert "10 từ" in bodies["wordchain"]
    assert "+500 $" in bodies["vua"]
    for cmd in ("iydaily", "iybal", "iygive", "iyme"):
        assert cmd in bodies["gold"]
    for cmd in ("iytaixiu", "iybj", "iycf", "iyslot", "iymines",
                "iymeono", "iyspyfall", "iymasoi", "iyfarm", "iyfish",
                "iyarmy", "iyboss", "iypvp"):
        assert cmd in bodies["minigame"], cmd
    assert "iybaucua" in bodies["baucua"] and "iyxuxi" in bodies["xuxi"]
    assert "/mute" in bodies["khac"] and "/confess" in bodies["khac"]
    joined = "\n".join(bodies.values()).lower()
    for cmd in ("rmbg", "lixi", "monopoly", "anxin", "check-var",
                "them-tu", "report", "farmhelp"):
        assert cmd in joined, cmd
    # Help hiển thị cho người dùng không nhắc Neko
    visible = (home.description + "\n" + joined + "\n" + "\n".join(
        f"{o.label} {o.description}" for o in select.options)).lower()
    assert "neko" not in visible
    assert "minigame và nối từ kiếm $" in bodies["bot"].lower()


def test_joined_iy_prefix_parse():
    bot = _ready_bot()
    bot._connection.user = SimpleNamespace(id=1)

    def parse(content):
        msg = SimpleNamespace(content=content, _state=bot._connection,
                              author=SimpleNamespace(id=42, bot=False))
        ctx = asyncio.run(bot.get_context(msg))
        assert msg.content == content  # nội dung gốc không bị sửa vĩnh viễn
        return ctx

    for content, name in [
            ("iydaily", "daily"), ("iybal", "bal"), ("iyhelp", "help"),
            ("iytaixiu", "taixiu"), ("iybaucua", "baucua"),
            ("iyxuxi 100", "xu-xi"), ("iymeono", "meono"),
            ("iyspyfall", "spyfall"), ("iymasoi", "masoi"),
            ("iyfarm", "farm"), ("iyfish", "fish"), ("iybj 100", "bj"),
            ("iycf 100 ngua", "cf"), ("iyrank", "rank"), ("iy rank", "rank"), ("iygive @u 2k", "give"),
            ("iynoitu start", "noitu"), ("IyDaily", "daily"),
            ("iy daily", "daily"), ("iyfarmshop", "farm"),
            ("iynoitustart", "noitu")]:
        ctx = parse(content)
        assert ctx.command is not None and ctx.command.name == name, content
    # Không phá nối từ/chat thường: không khớp lệnh thì không nhận
    for content in ("iyên ương", "iyxyz", "iy", "mèo nổ", "daily"):
        assert parse(content).command is None, content


def test_rank_board_neko_style():
    from inky.cogs_neko import RANK_BLUE, RankView, rank_embed
    bot_user_id = 999000111222333444  # khác application/client ID
    guild_a, guild_b = 1001, 1002
    users = [
        # Chính bot Inky (bot user ID thật) stats cao nhất bị loại mọi bảng
        {"_id": str(bot_user_id), "rank_stats": {
            str(guild_a): {"vn_wins": 99, "vn_moves": 999,
                           "en_wins": 99, "en_moves": 999, "vua_wins": 99},
            str(guild_b): {"vn_wins": 88, "vn_moves": 888}}},
        # Application ID không tự bị coi là bot nếu không phải bot user ID
        {"_id": "1585208511174938647", "rank_stats": {
            str(guild_a): {"vn_wins": 50, "vn_moves": 500,
                           "en_wins": 50, "en_moves": 500, "vua_wins": 50}}},
        {"_id": "111", "rank_stats": {
            str(guild_a): {"vn_wins": 3, "vn_moves": 40,
                           "en_wins": 1, "en_moves": 9, "vua_wins": 7},
            str(guild_b): {"vn_wins": 6, "vn_moves": 70, "vua_wins": 4}}},
        {"_id": "222", "rank_stats": {
            str(guild_a): {"vn_wins": 5, "vn_moves": 60, "vua_wins": 2}}},
        {"_id": "333", "gold": 100},  # chưa chơi -> không lên bảng
    ]
    e = rank_embed(users, "vn", guild_id=guild_a,
                   exclude_ids={bot_user_id})
    assert e.title == "Ranking Nối Từ tiếng Việt"
    assert e.color == RANK_BLUE and e.timestamp is not None
    assert e.description.splitlines() == [
        "1. <@1585208511174938647> - Wins: 50, Total: 500",
        "2. <@222> - Wins: 5, Total: 60",
        "3. <@111> - Wins: 3, Total: 40"]
    assert str(bot_user_id) not in e.description
    # Server B bảng riêng, không lẫn dữ liệu server A
    other = rank_embed(users, "vn", guild_id=guild_b,
                       exclude_ids={bot_user_id})
    assert other.description == "1. <@111> - Wins: 6, Total: 70"
    en = rank_embed(users, "en", guild_id=guild_a,
                    exclude_ids={bot_user_id})
    assert en.title == "Ranking Word Chain (tiếng Anh)"
    assert en.description.splitlines() == [
        "1. <@1585208511174938647> - Wins: 50, Total: 500",
        "2. <@111> - Wins: 1, Total: 9"]
    vua = rank_embed(users, "vua", guild_id=guild_a,
                     exclude_ids={bot_user_id})
    assert vua.title == "Ranking Vua Tiếng Việt"
    assert vua.description.splitlines() == [
        "1. <@1585208511174938647> - Wins: 50",
        "2. <@111> - Wins: 7", "3. <@222> - Wins: 2"]
    assert "Total" not in vua.description
    assert rank_embed([], "vn", guild_id=guild_a).description == \
        "Chưa có dữ liệu xếp hạng."
    assert rank_embed(users, "vn").description == \
        "Chưa có dữ liệu xếp hạng."  # DM/không guild không hiện bảng gộp
    # Top 20, không huy chương/bold
    many = [{"_id": str(1000 + i), "rank_stats": {
        str(guild_a): {"vn_wins": i, "vn_moves": i}}}
        for i in range(1, 26)]
    lines = rank_embed(many, "vn", guild_id=guild_a).description.splitlines()
    assert len(lines) == 20 and lines[0].startswith("1. <@1025>")
    assert "**" not in "\n".join(lines)
    # Select persistent, người khác bấm được, ack defer trước khi đọc store
    events = []

    class RankStore:
        def list_all(self, coll):
            events.append(("store", coll))
            return users

    fake_cog = SimpleNamespace(
        store=RankStore(),
        bot=SimpleNamespace(user=SimpleNamespace(id=bot_user_id)))
    view = RankView(fake_cog)
    assert view.timeout is None
    select = view.items[0]
    assert select.custom_id == "inky_rank_game"
    assert select.placeholder == "Chọn game ranking để hiển thị"
    assert [(o.label, o.value) for o in select.options] == [
        ("Nối Từ tiếng Việt", "vn"), ("Word Chain (tiếng Anh)", "en"),
        ("Vua Tiếng Việt", "vua"),
        ("Đổi Chữ (tiếng Anh)", "ladder")]
    assert all(o.description.startswith("Hiển thị bảng xếp hạng")
               for o in select.options)

    class Resp:
        def is_done(self):
            return "defer" in events

        async def defer(self, **kw):
            events.append("defer")

    async def edit_original_response(**kwargs):
        assert kwargs["content"] is None and kwargs["embed"] is None
        events.append(("edit", _board_text(kwargs["view"])))

    interaction = SimpleNamespace(
        user=SimpleNamespace(id=111), guild_id=guild_b,
        data={"values": ["vua"]}, response=Resp(),
        client=SimpleNamespace(user=SimpleNamespace(id=bot_user_id)),
        edit_original_response=edit_original_response)
    asyncio.run(select.callback(interaction))
    assert events[0] == "defer" and events[1] == ("store", "users")
    assert events[2][0] == "edit"
    assert "1. <@111> - Wins: 4" in events[2][1]
    # Lệnh rank: DM báo dùng trong server; trong guild hiện đúng bảng guild
    # và loại bot user ID thật lấy từ ctx.me.
    from inky.cogs_neko import Neko
    sent = []

    async def fake_send(*args, **kwargs):
        sent.append((args, kwargs))

    fake_self = SimpleNamespace(store=RankStore(), bot=fake_cog.bot)
    dm_ctx = SimpleNamespace(guild=None, me=SimpleNamespace(id=bot_user_id),
                             bot=fake_cog.bot, send=fake_send)
    asyncio.run(Neko.rank.callback(fake_self, dm_ctx))
    assert "trong server" in sent[-1][0][0]
    guild_ctx = SimpleNamespace(
        guild=SimpleNamespace(id=guild_a),
        me=SimpleNamespace(id=bot_user_id), bot=fake_cog.bot,
        send=fake_send)
    asyncio.run(Neko.rank.callback(fake_self, guild_ctx))
    rank_kwargs = sent[-1][1]
    assert "embed" not in rank_kwargs  # bảng container, không embed rời
    assert str(bot_user_id) not in _board_text(rank_kwargs["view"])
    assert "<@222> - Wins: 5" in _board_text(rank_kwargs["view"])
    assert isinstance(rank_kwargs["view"], RankView)
    # Reward cộng ranking đúng guild + mode, tổng cá nhân /me cộng chung
    from inky import neko_logic as nk
    u = {}
    nk.reward_noitu_move(u, won=True, mode="en", guild_id=guild_a)
    nk.reward_noitu_move(u, mode="vn", guild_id=guild_b)
    nk.record_vua_rank_win(u, guild_id=guild_b)
    assert u["rank_stats"][str(guild_a)] == {"en_moves": 1, "en_wins": 1}
    assert u["rank_stats"][str(guild_b)] == {"vn_moves": 1, "vua_wins": 1}
    assert u["noitu_wins"] == 1 and u["noitu_moves"] == 2
    # Migration reset ranking cũ một lần, giữ Gold/ticket/farm/tổng cá nhân
    from inky.store import MemoryStore
    store = MemoryStore()
    store.put("users", "111", {
        "gold": 12345, "ticket_neko": 3, "farm": {"plots": 4},
        "noitu_wins": 9, "noitu_moves": 90, "vua_round_wins": 8,
        "vua_wins": 2, "noitu_vn_wins": 9, "noitu_vn_moves": 90,
        "wc_wins": 4, "wc_moves": 40,
        "rank_stats": {str(guild_a): {"vn_wins": 9, "vn_moves": 90}}})
    assert nk.migrate_ranking_reset(store) is True
    migrated = store.user(111)
    assert migrated["gold"] == 12345 and migrated["ticket_neko"] == 3
    assert migrated["farm"] == {"plots": 4}
    assert (migrated["noitu_wins"], migrated["noitu_moves"]) == (9, 90)
    assert (migrated["vua_round_wins"], migrated["vua_wins"]) == (8, 2)
    assert migrated["rank_stats"] == {}
    assert not any(k in migrated for k in
                   ("noitu_vn_wins", "noitu_vn_moves", "wc_wins", "wc_moves"))
    # Dữ liệu mới sau reset không bị reset lại khi restart/migration chạy lại
    nk.reward_noitu_move(migrated, won=True, mode="vn", guild_id=guild_a)
    store.save_user(migrated)
    assert nk.migrate_ranking_reset(store) is False
    assert store.user(111)["rank_stats"][str(guild_a)] == {
        "vn_moves": 1, "vn_wins": 1}


def test_beauty_lobby_boards_kitsune_style():
    """Lobby 3 game + bàn Mèo Nổ bố cục mẫu Kitsune Kou gửi."""
    import discord
    from inky import games_logic as gl
    import random as _r
    bot = _ready_bot()
    games = bot.get_cog("Games")
    lobby = {"host": 1, "players": [1, 2], "channel_id": 555,
             "mode": "classic", "self_pick": False, "show_roles": False}
    e = games.ek_lobby_embed(lobby)
    assert e.title == "💣 PHÒNG CHỜ MÈO NỔ (EXPLODING KITTENS)"
    assert e.color == discord.Color.from_rgb(230, 126, 34)
    assert "trò chơi sinh tồn đầy kịch tính **Mèo Nổ**" in e.description
    assert e.fields[0].name == "👥 Người chơi hiện tại (2/10):"
    assert e.fields[0].value.splitlines()[0] == "1. <@1> 👑 [Chủ phòng]"
    assert "*(Yêu cầu tối thiểu 2 người" in e.fields[-2].value
    assert "> ⏳ Phòng sẽ tự đóng sau **2 phút**" in e.fields[-2].value
    # Kênh/phòng tự đóng là chữ thường trong nội dung, không footer mờ.
    assert e.fields[-1].value.startswith(
        "*Phòng tự đóng sau 2 phút • Mèo Nổ • Kênh:")
    assert not e.footer.text
    for embed, title in (
            (games.spy_lobby_embed(lobby), "PHÒNG CHỜ SPYFALL"),
            (games.ww_lobby_embed(lobby), "PHÒNG CHỜ MA SÓI")):
        assert title in embed.title
        assert embed.fields[0].name.startswith("👥 Người chơi hiện tại")
        assert "> ⏳ Phòng sẽ tự đóng sau" in embed.fields[-2].value
        assert "Kênh:" in embed.fields[-1].value
        assert not embed.footer.text
    # Bàn EK: field tách rõ, footer gọn không nmn.
    state = gl.ek_new([1, 2], _r.Random(3))
    games._ek[777001] = state
    board = games.ek_embed(777001)
    assert [f.name for f in board.fields] == [
        "🃏 Bộ bài", "🎯 Lượt rút", "👥 Người chơi", "📌 Lưu ý"]
    assert "▶️ <@1>" in board.fields[2].value
    assert "Bỏ cuộc phạt 2,000 $" in board.fields[-1].value
    assert not board.footer.text
    games._ek.pop(777001, None)


def test_persistent_views_survive_restart_simulation():
    """Mô phỏng restart: cog mới + cache trống, store cũ -> bấm nút
    bàn Mèo Nổ cũ rút/Nope, lobby cũ join/start, phòng tài xỉu cũ
    cược, dynamic Spy/WW, xù xì/BJ/mine theo message_id, timer hết
    hạn tự chốt."""
    import asyncio as _a
    import random as _r
    import re as _re
    import time as _t
    from inky import games_logic as gl
    from inky.cogs_games import (EkView, Games, LobbyView, MineCashButton,
                                MineCellButton,
                                SpyVoteButton, WwTargetSelect, XuxiView)
    from inky.cogs_neko import TaiXiuView
    bot = _ready_bot()
    games, neko = bot.get_cog("Games"), bot.get_cog("Neko")
    store = bot.store

    class Resp:
        def __init__(self, events):
            self.events, self.done = events, False

        def is_done(self):
            return self.done

        async def defer(self, **kw):
            self.done = True
            self.events.append("defer")

        async def send_message(self, *a, **kw):
            self.done = True
            self.events.append(("send", a, kw))

        async def send_modal(self, modal):
            self.done = True
            self.events.append(("modal", modal))

    class Follow:
        def __init__(self, events):
            self.events = events

        async def send(self, *a, **kw):
            self.events.append(("followup", a, kw))

    def interaction(uid, channel_id, message_id=1, values=None):
        events = []
        inter = SimpleNamespace(
            user=SimpleNamespace(id=uid),
            channel=SimpleNamespace(id=channel_id, guild=None),
            guild=None, message=SimpleNamespace(id=message_id),
            data={"values": values or []}, response=Resp(events),
            followup=Follow(events), client=bot)
        inter.events = events

        async def edit_original_response(**kw):
            events.append(("edit", kw))
        inter.edit_original_response = edit_original_response
        return inter

    def restarted_games():
        # Cog mới cache trống như sau restart, cùng store bền.
        cog = Games.__new__(Games)
        cog.bot, cog.store = bot, store
        cog._tasks, cog._restored = {}, False
        from inky.cogs_games import _StateDict
        cog._ww = _StateDict(cog, "ww")
        cog._spy = _StateDict(cog, "spy")
        cog._ek = _StateDict(cog, "ek")
        return cog

    async def scenario():
        # --- Bàn Mèo Nổ cũ: rút bài ---
        state = gl.ek_new([11, 22], _r.Random(7))
        state["message_id"] = 9001
        state["deck"] = ["xao_bai"] * 10  # rút an toàn, không nổ
        games._ek[61001] = state
        hand_before = len(state["hands"]["11"])
        cog2 = restarted_games()
        assert dict.__len__(cog2._ek) == 0  # cache nguội sau restart
        draw = next(b for b in EkView(cog2, 0).items
                    if b.custom_id == "inky_ek:draw")
        inter = interaction(11, 61001, 9001)
        await draw.callback(inter)
        assert inter.events[0] == "defer"  # ack ngay
        saved = store.get("ek_games", "61001")
        assert len(saved["hands"]["11"]) == hand_before + 1
        assert saved["turn_deadline"] > _t.time()
        assert any(e[0] == "edit" for e in inter.events[1:])
        # --- Chờ Nope cũ: bấm Nope ---
        state = cog2._ek.get(61001)
        current = gl.ek_current(state)
        other = 22 if current == 11 else 11
        state["hands"][str(current)] = ["bo_luot"]
        state["hands"][str(other)] = ["nope", "go_bom"]
        assert gl.ek_declare(state, current, "bo_luot") is None
        cog2._save_state("ek", 61001, state)
        cog3 = restarted_games()
        nope = next(b for b in EkView(cog3, 0).items
                    if b.custom_id == "inky_ek:nope")
        inter = interaction(other, 61001, 9001)
        await nope.callback(inter)
        saved = store.get("ek_games", "61001")
        assert saved["pending"]["nopes"] == 1
        assert saved["nope_deadline"] > _t.time()
        # Timer Nope hết hạn khi restart: tự chốt (bị chặn, hết pending)
        saved["nope_deadline"] = _t.time() - 1
        store.put("ek_games", "61001", saved)
        cog4 = restarted_games()
        sent = []

        class FakeChannel:
            id = 61001
            guild = None

            async def fetch_message(self, mid):
                return SimpleNamespace(
                    id=mid,
                    edit=lambda **kw: _a.sleep(0, result=sent.append(kw)))

            async def send(self, *a, **kw):
                sent.append((a, kw))
                return SimpleNamespace(id=9002)
        bot.get_channel = lambda cid: FakeChannel()
        cog4._restore_games()
        await _a.sleep(0.2)
        saved = store.get("ek_games", "61001")
        assert not saved.get("pending")
        for task in cog4._tasks.values():
            task.cancel()
        cog4._ek.pop(61001, None)

        # --- Lobby cũ: join rồi start ---
        store.put("lobbies", "ek:61002", {
            "host": 11, "players": [11], "channel_id": 61002,
            "created_at": _t.time(), "mode": "classic"})
        cog5 = restarted_games()
        join = next(b for b in LobbyView(cog5, "ek").items
                    if b.custom_id == "inky_lobby_ek:join")
        inter = interaction(22, 61002, 9100)
        await join.callback(inter)
        assert inter.events[0] == "defer"
        assert store.get("lobbies", "ek:61002")["players"] == [11, 22]
        start = next(b for b in LobbyView(cog5, "ek").items
                     if b.custom_id == "inky_lobby_ek:start")
        inter = interaction(11, 61002, 9100)
        inter.channel = FakeChannel()
        inter.channel.id = 61002
        await start.callback(inter)
        assert store.get("lobbies", "ek:61002") is None
        assert store.get("ek_games", "61002")["players"] == [11, 22]
        for task in cog5._tasks.values():
            task.cancel()
        cog5._ek.pop(61002, None)

        # --- Phòng tài xỉu cũ: bấm nút mở modal + đặt cược ---
        user = store.user(33)
        user["gold"] = 5000
        store.save_user(user)
        store.put("taixiu_rooms", "txold", {
            "channel_id": 61003, "message_id": 9200, "status": "open",
            "deadline": _t.time() + 45, "bets": []})
        tai = next(b for b in TaiXiuView(neko).items
                   if b.custom_id == "inky_taixiu:tai")
        inter = interaction(33, 61003, 9200)
        await tai.callback(inter)
        modal = next(e[1] for e in inter.events if e[0] == "modal")
        modal.amount._value = "1000"
        inter2 = interaction(33, 61003, 9200)
        await modal.on_submit(inter2)
        room = store.get("taixiu_rooms", "txold")
        assert room["bets"] == [{"user_id": 33, "choice": "tai",
                                 "amount": 1000}]
        assert store.user(33)["gold"] == 4000
        store.delete("taixiu_rooms", "txold")

        # --- DynamicItem: Spy vote + WW target custom_id cũ ---
        cog6 = restarted_games()
        bot.get_cog = lambda name: cog6 if name == "Games" else neko
        spy_game = {"players": [11, 22, 33], "alive": [11, 22, 33],
                    "spies": [33], "spy": 33, "mode": "classic",
                    "place": "Bệnh viện", "keyword": "a",
                    "spy_keyword": "b", "phase": "vote", "votes": {},
                    "done": False, "round": 1, "rounds": 1,
                    "discuss": 300, "vote_seconds": 60,
                    "token": "tok", "channel_id": 61004,
                    "phase_deadline": _t.time() + 60}
        cog6._spy[61004] = spy_game
        match = SpyVoteButton.__discord_ui_compiled_template__.fullmatch("yan5_spy:vote:33")
        item = await SpyVoteButton.from_custom_id(None, None, match)
        inter = interaction(11, 61004, 9300)
        await item.callback(inter)
        assert store.get("spy_games", "61004")["votes"] == {"11": 33}
        cog6._spy.pop(61004, None)
        ww_game = {"roles": {11: "soi", 22: "dan"}, "alive": {11, 22},
                   "players": [11, 22], "night": 1, "phase": "night",
                   "wolf_votes": {}, "protected": None,
                   "channel_id": 61005,
                   "phase_deadline": _t.time() + 60}
        cog6._ww[61005] = ww_game
        match = WwTargetSelect.__discord_ui_compiled_template__.fullmatch("inky_ww:wolf")
        assert match  # custom_id cũ không chứa kênh vẫn khớp
        item = await WwTargetSelect.from_custom_id(
            None, SimpleNamespace(options=[]), match)
        inter = interaction(11, 99999, 9400, values=["22"])
        await item.callback(inter)
        assert store.get("ww_games", "61005")["wolf_votes"] == {"11": 22}
        cog6._ww.pop(61005, None)

        # --- Xù xì/BJ/mine cũ theo message_id ---
        user = store.user(44)
        user["gold"] = 1000
        store.save_user(user)
        store.put("xuxi_games", "9500", {
            "owner": 44, "bet": 100, "first": None, "done": False,
            "channel_id": 61006, "deadline": _t.time() + 30})
        cog7 = restarted_games()
        bua = next(b for b in XuxiView(cog7, 0, 0).items
                   if b.custom_id == "inky_xuxi:bua")
        inter = interaction(44, 61006, 9500)
        await bua.callback(inter)
        assert inter.events[0] == "defer"
        assert store.get("xuxi_games", "9500") is None  # chốt + xóa
        store.put("bj_games", "9600", {
            "owner": 44, "channel_id": 61006,
            "deadline": _t.time() + 60,
            "game": {"bet": 100, "player": ["10♠", "9♥"],
                     "dealer": ["10♦", "7♣"], "deck": ["2♠"],
                     "done": False}})
        from inky.cogs_games import BlackjackView
        stand = next(b for b in BlackjackView(cog7, 0).items
                     if b.custom_id == "inky_bj:stand")
        inter = interaction(44, 61006, 9600)
        inter.message.edit = lambda **kw: _a.sleep(0)
        inter.message.guild = None
        await stand.callback(inter)
        assert store.get("bj_games", "9600") is None
        assert store.user(44)["gold"] >= 1000  # 19 thắng 17 nhận x2
        # Mines OwO: ván cũ trong store, cog mới (restart) bấm tiếp
        # qua DynamicItem; người khác bấm bị chặn ephemeral.
        user = store.user(44)
        user["gold"] = 0  # cược 100k coi như đã trừ trước
        store.save_user(user)
        store.put("mine_games", "abc123def0", {
            "v": 2, "bet": 100_000, "mines": [0, 1, 2], "opened": [],
            "done": False, "result": None, "payout": 0,
            "owner": 44, "message_id": 9700})

        async def click_mine(uid, custom_id):
            cls = (MineCashButton if "cash" in custom_id
                   else MineCellButton)
            match = cls.__discord_ui_compiled_template__.fullmatch(
                custom_id)
            assert match, custom_id
            item = await cls.from_custom_id(None, None, match)
            inter = interaction(uid, 61006, 9700)
            await item.callback(inter)
            return inter

        inter = await click_mine(45, "inky_mine:abc123def0:5")
        assert any(e[0] == "followup" and e[2].get("ephemeral")
                   for e in inter.events)
        assert store.get("mine_games", "abc123def0")["opened"] == []
        # Mở 3 ô an toàn: Rút tiền/Ô tiếp theo khớp hệ số video OwO
        for cell, cash, nxt in ((5, "141,000", "225,599"),
                                (6, "225,599", "394,800"),
                                (7, "394,800", "789,600")):
            inter = await click_mine(44, f"inky_mine:abc123def0:{cell}")
            view = [e[1]["view"] for e in inter.events
                    if e[0] == "edit"][-1]
            text = _board_text(view)
            assert "**<@44> đang chơi ván dò mìn.**" in text, text
            assert not text.startswith("#"), text  # tiêu đề cỡ thường
            assert "Cược: `100,000`  Bom: `3`" in text, text
            assert f"Rút tiền: `{cash}`" in text, text
            assert f"Ô tiếp theo: `{nxt}`" in text, text
            assert "-#" not in text
        assert store.get("mine_games", "abc123def0")["opened"] == [5, 6, 7]
        # Rút tiền nhận đúng một lần, bảng cuối lộ lưới + khóa nút
        inter = await click_mine(44, "inky_mine_cash:abc123def0")
        assert store.user(44)["gold"] == 394_800
        assert store.get("mine_games", "abc123def0") is None
        view = [e[1]["view"] for e in inter.events if e[0] == "edit"][-1]
        text = _board_text(view)
        assert "đã rút tiền!" in text and "Tiền thắng: `394,800`" in text
        assert "`(3.95x)`" in text
        assert len(view.items) == 10
        assert all(b.disabled for b in view.items)
        assert view.items[-1].label == "Rút tiền"
        inter = await click_mine(44, "inky_mine_cash:abc123def0")
        assert any(e[0] == "followup" and e[2].get("ephemeral")
                   for e in inter.events)
        assert store.user(44)["gold"] == 394_800  # không nhận đôi
        # Trúng bom: mất cược, lộ hết, nút khóa
        store.put("mine_games", "def456abc0", {
            "v": 2, "bet": 100_000, "mines": [0, 1, 2], "opened": [5],
            "done": False, "result": None, "payout": 0,
            "owner": 44, "message_id": 9700})
        inter = await click_mine(44, "inky_mine:def456abc0:0")
        assert store.user(44)["gold"] == 394_800
        assert store.get("mine_games", "def456abc0") is None
        view = [e[1]["view"] for e in inter.events if e[0] == "edit"][-1]
        text = _board_text(view)
        assert "đạp trúng bom!" in text
        assert "Tiền thắng: `0`" in text and "`(0.00x)`" in text
        assert all(b.disabled for b in view.items)
        labels = [b.label for b in view.items[:9]]
        # Ký hiệu nằm giữa nhãn, không emoji param (❓ đỏ lệch trái)
        assert all(b.emoji is None for b in view.items[:9])
        assert sum("💣" in lb for lb in labels) == 3, labels
        assert sum("💎" in lb for lb in labels) == 6, labels
        # Lộ lưới/khóa: đệm 1 braille blank mỗi bên, mọi ô cùng rộng
        assert len({len(lb) for lb in labels}) == 1, labels
        assert all(lb[:1] == lb[-1:] == "\u2800"
                   for lb in labels), labels
        for task in cog7._tasks.values():
            task.cancel()

    _a.run(scenario())
    # Mọi view persistent đã đăng ký trong setup_hook + dynamic items
    import discord as _d
    from inky.cogs_games import DYNAMIC_ITEMS
    assert len(DYNAMIC_ITEMS) == 16  # + bầu cua cược/legacy
    assert all(issubclass(c, _d.ui.DynamicItem) for c in DYNAMIC_ITEMS)


def test_container_buttons_countdown_dice_outside_neko_style():
    """Mẫu Neko gốc: nút chọn cửa/số TRONG Container; đếm ngược +
    xúc xắc/GIF lăn jumbo ở tin riêng NGOÀI bảng; khóa cược container
    đổi tiêu đề + disable nút; lộ từng viên/con 1-2-3 ở tin ngoài;
    tổng kết reply vào tin container phòng. Emoji gốc yan16 bc/bc1
    xen kẽ bầu cua, back_card Blackjack, lixi/nohu đăng ký sẵn."""
    import asyncio as _a
    import time as _t
    from pathlib import Path as _P
    from PIL import Image as _Im
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    from inky.store import MemoryStore
    # Emoji gốc tải từ tin thật: file đúng định dạng/frame, đăng ký app emoji
    for name, ext, frames in (("yan16_lixi", "png", 1),
                              ("yan16_nohu", "png", 1),
                              ("yan16_back_card", "png", 1),
                              ("yan16_bc", "gif", 6),
                              ("yan16_bc1", "gif", 6)):
        assert name in EMOJI_FALLBACK
        im = _Im.open(_P(f"inky/assets/emoji/{name}.{ext}"))
        assert getattr(im, "n_frames", 1) == frames, name
    assert {"yan16_bc", "yan16_bc1"} <= ANIMATED_EMOJI
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    bot.store = games.store = neko.store = MemoryStore()
    neko.emoji.app.update({
        "yan13_dice": "<a:yan13_dice:1>",
        "yan16_bc": "<a:yan16_bc:2>", "yan16_bc1": "<a:yan16_bc1:3>",
        "yan16_back_card": "<:yan16_back_card:4>",
        **{f"yan12_dice{i}": f"<:dice{i}:{10 + i}>" for i in range(1, 7)},
        **{f"yan12_{c}": f"<:{c}:2{i}>" for i, c in enumerate(
            ("nai", "bau", "ga", "ca", "cua", "tom"))}})
    # Bầu cua đếm ngược: bc/bc1 xen kẽ, offset lật cặp
    assert games._baucua_shake(None, 0) == \
        "<a:yan16_bc:2> <a:yan16_bc1:3> <a:yan16_bc:2>"
    assert games._baucua_shake(None, 1) == \
        "<a:yan16_bc1:3> <a:yan16_bc:2> <a:yan16_bc1:3>"
    # Blackjack: lá úp vẽ trong ảnh bàn, nút Dằn icon tay custom
    # yan26_hand đăng ký sẵn; board không emoji unicode mặc định.
    from inky import games_logic as gl
    assert "yan26_hand" in EMOJI_FALLBACK
    assert _P("inky/assets/emoji/yan26_hand.png").exists()
    # Nút Rút icon yan27_hit lá trắng tương phản trên xanh (thay
    # yan18_cards bài hồng mờ); tiêu đề bàn vẫn yan18_cards.
    assert "yan27_hit" in EMOJI_FALLBACK
    assert _P("inky/assets/emoji/yan27_hit.png").exists()
    # Bộ bài thật nguyên một bộ English pattern CC0: đủ 52 lá +
    # mặt sau tím cùng style/kích thước, không thiếu/lẫn file.
    for suit in "SHDC":
        for rank in ("A", "2", "3", "4", "5", "6", "7", "8", "9",
                     "10", "J", "Q", "K"):
            im = _Im.open(_P(f"inky/assets/cards/{rank}{suit}.png"))
            assert im.size == (230, 345), f"{rank}{suit}"
    assert _Im.open(_P("inky/assets/cards/back.png")).size == (230, 345)
    assert _P("inky/assets/cards/NOTICE.md").exists()
    neko.emoji.app.update({"yan27_hit": "<:yan27_hit:1585611121740615027>",
                           "yan18_cards": "<a:yan18_cards:1585611121740615018>"})
    game = gl.bj_new(1000, deck=["5♠", "9♥", "6♦", "7♣"])
    board, _file = games._bj_board(1, "Zi_K", game)
    bj_text = "\n".join(c.get("content", "")
                         for c in board.to_components()[0]["components"])
    assert "🂠" not in bj_text and "🎩" not in bj_text
    # Payload: tiêu đề yan18_cards, nút Rút (xanh success) yan27_hit.
    assert "<a:yan18_cards:1585611121740615018>" in bj_text
    bj_btns = [c for c in board.to_components()[0]["components"]
               if c["type"] == 1][0]["components"]
    assert [b["label"] for b in bj_btns] == ["Rút", "Dằn", "Số dư"]
    assert bj_btns[0]["style"] == 3  # success xanh lá
    assert bj_btns[0]["emoji"]["name"] == "yan27_hit"
    assert bj_btns[0]["emoji"]["id"] == 1585611121740615027
    # Bảng container: nút trong khung, không field đếm ngược
    room = {"deadline": _t.time() + 45, "bets": []}
    assert all("Đếm ngược" not in f.name
               for f in neko.taixiu_embed(room).fields)
    assert all("Đếm ngược" not in f.name
               for f in games.baucua_embed(room).fields)

    class FakeMsg:
        def __init__(self, mid):
            self.id = mid
            self.edits = []
            self.deleted = False

        async def edit(self, **kw):
            self.edits.append(kw)

        async def delete(self):
            self.deleted = True

    class FakeChannel:
        id = 70001
        guild = SimpleNamespace(id=70002)

        def __init__(self, msgs):
            self.msgs = msgs
            self.sent = []

        async def fetch_message(self, mid):
            return self.msgs[mid]

        async def send(self, content=None, **kw):
            self.sent.append((content, kw))
            return SimpleNamespace(id=79999)

    async def scenario():
        # --- Tài xỉu: khóa container, đếm ngược 0, reveal tin ngoài ---
        msgs = {7100: FakeMsg(7100), 7101: FakeMsg(7101),
                7102: FakeMsg(7102)}
        channel = FakeChannel(msgs)
        bot.get_channel = lambda cid: channel
        neko.store.put("taixiu_rooms", "tx1", {
            "channel_id": 70001, "message_id": 7100,
            "countdown_id": 7101, "dice_id": 7102, "status": "open",
            "deadline": _t.time(), "bets": []})
        await neko._lock_and_roll("tx1")
        assert not msgs[7101].deleted and not msgs[7102].deleted
        # Container phòng: 1 lần sửa khóa cược, nút disable trong khung
        edits = msgs[7100].edits
        assert len(edits) == 1
        assert edits[0]["content"] is None and edits[0]["embed"] is None
        assert all(b.disabled for b in edits[0]["view"].items)
        assert "Đã khóa cược!" in _board_text(edits[0]["view"])
        # Đếm ngược ngoài về 0; xúc xắc ngoài lộ 1-2-3 + tổng
        assert msgs[7101].edits == [{"content": "Đếm ngược: 0 giây"}]
        frames = [kw["content"] for kw in msgs[7102].edits]
        assert len(frames) == 3
        assert frames[0].count("<a:yan13_dice:1>") == 2
        assert frames[1].count("<a:yan13_dice:1>") == 1
        assert "<a:yan13_dice:1>" not in frames[2]
        assert " = **" in frames[2]
        assert neko.store.get("taixiu_rooms", "tx1") is None
        content, kw = channel.sent[0]
        assert kw["reference"].message_id == 7100  # reply tin phòng

        # --- Bầu cua: tương tự, reveal mặt con gốc ở tin ngoài ---
        msgs = {7200: FakeMsg(7200), 7201: FakeMsg(7201),
                7202: FakeMsg(7202)}
        channel = FakeChannel(msgs)
        bot.get_channel = lambda cid: channel
        games.store.put("baucua_rooms", "bc1", {
            "channel_id": 70001, "message_id": 7200,
            "countdown_id": 7201, "dice_id": 7202, "status": "open",
            "deadline": _t.time(), "bets": []})
        await games._baucua_roll("bc1")
        assert not msgs[7201].deleted and not msgs[7202].deleted
        edits = msgs[7200].edits
        assert len(edits) == 1
        assert edits[0]["content"] is None and edits[0]["embed"] is None
        assert all(b.disabled for b in edits[0]["view"].items)
        assert "Đã khóa cược!" in _board_text(edits[0]["view"])
        assert msgs[7201].edits == [{"content": "Đếm ngược: 0 giây"}]
        frames = [kw["content"] for kw in msgs[7202].edits]
        assert len(frames) == 3
        assert frames[0].count("<a:yan16_bc:2>") == 2
        assert frames[1].count("<a:yan16_bc:2>") == 1
        assert "<a:yan16_bc:2>" not in frames[2]
        assert games.store.get("baucua_rooms", "bc1") is None
        content, kw = channel.sent[0]
        assert kw["reference"].message_id == 7200

    _a.run(scenario())


def test_boards_are_components_v2_containers():
    """Mọi bảng chính: Container accent + TextDisplay + Separator +
    ActionRow nút TRONG khung, persistent custom_id."""
    from inky.bot import HelpView
    from inky.cogs_games import (BauCuaView, BlackjackView, EkView,
                                 LobbyView, SpyView, XuxiView)
    from inky.cogs_neko import RankView, TaiXiuView
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    boards = {
        "help": (HelpView(), [1]),
        "rank": (RankView(neko), [1]),
        "taixiu": (TaiXiuView(neko), [4, 4, 4, 4, 4, 1]),
        "baucua": (BauCuaView(games), [3, 3, 1]),
        "lobby_ek": (LobbyView(games, "ek",
                               {"host": 1, "players": [1]}), [2, 2]),
        "lobby_spy": (LobbyView(games, "spy",
                                {"host": 1, "players": [1]}), [2, 2, 3]),
        "lobby_ww": (LobbyView(games, "ww",
                               {"host": 1, "players": [1]}),
                     [2, 2, 2, 2]),
        "ek_board": (EkView(games, 1), [2, 2, 1]),
        "xuxi": (XuxiView(games, 1, 100), [3]),
        "blackjack": (BlackjackView(games, 1), [3]),
        "spy_vote": (SpyView(games, 1, [1, 2, 3], text="## Vote"),
                     [3, 1]),
    }
    for name, (view, rows) in boards.items():
        comps = view.to_components()
        assert len(comps) == 1 and comps[0]["type"] == 17, name
        assert comps[0].get("accent_color"), name
        kinds = [c["type"] for c in comps[0]["components"]]
        assert 10 in kinds, (name, kinds)        # TextDisplay
        assert 14 in kinds, (name, kinds)        # Separator
        got_rows = [len(c["components"]) for c in comps[0]["components"]
                    if c["type"] == 1]
        assert got_rows == rows, (name, got_rows)
        # Nút nằm sau separator, trong container; custom_id persistent
        assert kinds.index(14) < kinds.index(1), name
        assert view.is_persistent(), name
        assert all(i.custom_id for i in view.items), name


def test_no_muted_footer_in_containers():
    """Kou chê dòng footer mờ cuối bảng: container không còn -#,
    help/rank/tài xỉu/bầu cua/lobby/bàn game chỉ nội dung + nút."""
    from inky.bot import HelpView
    from inky.cogs_games import BauCuaView, FarmHelpView, LixiView
    from inky.cogs_neko import RankView, TaiXiuView, rank_embed
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    room = {"deadline": 9999999999, "bets": []}
    views = [HelpView(), RankView(neko, board=rank_embed([], "vn")),
             TaiXiuView(neko, board=neko.taixiu_embed(room)),
             TaiXiuView(neko, board=neko.taixiu_embed(room, locked=True)),
             BauCuaView(games, board=games.baucua_embed(room)),
             BauCuaView(games, board=games.baucua_embed(room, locked=True)),
             LixiView(games), FarmHelpView(games, 0)]
    for view in views:
        text = _board_text(view)
        assert "-#" not in text, text
        assert "Chờ xúc xắc" not in text
        assert "Chờ mở từng con" not in text
        assert "giây đặt cược •" not in text
        assert "Động Yan của Inky ♡" not in text
        # Không separator thừa ở cuối container: thành phần cuối
        # phải là hàng nút/select (type 1), không phải separator (14).
        for comp in view.to_components():
            children = comp.get("components", [])
            if children:
                assert children[-1]["type"] != 14, children
    # Farm help 9 trang: trang đầu chỉ ▶, cuối chỉ ◀, số trang chữ thường.
    first = FarmHelpView(games, 0)
    assert [b.label for b in first.items] == ["▶"]
    assert "Trang 1/9" in _board_text(first)
    last = FarmHelpView(games, 8)
    assert [b.label for b in last.items] == ["◀"]
    assert "Trang 9/9" in _board_text(last)
    # Lì xì nút chỉ emoji trong container, custom_id persistent.
    lixi = LixiView(games)
    assert [b.custom_id for b in lixi.items] == ["inky_lixi:claim"]


def test_taixiu_baucua_settle_resumes_after_restart_idempotent():
    """Restart ở mọi mốc chốt ván không kẹt/không trả đôi: trước khóa
    (open quá deadline), vừa khóa (locked+dice, chưa trả), lộ dở/đã
    trả từng cược (paid), đã trả chưa tổng kết (payout_done), đã
    tổng kết chưa xóa room (summary_sent). on_ready phải hẹn cả
    phòng locked, không chỉ open."""
    import asyncio as _a
    import time as _t
    from inky.store import MemoryStore
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    bot.store = games.store = neko.store = MemoryStore()
    neko.emoji.app.update({
        "yan13_dice": "<a:roll:1>", "yan16_bc": "<a:bc:2>",
        "yan10_tick": "<:tick:5>", "yan10_cross": "<:cross:6>",
        "yan8_gold": "<a:gold:7>",
        "yan16_bc1": "<a:bc1:3>",
        **{f"yan12_dice{i}": f"<:d{i}:{i}>" for i in range(1, 7)},
        **{f"yan12_{c}": f"<:{c}:9>" for c in
           ("nai", "bau", "ga", "ca", "cua", "tom")}})

    class FakeMsg:
        def __init__(self, mid):
            self.id, self.edits = mid, []

        async def edit(self, **kw):
            self.edits.append(kw)

    class FakeChannel:
        id = 80001
        guild = SimpleNamespace(id=80002, emojis=[])

        def __init__(self):
            self.msgs = {i: FakeMsg(i) for i in
                         (8100, 8101, 8102, 8200, 8201, 8202)}
            self.sent = []

        async def fetch_message(self, mid):
            return self.msgs[mid]

        async def send(self, content=None, **kw):
            self.sent.append((content, kw))
            return SimpleNamespace(id=89999)

    channel = FakeChannel()
    bot.get_channel = lambda cid: channel

    def gold(uid):
        return int((neko.store.get("users", str(uid)) or {})
                   .get("gold", 0))

    def tx_room(**kw):
        room = {"channel_id": 80001, "message_id": 8100,
                "countdown_id": 8101, "dice_id": 8102,
                "deadline": _t.time() - 5,
                "bets": [{"user_id": 42, "choice": "xiu",
                          "amount": 100}]}
        room.update(kw)
        neko.store.put("taixiu_rooms", "tx", room)

    async def scenario():
        # on_ready hẹn cả locked (nguyên nhân kẹt cũ: chỉ hẹn open)
        tx_room(status="locked", dice=[5, 2, 2])
        scheduled = []
        neko._schedule_room = scheduled.append

        async def _load():
            return None
        neko.emoji.load = _load
        bot.get_guild = lambda gid: None
        await neko.on_ready()
        assert scheduled == ["tx"]
        del neko._schedule_room

        # Mốc vừa khóa/lộ dở: dice 5-2-2 đã lưu, chưa trả -> chốt
        # tiếp đúng dice cũ, Xỉu thắng nhận 200, tổng kết reply phòng.
        await neko._lock_and_roll("tx")
        assert gold(42) == 200
        assert neko.store.get("taixiu_rooms", "tx") is None
        frames = [kw["content"] for kw in channel.msgs[8102].edits]
        assert frames[-1].endswith("= **9**"), frames
        assert len(channel.sent) == 1
        summary = _board_text(channel.sent[0][1]["view"])
        assert "TÀI XỈU — XỈU • LẺ" in summary, summary
        assert "nhận **200**" in summary and "lời **+100**" in summary
        assert [b.label for b in channel.sent[0][1]["view"].items] == \
            ["Mở ván mới", "Số dư của tôi"]
        # Gọi lại sau khi xong: không trả đôi, không tổng kết đôi.
        await neko._lock_and_roll("tx")
        assert gold(42) == 200 and len(channel.sent) == 1

        # Mốc đã trả từng cược (paid) chưa payout_done: không trả đôi.
        tx_room(status="locked", dice=[5, 2, 2], bets=[
            {"user_id": 42, "choice": "xiu", "amount": 100,
             "paid": True, "net": 100}])
        await neko._lock_and_roll("tx")
        assert gold(42) == 200 and len(channel.sent) == 2

        # Mốc đã trả xong chưa tổng kết: chỉ reveal + tổng kết.
        tx_room(status="locked", dice=[5, 2, 2], payout_done=True,
                settled=True,
                result_text="<:d5:5> = **9**\n**Xỉu** • **Lẻ**\n"
                            "— Tổng kết —\n<@42> thắng")
        await neko._lock_and_roll("tx")
        assert gold(42) == 200 and len(channel.sent) == 3
        assert neko.store.get("taixiu_rooms", "tx") is None

        # Mốc đã tổng kết chưa xóa room: dọn room, không gửi lại.
        tx_room(status="locked", dice=[5, 2, 2], payout_done=True,
                result_text="x\ny", summary_sent=True)
        await neko._lock_and_roll("tx")
        assert len(channel.sent) == 3
        assert neko.store.get("taixiu_rooms", "tx") is None

        # Mốc trước khóa: open quá deadline qua đường countdown.
        import inky.cogs_neko as cn
        old = cn.random.randint
        cn.random.randint = lambda a, b: 2
        try:
            tx_room(status="open")
            await neko._room_countdown("tx")
        finally:
            cn.random.randint = old
        assert gold(42) == 400  # 2-2-2=6 Xỉu, nhận thêm 200
        assert neko.store.get("taixiu_rooms", "tx") is None

        # Bầu cua locked đã trả chưa tổng kết + on_ready hẹn locked.
        games.store.put("baucua_rooms", "bc", {
            "channel_id": 80001, "message_id": 8200,
            "countdown_id": 8201, "dice_id": 8202, "status": "locked",
            "deadline": _t.time() - 5, "dice": ["cua", "bau", "cua"],
            "bets": [{"user_id": 43, "choice": "cua", "amount": 100,
                      "paid": True, "net": 200}]})
        games.store.put("users", "43", {"gold": 300})
        keys = []
        games._schedule_once = lambda k, coro: (keys.append(k),
                                                coro.close())
        await games.on_ready()
        assert "bc:bc" in keys
        del games._schedule_once
        sent_before = len(channel.sent)
        await games._baucua_countdown("bc")  # locked -> chốt tiếp
        assert gold(43) == 300  # không trả đôi
        assert games.store.get("baucua_rooms", "bc") is None
        assert len(channel.sent) == sent_before + 1
        summary = _board_text(channel.sent[-1][1]["view"])
        assert "BẦU CUA — CUA • BẦU • CUA" in summary, summary
        assert "nhận **300**" in summary and "lời **+200**" in summary
        frames = [kw["content"] for kw in channel.msgs[8202].edits]
        assert frames[-1].count("<:cua:9>") == 2

    _a.run(scenario())


def test_monopoly_number_emoji_yan17_kimbe():
    """Số monopoly là bộ Number0-9 animated kimbe (emoji.gg) hồng
    gradient yan17_num0..9, đủ 0-9, 128px, đăng ký application
    emoji; monopoly quay/kết quả dùng bộ này, không ô vuông xanh."""
    from pathlib import Path as _P
    from PIL import Image as _Im
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    for d in range(10):
        name = f"yan17_num{d}"
        assert name in EMOJI_FALLBACK and name in ANIMATED_EMOJI
        path = _P(f"inky/assets/emoji/{name}.gif")
        im = _Im.open(path)
        assert im.size == (128, 128) and im.n_frames > 1, name
        assert path.stat().st_size < 256_000, name
    assert "yan17_num" in _P(
        "inky/assets/emoji/NOTICE.md").read_text()
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    neko.emoji.app.update({f"yan17_num{d}": f"<a:num{d}:{d}>"
                           for d in range(10)})
    assert games._num_faces(None) == [f"<a:num{d}:{d}>"
                                      for d in range(10)]
    # Điểm đua Word Chain cạnh tick dùng cùng bộ số hồng này:
    # 7 là một emoji số 7, 10 là số 1 rồi số 0 theo đúng thứ tự.
    reacted = []

    async def fake_react(message, name):
        reacted.append(name)
    neko._react = fake_react
    asyncio.run(neko._react_en_score(object(), 7))
    asyncio.run(neko._react_en_score(object(), 10))
    assert reacted == ["yan17_num7", "yan17_num1", "yan17_num0"]
    src = _P("inky/cogs_games.py").read_text()
    mono = src[src.index("async def monopoly"):src.index("# -- Ăn xin")]
    assert "_num_faces" in mono and "0️⃣" not in mono
    # Quay thấy rõ trên mobile: sửa tin đổi dãy số nhiều nhịp rồi
    # mới chốt kết quả (GIF động nhẹ nhìn như tĩnh ở cỡ nhỏ).
    import asyncio as _a
    from inky import cogs_games as _cg
    from inky.store import MemoryStore
    bot.store = games.store = neko.store = MemoryStore()
    user = bot.store.user(910777)
    user.update(gold=10_000)
    bot.store.save_user(user)
    neko.emoji.app["yan8_gold"] = "<a:gold:99>"
    sends, edits, sleeps = [], [], []

    class _Msg:
        async def edit(self, content=None, **kw):
            edits.append({"content": content, **kw})

    async def _send(text=None, **kw):
        sends.append({"content": text, **kw})
        return _Msg()

    async def _sleep(seconds):
        sleeps.append(seconds)

    ctx = SimpleNamespace(
        author=SimpleNamespace(id=910777, mention="<@910777>"),
        guild=None, send=_send)
    real_sleep = _cg.asyncio.sleep
    _cg.asyncio.sleep = _sleep
    try:
        _a.run(games.monopoly.callback(games, ctx, 100))
    finally:
        _cg.asyncio.sleep = real_sleep
    assert sleeps == [_cg.MONOPOLY_SPIN_INTERVAL] * \
        _cg.MONOPOLY_SPIN_FRAMES
    assert _cg.MONOPOLY_SPIN_FRAMES >= 6
    assert 1.8 <= _cg.MONOPOLY_SPIN_FRAMES * \
        _cg.MONOPOLY_SPIN_INTERVAL <= 2.5
    # Dãy số nằm trong container: tiêu đề lớn, người chơi + cược,
    # 6 số ở heading `#`, viền màu, không footer mờ `-#`.
    from inky.common import BoardView as _BoardView

    def _board_text(view):
        assert isinstance(view, _BoardView)
        container = view.children[0]
        assert container.accent_color is not None
        return "\n".join(c.content for c in container.children
                         if hasattr(c, "content"))

    assert len(sends) == 1 and sends[0]["content"] is None
    first = _board_text(sends[0]["view"])
    assert first.startswith("# 🎰 Monopoly\n")
    assert "<@910777> cược **100** <a:gold:99>" in first
    assert "\n# <a:num" in first and first.count("<a:num") == 6
    assert "Đang quay..." in first and "-#" not in first
    assert all(e["content"] is None and e["embed"] is None
               for e in edits)
    spin_edits = [_board_text(e["view"]) for e in edits[:-1]]
    final = _board_text(edits[-1]["view"])
    assert len(spin_edits) == _cg.MONOPOLY_SPIN_FRAMES == 7
    assert all(e.count("<a:num") == 6 for e in spin_edits)
    assert all("\n# <a:num" in e and "Đang quay..." in e
               for e in spin_edits)
    assert all(a != b for a, b in zip(spin_edits, spin_edits[1:]))
    assert "Nhận **" in final and final.count("<a:num") == 6
    assert any(word in final for word in ("Lời **+", "Lỗ **",
                                           "Hòa vốn"))
    assert "-#" not in final


def test_lixi_claim_ephemeral_all_branches():
    """Bấm lì xì: ephemeral trực tiếp không defer, mọi nhánh hiện rõ
    (tự nhận/đã nhận/hết bao/hết giờ/thành công), không loading im."""
    import asyncio as _a
    import time as _t
    from inky.store import MemoryStore
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    bot.store = games.store = neko.store = MemoryStore()
    neko.emoji.app.update({"yan16_lixi": "<:lixi:1>",
                           "yan8_gold": "<a:gold:2>"})

    class Resp:
        def __init__(self):
            self.done = False
            self.defer_kw = None
            self.sent = []

        def is_done(self):
            return self.done

        async def defer(self, **kw):
            self.done = True
            self.defer_kw = kw

        async def send_message(self, text, **kw):
            self.done = True
            self.sent.append((text, kw))

    class Follow:
        def __init__(self, resp):
            self.resp = resp

        async def send(self, text, **kw):
            self.resp.sent.append((text, kw))

    def interaction(uid):
        resp = Resp()

        async def edit(**kw):
            pass

        return SimpleNamespace(
            response=resp, followup=Follow(resp), data={},
            user=SimpleNamespace(id=uid),
            message=SimpleNamespace(id=9001, edit=edit),
            channel_id=1, guild=None)

    def record(**kw):
        rec = {"owner": 42, "total": 1000, "remaining": 1000,
               "claimed": {}, "channel_id": 1,
               "deadline": _t.time() + 60, "done": False}
        rec.update(kw)
        games.store.put("lixi_events", "9001", rec)

    async def scenario():
        # chạy tuần tự từng ca, reset record giữa các ca
        results = []
        record()
        ix = interaction(42)
        await games.lixi_claim(ix)
        results.append(ix)
        record(claimed={"43": 100}, remaining=900)
        ix = interaction(43)
        await games.lixi_claim(ix)
        results.append(ix)
        record(remaining=0)
        ix = interaction(44)
        await games.lixi_claim(ix)
        results.append(ix)
        record(done=True)
        ix = interaction(44)
        await games.lixi_claim(ix)
        results.append(ix)
        record()
        ix = interaction(44)
        await games.lixi_claim(ix)
        results.append(ix)
        expect = ["tự nhận", "rồi", "hết $", "kết thúc",
                  "Bạn nhận được"]
        for ix, needle in zip(results, expect):
            assert ix.response.defer_kw is None  # không defer, trả thẳng
            assert len(ix.response.sent) == 1, ix.response.sent
            text, kw = ix.response.sent[0]
            assert kw.get("ephemeral") is True, kw
            assert needle in text, text
        # Nhận thành công cộng Gold đúng share đã ghi.
        rec = games.store.get("lixi_events", "9001")
        share = rec["claimed"]["44"]
        user = games.store.get("users", "44")
        assert int(user.get("gold", 0)) == share > 0

    _a.run(scenario())


def test_lixi_claim_dispatch_persistent_board_edit_and_fast_click():
    """Nút lì xì dispatch qua persistent view (custom_id inky_lixi:claim,
    message lạ sau restart) vẫn nhận được: cộng Gold, ephemeral số
    nhận, sửa bảng hiện số người nhận/bao còn lại. Bấm nhanh trước
    khi record kịp lưu cũng không bị báo kết thúc oan."""
    import asyncio as _a
    import time as _t
    from inky.store import MemoryStore
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    bot.store = games.store = neko.store = MemoryStore()
    neko.emoji.app.update({"yan16_lixi": "<:lixi:1>",
                           "yan16_nohu": "<:nohu:3>",
                           "yan8_gold": "<a:gold:2>"})

    class Resp:
        def __init__(self):
            self.done = False
            self.sent = []

        def is_done(self):
            return self.done

        async def defer(self, **kw):
            self.done = True

        async def send_message(self, text, **kw):
            self.done = True
            self.sent.append((text, kw))

    class Follow:
        def __init__(self, resp):
            self.resp = resp

        async def send(self, text, **kw):
            self.resp.sent.append((text, kw))

    def interaction(uid, message_id):
        resp = Resp()
        edits = []

        async def edit(**kw):
            edits.append(kw)

        ix = SimpleNamespace(
            response=resp, followup=Follow(resp), data={},
            user=SimpleNamespace(id=uid),
            message=SimpleNamespace(id=message_id, edit=edit),
            channel_id=777, guild=None)
        ix.edits = edits
        return ix

    def record(message_id="9100"):
        games.store.put("lixi_events", message_id, {
            "owner": 42, "total": 1000, "remaining": 1000,
            "claimed": {}, "channel_id": 777,
            "deadline": _t.time() + 60, "done": False})

    async def scenario():
        # Dispatch như gateway: message_id không có view riêng (sau
        # restart) -> khớp persistent view đăng ký setup_hook.
        record()
        ix = interaction(99, 9100)
        bot._connection._view_store.dispatch_view(
            2, "inky_lixi:claim", ix)
        await _a.sleep(0.3)
        assert len(ix.response.sent) == 1, ix.response.sent
        text, kw = ix.response.sent[0]
        assert kw.get("ephemeral") is True and "Bạn nhận được" in text
        rec = games.store.get("lixi_events", "9100")
        share = rec["claimed"]["99"]
        assert share > 0 and rec["remaining"] == 1000 - share
        assert int(games.store.get("users", "99")["gold"]) == share
        # Bảng được sửa: hiện 1 người nhận + bao còn lại, nút còn bấm.
        assert len(ix.edits) == 1, ix.edits
        board = _board_text(ix.edits[0]["view"])
        assert "Đã có **1** người nhận" in board, board
        assert f"Bao còn **{1000 - share:,}** $" in board, board
        assert not ix.edits[0]["view"].items[0].disabled
        # Nhận lần hai bị chặn, không cộng thêm.
        ix2 = interaction(99, 9100)
        await games.lixi_claim(ix2)
        assert "mỗi người 1 lần" in ix2.response.sent[0][0]
        assert int(games.store.get("users", "99")["gold"]) == share
        # Bấm nhanh: record lưu chậm 0.3s sau khi bảng hiện vẫn nhận.
        async def late_record():
            await _a.sleep(0.3)
            record("9200")
        _a.create_task(late_record())
        ix3 = interaction(100, 9200)
        await games.lixi_claim(ix3)
        assert "Bạn nhận được" in ix3.response.sent[0][0], \
            ix3.response.sent
        assert games.store.get("lixi_events", "9200")["claimed"]["100"] > 0

    _a.run(scenario())


def test_ephemeral_no_view_kwarg_and_farmhelp_single_ack():
    """_ephemeral không view không truyền view=None (console Pika:
    followup.send TypeError expected View/LayoutView not NoneType);
    có view thì truyền đúng. FarmHelp lật trang dispatch một ack
    duy nhất, không defer trùng 40060."""
    import asyncio as _a
    from inky.cogs_games import FarmHelpView
    from inky.store import MemoryStore
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    bot.store = games.store = neko.store = MemoryStore()

    class Resp:
        def __init__(self, done=False):
            self.done, self.sent, self.defers = done, [], 0

        def is_done(self):
            return self.done

        async def defer(self, **kw):
            self.defers += 1
            if self.done:
                raise RuntimeError("40060 already acknowledged")
            self.done = True

        async def send_message(self, text, **kw):
            self.done = True
            self.sent.append((text, kw))

    class Follow:
        def __init__(self, resp):
            self.resp = resp

        async def send(self, text, **kw):
            self.resp.sent.append((text, kw))

    async def scenario():
        # Đã ack (followup) + chưa ack (response), đều không view.
        for done in (True, False):
            resp = Resp(done)
            ix = SimpleNamespace(response=resp, followup=Follow(resp))
            await games._ephemeral(ix, "chặn tự nhận")
            text, kw = resp.sent[0]
            assert text == "chặn tự nhận" and kw == {"ephemeral": True}, kw
        # Có view thì truyền view.
        resp = Resp()
        ix = SimpleNamespace(response=resp, followup=Follow(resp))
        view = FarmHelpView(games, 0)
        await games._ephemeral(ix, "xem trang", view=view)
        assert resp.sent[0][1]["view"] is view
        # FarmHelp: view đã gửi đăng ký theo message + DynamicItem
        # vẫn chỉ một callback/ack khi dispatch như gateway.
        bot.add_view(FarmHelpView(games, 0), message_id=12345)
        resp = Resp()
        edits = []

        async def edit_original(**kw):
            edits.append(kw)

        ix = SimpleNamespace(
            response=resp, followup=Follow(resp), data={},
            user=SimpleNamespace(id=99), client=bot,
            message=SimpleNamespace(
                id=12345,
                # Component đã parse như gateway thật (DynamicItem
                # dựng lại view từ message.components).
                components=[__import__("discord").components
                            ._component_factory(d)
                            for d in FarmHelpView(games, 0)
                            .to_components()],
                flags=SimpleNamespace(components_v2=True)),
            channel_id=777,
            guild=None, edit_original_response=edit_original)
        bot._connection._view_store.dispatch_view(
            2, "inky_farmhelp:1", ix)
        await _a.sleep(0.3)
        assert resp.defers == 1, resp.defers
        assert len(edits) == 1, edits
        assert "Trang 2/9" in _board_text(edits[0]["view"])

    _a.run(scenario())


def test_casino_one_room_per_channel_and_settled_not_rescheduled():
    """Mở 2 lệnh tài xỉu liên tiếp cùng kênh chỉ 1 phòng; phòng
    locked đang chốt chặn cả bầu cua; on_ready/reconnect bắn 2 lần
    phòng settled+summary_sent không hẹn chốt/gửi tổng kết lại."""
    import asyncio as _a
    import time as _t
    from inky.store import MemoryStore
    bot = _ready_bot()
    neko, games = bot.get_cog("Neko"), bot.get_cog("Games")
    bot.store = games.store = neko.store = MemoryStore()
    neko._schedule_room = lambda room_id: None

    class Channel:
        id = 55501

        def __init__(self):
            self.sent = []
            self.next_id = 60000

        async def send(self, content=None, **kw):
            self.sent.append((content, kw))
            self.next_id += 1
            return SimpleNamespace(id=self.next_id)

    channel = Channel()
    guild = SimpleNamespace(id=55502, emojis=[])

    def ctx():
        sent = []

        async def send(content=None, **kw):
            sent.append((content, kw))
            channel.next_id += 1
            return SimpleNamespace(id=channel.next_id)

        c = SimpleNamespace(channel=channel, guild=guild,
                            author=SimpleNamespace(id=42),
                            interaction=None, send=send)
        c.sent = sent
        return c

    async def scenario():
        c1, c2 = ctx(), ctx()
        await _a.gather(neko.taixiu(c1), neko.taixiu(c2))
        rooms = neko.store.list_all("taixiu_rooms")
        assert len(rooms) == 1, rooms
        replies = [s for c in (c1, c2) for s in c.sent
                   if s[0] and "đang chạy rồi" in s[0]]
        assert len(replies) == 1, (c1.sent, c2.sent)
        assert "ephemeral" not in replies[0][1]  # prefix không ephemeral
        # Phòng locked đang chốt: bầu cua cùng kênh bị chặn.
        room = rooms[0]
        room["status"] = "locked"
        neko.store.put("taixiu_rooms", room["_id"], room)
        c3 = ctx()
        await games.baucua(c3)
        assert games.store.list_all("baucua_rooms") == []
        assert "đang chạy rồi" in c3.sent[0][0]
        assert "đang chốt kết quả" in c3.sent[0][0]
        # Settled + summary claim: on_ready 2 lần chỉ dọn, không hẹn.
        room.update(settled=True, summary_sent=True)
        neko.store.put("taixiu_rooms", room["_id"], room)
        scheduled = []
        neko._schedule_room = scheduled.append

        async def _load():
            return None
        neko.emoji.load = _load
        bot.get_guild = lambda gid: None
        await neko.on_ready()
        await neko.on_ready()
        assert scheduled == []
        assert neko.store.list_all("taixiu_rooms") == []
        # Chốt lại phòng đã tổng kết: không gửi thêm tổng kết.
        neko.store.put("taixiu_rooms", "old", {
            "channel_id": 55501, "status": "locked",
            "deadline": _t.time() - 5, "dice": [1, 2, 3], "bets": [],
            "settled": True, "summary_sent": True,
            "payout_done": True, "result_text": "x\ny"})
        await neko._lock_and_roll("old")
        assert neko.store.get("taixiu_rooms", "old") is None
        assert channel.sent == [] or all(
            "Tổng kết" not in str(s[0]) for s in channel.sent)

    _a.run(scenario())


def test_ack_race_single_defer_and_mines_cells_fixed_width():
    """40060 mines: hai callback dispatch song song cùng qua is_done
    (chỉ bật sau HTTP defer) -> ack_interaction claim đồng bộ trước
    await nên chỉ defer một lần; 40060 lọt qua cũng nuốt. Nút lưới
    mines là DynamicItem thật (một đường dispatch) và nhãn đệm
    braille blank cố định độ rộng ở cả 3 trạng thái đóng/mở/bom."""
    import asyncio as _a
    import discord
    from inky.common import ack_interaction
    from inky.cogs_games import (MINE_CELL_PAD, MineCashButton,
                                 MineCellButton, MinesView,
                                 mine_cell_label)

    class Resp:
        def __init__(self, fail_code=None):
            self.done = False
            self.calls = 0
            self.fail_code = fail_code

        def is_done(self):
            return self.done

        async def defer(self, ephemeral=False):
            self.calls += 1
            await _a.sleep(0.01)  # HTTP defer chưa về: is_done còn False
            if self.fail_code:
                raise discord.HTTPException(
                    SimpleNamespace(status=400, reason="Bad Request"),
                    {"code": self.fail_code, "message": "ack trùng"})
            self.done = True

    class SlotsInter:
        # Interaction thật dùng __slots__ không __dict__: gán claim
        # thuộc tính lên nó từng ném AttributeError trước defer,
        # bấm ô mines không phản hồi. Claim phải ở ngoài object.
        __slots__ = ("response",)

        def __init__(self, response):
            self.response = response

    async def scenario():
        inter = SlotsInter(Resp())
        assert not hasattr(inter, "__dict__")
        results = await _a.gather(ack_interaction(inter),
                                  ack_interaction(inter))
        assert sorted(results) == [False, True], results
        assert inter.response.calls == 1  # chỉ một defer, hết 40060
        # Đã ack rồi: gọi nữa không defer thêm
        assert await ack_interaction(inter) is False
        assert inter.response.calls == 1
        # 40060 từ Discord (ack ở nơi khác) được nuốt, lỗi khác ném
        inter2 = SlotsInter(Resp(fail_code=40060))
        assert await ack_interaction(inter2) is False
        inter3 = SlotsInter(Resp(fail_code=50001))
        try:
            await ack_interaction(inter3)
            raise AssertionError("lỗi HTTP khác phải ném ra")
        except discord.HTTPException as exc:
            assert exc.code == 50001

    _a.run(scenario())

    # Nhãn 3 trạng thái: ký hiệu giữa nhãn, đệm đúng 1 braille
    # blank U+2800 mỗi bên, thật ngắn (đệm dài từng rớt mỗi ô một
    # hàng; ? trắng thường, không ❓ đỏ qua emoji param)
    labels = [mine_cell_label(sym) for sym in ("?", "💎", "💣")]
    pad = "\u2800"
    assert labels == [f"{pad}?{pad}", f"{pad}💎{pad}",
                      f"{pad}💣{pad}"], labels
    assert MINE_CELL_PAD == pad
    assert len({len(lb) for lb in labels}) == 1, labels
    # Bảng thật 3 trạng thái: đóng / mở kim cương / lộ bom khóa nút
    cog = SimpleNamespace(
        mines_board_text=lambda game, guild=None: "bảng dò mìn")
    states = [
        {"bet": 100, "mines": [0, 1, 2], "opened": [], "done": False,
         "owner": 44, "result": None},
        {"bet": 100, "mines": [0, 1, 2], "opened": [5], "done": False,
         "owner": 44, "result": None},
        {"bet": 100, "mines": [0, 1, 2], "opened": [5], "done": True,
         "owner": 44, "result": "boom", "boom_cell": 0, "payout": 0},
    ]
    for game in states:
        view = MinesView(cog, "abc123def0", game)
        cells = view.items[:9]
        assert len({len(b.label) for b in cells}) == 1, \
            [b.label for b in cells]
        assert all(b.label == mine_cell_label(
            b.label[1]) for b in cells)
        assert {b.label[1] for b in cells} <= {"?", "💎", "💣"}
        assert all(b.emoji is None for b in cells)
        # Lưới 3/3/3 + hàng Rút tiền, không rớt hàng trên mobile
        assert [len(r) for r in view._rows] == [3, 3, 3, 1]
        assert view.items[-1].label == "Rút tiền"
        # Nút là DynamicItem thật: add_view không đăng ký dispatch
        # thường trùng mẫu DynamicItem (một đường dispatch duy nhất)
        dyn = [c for c in view.walk_children()
               if isinstance(c, discord.ui.DynamicItem)]
        assert len(dyn) == 10, dyn
        assert sum(isinstance(c, MineCellButton) for c in dyn) == 9
        assert sum(isinstance(c, MineCashButton) for c in dyn) == 1
        assert [b.custom_id for b in cells] == [
            f"inky_mine:abc123def0:{i}" for i in range(9)]


def _mini_harness():
    """Bot + Minigames cog với store RAM, kênh/tin giả ghi lại mọi
    lần sửa bảng (animation edit sequence), sleep rút ngắn."""
    import time as _time
    from inky import cogs_minigames as cm
    from inky import neko_logic as nk
    from inky.store import MemoryStore
    bot = build_bot()
    bot.store = MemoryStore()
    asyncio.run(bot.setup_hook())
    cog = bot.get_cog("Minigames")
    edits, sent = [], []

    class FakeMsg:
        def __init__(self, mid=555):
            self.id = mid

        async def edit(self, content=None, embed=None, view=None,
                       attachments=None):
            edits.append(_board_text(view) if view is not None
                         else content)
            return self

    class FakeChannel:
        id = 777
        guild = None

        async def fetch_message(self, mid):
            return FakeMsg(mid)

        async def send(self, content=None, view=None, **kw):
            sent.append(_board_text(view) if view is not None
                        else content)
            return FakeMsg(900 + len(sent))

    bot.get_channel = lambda cid: FakeChannel()
    real_sleep = asyncio.sleep

    class FastAsyncio:
        Lock = asyncio.Lock
        create_task = staticmethod(asyncio.create_task)
        to_thread = staticmethod(asyncio.to_thread)

        @staticmethod
        async def sleep(_s):
            await real_sleep(0)

    cm.asyncio = FastAsyncio

    def interaction(uid):
        state = {"done": False, "ephemeral": []}

        class Resp:
            def is_done(self):
                return state["done"]

            async def defer(self, ephemeral=False):
                state["done"] = True

            async def send_message(self, text, ephemeral=False):
                state["done"] = True
                state["ephemeral"].append(text)

            async def edit_message(self, content=None, embed=None,
                                   view=None):
                state["done"] = True
                edits.append(_board_text(view))

        class Followup:
            async def send(self, text, ephemeral=False):
                state["ephemeral"].append(text)

        async def edit_original(content=None, embed=None, view=None):
            edits.append(_board_text(view))

        return SimpleNamespace(
            user=SimpleNamespace(id=uid), guild=None,
            message=FakeMsg(), response=Resp(), followup=Followup(),
            edit_original_response=edit_original, _state=state)

    def seed(uid, gold=100_000):
        user = bot.store.user(uid)
        nk.add_gold(user, gold - nk.gold_of(user))
        bot.store.save_user(user)

    def put_game(gid, kind, owner=42, bet=1000, **extra):
        game = {"kind": kind, "owner": owner, "bet": bet,
                "channel_id": 777, "guild_id": None, "done": False,
                "paid": False, "result": None, "payout": 0,
                "message_id": 555, **extra}
        bot.store.put("mini_games", gid, game)
        return game

    return bot, cog, edits, sent, interaction, seed, put_game, _time


def test_minigames_crash_cashout_boom_and_other_blocked():
    from inky import neko_logic as nk
    bot, cog, edits, sent, interaction, seed, put_game, _time = \
        _mini_harness()
    seed(42)
    put_game("c1a501", "crash", crash_at=50.0,
             started_at=_time.time() - 2, cashed_mult=0.0)
    # Người khác bấm rút: chặn ephemeral, ván còn nguyên
    other = interaction(99)
    asyncio.run(cog.crash_cashout(other, "c1a501"))
    assert other._state["ephemeral"]
    assert bot.store.get("mini_games", "c1a501") is not None
    # Chủ ván rút ở ~1.26x: nhận hơn cược, record xóa, bảng rút tiền
    asyncio.run(cog.crash_cashout(interaction(42), "c1a501"))
    assert nk.gold_of(bot.store.user(42)) > 100_000
    assert bot.store.get("mini_games", "c1a501") is None
    assert "Rút ở" in edits[-1] and "💰" in edits[-1]
    # Nổ ngay 1.00x: rút cũng mất cược, bảng 💥
    put_game("c1a502", "crash", crash_at=1.0,
             started_at=_time.time(), cashed_mult=0.0)
    gold_before = nk.gold_of(bot.store.user(42))
    asyncio.run(cog.crash_cashout(interaction(42), "c1a502"))
    assert nk.gold_of(bot.store.user(42)) == gold_before
    assert "NỔ ở 1.00x" in edits[-1]
    # Bảng đang bay: đồ thị + hệ số lớn, màu đổi theo hệ số
    from inky.cogs_minigames import CrashView, GREEN, RED, YELLOW
    game = {"owner": 42, "bet": 1000, "done": False, "result": None,
            "crash_at": 50.0, "started_at": _time.time()}
    for mult, accent in ((1.2, GREEN), (3.0, YELLOW), (6.0, RED)):
        view = CrashView(cog, "c1a50a", game, mult=mult)
        assert "🚀" in _board_text(view) and "▓" in _board_text(view)
        assert cog.crash_accent(game, mult=mult) == accent


def test_minigames_hilo_flip_animation_and_cashout():
    from inky import cogs_minigames as cm
    from inky import neko_logic as nk
    bot, cog, edits, sent, interaction, seed, put_game, _time = \
        _mini_harness()
    seed(42)
    # Deck còn đúng 10♥: rút bài thật không hoàn lại, chắc chắn mở
    # lá đó; hệ số bước 0.94/1.0 theo lá còn lại.
    put_game("b11001", "hilo", rank=2, suit="♠", deck=[[10, "♥"]],
             prev_rank=None, prev_suit=None, mult=1.0, streak=0)
    other = interaction(99)
    asyncio.run(cog.hilo_guess(other, "b11001", "cao"))
    assert other._state["ephemeral"]
    asyncio.run(cog.hilo_guess(interaction(42), "b11001", "cao"))
    # Animation lật bài: khung úp 🂠 trước, khung mở 10♥ sau
    assert any("🂠" in e for e in edits)
    assert "10♥" in edits[-1] and "Chuỗi: `1`" in edits[-1]
    game = bot.store.get("mini_games", "b11001")
    assert game["streak"] == 1 and game["deck"] == []
    assert abs(game["mult"] - 0.94) < 1e-9
    assert "Còn 0 lá" in edits[-1]
    asyncio.run(cog.hilo_cashout(interaction(42), "b11001"))
    assert nk.gold_of(bot.store.user(42)) == 100_000 + \
        int(1000 * game["mult"])
    assert "đã rút tiền" in edits[-1]


def test_minigames_hilo_locked_buttons_grey_and_cash_needs_streak():
    import discord
    from inky.cogs_minigames import HiloView
    bot, cog, edits, sent, interaction, seed, put_game, _time = \
        _mini_harness()
    seed(42)

    def buttons(game):
        return {b.custom_id.split(":")[1]: b
                for b in HiloView(cog, "b11002", game).items}

    base = {"owner": 42, "bet": 100, "suit": "♣", "prev_rank": None,
            "prev_suit": None, "mult": 1.0, "streak": 0, "done": False,
            "result": None, "payout": 0}
    # Lá 2 chuỗi 0: Thấp hơn + Rút tiền khóa xám, Cao hơn sáng
    btns = buttons({**base, "rank": 2})
    assert not btns["cao"].disabled
    assert btns["thap"].disabled and btns["cash"].disabled
    assert btns["thap"].style is discord.ButtonStyle.secondary
    assert btns["cash"].style is discord.ButtonStyle.secondary
    # Lá A chuỗi 1: Cao hơn khóa xám, Thấp hơn + Rút tiền sáng
    btns = buttons({**base, "rank": 14, "streak": 1, "mult": 1.5})
    assert btns["cao"].disabled
    assert btns["cao"].style is discord.ButtonStyle.secondary
    assert not btns["thap"].disabled and not btns["cash"].disabled
    # Bấm Rút tiền bảng cũ chuỗi 0: ephemeral, ván còn nguyên, không trả
    put_game("b11002", "hilo", rank=2, suit="♣", prev_rank=None,
             prev_suit=None, mult=1.0, streak=0)
    click = interaction(42)
    asyncio.run(cog.hilo_cashout(click, "b11002"))
    assert click._state["ephemeral"]
    assert bot.store.get("mini_games", "b11002") is not None


def test_minigames_plinko_roulette_race_animation_sequences():
    from inky import neko_logic as nk
    bot, cog, edits, sent, interaction, seed, put_game, _time = \
        _mini_harness()
    seed(42)
    # Plinko: bóng rơi 8 nhịp, ô rìa 5.6x sáng ở khung cuối
    put_game("p11101", "plinko", path=[1] * 8, step=0)
    asyncio.run(cog._plinko_run("p11101"))
    assert len(edits) == 8
    # Lưới trong code block chỉ ký tự unicode ●/◆/· (emoji custom trong
    # code block hiện raw '<a:yan18_ball:...>'), emoji bóng ở tiêu đề
    # ngoài code block, hàng hệ số một dòng gọn không rớt dòng.
    assert "●" in edits[0] and "◆" in edits[1]
    assert "5.6│2.1│1.1│0.6│0.4│0.6│1.1│2.1│5.6" in edits[0]
    assert "**【5.6】**" in edits[-1]
    for frame in edits:
        block = frame.split("```")[1]
        assert "<a:" not in block and "<:" not in block
    assert nk.gold_of(bot.store.user(42)) == 100_000 + 5600
    assert bot.store.get("mini_games", "p11101") is None
    # Roulette: quay nhiều nhịp chậm dần, dừng đúng số/màu, đỏ x2
    edits.clear()
    put_game("r00101", "roulette", choice="do", pick=None, number=1,
             step=0, shown=[])
    asyncio.run(cog._roulette_run("r00101"))
    assert len(edits) == 9
    assert "🔴 1" in edits[-1] and "Nhận **2,000**" in edits[-1]
    assert nk.gold_of(bot.store.user(42)) == 100_000 + 5600 + 2000
    # Đua thú ván solo cũ: board ảnh sân đua sửa từng nhịp tới đích
    edits.clear()
    put_game("aace01", "race", pick=0, positions=[0] * 6, winner=None)
    asyncio.run(cog._race_run("aace01"))
    assert len(edits) >= 4
    assert "ĐUA THÚ" in edits[0] and "Vé:" in edits[0]
    assert "về nhất" in edits[-1]
    assert bot.store.get("mini_games", "aace01") is None


def test_minigames_persistent_resume_after_restart():
    from inky import neko_logic as nk
    from inky.cogs_minigames import Minigames
    bot, cog, edits, sent, interaction, seed, put_game, _time = \
        _mini_harness()
    seed(42)
    # Ván plinko dở bước 5 + ván crash đã nổ chưa chốt: cog mới
    # (restart) on_ready khôi phục, trả tiền đúng một lần.
    put_game("p11109", "plinko", path=[0] * 8, step=5)
    put_game("c1a509", "crash", crash_at=1.0,
             started_at=_time.time() - 10, cashed_mult=0.0)
    cog2 = Minigames(bot)
    bot.get_channel = lambda cid: cog._fetch_message.__self__ and \
        __import__("types").SimpleNamespace(
            id=777, guild=None,
            fetch_message=lambda mid: _fake_msg(edits, mid),
            send=lambda *a, **k: _fake_send(sent))
    async def resume_and_drain():
        await cog2.on_ready()
        tasks = [t for t in cog2._tasks.values() if not t.done()]
        if tasks:
            await asyncio.gather(*tasks)

    asyncio.run(resume_and_drain())
    assert bot.store.get("mini_games", "p11109") is None
    assert bot.store.get("mini_games", "c1a509") is None
    assert nk.gold_of(bot.store.user(42)) == 100_000 + 5600


async def _fake_msg(edits, mid):
    class M:
        id = mid

        async def edit(self, content=None, embed=None, view=None):
            edits.append(_board_text(view) if view is not None
                         else content)
            return self
    return M()


async def _fake_send(sent):
    sent.append("x")
    return SimpleNamespace(id=999)


def test_xocdia_room_settle_once_and_casino_block():
    import time as _time2
    from inky import neko_logic as nk
    bot, cog, edits, sent, interaction, seed, put_game, _time = \
        _mini_harness()
    seed(42)
    room = {"channel_id": 777, "status": "locked",
            "deadline": _time.time() - 1, "message_id": 555,
            "countdown_id": 556, "coins_id": 557,
            "coins": [True, True, False, False],
            "bets": [{"user_id": 42, "choice": "chan",
                      "amount": 1000}]}
    bot.store.put("xocdia_rooms", "xd1", room)
    # Phòng tài xỉu cùng kênh chặn mở xóc đĩa (một phòng/kênh)
    bot.store.put("taixiu_rooms", "tx1",
                  {"channel_id": 777, "status": "open",
                   "deadline": _time.time() + 45, "message_id": 1,
                   "bets": []})
    label, found = cog._active_casino_room(777)
    assert label == "xóc đĩa" and found["_id"] == "xd1"
    bot.store.delete("taixiu_rooms", "tx1")
    asyncio.run(cog._xocdia_roll("xd1"))
    # 2 đỏ 2 trắng = Chẵn x2, tổng kết gửi 1 lần, room xóa
    assert nk.gold_of(bot.store.user(42)) == 100_000 + 2000
    assert bot.store.get("xocdia_rooms", "xd1") is None
    summaries = [s for s in sent if s and "XÓC ĐĨA —" in str(s)]
    assert len(summaries) == 1 and "lời **+1,000**" in summaries[0]
    assert "nhận **2,000**" in summaries[0]
    # Lộ từng đồng ngoài khung: khung cuối đủ 4 đồng
    coin_frames = [e for e in edits if e and "🔴" in str(e)
                   and "⚪" in str(e)]
    assert coin_frames and coin_frames[-1].count("🔴") == 2
    # Chốt lại lần hai: không trả đôi, không tổng kết đôi
    asyncio.run(cog._xocdia_roll("xd1"))
    assert nk.gold_of(bot.store.user(42)) == 100_000 + 2000


def test_xocdia_open_expired_reveals_and_stuck_locked_resumes():
    # Regression ván kẹt 24/12: _shake_frame staticmethod dùng self
    # -> NameError giết reveal sau khi khóa, xu đứng 🪙, không tổng kết.
    from inky import neko_logic as nk
    from inky.cogs_minigames import Minigames
    bot, cog, edits, sent, interaction, seed, put_game, _time = \
        _mini_harness()
    seed(42)
    assert cog._shake_frame(1).count("🔴") + \
        cog._shake_frame(1).count("⚪") == 4
    # Phòng open đã hết giờ, không ai cược thêm: countdown phải tự
    # khóa -> lắc -> lộ từng đồng -> tổng kết -> xóa phòng.
    bot.store.put("xocdia_rooms", "xd-open", {
        "channel_id": 777, "status": "open",
        "deadline": _time.time() - 1, "message_id": 555,
        "countdown_id": 556, "coins_id": 557,
        "bets": [{"user_id": 42, "choice": "chan", "amount": 100}]})
    asyncio.run(cog._xocdia_countdown("xd-open"))
    assert bot.store.get("xocdia_rooms", "xd-open") is None
    summaries = [x for x in sent if x and "XÓC ĐĨA —" in str(x)]
    assert len(summaries) == 1
    # Xu ngoài khung là yan18 (fallback 🔴/⚪ trong test), không 🪙 unicode
    assert not any(str(e).strip() == "🪙 🪙 🪙 🪙" for e in edits if e)
    assert any("🔴" in str(e) or "⚪" in str(e) for e in edits if e)
    gold_after_open = nk.gold_of(bot.store.user(42))
    assert gold_after_open in (100_000, 100_200)  # thua giữ nguyên/thắng x2
    # Phòng locked kẹt từ bản cũ: restart (cog mới on_ready) chốt nốt,
    # trả đúng một lần, không kẹt tiền.
    edits.clear(); sent.clear()
    bot.store.put("xocdia_rooms", "xd-stuck", {
        "channel_id": 777, "status": "locked",
        "deadline": _time.time() - 60, "message_id": 555,
        "countdown_id": 556, "coins_id": 557,
        "coins": [True, False, False, False],
        "bets": [{"user_id": 42, "choice": "le", "amount": 100}]})
    cog2 = Minigames(bot)

    async def resume_and_drain():
        await cog2.on_ready()
        tasks = [t for t in cog2._tasks.values() if not t.done()]
        if tasks:
            await asyncio.gather(*tasks)

    asyncio.run(resume_and_drain())
    assert bot.store.get("xocdia_rooms", "xd-stuck") is None
    # 1 đỏ 3 trắng = Lẻ x2 -> +200 đúng một lần
    assert nk.gold_of(bot.store.user(42)) == gold_after_open + 200
    summaries = [x for x in sent if x and "XÓC ĐĨA —" in str(x)]
    assert len(summaries) == 1 and "lời **+100**" in summaries[0]


def test_no_broken_mention_missing_gt():
    import re
    for path in Path("inky").glob("*.py"):
        src = path.read_text(encoding="utf-8")
        bad = re.findall(r"<@\{[^}]*\}(?![>])", src)
        assert bad == [], f"{path}: mention thiếu > {bad}"


def test_yan18_emoji_registered_and_files_ok():
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    for name in ("yan18_rocket", "yan18_boom", "yan18_cards",
                 "yan18_ball", "yan18_chip", "yan18_horse",
                 "yan18_coin_red", "yan18_coin_white"):
        assert name in EMOJI_FALLBACK, name
        files = list(Path("inky/assets/emoji").glob(name + ".*"))
        assert len(files) == 1, name
        assert files[0].stat().st_size < 256 * 1024, name
        if files[0].suffix == ".gif":
            assert name in ANIMATED_EMOJI, name


def test_casino_summary_containers_and_reopen_button():
    """Tổng kết 3 game là container: kết quả lớn, thắng nhận/lời,
    thua gọn, tổng cược/trả, nút Mở ván mới + Số dư trong khung.
    Không ai cược / thua hết có dòng riêng. Nút mở ván tôn trọng
    1 phòng/kênh."""
    from inky.common import CasinoBalButton, CasinoNewButton
    from inky.store import MemoryStore
    bot = _ready_bot()
    neko, games, mini = (bot.get_cog("Neko"), bot.get_cog("Games"),
                         bot.get_cog("Minigames"))
    bot.store = neko.store = games.store = mini.store = MemoryStore()
    neko.emoji.app.update({
        "yan8_gold": "<a:gold:7>", "yan12_bag": "<:bag:8>",
        "yan10_cross": "<:cross:6>", "yan13_dice": "<a:roll:1>",
        "yan16_bc": "<a:bc:2>", "yan18_coin_red": "<a:red:3>",
        "yan18_coin_white": "<a:white:4>",
        "yan21_trophy": "<a:trophy:21>", "yan21_crown": "<a:crown:22>",
        "yan21_confetti": "<a:confetti:23>",
        **{f"yan12_dice{i}": f"<:d{i}:{i}>" for i in range(1, 7)},
        **{f"yan12_{c}": f"<:{c}:9>" for c in
           ("nai", "bau", "ga", "ca", "cua", "tom")}})

    # Tài xỉu đúng ảnh Kou: Xỉu 4,800 thắng +4,800, thêm người thua.
    view = neko.taixiu_summary_view(
        {"bets": [{"user_id": 42, "choice": "xiu", "amount": 4800,
                   "paid": True, "net": 4800},
                  {"user_id": 43, "choice": "tai", "amount": 1000,
                   "paid": True, "net": -1000}]},
        [2, 3, 3])
    text = _board_text(view)
    assert "TÀI XỈU — XỈU • CHẴN" in text, text
    assert "<:d2:2> <:d3:3> <:d3:3>" in text and "`Tổng 8`" in text
    assert "<@42> nhận **9,600**" in text and "lời **+4,800**" in text
    assert "Xỉu 4,800 → 9,600" in text
    assert "<@43> (Tài 1,000) mất **1,000**" in text
    assert "Tổng cược **5,800**" in text
    assert "Tổng trả **9,600**" in text
    assert "<a:trophy:21>" in text and "<a:crown:22>" in text
    assert [b.custom_id for b in view.items] == [
        "inky_casino_new:taixiu", "inky_casino_bal"]
    assert "— Tổng kết —" not in text

    # Bầu cua thắng + xóc đĩa thua hết + không ai cược.
    text = _board_text(games.baucua_summary_view(
        {"bets": [{"user_id": 42, "choice": "cua", "amount": 100,
                   "paid": True, "net": 200}]},
        ["cua", "bau", "cua"]))
    assert "BẦU CUA — CUA • BẦU • CUA" in text, text
    assert "Cua 100 → 300" in text and "lời **+200**" in text
    text = _board_text(mini.xocdia_summary_view(
        {"bets": [{"user_id": 42, "choice": "chan", "amount": 500,
                   "paid": True, "net": -500}]},
        [True, False, False, False]))
    assert "XÓC ĐĨA — LẺ" in text and "1 Đỏ • 3 Trắng" in text, text
    assert "Không ai thắng ván này." in text
    assert "mất **500**" in text
    for empty in (neko.taixiu_summary_view({"bets": []}, [1, 1, 1]),
                  games.baucua_summary_view({"bets": []},
                                            ["ga", "ga", "ga"]),
                  mini.xocdia_summary_view({"bets": []},
                                           [True] * 4)):
        assert "Không ai cược ván này" in _board_text(empty)
        assert [b.label for b in empty.items] == [
            "Mở ván mới", "Số dư của tôi"]

    # DynamicItem mẫu khớp custom_id cũ sau restart.
    assert CasinoNewButton("baucua").item.custom_id == \
        "inky_casino_new:baucua"
    assert CasinoBalButton().item.custom_id == "inky_casino_bal"

    # Mở ván mới: kênh đang có phòng -> chặn; kênh trống -> mở 1.
    sent, existing = [], []

    class Channel:
        def __init__(self, cid):
            self.id, self.guild = cid, None

        async def send(self, content=None, **kw):
            sent.append(content)
            return SimpleNamespace(id=9000 + len(sent))

    async def scenario():
        async def send_board(view=None, **kw):
            sent.append(view)
            return SimpleNamespace(id=9100)

        async def on_existing(text):
            existing.append(text)

        async def prepare():
            return None

        neko.store.put("taixiu_rooms", "busy", {
            "channel_id": 111, "status": "open",
            "deadline": 9999999999, "message_id": 5, "bets": []})
        await neko._open_taixiu(Channel(111), None,
                                send_board=send_board,
                                existing=on_existing, prepare=prepare)
        assert len(existing) == 1 and "đang chạy rồi" in existing[0]
        assert len(neko.store.list_all("taixiu_rooms")) == 1
        await neko._open_taixiu(Channel(222), None,
                                send_board=send_board,
                                existing=on_existing, prepare=prepare)
        rooms = [r for r in neko.store.list_all("taixiu_rooms")
                 if r["channel_id"] == 222]
        assert len(rooms) == 1 and rooms[0]["status"] == "open"
        for task in list(neko._rooms.values()):
            task.cancel()

    asyncio.run(scenario())


def test_yan21_emoji_registered_and_files_ok():
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    for name in ("yan21_trophy", "yan21_crown", "yan21_confetti"):
        assert name in EMOJI_FALLBACK, name
        files = list(Path("inky/assets/emoji").glob(name + ".*"))
        assert len(files) == 1 and files[0].suffix == ".gif", name
        assert files[0].stat().st_size < 256 * 1024, name
        assert name in ANIMATED_EMOJI, name


def test_blackjack_board_flow():
    """Bàn Blackjack mới: mở ván ảnh+nút một hàng, rút/dằn sửa tại
    chỗ, chốt trả đúng một lần, Chơi lại cùng cược (người khác/thiếu
    Gold bị chặn), blackjack tự nhiên chốt ngay, thiếu Gold container."""
    import asyncio as _a
    from inky import games_logic as gl
    from inky.cogs_games import BjAgainButton, BlackjackView
    bot = _ready_bot()
    games, store = bot.get_cog("Games"), bot.store
    user = store.user(777)
    user["gold"] = 5000
    store.save_user(user)
    sent, edits = [], []

    class FakeMsg:
        id = 31337
        guild = None

        async def edit(self, **kw):
            edits.append(kw)

    class FakeChannel:
        id = 4242
        guild = None

    author = SimpleNamespace(id=777, display_name="Zi_K")
    real_new = gl.bj_new
    # Chia: người 7+3, dealer 6 úp + 9; rút 5 -> 15, dealer rút 2 -> 17.
    gl.bj_new = lambda bet, **kw: real_new(
        bet, deck=["2♣", "5♠", "9♥", "6♦", "3♠", "7♦"])
    # bj_new pop từ cuối: người 7♦,3♠ dealer 6♦,9♥ deck còn 2♣,5♠
    # rút -> 5♠ (15), dealer 15 -> rút 2♣ (17): thua.
    async def scenario():
        async def send(view, file):
            sent.append((view, file))
            return FakeMsg()
        # Giữ cược như lệnh bj rồi mở ván.
        u = store.user(777)
        u["gold"] -= 1000
        store.save_user(u)
        await games._bj_open(FakeChannel(), author, 1000, b"", send)
        view, file = sent[-1]
        assert [b.label for b in view.items] == [
            "Rút", "Dằn", "Số dư"]
        assert file.filename == "blackjack.png"
        assert store.get("bj_games", "31337")["name"] == "Zi_K"
        assert store.user(777)["gold"] == 4000

        def interaction(uid):
            events = []

            class Resp:
                def is_done(self):
                    return bool(events)

                async def defer(self, **kw):
                    events.append("defer")

                async def send_message(self, *a, **kw):
                    events.append(("send", a, kw))

            class Follow:
                async def send(self, *a, **kw):
                    events.append(("followup", a, kw))
                    return FakeMsg()
            inter = SimpleNamespace(
                user=SimpleNamespace(id=uid, display_name="Zi_K"),
                channel=FakeChannel(), guild=None, message=FakeMsg(),
                response=Resp(), followup=Follow(), client=bot)
            inter.events = events

            async def edit_original_response(**kw):
                events.append(("edit", kw))
            inter.edit_original_response = edit_original_response
            return inter

        # Người khác bấm Rút: chặn ephemeral, bài không đổi.
        hit = next(b for b in BlackjackView(games, 0).items
                   if b.custom_id == "inky_bj:hit")
        inter = interaction(888)
        await hit.callback(inter)
        assert len(store.get("bj_games", "31337")["game"]["player"]) == 2
        # Chủ ván rút 5 -> 15, board sửa tại chỗ kèm ảnh mới.
        inter = interaction(777)
        await hit.callback(inter)
        assert store.get("bj_games", "31337")["game"]["player"][-1] == "5♠"
        edit_kw = next(e[1] for e in inter.events if e[0] == "edit")
        assert edit_kw["attachments"][0].filename == "blackjack.png"
        # Dằn: dealer 15 rút 2 -> 17 thắng 15, mất cược, record xóa,
        # nút Chơi lại + Số dư; bấm dằn lần nữa không trả đôi.
        stand = next(b for b in BlackjackView(games, 0).items
                     if b.custom_id == "inky_bj:stand")
        inter = interaction(777)
        await stand.callback(inter)
        assert store.get("bj_games", "31337") is None
        assert store.user(777)["gold"] == 4000
        edit_kw = next(e[1] for e in inter.events if e[0] == "edit")
        labels = [b.label for b in edit_kw["view"].items]
        assert labels == ["Chơi lại 1,000", "Số dư"]
        inter = interaction(777)
        await stand.callback(inter)
        assert store.user(777)["gold"] == 4000
        # Chơi lại: người khác bị chặn, chủ ván mở ván mới trừ cược.
        match = BjAgainButton.__discord_ui_compiled_template__.fullmatch(
            "inky_bj:again:777:1000")
        again = await BjAgainButton.from_custom_id(None, None, match)
        bot.get_cog = lambda name: games if name == "Games" else None
        inter = interaction(888)
        await again.callback(inter)
        assert store.user(777)["gold"] == 4000
        inter = interaction(777)
        await again.callback(inter)
        assert store.user(777)["gold"] == 3000
        assert store.get("bj_games", "31337") is not None
        # Chơi lại cược lớn hơn số dư: ephemeral container, không trừ.
        match = BjAgainButton.__discord_ui_compiled_template__.fullmatch(
            "inky_bj:again:777:99999")
        again = await BjAgainButton.from_custom_id(None, None, match)
        inter = interaction(777)
        await again.callback(inter)
        assert store.user(777)["gold"] == 3000
        follow = next(e for e in inter.events if e[0] == "followup")
        assert "Không đủ $" in _board_text(follow[2]["view"])
        for task in games._tasks.values():
            task.cancel()
    try:
        _a.run(scenario())
    finally:
        gl.bj_new = real_new

    # Blackjack tự nhiên: chốt ngay một tin, nhận x2.5, không record.
    async def natural():
        u = store.user(777)
        u["gold"] = 4000  # đã giữ cược 1000 từ 5000
        store.save_user(u)
        game = {"bet": 1000, "deck": [], "player": ["A♠", "K♥"],
                "dealer": ["9♣", "7♠"], "done": False, "outcome": None}
        gl.bj_new = lambda bet, **kw: dict(game)
        try:
            async def send(view, file):
                sent.append((view, file))
                return FakeMsg()
            await games._bj_open(FakeChannel(), author, 1000, b"", send)
        finally:
            gl.bj_new = real_new
        view, _file = sent[-1]
        assert [b.label for b in view.items] == ["Chơi lại 1,000", "Số dư"]
        assert "Blackjack!" in _board_text(view)
        assert store.user(777)["gold"] == 6500
    _a.run(natural())

    # Lệnh bj thiếu Gold: container đỏ rõ số dư, không trừ tiền.
    async def broke():
        ctx_sent = []

        async def ctx_send(**kw):
            ctx_sent.append(kw)
        ctx = SimpleNamespace(
            author=SimpleNamespace(id=777, display_name="Zi_K"),
            guild=None, channel=FakeChannel(), interaction=None,
            send=ctx_send)
        await games.bj.callback(games, ctx, 99999)
        text = _board_text(ctx_sent[-1]["view"])
        assert "Không đủ $" in text and "6,500" in text
        assert store.user(777)["gold"] == 6500
    _a.run(broke())
