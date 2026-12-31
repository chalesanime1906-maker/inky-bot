"""Word Ladder (Đổi Chữ): kho từ, đường ngắn nhất, sinh đề,
luật nước đi, thưởng chống farm, board + nút."""
import random
import time
from types import SimpleNamespace

from inky import copy_logic as cl
from inky.cogs_copygames import CopyGames, ladder_image
from inky.cogs_neko import Emoji
from inky.store import MemoryStore


def make_cog():
    store = MemoryStore()
    bot = SimpleNamespace(
        store=store, user=SimpleNamespace(id=999),
        get_user=lambda uid: None, get_channel=lambda cid: None)
    emoji = Emoji(bot)
    bot.get_cog = lambda name: SimpleNamespace(emoji=emoji)
    cog = CopyGames.__new__(CopyGames)
    cog.bot, cog.store = bot, store
    cog.rng = random.Random(3)
    cog._locks, cog._tasks = {}, {}
    cog._boss_edit_at = {}
    return cog


def text_of(view):
    return "\n".join(
        child["content"] for comp in view.to_components()
        for child in comp.get("components", [])
        if child["type"] == 10)


def test_pool_loads_and_rejects_invented_word():
    valid, puzzle, adjacency = cl.load_ladder()
    assert len(valid) > 3500
    assert len(puzzle) == 744
    assert set(puzzle) <= valid
    # LARE bị báo "không có từ này" trong video mẫu; từ thật từng
    # bị X oan (pail, mink) phải có trong kho mở rộng
    assert "lare" not in valid
    assert "zzzz" not in valid
    for word in ("pail", "mink", "sear", "slop"):
        assert word in valid, word
    for word in ("fine", "line", "live", "love", "nose", "lose",
                 "lore", "core", "care", "jane", "stop"):
        assert word in valid, word
    # Kề = đổi đúng 1 chữ cái
    for near in adjacency["fine"]:
        assert sum(a != b for a, b in zip("fine", near)) == 1


def test_shortest_paths_match_video():
    path = cl.ladder_path("fine", "love")
    assert len(path) - 1 == 3
    assert path[0] == "fine" and path[-1] == "love"
    for a, b in zip(path, path[1:]):
        assert sum(x != y for x, y in zip(a, b)) == 1
    # Kho mở rộng có đường tắt hơn video mẫu (nose->care 3 bước,
    # jane->stop 6 bước thay vì 4 và 8)
    assert len(cl.ladder_path("nose", "care")) - 1 == 3
    assert len(cl.ladder_path("jane", "stop")) - 1 == 6
    # Tránh từ đã dùng: đường đi không quay lại đường cũ
    hint_path = cl.ladder_path("live", "love", banned=["fine",
                                                       "line"])
    assert hint_path == ["live", "love"]


def test_puzzle_par_4_to_6_many_seeds():
    _valid, puzzle, _adj = cl.load_ladder()
    for seed in range(60):
        start, target, par = cl.ladder_new_puzzle(
            random.Random(seed))
        assert start in puzzle and target in puzzle
        assert 4 <= par <= 6
        assert len(cl.ladder_path(start, target)) - 1 == par


def test_validate_move_reasons():
    used = ["fine"]
    assert cl.ladder_validate("fine", "line", used, 1) == "ok"
    assert cl.ladder_validate("fine", "lin", used, 1) == "format"
    assert cl.ladder_validate("fine", "line1", used, 1) == "format"
    assert cl.ladder_validate("fine", "fine", used, 1) == "used"
    # Đổi 2 chữ cái một lúc
    assert cl.ladder_validate("fine", "love", used, 1) == "change"
    assert cl.ladder_validate("fine", "fine", used, 1) == "used"
    # Đổi đúng 1 chữ nhưng từ bịa
    assert cl.ladder_validate(
        "lore", "lare", ["nose", "lose", "lore"], 1) == "unknown"
    # Người vừa đi không đi tiếp ngay...
    assert cl.LADDER_SELF_WAIT == 20
    assert cl.ladder_validate(
        "fine", "line", used, 7, last_author=7,
        last_at=1000, now=1010) == "self"
    # ...nhưng sau 20 giây vắng người thì đi tiếp được
    assert cl.ladder_validate(
        "fine", "line", used, 7, last_author=7,
        last_at=1000, now=1021) == "ok"
    # Người khác đi ngay được
    assert cl.ladder_validate(
        "fine", "line", used, 8, last_author=7,
        last_at=1000, now=1001) == "ok"


