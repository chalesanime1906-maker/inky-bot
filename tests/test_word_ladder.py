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
    assert len(valid) == 1667
    assert len(puzzle) == 744
    assert set(puzzle) <= valid
    # LARE bị báo "không có từ này" trong video mẫu
    assert "lare" not in valid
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
    assert len(cl.ladder_path("nose", "care")) - 1 == 4
    assert len(cl.ladder_path("jane", "stop")) - 1 == 8
    # Tránh từ đã dùng: gợi ý không chỉ lại đường cũ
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
    assert cl.ladder_validate(
        "fine", "line", used, 7, last_author=7,
        last_at=1000, now=1030) == "self"
    # ...nhưng sau 60 giây vắng người thì đi tiếp được
    assert cl.ladder_validate(
        "fine", "line", used, 7, last_author=7,
        last_at=1000, now=1061) == "ok"
    # Người khác đi ngay được
    assert cl.ladder_validate(
        "fine", "line", used, 8, last_author=7,
        last_at=1000, now=1001) == "ok"


def test_reward_math_anti_farm():
    # +100 $/bước cho par+4 bước đầu, sau đó 0
    assert cl.ladder_step_reward(4, 1) == 100
    assert cl.ladder_step_reward(4, 8) == 100
    assert cl.ladder_step_reward(4, 9) == 0
    assert cl.ladder_step_reward(6, 10) == 100
    assert cl.ladder_step_reward(6, 11) == 0
    # Thưởng về đích
    assert cl.ladder_finish_bonus(4, 4) == 600
    assert cl.ladder_finish_bonus(4, 7) == 600
    assert cl.ladder_finish_bonus(6, 4) == 800


def test_board_view_and_buttons():
    cog = make_cog()
    room = {"kind": "wordladder", "channel_id": "1234567890123456789",
            "host": 7, "phase": "play", "start": "fine",
            "target": "love", "par": 3,
            "chain": ["fine", "line", "live"], "hints": 1,
            "last_author": 7, "last_at": time.time(),
            "deadline": time.time() + 600, "msg_id": None}
    view, file = cog.ladder_view(room)
    text = text_of(view)
    assert "FINE → LOVE" in text
    assert "Đã đi **2 bước**" in text
    assert "ngắn nhất **3 bước**" in text
    assert "iydoichu <từ>" in text
    assert "+100 $" in text and "+600 $" in text
    assert file is not None and file.filename == "wordladder.png"
    labels = [i.label for i in view.items]
    assert labels == ["Gợi ý (còn 2)", "Chi tiết", "Bỏ ván"]
    for item in view.items:
        assert len(item.custom_id) < 100, item.custom_id
    # Board kết thúc: không nút, không dòng hết giờ
    room["chain"] = ["fine", "line", "live", "love"]
    view, file = cog.ladder_view(room, note="về đích",
                                 finished=True)
    assert view.items == []
    assert "hết giờ" not in text_of(view)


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
