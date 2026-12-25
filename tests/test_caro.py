"""Caro PvP/đấu bot: logic thắng 4 hướng, thách đấu/giữ cược,
timeout/đầu hàng/hòa, AI, layout 25 nút + emoji yan22."""
import asyncio
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky import games_logic as gl
from inky.bot import HELP_CATEGORIES, build_bot
from inky.cogs_minigames import CaroView, _caro_parse_bet
from inky.store import MemoryStore


def _board(marks):
    board = [""] * 25
    for mark, cells in marks.items():
        for cell in cells:
            board[cell] = mark
    return board


def test_caro_winner_four_directions_and_draw_board():
    assert gl.caro_winner(_board({"X": [5, 6, 7, 8]})) == \
        ("X", [5, 6, 7, 8])                       # ngang
    assert gl.caro_winner(_board({"O": [2, 7, 12, 17]})) == \
        ("O", [2, 7, 12, 17])                     # dọc
    assert gl.caro_winner(_board({"X": [0, 6, 12, 18]})) == \
        ("X", [0, 6, 12, 18])                     # chéo xuống
    assert gl.caro_winner(_board({"O": [4, 8, 12, 16]})) == \
        ("O", [4, 8, 12, 16])                     # chéo lên
    assert gl.caro_winner(_board({"X": [0, 1, 2]})) is None  # mới 3
    draw = list("XXOOXOOXXOXXOOXOOXXOXXOOX")
    assert len(draw) == 25 and gl.caro_winner(draw) is None
    assert gl.caro_payout(1000) == 1900           # PvP 2 cược x0.95
    assert _caro_parse_bet(None) == (0, None)
    assert _caro_parse_bet("0") == (0, None)
    assert _caro_parse_bet("2k") == (2000, None)
    assert _caro_parse_bet("29")[0] is None
    assert _caro_parse_bet("250001")[0] is None


def test_caro_ai_wins_blocks_and_prefers_center():
    # Bot O có 3 quân: thắng ngay ô 3.
    board = _board({"O": [0, 1, 2], "X": [10, 11]})
    assert gl.caro_ai_move(list(board)) == 3
    # Người X có 3 quân: bot chặn ô 3.
    board = _board({"X": [0, 1, 2], "O": [10]})
    assert gl.caro_ai_move(list(board)) == 3
    # Bàn trống: bot lấy trung tâm.
    assert gl.caro_ai_move([""] * 25) == 12
    assert gl.caro_ai_move(list("XO" * 12 + "X")) is None


def test_caro_ai_blocks_open_two_and_fork_creates_open_three():
    # X 11,12 hở hai đầu: không chặn 10/13 thì X thành 3 hở hai đầu
    # (hai ô thắng) không đỡ được — lỗi trong ảnh Kou chụp.
    board = _board({"X": [11, 12], "O": [0]})
    assert gl.caro_ai_move(board, time_budget=0.2) in (10, 13)
    # Fork hai đường: X đánh 12 tạo hai dãy 3 (ô thắng 13 và 17),
    # bot phải chiếm ô giao 12 trước.
    board = _board({"X": [10, 11, 2, 7], "O": [24, 20]})
    assert gl.caro_ai_move(board, time_budget=0.2) == 12
    # Bot tự tạo 3 hở hai đầu khi có cơ hội.
    board = _board({"O": [11, 12], "X": [0, 24]})
    assert gl.caro_ai_move(board, time_budget=0.2) in (10, 13)
    # Bot tự đánh ô giao tạo fork hai đường thắng.
    board = _board({"O": [10, 11, 2, 7], "X": [24, 20]})
    assert gl.caro_ai_move(board, time_budget=0.2) == 12
    # Deterministic: cùng thế luôn cùng nước.
    board = _board({"X": [12, 6], "O": [7]})
    assert gl.caro_ai_move(list(board), time_budget=0.1) == \
        gl.caro_ai_move(list(board), time_budget=0.1)


class FakeResp:
    def __init__(self, sent):
        self.sent, self.done = sent, False

    def is_done(self):
        return self.done

    async def defer(self, ephemeral=False):
        self.done = True

    async def send_message(self, text=None, **kwargs):
        self.done = True
        self.sent.append(("msg", text, kwargs))