def test_reward_math_anti_farm():
    # +350 $/bước cho par+4 bước đầu, sau đó 0
    assert cl.ladder_step_reward(4, 1) == 350
    assert cl.ladder_step_reward(4, 8) == 350
    assert cl.ladder_step_reward(4, 9) == 0
    assert cl.ladder_step_reward(6, 10) == 350
    assert cl.ladder_step_reward(6, 11) == 0
    # Thưởng về đích +1.500 $, ít hơn par cộng 150 $/bước
    assert cl.ladder_finish_bonus(4, 4) == 1500
    assert cl.ladder_finish_bonus(4, 7) == 1500
    assert cl.ladder_finish_bonus(6, 4) == 1800


def test_board_view_and_buttons():
    cog = make_cog()
    room = {"kind": "wordladder", "channel_id": "1234567890123456789",
            "host": 7, "phase": "play", "start": "fine",
            "target": "love", "par": 3,
            "chain": ["fine", "line", "live"],
            "last_author": 7, "last_at": time.time(),
            "deadline": time.time() + 600, "msg_id": None}
    view, file = cog.ladder_view(room)
    text = text_of(view)
    assert "FINE → LOVE" in text
    # Dòng bước/par/hết giờ đã xoá khỏi board (Kou)
    assert "Đã đi" not in text
    assert "ngắn nhất" not in text
    assert "hết giờ" not in text
    # Dòng luật/thưởng đã xoá khỏi board, nằm trong Chi tiết
    assert "Mỗi bước đổi" not in text
    assert "iydoichu <từ>" not in text
    assert "+350 $" not in text and "+1.500 $" not in text
    assert file is not None and file.filename == "wordladder.png"
    labels = [i.label for i in view.items]
    assert labels == ["Chi tiết"]  # nút Gợi ý/Bỏ ván đã bỏ
    for item in view.items:
        assert len(item.custom_id) < 100, item.custom_id
    # Board kết thúc: không nút, không dòng hết giờ
    room["chain"] = ["fine", "line", "live", "love"]
    view, file = cog.ladder_view(room, note="về đích",
                                 finished=True)
    assert view.items == []
    assert "hết giờ" not in text_of(view)
    assert "về đích" in text_of(view)  # note sự kiện vẫn giữ


def test_ladder_image_renders():
    mid = ladder_image(["fine", "line", "live"], "love", 3)
    done = ladder_image(["fine", "line", "live", "love"], "love", 3)
    long_chain = ladder_image(
        ["jane", "sane", "sale", "salt", "halt", "hall", "hell",
         "help", "heap", "reap", "rear", "sear", "star", "stab",
         "slab", "slap", "slop"], "stop", 8)
    for png in (mid, done, long_chain):
        assert png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) > 2000
    assert mid != done


def test_command_registered_with_aliases():
    cog = make_cog()
    cmds = {c.name: c for c in cog.__cog_commands__}
    assert "wordladder" in cmds
    assert set(cmds["wordladder"].aliases) == {"doichu", "noichu"}


# -- Chế độ vô tận (kênh riêng) -------------------------------------------
import asyncio
from unittest.mock import AsyncMock, patch

from inky import neko_logic as nk


def fake_channel(cid=4242):
    channel = SimpleNamespace(id=cid, guild=SimpleNamespace(id=1))
    channel.send = AsyncMock(
        return_value=SimpleNamespace(id=555000111))
    return channel


def fake_author(uid=7, manage=False):
    return SimpleNamespace(
        id=uid, mention=f"<@{uid}>", bot=False,
        guild_permissions=SimpleNamespace(
            manage_messages=manage))


