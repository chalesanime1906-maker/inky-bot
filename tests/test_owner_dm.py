"""DM owner gửi link kênh nối từ: bot canh kênh, người khác nối
từ thì DM owner 1 từ bẫy. Chỉ owner dùng được."""
import asyncio
from types import SimpleNamespace

from inky import neko_logic as nk, noi_tu
from inky.cogs_neko import Neko, noi_tu_move_word, parse_channel_ref
from inky.store import MemoryStore

OWNER = nk.BOT_OWNER_ID
GUILD_ID = 111111111111111111
CHAN_ID = 222222222222222222
CHAN2_ID = 333333333333333333


class FakeChannel:
    def __init__(self, cid, name="noi-tu", guild=None, view=True,
                 history=True):
        self.id = cid
        self.name = name
        self.guild = guild
        self._view = view
        self._history = history
        self.sent = []

    def permissions_for(self, member):
        return SimpleNamespace(view_channel=self._view,
                               read_message_history=self._history)

    async def send(self, text):
        self.sent.append(text)


class FakeUser:
    def __init__(self, uid, bot=False):
        self.id = uid
        self.bot = bot
        self.sent = []

    async def send(self, text):
        self.sent.append(text)


def make(channels=None):
    store = MemoryStore()
    owner = FakeUser(OWNER)
    channels = channels or {}
    bot = SimpleNamespace(
        store=store, user=SimpleNamespace(id=999), all_commands={},
        get_user=lambda uid: owner if uid == OWNER else None,
        get_channel=lambda cid: channels.get(cid))
    cog = Neko.__new__(Neko)
    cog.bot, cog.store = bot, store
    cog._watch_lock = asyncio.Lock()
    cog._watch_seen_msgs = set()
    cog._watch = None
    return cog, store, owner


def guild_with(channel):
    guild = SimpleNamespace(id=GUILD_ID, name="Server Test",
                            me=SimpleNamespace(id=999))
    channel.guild = guild
    return guild


def dm(content, author_id=OWNER):
    channel = FakeChannel(444444444444444444, name="dm")
    return SimpleNamespace(
        id=1, content=content, guild=None, channel=channel,
        author=FakeUser(author_id))


def guild_msg(content, author_id=7, bot=False, mid=10,
              channel_id=CHAN_ID):
    return SimpleNamespace(
        id=mid, content=content,
        guild=SimpleNamespace(id=GUILD_ID),
        channel=FakeChannel(channel_id),
        author=FakeUser(author_id, bot=bot))


def test_parse_channel_ref_variants():
    link = f"https://discord.com/channels/{GUILD_ID}/{CHAN_ID}"
    assert parse_channel_ref(link) == (GUILD_ID, CHAN_ID)
    assert parse_channel_ref(
        f"https://canary.discord.com/channels/{GUILD_ID}/{CHAN_ID}"
    ) == (GUILD_ID, CHAN_ID)
    assert parse_channel_ref(
        f"https://ptb.discordapp.com/channels/{GUILD_ID}/{CHAN_ID}"
    ) == (GUILD_ID, CHAN_ID)
    assert parse_channel_ref(f"canh kênh này {link} nhé") == \
        (GUILD_ID, CHAN_ID)
    assert parse_channel_ref(f"<#{CHAN_ID}>") == (None, CHAN_ID)
    assert parse_channel_ref(str(CHAN_ID)) == (None, CHAN_ID)
    assert parse_channel_ref("https://discord.com/channels/@me/123") \
        is None
    assert parse_channel_ref("hello") is None
    assert parse_channel_ref("") is None


def test_move_word_filter():
    assert noi_tu_move_word("Cá Sộp") == "cá sộp"
    assert noi_tu_move_word("stop!") is None
    assert noi_tu_move_word("một hai ba") is None
    assert noi_tu_move_word("https://example.com") is None
    assert noi_tu_move_word("cá 123") is None
    assert noi_tu_move_word("") is None


def test_owner_dm_start_switch_stop_and_persist():
    chan = FakeChannel(CHAN_ID)
    guild_with(chan)
    chan2 = FakeChannel(CHAN2_ID, name="noi-tu-2")
    guild_with(chan2)
    cog, store, _owner = make({CHAN_ID: chan, CHAN2_ID: chan2})

    msg = dm(f"https://discord.com/channels/{GUILD_ID}/{CHAN_ID}")
    assert asyncio.run(cog._handle_watch_dm(msg)) is True
    assert cog._watch["channel_id"] == CHAN_ID
    assert "Đang canh #noi-tu" in msg.channel.sent[-1]
    # Lưu bền: cog mới nạp lại đúng kênh đang canh.
    assert cog._load_watch()["channel_id"] == CHAN_ID

    # Gửi link khác: đổi kênh, used reset.
    cog._watch["used"].add("cá sộp")
    msg = dm(f"https://discord.com/channels/{GUILD_ID}/{CHAN2_ID}")
    assert asyncio.run(cog._handle_watch_dm(msg)) is True
    assert cog._watch["channel_id"] == CHAN2_ID
    assert cog._watch["used"] == set()

    # Trạng thái + dừng (kèm prefix dính).
    msg = dm("trạng thái")
    assert asyncio.run(cog._handle_watch_dm(msg)) is True
    assert "Đang canh #noi-tu-2" in msg.channel.sent[-1]
    msg = dm("iydung")
    assert asyncio.run(cog._handle_watch_dm(msg)) is True
    assert cog._watch is None
    assert cog._load_watch() is None
    assert "Đã dừng" in msg.channel.sent[-1]