class FakeFollowup:
    def __init__(self, sent):
        self.sent = sent

    async def send(self, text=None, **kwargs):
        self.sent.append(("followup", text, kwargs))
        return SimpleNamespace(id=777001)


def _interaction(uid, sent):
    async def edit_original_response(**kwargs):
        sent.append(("edit", kwargs))

    return SimpleNamespace(
        user=SimpleNamespace(id=uid), guild=None,
        channel=SimpleNamespace(id=555),
        response=FakeResp(sent), followup=FakeFollowup(sent),
        edit_original_response=edit_original_response)


def _ready():
    bot = build_bot()
    asyncio.run(bot.setup_hook())
    bot.store = MemoryStore()
    mini = bot.get_cog("Minigames")
    mini.store = bot.store
    neko = bot.get_cog("Neko")
    neko.store = bot.store
    for uid, gold in ((111111, 5000), (222222, 5000), (333333, 5000)):
        bot.store.put("users", str(uid), {"gold": gold})
    return bot, mini


def _gold(bot, uid):
    return bot.store.user(uid).get("gold", 0)


def _ctx(bot, uid, sent):
    async def send(text=None, **kwargs):
        sent.append(("ctx", text, kwargs))
        return SimpleNamespace(id=777002)

    return SimpleNamespace(
        author=SimpleNamespace(id=uid), channel=SimpleNamespace(id=555),
        guild=SimpleNamespace(id=999, get_member=lambda _id: None),
        send=send)


async def _cancel_tasks(mini):
    for task in list(mini._tasks.values()):
        task.cancel()
    await asyncio.gather(*mini._tasks.values(),
                         return_exceptions=True)