def endless_room(cog, channel_id="4242", **over):
    room = {"kind": "wordladder", "channel_id": channel_id,
            "host": 999, "phase": "play", "start": "fine",
            "target": "love", "par": 3,
            "chain": ["fine", "line", "live"],
            "last_author": 8, "last_at": 0, "endless": True,
            "deadline": None, "msg_id": None}
    room.update(over)
    cog.store.put("copy_rooms",
                  cog._word_key("wordladder", channel_id), room)
    return room


def test_endless_board_text_no_deadline():
    cog = make_cog()
    room = endless_room(cog)
    view, _file = cog.ladder_view(room)
    text = text_of(view)
    assert "Đã đi" not in text
    assert "vô tận, về đích sang ván mới" not in text
    assert "hết giờ" not in text
    assert "Mỗi bước đổi" not in text
    assert "Gõ thẳng từ 4 chữ" not in text
    assert [i.label for i in view.items] == ["Chi tiết"]


def test_toggle_permission_and_persistence():
    cog = make_cog()
    assert not cog._ladder_can_toggle(fake_author(7))
    assert cog._ladder_can_toggle(fake_author(7, manage=True))
    assert cog._ladder_can_toggle(
        fake_author(nk.BOT_OWNER_ID))
    # Người thường gõ votan bị từ chối, không bật gì cả
    channel = fake_channel()
    ctx = SimpleNamespace(
        guild=channel.guild, channel=channel,
        author=fake_author(7), send=AsyncMock())
    asyncio.run(cog._ladder_toggle(ctx))
    assert not cog._ladder_is_endless(channel.id)
    assert "quản trị" in ctx.send.await_args.args[0]
    # Quản trị bật: lưu store + mở ván ngay, không deadline
    ctx.author = fake_author(7, manage=True)
    asyncio.run(cog._ladder_toggle(ctx))
    assert cog._ladder_is_endless(channel.id)
    assert cog.store.get("copy_meta", "ladder_endless")[
        "channels"] == [str(channel.id)]
    room = cog.store.get(
        "copy_rooms", cog._word_key("wordladder", channel.id))
    assert room and room["endless"] and room["deadline"] is None
    assert len(room["chain"]) == 1 and 4 <= room["par"] <= 6
    channel.send.assert_awaited()  # board ván mới đã gửi


def test_toggle_off_current_round_finishes_normal():
    cog = make_cog()
    channel = fake_channel()
    cog._ladder_set_endless(channel.id, True)
    endless_room(cog, str(channel.id))
    ctx = SimpleNamespace(
        guild=channel.guild, channel=channel,
        author=fake_author(7, manage=True), send=AsyncMock())
    before = time.time()
    asyncio.run(cog._ladder_toggle(ctx))
    assert not cog._ladder_is_endless(channel.id)
    room = cog.store.get(
        "copy_rooms", cog._word_key("wordladder", channel.id))
    assert room and not room["endless"]
    assert before + 590 < room["deadline"] < before + 610
    assert "không tự sang ván mới" in ctx.send.await_args.args[0]


def test_endless_finish_auto_opens_next_round():
    cog = make_cog()
    channel = fake_channel()
    cog._ladder_set_endless(channel.id, True)
    endless_room(cog, str(channel.id))
    replies = []

    async def respond(text, delete_after=None):
        replies.append(text)

    cog._edit_room_msg = AsyncMock()
    asyncio.run(cog._ladder_move(
        channel, channel.guild, fake_author(7), "love", respond,
        bare=True))
    # Câu thắng: chốt đích + tiền đúng + báo ván mới (vô tận)
    assert replies == [
        "Chốt đích **LOVE**! <@7> khép ván sau 3 bước, "
        "nhận **1,850 $**. Ván mới lên luôn đây."]
    board = text_of(cog._edit_room_msg.await_args.args[1])
    assert "chốt đích **LOVE** sau **3 bước**" in board
    assert "(ngắn nhất 3), ẵm trọn **1,850 $**!" in board
    assert "FINE → LINE → LIVE → LOVE" in board
    room = cog.store.get(
        "copy_rooms", cog._word_key("wordladder", channel.id))
    # Ván mới tự mở: đề mới, chuỗi 1 từ, vô tận
    assert room and room["endless"] and room["deadline"] is None
    assert len(room["chain"]) == 1
    assert 4 <= room["par"] <= 6
    channel.send.assert_awaited()  # board ván mới