def test_non_owner_silence_and_bad_channel_error():
    chan = FakeChannel(CHAN_ID)
    guild_with(chan)
    cog, _store, _owner = make({CHAN_ID: chan})
    # Người khác gửi link/dừng: im lặng, không đổi trạng thái.
    for content in (
            f"https://discord.com/channels/{GUILD_ID}/{CHAN_ID}",
            "dừng"):
        msg = dm(content, author_id=7)
        assert asyncio.run(cog._handle_watch_dm(msg)) is False
        assert msg.channel.sent == []
    assert cog._watch is None

    # Kênh bot không thấy: báo lỗi ngắn, không canh.
    msg = dm(f"https://discord.com/channels/{GUILD_ID}/"
             "999999999999999999")
    assert asyncio.run(cog._handle_watch_dm(msg)) is True
    assert "chưa vào server" in msg.channel.sent[-1]
    assert cog._watch is None

    # Thiếu quyền xem kênh: cũng lỗi, không canh.
    blind = FakeChannel(CHAN_ID, view=False)
    guild_with(blind)
    cog2, _s, _o = make({CHAN_ID: blind})
    msg = dm(f"https://discord.com/channels/{GUILD_ID}/{CHAN_ID}")
    assert asyncio.run(cog2._handle_watch_dm(msg)) is True
    assert "không có quyền xem" in msg.channel.sent[-1]
    assert cog2._watch is None


def test_trigger_filters_and_trap_dead_end():
    cog, _store, owner = make()
    cog._watch = {"guild_id": GUILD_ID, "channel_id": CHAN_ID,
                  "used": set()}
    dictionary = noi_tu.load_dict()
    # Tìm âm chờ có cả từ cụt đường (âm cuối 0 đường nối) lẫn từ
    # còn nhiều đường nối, để chứng minh gợi ý ưu tiên cụt đường.
    waiting = trap = None
    for start, words in dictionary.items():
        ends = [len(dictionary.get(w.split()[1], [])) for w in words]
        if 0 in ends and max(ends) >= 20:
            waiting = start
            trap = words[ends.index(0)]
            break
    assert waiting and trap
    opponent = f"zz {waiting}"  # âm cuối = waiting

    # Tin của owner/bot/chat thường/kênh khác: không DM.
    for msg in (
            guild_msg(opponent, author_id=OWNER, mid=1),
            guild_msg(opponent, author_id=8, bot=True, mid=2),
            guild_msg("chào mọi người nhé", mid=3),
            guild_msg("stop!", mid=4),
            guild_msg(opponent, mid=5, channel_id=CHAN2_ID)):
        asyncio.run(cog._watch_trigger(msg))
    assert owner.sent == []

    # Người khác nối từ: DM đúng 1 từ bẫy cụt đường, copy-ready.
    # Kênh đang canh không nhận bất kỳ tin công khai nào.
    move = guild_msg(opponent, mid=6)
    asyncio.run(cog._watch_trigger(move))
    assert len(owner.sent) == 1
    suggested = owner.sent[0]
    assert suggested.split()[0] == waiting
    assert move.channel.sent == []
    # Từ được chọn cụt đường thật (âm cuối 0 đường nối tiếp).
    assert len(dictionary.get(suggested.split()[1], [])) == 0

    # Cùng tin gửi lại (trùng message id): không DM lần hai.
    asyncio.run(cog._watch_trigger(guild_msg(opponent, mid=6)))
    assert owner.sent == [suggested]


def test_on_message_dm_routing_owner_only():
    chan = FakeChannel(CHAN_ID)
    guild_with(chan)
    cog, _store, _owner = make({CHAN_ID: chan})
    cog._vua = {}
    msg = dm(f"https://discord.com/channels/{GUILD_ID}/{CHAN_ID}")
    asyncio.run(Neko.on_message(cog, msg))
    assert cog._watch["channel_id"] == CHAN_ID
    msg = dm("dừng", author_id=7)
    asyncio.run(Neko.on_message(cog, msg))
    assert cog._watch["channel_id"] == CHAN_ID  # người khác không tắt được
    assert msg.channel.sent == []


def test_feature_hidden_from_public_text():
    # Không hiện trong help công khai, không có slash/prefix riêng.
    from inky.bot import HELP_CATEGORIES
    help_text = "\n".join(body for *_x, body in HELP_CATEGORIES)
    for phrase in ("canh kênh", "DM link", "gửi link kênh"):
        assert phrase not in help_text