def test_caro_challenge_escrow_play_win_rematch():
    bot, mini = _ready()
    sent = []

    async def scenario():
        await mini.caro.callback(mini, _ctx(bot, 111111, sent),
                                 "<@222222>", "1000")
        game = bot.store.list_all("caro_games")[0]
        gid = game["_id"]
        assert game["status"] == "challenge" and game["bet"] == 1000
        assert _gold(bot, 111111) == 5000  # chưa trừ trước khi chấp nhận
        # Người ngoài không chấp nhận hộ được.
        await mini.caro_accept(_interaction(333333, sent), gid)
        assert bot.store.get("caro_games", gid)["status"] == "challenge"
        await mini.caro_accept(_interaction(222222, sent), gid)
        game = bot.store.get("caro_games", gid)
        assert game["status"] == "playing" and game["escrow"]
        assert _gold(bot, 111111) == 4000 and _gold(bot, 222222) == 4000
        # Chưa tới lượt / người ngoài / ô đã đánh đều bị chặn.
        await mini.caro_cell(_interaction(222222, sent), gid, 0)
        await mini.caro_cell(_interaction(333333, sent), gid, 0)
        assert bot.store.get("caro_games", gid)["moves"] == 0
        for uid, cell in ((111111, 0), (222222, 5), (111111, 1), (222222, 6),
                          (111111, 2), (222222, 7)):
            await mini.caro_cell(_interaction(uid, sent), gid, cell)
        await mini.caro_cell(_interaction(111111, sent), gid, 0)  # ô bận
        assert bot.store.get("caro_games", gid)["moves"] == 6
        await mini.caro_cell(_interaction(111111, sent), gid, 3)  # X thắng
        game = bot.store.get("caro_games", gid)
        assert game["status"] == "done" and game["winner"] == 111111
        assert game["win_cells"] == [0, 1, 2, 3] and game["paid"]
        assert _gold(bot, 111111) == 5900 and _gold(bot, 222222) == 4000
        # Chốt lại không trả đôi.
        mini._caro_finish(gid, game, 111111, "win", [0, 1, 2, 3])
        assert _gold(bot, 111111) == 5900
        # Highlight 4 ô thắng xanh lá trên board tổng kết.
        view = CaroView(mini, gid, game)
        import discord
        cells = [b for b in view.items
                 if b.custom_id.startswith("inky_caro_cell:")]
        assert len(cells) == 25
        assert all(cells[i].style == discord.ButtonStyle.success
                   for i in (0, 1, 2, 3))
        labels = [b.label for b in view.items]
        assert "Chơi lại" in labels and "Mở ván mới" in labels
        # Người ngoài bấm Chơi lại/Mở ván mới đều bị chặn.
        await mini.caro_rematch(_interaction(333333, sent), gid)
        await mini.caro_rematch(_interaction(333333, sent), gid,
                                fresh=True)
        assert len(bot.store.list_all("caro_games")) == 1
        # Người thua bấm Chơi lại: chỉ gửi yêu cầu chờ đồng ý,
        # CHƯA giữ/trừ cược, đổi người đi trước (222222 cầm X).
        await mini.caro_rematch(_interaction(222222, sent), gid)
        games = [g for g in bot.store.list_all("caro_games")
                 if g["_id"] != gid]
        assert len(games) == 1
        new = games[0]
        assert new["status"] == "challenge" and new["x_player"] == 222222
        assert new["challenger"] == 222222 and new["opponent"] == 111111
        assert not new["escrow"]
        assert _gold(bot, 111111) == 5900 and _gold(bot, 222222) == 4000
        # Board cũ khóa cả hai nút + hiện dòng đang chờ.
        old = bot.store.get("caro_games", gid)
        assert old["pending_opponent"] == 111111
        view = CaroView(mini, gid, old)
        btns = {b.label: b for b in view.items if b.label}
        assert btns["Chơi lại"].disabled and btns["Mở ván mới"].disabled
        assert "Đang chờ <@111111> chấp nhận" in \
            mini.caro_board_text(old)
        assert "Chưa giữ cược" in mini.caro_board_text(new)
        # Bấm đôi/spam cả hai nút, cả hai người: không thêm yêu cầu.
        await mini.caro_rematch(_interaction(222222, sent), gid)
        await mini.caro_rematch(_interaction(111111, sent), gid,
                                fresh=True)
        assert len(bot.store.list_all("caro_games")) == 2
        assert _gold(bot, 111111) == 5900 and _gold(bot, 222222) == 4000
        # Đối thủ từ chối: không trừ tiền, board cũ mở khóa bấm lại.
        await mini.caro_decline(_interaction(111111, sent), new["_id"])
        assert bot.store.get("caro_games", new["_id"])["result"] == \
            "declined"
        assert _gold(bot, 111111) == 5900 and _gold(bot, 222222) == 4000
        old = bot.store.get("caro_games", gid)
        assert not old["rematch_used"] and not old["new_used"]
        assert old["pending_opponent"] is None
        view = CaroView(mini, gid, old)
        btns = {b.label: b for b in view.items if b.label}
        assert not btns["Chơi lại"].disabled
        # Bấm lại -> đối thủ chấp nhận mới giữ cược + mở bàn đổi X.
        await mini.caro_rematch(_interaction(222222, sent), gid)
        pending = [g for g in bot.store.list_all("caro_games")
                   if g["status"] == "challenge"]
        assert len(pending) == 1
        new = pending[0]
        assert _gold(bot, 111111) == 5900 and _gold(bot, 222222) == 4000
        # Người thách không tự chấp nhận hộ được.
        await mini.caro_accept(_interaction(222222, sent), new["_id"])
        assert bot.store.get("caro_games", new["_id"])["status"] == \
            "challenge"
        await mini.caro_accept(_interaction(111111, sent), new["_id"])
        new = bot.store.get("caro_games", new["_id"])
        assert new["status"] == "playing" and new["escrow"]
        assert new["x_player"] == 222222 and new["o_player"] == 111111
        assert _gold(bot, 111111) == 4900 and _gold(bot, 222222) == 3000
        # Settlement ván cũ không trả/trừ lại.
        old = bot.store.get("caro_games", gid)
        assert old["paid"] and old["pending_opponent"] is None
        mini._caro_finish(gid, old, 111111, "win", [0, 1, 2, 3])
        assert _gold(bot, 111111) == 4900 and _gold(bot, 222222) == 3000
        await _cancel_tasks(mini)

    asyncio.run(scenario())