def test_endless_round_never_expires():
    cog = make_cog()
    endless_room(cog)
    key = cog._word_key("wordladder", "4242")
    with patch("inky.cogs_copygames.asyncio.sleep",
               new=AsyncMock()):
        asyncio.run(cog._watch(key))  # phải tự thoát, không xóa
    assert cog.store.get("copy_rooms", key)
    asyncio.run(cog._word_room_expire(key))
    assert cog.store.get("copy_rooms", key)


def test_bare_word_moves_in_endless_channel():
    cog = make_cog()
    channel = fake_channel()
    cog._ladder_set_endless(channel.id, True)
    endless_room(cog, str(channel.id), start="nose",
                 target="care", par=4,
                 chain=["nose", "lose", "lore"])
    # ladder_owns_bare: nối từ nhường từ trần cho Đổi Chữ
    assert cog.ladder_owns_bare(channel.id, "core")
    assert not cog.ladder_owns_bare(channel.id, "hello world")
    assert not cog.ladder_owns_bare(9999, "core")

    def message(content, uid=7):
        msg = SimpleNamespace(
            author=fake_author(uid), guild=channel.guild,
            channel=channel, content=content)
        msg.reply = AsyncMock()
        msg.add_reaction = AsyncMock()
        return msg

    # Emoji custom giả để kiểm reaction tick/X
    cog.em = lambda name, guild=None: f"<:{name}:123>"
    # Từ trần sai mọi lý do: chỉ thả dấu X như nối từ, không
    # nhắn chữ nào, chuỗi giữ nguyên
    for bad, uid in (("lare", 7),    # không có từ
                     ("care", 7),    # đổi hơn 1 chữ từ LORE
                     ("lose", 7)):   # đã dùng rồi
        msg = message(bad, uid=uid)
        asyncio.run(cog.on_message(msg))
        msg.reply.assert_not_awaited()
        msg.add_reaction.assert_awaited_once()
        assert "yan10_cross" in str(
            msg.add_reaction.await_args.args[0])
    room = cog.store.get(
        "copy_rooms", cog._word_key("wordladder", channel.id))
    assert room["chain"] == ["nose", "lose", "lore"]
    # Người vừa đi đi tiếp ngay: ngoại lệ duy nhất còn nhắn
    # chữ — đếm ngược <t:...:R> 20 giây, tự xóa khi hết chờ
    room["last_at"] = time.time()
    cog.store.put("copy_rooms",
                  cog._word_key("wordladder", channel.id), room)
    msg = message("core", uid=8)  # last_author=8
    asyncio.run(cog.on_message(msg))
    msg.add_reaction.assert_not_awaited()
    msg.reply.assert_awaited_once()
    text = msg.reply.await_args.args[0]
    ready = int(room["last_at"]) + 20
    assert f"<t:{ready}:R>" in text
    assert "đợi người khác đi đã" in text
    assert 1 <= msg.reply.await_args.kwargs["delete_after"] <= 21
    room["last_at"] = 0
    cog.store.put("copy_rooms",
                  cog._word_key("wordladder", channel.id), room)
    # Đi bằng lệnh sai: vẫn trả lý do tiếng Việt đầy đủ
    replies = []

    async def respond(text, delete_after=None):
        replies.append(text)

    asyncio.run(cog._ladder_move(
        channel, channel.guild, fake_author(7), "lare", respond))
    assert replies == [
        "Không có từ **LARE** trong kho từ của bot."]
    # Đi bằng lệnh mà trùng lượt: cùng câu đếm ngược 20 giây
    room["last_at"] = time.time()
    cog.store.put("copy_rooms",
                  cog._word_key("wordladder", channel.id), room)
    replies.clear()
    asyncio.run(cog._ladder_move(
        channel, channel.guild, fake_author(8), "core", respond))
    ready = int(room["last_at"]) + 20
    assert replies == [
        "Cậu vừa đi bước trước rồi, đợi người khác đi đã — "
        f"vắng người thì đi tiếp được <t:{ready}:R>."]
    room["last_at"] = 0
    cog.store.put("copy_rooms",
                  cog._word_key("wordladder", channel.id), room)
    # Chat thường không phải 4 chữ: im lặng
    msg = message("xin chào mọi người")
    asyncio.run(cog.on_message(msg))
    msg.reply.assert_not_awaited()
    msg.add_reaction.assert_not_awaited()
    # Từ đúng: chuỗi dài thêm, thả tick, không nhắn spam
    msg = message("core")
    asyncio.run(cog.on_message(msg))
    room = cog.store.get(
        "copy_rooms", cog._word_key("wordladder", channel.id))
    assert room["chain"][-1] == "core"
    msg.reply.assert_not_awaited()
    assert "yan10_tick" in str(
        msg.add_reaction.await_args.args[0])