def test_caro_decline_expire_insufficient_surrender_timeout_draw():
    bot, mini = _ready()
    sent = []

    async def scenario():
        # Từ chối: không ai mất tiền.
        await mini.caro.callback(mini, _ctx(bot, 111111, sent),
                                 "<@222222>", "1000")
        gid = bot.store.list_all("caro_games")[0]["_id"]
        await mini.caro_decline(_interaction(222222, sent), gid)
        game = bot.store.get("caro_games", gid)
        assert game["result"] == "declined"
        assert _gold(bot, 111111) == 5000 and _gold(bot, 222222) == 5000
        # Hết hạn thách đấu 60 giây.
        await mini.caro.callback(mini, _ctx(bot, 111111, sent),
                                 "<@222222>", "0")
        gid = [g for g in bot.store.list_all("caro_games")
               if g["status"] == "challenge"][0]["_id"]
        game = bot.store.get("caro_games", gid)
        game["deadline"] = time.time() - 1
        mini._caro_save(gid, game)
        await mini._caro_timeout(gid)
        assert bot.store.get("caro_games", gid)["result"] == "expired"
        # Đối thủ không đủ Gold lúc chấp nhận: không trừ ai.
        bot.store.put("users", "222222", {"gold": 100})
        await mini.caro.callback(mini, _ctx(bot, 111111, sent),
                                 "<@222222>", "1000")
        gid = [g for g in bot.store.list_all("caro_games")
               if g["status"] == "challenge"][0]["_id"]
        await mini.caro_accept(_interaction(222222, sent), gid)
        assert bot.store.get("caro_games", gid)["status"] == "challenge"
        assert _gold(bot, 111111) == 5000 and _gold(bot, 222222) == 100
        bot.store.put("users", "222222", {"gold": 5000})
        await mini.caro_accept(_interaction(222222, sent), gid)
        assert _gold(bot, 111111) == 4000 and _gold(bot, 222222) == 4000
        # Đầu hàng: đối thủ thắng nhận x1.9.
        await mini.caro_surrender(_interaction(111111, sent), gid)
        game = bot.store.get("caro_games", gid)
        assert game["result"] == "surrender" and game["winner"] == 222222
        assert _gold(bot, 222222) == 5900
        # Quá giờ lượt: người tới lượt thua.
        await mini.caro.callback(mini, _ctx(bot, 111111, sent),
                                 "<@222222>", "0")
        gid = [g for g in bot.store.list_all("caro_games")
               if g["status"] == "challenge"][0]["_id"]
        await mini.caro_accept(_interaction(222222, sent), gid)
        game = bot.store.get("caro_games", gid)
        game["deadline"] = time.time() - 1
        mini._caro_save(gid, game)
        await mini._caro_timeout(gid)
        game = bot.store.get("caro_games", gid)
        assert game["result"] == "timeout" and game["winner"] == 222222
        # Hòa: bàn đầy hoàn cược hai bên.
        gid2, game = mini._caro_new_record(555, 999, 111111, 222222, 500, 111111)
        assert mini._caro_start_playing(gid2, game) is None
        assert _gold(bot, 111111) == 3500 and _gold(bot, 222222) == 5400
        game = bot.store.get("caro_games", gid2)
        draw = list("XXOOXOOXXOXXOOXOOXXOXXOOX")
        game["board"] = draw[:24] + [""]
        game["turn_mark"] = "X" if draw[24] == "X" else "O"
        game["moves"] = 24
        mini._caro_save(gid2, game)
        turn_uid = 111111 if game["turn_mark"] == "X" else 222222
        await mini.caro_cell(_interaction(turn_uid, sent), gid2, 24)
        game = bot.store.get("caro_games", gid2)
        assert game["result"] == "draw" and game["winner"] is None
        assert _gold(bot, 111111) == 4000 and _gold(bot, 222222) == 5900
        await _cancel_tasks(mini)

    asyncio.run(scenario())