def test_cog_load_reopens_endless_channel():
    cog = make_cog()
    channel = fake_channel()
    cog._ladder_set_endless(channel.id, True)
    cog.bot.get_channel = lambda cid: channel

    async def scenario():
        await cog.cog_load()
        for _ in range(5):
            await asyncio.sleep(0)

    asyncio.run(scenario())
    room = cog.store.get(
        "copy_rooms", cog._word_key("wordladder", channel.id))
    assert room and room["endless"] and room["deadline"] is None
    channel.send.assert_awaited()


def test_old_hint_quit_buttons_reply_removed():
    # Bảng cũ còn nút Gợi ý/Bỏ ván bấm vào không lỗi, chỉ báo bỏ.
    cog = make_cog()
    for action in ("wlhint", "wlquit"):
        interaction = SimpleNamespace(
            guild=None, user=fake_author(7),
            response=SimpleNamespace(
                send_message=AsyncMock()))
        asyncio.run(cog._ladder_button(interaction, action, "4242"))
        args = interaction.response.send_message.await_args
        assert "đã bỏ" in args.args[0]
        assert args.kwargs["ephemeral"] is True


def test_detail_button_has_rules_and_rewards():
    # Board bỏ dòng luật/thưởng nên Chi tiết phải giữ đủ.
    cog = make_cog()
    interaction = SimpleNamespace(
        guild=None, user=fake_author(7),
        response=SimpleNamespace(
            is_done=lambda: False, defer=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()))
    asyncio.run(cog._ladder_button(interaction, "wlhelp", "4242"))
    args = interaction.followup.send.await_args
    text = args.args[0]
    assert args.kwargs["ephemeral"] is True
    assert "đổi đúng 1 chữ cái" in text
    assert "iydoichu <từ>" in text
    assert "+350 $" in text and "par+4" in text
    assert "+1.500 $" in text
    assert "sau 20 giây" in text
    assert "không hết giờ" in text
    assert "về đích tự sang ván mới" in text


# -- Rank Đổi Chữ trong iyrank ------------------------------------------
def test_ladder_ranking_rows_and_select():
    from inky.cogs_neko import RANK_GAMES, RankView
    assert [k for k, _l, _d in RANK_GAMES] == \
        ["vn", "en", "vua", "ladder"]
    assert dict((k, l) for k, l, _d in RANK_GAMES)["ladder"] == \
        "Đổi Chữ (tiếng Anh)"
    view = RankView(SimpleNamespace(store=MemoryStore()))
    options = view.items[0].options
    assert [o.value for o in options] == \
        ["vn", "en", "vua", "ladder"]
    assert options[-1].label == "Đổi Chữ (tiếng Anh)"
    users = [
        {"_id": "999", "rank_stats": {"1": {
            "ladder_wins": 99, "ladder_moves": 999}}},  # bot, loại
        {"_id": "111", "rank_stats": {
            "1": {"ladder_wins": 2, "ladder_moves": 30},
            "2": {"ladder_wins": 9, "ladder_moves": 90}}},
        {"_id": "222", "rank_stats": {"1": {
            "ladder_wins": 2, "ladder_moves": 45}}},
        {"_id": "333", "rank_stats": {"1": {
            "ladder_wins": 0, "ladder_moves": 5}}},
        {"_id": "444", "gold": 100},  # chưa chơi, không lên bảng
    ]
    rows = nk.ranking_rows(users, "ladder", guild_id=1,
                           exclude_ids={999})
    # Wins trước, hoà Wins thì Total cao hơn đứng trên
    assert rows == [("222", 2, 45), ("111", 2, 30),
                    ("333", 0, 5)]
    # Server khác bảng riêng, DM không có bảng
    assert nk.ranking_rows(users, "ladder", guild_id=2) == \
        [("111", 9, 90)]
    assert nk.ranking_rows(users, "ladder") == []


def test_ladder_move_records_rank_per_guild():
    cog = make_cog()
    channel = fake_channel()  # guild id 1
    cog._ladder_set_endless(channel.id, True)
    endless_room(cog, str(channel.id), start="nose",
                 target="care", par=4,
                 chain=["nose", "lose", "lore"])

    async def respond(text, delete_after=None):
        pass

    # Nước đúng chưa về đích: +1 moves, chưa wins, +350 $
    asyncio.run(cog._ladder_move(
        channel, channel.guild, fake_author(7), "core", respond,
        bare=True))
    user = cog.store.user(7)
    assert user["rank_stats"]["1"] == {"ladder_moves": 1}
    assert user["gold"] == 350
    # Về đích: +1 moves nữa, +1 wins, bước +350 + thưởng 1.500
    asyncio.run(cog._ladder_move(
        channel, channel.guild, fake_author(8), "care", respond,
        bare=True))
    finisher = cog.store.user(8)
    assert finisher["rank_stats"]["1"] == {
        "ladder_moves": 1, "ladder_wins": 1}
    assert finisher["gold"] == 1850
    # DM (không guild): đi được, không ghi rank, không lỗi
    dm_channel = fake_channel(7777)
    endless_room(cog, "7777", endless=False,
                 deadline=time.time() + 600)
    asyncio.run(cog._ladder_move(
        dm_channel, None, fake_author(9), "love", respond))
    dm_user = cog.store.user(9)
    assert not dm_user.get("rank_stats")
    assert dm_user["gold"] == 1850


# -- Cụt đường: chốt ván, sang ván mới ------------------------------------
def test_dead_end_detection():
    # Ván thật bị kẹt ở KYO CLUB: KNEE chỉ kề KNEW đã dùng
    assert cl.ladder_dead_end(
        ["knit", "knot", "know", "knew", "knee"], "spas")
    # Còn đường (KNOT -> SNOT -> SPOT -> SPAT -> SPAS): chưa cụt
    assert not cl.ladder_dead_end(["knit", "knot"], "spas")
    assert not cl.ladder_dead_end(
        ["fine", "line", "live"], "love")
    # Pool câu chế: 15 câu Gemini, câu nào cũng tag người chơi
    assert len(cl.LADDER_DEAD_LINES) == 15
    assert all(line.startswith("{mention} ")
               for line in cl.LADDER_DEAD_LINES)
    # Đã về đích thì không tính cụt
    assert not cl.ladder_dead_end(
        ["fine", "line", "live", "love"], "love")