def test_caro_fresh_new_game_also_needs_consent_and_expiry_unlocks():
    bot, mini = _ready()
    sent = []

    async def scenario():
        # Ván xong bằng đầu hàng, cược 900 như ảnh Kou chụp.
        await mini.caro.callback(mini, _ctx(bot, 111111, sent),
                                 "<@222222>", "900")
        gid = bot.store.list_all("caro_games")[0]["_id"]
        await mini.caro_accept(_interaction(222222, sent), gid)
        await mini.caro_surrender(_interaction(222222, sent), gid)
        assert _gold(bot, 111111) == 5810 and _gold(bot, 222222) == 4100
        # Bên thua bấm Mở ván mới: vẫn phải chờ bên kia đồng ý,
        # chưa giữ cược, người bấm cầm X.
        await mini.caro_rematch(_interaction(222222, sent), gid,
                                fresh=True)
        pending = [g for g in bot.store.list_all("caro_games")
                   if g["status"] == "challenge"]
        assert len(pending) == 1
        new = pending[0]
        assert new["x_player"] == 222222 and not new["escrow"]
        assert _gold(bot, 111111) == 5810 and _gold(bot, 222222) == 4100
        # Hết hạn 60 giây: không trừ tiền, board cũ mở khóa lại.
        new["deadline"] = time.time() - 1
        mini._caro_save(new["_id"], new)
        await mini._caro_timeout(new["_id"])
        assert bot.store.get("caro_games", new["_id"])["result"] == \
            "expired"
        assert _gold(bot, 111111) == 5810 and _gold(bot, 222222) == 4100
        old = bot.store.get("caro_games", gid)
        assert not old["rematch_used"] and not old["new_used"]
        assert old["pending_opponent"] is None
        await _cancel_tasks(mini)

    asyncio.run(scenario())


def test_caro_vs_bot_moves_and_payout():
    bot, mini = _ready()
    sent = []

    async def scenario():
        await mini.caro.callback(mini, _ctx(bot, 111111, sent),
                                 "bot", "1000")
        game = bot.store.list_all("caro_games")[0]
        gid = game["_id"]
        assert game["status"] == "playing" and game["vs_bot"]
        assert _gold(bot, 111111) == 4000  # chỉ người chơi giữ cược
        await mini.caro_cell(_interaction(111111, sent), gid, 12)
        await asyncio.sleep(1.8)  # bot nghĩ 0.8-1.5 giây rồi đi
        game = bot.store.get("caro_games", gid)
        assert game["moves"] == 2 and game["board"].count("O") == 1
        assert game["turn_mark"] == "X" and not game["thinking"]
        # Bot chặn thắng ngay trong ván thật.
        game["board"] = _board({"X": [0, 1, 2], "O": [12]})
        game["turn_mark"] = "O"
        mini._caro_save(gid, game)
        await mini._caro_bot_move(gid)
        game = bot.store.get("caro_games", gid)
        assert game["board"][3] == "O"
        # Người chơi đầu hàng trước bot: mất cược.
        await mini.caro_surrender(_interaction(111111, sent), gid)
        game = bot.store.get("caro_games", gid)
        assert game["winner"] == 0 and _gold(bot, 111111) == 4000
        # Đấu bot Chơi lại mở ngay không chờ đồng ý, bot cầm X đi
        # trước (đổi người đi trước), giữ cược người chơi luôn.
        await mini.caro_rematch(_interaction(111111, sent), gid)
        games = [g for g in bot.store.list_all("caro_games")
                 if g["_id"] != gid]
        assert len(games) == 1
        new = games[0]
        assert new["status"] == "playing" and new["vs_bot"]
        assert new["x_player"] == 0 and new["o_player"] == 111111
        assert _gold(bot, 111111) == 3000
        # Bot cầm X đi trước phải tự đánh trung tâm ngay, không treo
        # bàn trống chờ timeout (bug ảnh Kou: Nước 0, lượt bot).
        await asyncio.sleep(1.2)
        new = bot.store.get("caro_games", new["_id"])
        assert new["board"][12] == "X" and new["moves"] == 1
        assert new["turn_mark"] == "O" and not new["thinking"]
        assert new["deadline"] > time.time() + 60
        assert _gold(bot, 111111) == 3000
        await _cancel_tasks(mini)

    asyncio.run(scenario())


def test_caro_layout_emoji_and_help():
    bot, mini = _ready()
    gid, game = mini._caro_new_record(555, 999, 111111, 222222, 1000, 111111)
    challenge = CaroView(mini, gid, game)
    assert [b.label for b in challenge.items] == ["Chấp nhận", "Từ chối"]
    assert mini._caro_start_playing(gid, game) is None
    board_text = mini.caro_board_text(game)
    assert f"<t:{int(game['deadline'])}:R> (quá giờ thua ván)" in board_text
    assert "90 giây" not in board_text
    view = CaroView(mini, gid, game)
    cells = [b for b in view.items
             if b.custom_id.startswith("inky_caro_cell:")]
    assert len(cells) == 25
    assert all(b.label is None for b in cells)  # ô chỉ emoji
    assert all(str(b.emoji) == "·" for b in cells)  # fallback ô trống
    assert [b.label for b in view.items[25:]] == \
        ["Đầu hàng", "Số dư của tôi"]
    comps = view.to_components()[0]["components"]
    rows = [c for c in comps if c["type"] == 1]  # ActionRow
    assert [len(r["components"]) for r in rows] == [5, 5, 5, 5, 5, 2]
    # Emoji yan22: file có thật, fallback + animated cờ trắng đăng ký.
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    emoji_dir = Path(__file__).parent.parent / "inky/assets/emoji"
    for name, ext in (("yan22_x", "png"), ("yan22_o", "png"),
                      ("yan22_empty", "png"), ("yan22_vs", "png"),
                      ("yan22_flag", "gif")):
        assert (emoji_dir / f"{name}.{ext}").exists(), name
        assert name in EMOJI_FALLBACK
    assert EMOJI_FALLBACK["yan22_x"] == "❌"
    assert EMOJI_FALLBACK["yan22_o"] == "⭕"
    assert "yan22_flag" in ANIMATED_EMOJI
    assert "iycaro" in dict((k, body) for k, _l, _d, body
                            in HELP_CATEGORIES)["minigame"]
    asyncio.run(_cancel_tasks(mini))


def test_caro_bot_first_recovery_and_ai_fallback():
    bot, mini = _ready()
    sent = []

    async def scenario():
        # Người cầm X đi trước: bot không đánh hộ.
        await mini.caro.callback(mini, _ctx(bot, 111111, sent),
                                 "bot", "0")
        gid = bot.store.list_all("caro_games")[0]["_id"]
        await asyncio.sleep(0.5)
        game = bot.store.get("caro_games", gid)
        assert game["moves"] == 0 and not any(game["board"])
        task = mini._tasks.get(f"caro-bot:{gid}")
        assert task is None or task.done()
        # Tạo ván bot cầm X đi trước: tự đánh trung tâm, sang lượt O.
        gid2, game = mini._caro_new_record(555, 999, 111111, 0, 0, 0)
        game["message_id"] = 777003
        assert mini._caro_start_playing(gid2, game) is None
        await asyncio.sleep(1.2)
        game = bot.store.get("caro_games", gid2)
        assert game["board"][12] == "X" and game["moves"] == 1
        assert game["turn_mark"] == "O" and not game["thinking"]
        assert game["deadline"] > time.time() + 60
        # Khôi phục sau restart: ván đang lượt bot, mất hết task,
        # on_ready phải schedule bot đánh lại ngay.
        gid3, game = mini._caro_new_record(555, 999, 111111, 0, 0, 0)
        game["message_id"] = 777004
        assert mini._caro_start_playing(
            gid3, game, schedule_bot=False) is None
        await _cancel_tasks(mini)
        mini._tasks.clear()
        assert bot.store.get("caro_games", gid3)["moves"] == 0
        await mini.on_ready()
        await asyncio.sleep(1.2)
        game = bot.store.get("caro_games", gid3)
        assert game["board"][12] == "X" and game["moves"] == 1
        assert game["turn_mark"] == "O"
        # AI lỗi: fallback trung tâm, không treo lượt bot.
        gid4, game = mini._caro_new_record(555, 999, 111111, 0, 0, 0)
        game["message_id"] = 777005
        assert mini._caro_start_playing(
            gid4, game, schedule_bot=False) is None

        def boom(*args, **kwargs):
            raise RuntimeError("AI boom")

        orig = gl.caro_ai_move
        gl.caro_ai_move = boom
        try:
            await mini._caro_bot_move(gid4)
        finally:
            gl.caro_ai_move = orig
        game = bot.store.get("caro_games", gid4)
        assert game["board"][12] == "X" and game["moves"] == 1
        assert game["turn_mark"] == "O" and not game["thinking"]
        await _cancel_tasks(mini)

    asyncio.run(scenario())