def test_move_into_dead_end_opens_next_round():
    cog = make_cog()
    channel = fake_channel()
    cog._ladder_set_endless(channel.id, True)
    endless_room(cog, str(channel.id), start="knit",
                 target="spas", par=5,
                 chain=["knit", "knot", "know"])
    replies = []

    async def respond(text, delete_after=None):
        replies.append(text)

    cog._edit_room_msg = AsyncMock()
    asyncio.run(cog._ladder_move(
        channel, channel.guild, fake_author(7), "knew", respond,
        bare=True))
    # Bước đúng vẫn ăn 350 $, ván chốt vì cụt ngay ở KNEW
    # (KNEE/ANEW đều không tới được SPAS nữa), ván mới tự mở,
    # kèm câu chế người nối cụt
    assert len(replies) == 1
    assert any(replies[0].startswith(
        line.format(mention="<@7>"))
        for line in cl.LADDER_DEAD_LINES)
    assert replies[0].endswith(
        "**KNEW** cụt đường rồi, không còn lối tới **SPAS** "
        "mà không dùng lại từ cũ nên ván này chốt tại đây. "
        "Ván mới lên luôn đây.")
    assert cog.store.user(7)["gold"] == 350
    board = text_of(cog._edit_room_msg.await_args.args[1])
    assert "cụt đường" in board
    assert "KNIT → KNOT → KNOW → KNEW" in board
    room = cog.store.get(
        "copy_rooms", cog._word_key("wordladder", channel.id))
    assert room and room["endless"] and len(room["chain"]) == 1
    channel.send.assert_awaited()  # board ván mới


def test_stale_dead_room_replaced_on_next_move():
    # Ván kẹt sẵn từ trước: đi tiếp (kể cả từ sai như SNEE)
    # kích hoạt chốt ván cũ + sang ván mới, không ăn X oan
    cog = make_cog()
    channel = fake_channel()
    cog._ladder_set_endless(channel.id, True)
    endless_room(cog, str(channel.id), start="knit",
                 target="spas", par=5,
                 chain=["knit", "knot", "know", "knew", "knee"])
    replies = []

    async def respond(text, delete_after=None):
        replies.append(text)

    cog._edit_room_msg = AsyncMock()
    asyncio.run(cog._ladder_move(
        channel, channel.guild, fake_author(7), "snee", respond,
        bare=True))
    assert replies == [
        "Ván cũ cụt đường ở **KNEE**, không còn lối tới "
        "**SPAS** mà không dùng lại từ cũ nên chốt ván này. "
        "Ván mới lên luôn đây."]
    assert not cog.store.user(7).get("gold")
    room = cog.store.get(
        "copy_rooms", cog._word_key("wordladder", channel.id))
    assert room and len(room["chain"]) == 1
    assert room["start"] != "knit" or room["target"] != "spas" \
        or len(room["chain"]) == 1


def test_cog_load_replaces_dead_endless_room():
    cog = make_cog()
    channel = fake_channel()
    cog._ladder_set_endless(channel.id, True)
    endless_room(cog, str(channel.id), start="knit",
                 target="spas", par=5,
                 chain=["knit", "knot", "know", "knew", "knee"])
    cog.bot.get_channel = lambda cid: channel

    async def scenario():
        await cog.cog_load()
        for _ in range(10):
            await asyncio.sleep(0)

    asyncio.run(scenario())
    room = cog.store.get(
        "copy_rooms", cog._word_key("wordladder", channel.id))
    assert room and room["endless"] and len(room["chain"]) == 1
    # Báo chốt ván cũ + board ván mới
    assert channel.send.await_count >= 2
    assert "cụt đường" in channel.send.await_args_list[0].args[0]


def test_dead_end_normal_round_ends_without_auto_open():
    cog = make_cog()
    channel = fake_channel()
    endless_room(cog, str(channel.id), start="knit",
                 target="spas", par=5, endless=False,
                 deadline=time.time() + 600,
                 chain=["knit", "knot", "know"])
    replies = []

    async def respond(text, delete_after=None):
        replies.append(text)

    cog._edit_room_msg = AsyncMock()
    asyncio.run(cog._ladder_move(
        channel, channel.guild, fake_author(7), "knew", respond))
    assert len(replies) == 1
    assert replies[0].endswith(
        "**KNEW** cụt đường rồi, không còn lối tới **SPAS** "
        "mà không dùng lại từ cũ nên ván này chốt tại đây. "
        "Gõ `iydoichu` mở ván mới nhé.")
    assert any(replies[0].startswith(
        line.format(mention="<@7>"))
        for line in cl.LADDER_DEAD_LINES)
    assert cog.store.get(
        "copy_rooms",
        cog._word_key("wordladder", channel.id)) is None
