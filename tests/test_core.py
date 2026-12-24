import random
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky import cards, noi_tu, util
from inky.store import JsonFileStore, MemoryStore, default_store_path


def test_birthday_parse_and_next():
    assert util.parse_birthday("09/02") == (9, 2)
    assert util.parse_birthday("29/02") == (29, 2)
    assert util.parse_birthday("31/02") is None
    assert util.parse_birthday("abc") is None
    assert util.next_birthday(9, 2, date(2026, 12, 23)) == date(2027, 2, 9)
    assert util.next_birthday(29, 2, date(2027, 1, 1)) == date(2027, 2, 28)


def test_schedule_and_duration_parse():
    when = util.parse_schedule("2026-12-25 20:00")
    assert (when.day, when.hour) == (25, 20)
    assert util.parse_schedule("không phải lịch") is None
    assert util.parse_duration("2h").total_seconds() == 7200
    assert util.parse_duration("30").total_seconds() == 1800
    assert util.parse_duration("0m") is None


def test_giveaway_pick_no_level_condition():
    entrants = [{"user_id": 1}, {"user_id": 2}, {"user_id": 3},
                {"user_id": 3}]
    winners = util.pick_winners(entrants, 5, random.Random(1))
    assert sorted(winners) == [1, 2, 3]  # ai cũng được, không trùng


def test_trigger_match_whole_phrase():
    triggers = {"inky ơi": "gì thế", "yan": "🖤"}
    assert util.match_trigger("Inky ơi cậu đâu rồi", triggers) == "gì thế"
    assert util.match_trigger("yankee", triggers) is None


def test_noi_tu_suggest_trap_and_validate():
    dictionary = {"kép": ["kép vít"], "vít": [], "nhà": ["nhà hát", "nhà xe"],
                  "hát": ["hát hay"], "xe": []}
    assert noi_tu.is_valid("kép vít", dictionary)
    assert not noi_tu.is_valid("kép hát", dictionary)
    assert noi_tu.follows("kép vít", "kép")
    # nhà xe cụt đường (xe không có từ nối) nên phải được chọn làm bẫy
    assert noi_tu.suggest("nhà", dictionary=dictionary,
                          rng=random.Random(0)) == "nhà xe"
    assert noi_tu.suggest("vít", dictionary=dictionary) is None


def test_noi_tu_real_dictionary_loads():
    dictionary = noi_tu.load_dict()
    assert len(dictionary) > 1000
    opening = noi_tu.random_opening(rng=random.Random(2))
    assert noi_tu.is_valid(opening)


def test_memory_store_roundtrip():
    store = MemoryStore()
    user = store.user(42)
    user["note"] = 123
    store.save_user(user)
    assert store.user(42)["note"] == 123
    store.put("config", "triggers", {"map": {"a": "b"}})
    assert store.get("config", "triggers")["map"] == {"a": "b"}
    store.delete("config", "triggers")
    assert store.get("config", "triggers") is None


def test_json_store_persists_across_restart(tmp_path):
    path = tmp_path / "dong-yan" / "data" / "inky_store.json"
    store = JsonFileStore(path)  # tự tạo thư mục data
    user = store.user(42)
    user["note"] = 777
    store.save_user(user)
    store.put("config", "triggers", {"map": {"yan": "🖤"}})
    assert path.exists()
    assert not list(path.parent.glob("*.tmp"))  # ghi atomic, không sót file tạm

    reopened = JsonFileStore(path)  # mô phỏng restart bot
    assert reopened.user(42)["note"] == 777
    assert reopened.get("config", "triggers")["map"] == {"yan": "🖤"}
    reopened.delete("config", "triggers")
    assert JsonFileStore(path).get("config", "triggers") is None


def test_json_store_corrupt_file_kept_as_backup(tmp_path):
    path = tmp_path / "inky_store.json"
    path.write_text("{hỏng", encoding="utf-8")
    store = JsonFileStore(path)
    assert store.list_all("users") == []
    assert (tmp_path / "inky_store.json.corrupt").exists()


def test_default_store_path_env(monkeypatch, tmp_path):
    monkeypatch.delenv("STORE_PATH", raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    assert default_store_path() == tmp_path / "data" / "inky_store.json"
    monkeypatch.setenv("STORE_PATH", str(tmp_path / "custom.json"))
    assert default_store_path() == tmp_path / "custom.json"


def test_cards_render_png():
    welcome = cards.render_welcome_card("Thành viên mới", 70)
    assert welcome.startswith(b"\x89PNG")


def test_neko_daily_streak_and_gold():
    from datetime import date, timedelta
    from inky import neko_logic as nk
    user = {}
    assert nk.claim_daily(user, date(2026, 12, 23)) == (1000, 1)
    assert nk.claim_daily(user, date(2026, 12, 23)) is None  # đã nhận
    assert nk.claim_daily(user, date(2026, 12, 24)) == (1100, 2)  # chuỗi
    assert nk.claim_daily(user, date(2026, 12, 27)) == (1000, 1)  # đứt chuỗi
    assert nk.gold_of(user) == 3100


def test_give_gold_transfer_and_blocks():
    from inky import neko_logic as nk
    sender, receiver = {"gold": 5000}, {"gold": 100}
    assert nk.parse_give_amount("2000") == 2000
    assert nk.parse_give_amount("2.000") == 2000
    assert nk.parse_give_amount("2k") == 2000
    assert nk.parse_give_amount("abc") is None
    assert nk.transfer_gold(sender, receiver, 2000) is None
    assert (nk.gold_of(sender), nk.gold_of(receiver)) == (3000, 2100)
    # Số <= 0 và không đủ số dư: lỗi, số dư giữ nguyên
    assert nk.transfer_gold(sender, receiver, 0)
    assert nk.transfer_gold(sender, receiver, -500)
    assert nk.transfer_gold(sender, receiver, 3001)
    assert (nk.gold_of(sender), nk.gold_of(receiver)) == (3000, 2100)


def test_neko_taixiu_settle_and_history():
    from inky import neko_logic as nk
    assert nk.taixiu_side([6, 6, 5]) == "tai"
    assert nk.taixiu_side([1, 2, 3]) == "xiu"
    assert nk.taixiu_side([1, 1, 1]) == "bao"   # tổng 3: chỉ Số 3 ăn
    assert nk.taixiu_side([6, 6, 6]) == "bao"   # tổng 18: chỉ Số 18 ăn
    # Chẵn/Lẻ theo tổng, số cụ thể 1:10, còn lại 1:1
    assert nk.choice_wins("chan", [2, 2, 2]) and nk.choice_wins("le", [6, 6, 5])
    assert nk.choice_wins("so17", [6, 6, 5]) and not nk.choice_wins("so16", [6, 6, 5])
    assert nk.payout_for("tai", 100, [6, 6, 5]) == 200
    assert nk.payout_for("so17", 100, [6, 6, 5]) == 1100
    assert nk.payout_for("xiu", 100, [6, 6, 5]) == 0
    assert len(nk.TAIXIU_CHOICES) == 20
    assert nk.TAIXIU_CHOICES[:4] == ("xiu", "tai", "chan", "le")
    assert nk.TAIXIU_CHOICES[4:] == tuple(f"so{n}" for n in range(3, 19))
    # Modal nhập Gold: tối đa 250.000, không quá số dư
    assert nk.parse_bet("10000", 50000) == (10000, None)
    assert nk.parse_bet("250000", 250000) == (250000, None)
    assert nk.parse_bet("250001", 999999)[0] is None
    assert nk.parse_bet("abc", 999999)[0] is None
    assert nk.parse_bet("0", 999999)[0] is None
    assert nk.parse_bet("60000", 50000)[0] is None
    user = {"gold": 900}  # đã trừ cược 100 lúc đặt modal
    result = nk.settle_taixiu(user, 100, "tai", [6, 6, 5])
    assert result["won"] and result["net"] == 100 and nk.gold_of(user) == 1100
    result = nk.settle_taixiu(user, 100, "so9", [3, 3, 3])
    assert result["won"] and result["payout"] == 1100
    result = nk.settle_taixiu(user, 100, "xiu", [6, 6, 6])
    assert not result["won"] and user["taixiu"]["plays"] == 3
    assert user["taixiu"]["wins"] == 2 and len(user["taixiu"]["history"]) == 3


def test_neko_vn_chain_win_and_no_self_connect():
    from inky import neko_logic as nk
    dictionary = {"sạc": ["sạc pin"], "pin": ["pin sạc"], "nhà": ["nhà hát"],
                  "hát": ["hát hay"], "hay": []}
    game = {"waiting": "pin", "used": {"sạc pin"}, "last": None, "chain": 0}
    assert nk.vn_move(game, "chat thường thôi", 1, dictionary) == "ignore"
    assert nk.vn_move(game, "pin xyz", 1, dictionary) == "wrong"
    assert nk.vn_move(game, "pin sạc", 1, dictionary) == "win"  # sạc cụt
    game = {"waiting": "hát", "used": {"nhà hát"}, "last": 7, "chain": 1}
    assert nk.vn_move(game, "hát hay", 7, dictionary) == "self"  # tự nối: nhắc đợi, không X
    assert nk.vn_move(game, "hát hay", 8, dictionary) == "win"


def test_neko_vn_opening_has_continuations():
    from inky import neko_logic as nk
    dictionary = noi_tu.load_dict()
    for seed in range(20):
        opening = nk.vn_opening(rng=random.Random(seed))
        assert nk.vn_continuations(opening.split()[1], {opening}) >= 8


def test_neko_en_chain():
    from inky import neko_logic as nk
    words = {"apple", "egg", "grape", "eagle"}
    game = {"waiting": "e", "used": {"apple"}, "last": None, "chain": 0}
    assert nk.en_move(game, "hello", 1, words) == "wrong"  # sai chữ chờ
    assert nk.en_move(game, "elephant", 1, words) == "wrong"  # không trong kho
    assert nk.en_move(game, "egg", 1, words) == "ok"
    assert nk.en_move(game, "grape", 1, words) == "self"  # tự nối: nhắc đợi, không X
    assert nk.en_move(game, "grape", 2, words) == "ok"
    assert nk.en_move(game, "eagle", 1, words) == "win"  # hết từ chữ e chưa dùng
    assert len(nk.load_english()) > 100000


def test_neko_vua_scramble():
    from inky import neko_logic as nk
    word = nk.vua_word(rng=random.Random(3))
    shuffled = nk.scramble(word, random.Random(3))
    assert sorted(shuffled) == sorted(word.replace(" ", ""))
    assert shuffled != word.replace(" ", "")
    assert cards.render_vua_card(shuffled, 1).startswith(b"\x89PNG")


def test_vua_round_gold_500():
    from inky import neko_logic as nk
    assert nk.VUA_ROUND_GOLD == 500 and nk.VUA_ROUNDS == 5


def test_baucua_slot_cf_txx():
    from inky import games_logic as gl
    assert gl.baucua_payout("cua", 100, ["cua", "ga", "ca"]) == 200
    assert gl.baucua_payout("cua", 100, ["cua", "cua", "cua"]) == 400
    assert gl.baucua_payout("tom", 100, ["cua", "ga", "ca"]) == 0
    import random
    rng = random.Random(7)
    for _ in range(50):
        reels, mult = gl.slot_spin(rng)
        assert len(reels) == 3 and mult >= 0
    assert gl.coinflip("up", random.Random(1))[0] in ("up", "ngua")
    # CF cú pháp hai chiều + all + không quá số dư, mặc định ngửa.
    assert gl.parse_cf_args(("1000", "ngua"), 5000) == (1000, "ngua", None)
    assert gl.parse_cf_args(("up", "1000"), 5000) == (1000, "up", None)
    assert gl.parse_cf_args(("all", "tails"), 5000) == (5000, "up", None)
    assert gl.parse_cf_args(("250,000", "heads"), 300000)[0] == 250000
    assert gl.parse_cf_args(("1000",), 5000) == (1000, "ngua", None)
    assert gl.parse_cf_args(("6000", "ngua"), 5000)[2] is not None
    assert gl.parse_cf_args(("all",), 0)[2] is not None
    assert gl.parse_cf_args(("abc",), 5000)[2] is not None
    dice, won = gl.txx_roll(11, random.Random(2))
    assert won == (sum(dice) == 11)


def test_farm_fish_army_boss_pvp():
    from inky import games_logic as gl
    user = {"_id": "1", "gold": 5000}
    farm = gl.farm_of(user); farm["seeds"]["lua"] = 2
    assert gl.plant(user, "lua", 1000) is None
    assert gl.harvest(user, 1000) == {}
    got = gl.harvest(user, 1000 + gl.CROPS["lua"]["grow"])
    assert got == {"lua": 2} and gl.sell_crops(user) == 180
    data = gl.fish_of(user); data["bag"]["ca_chep"] = 1
    assert gl.army_add(user, "ca_chep") is None
    assert gl.army_power(user) == 3
    assert gl.army_remove(user, "ca_chep") is None
    kind, err = gl.catch_fish(user, 5000, __import__("random").Random(3))
    assert kind in gl.FISH and err is None
    from datetime import datetime
    boss = gl.new_boss(datetime(2026, 12, 23))
    boss["hp"] = 10
    dmg, err = gl.boss_hit(boss, user, 9000)
    assert dmg == 10 and boss["killed_by"] == "1"
    assert gl.boss_rewards(boss)["1"] == boss["reward_pool"]
    other = {"_id": "2", "gold": 0}
    a_wins, delta = gl.pvp_fight(user, other, __import__("random").Random(4))
    assert delta > 0 and gl.pvp_of(user)["elo"] != 1000


def test_masoi_spyfall_mine():
    from inky import games_logic as gl
    import random
    roles = gl.ww_assign(list(range(8)), random.Random(5))
    assert list(roles.values()).count("soi") == 2
    assert "tien_tri" in roles.values() and "bao_ve" in roles.values()
    assert gl.ww_winner(roles, {u for u, r in roles.items() if r != "soi"}) == "dan"
    assert gl.ww_night_kill({1: 9, 2: 9}, protected=9) is None
    assert gl.ww_night_kill({1: 9}, protected=8) == 9
    assert gl.ww_day_vote({1: 9, 2: 8}) is None
    assert gl.ww_day_vote({1: 9, 2: 9, 3: 8}) == 9
    spy, place = gl.spy_assign([1, 2, 3, 4], random.Random(6))
    assert spy in (1, 2, 3, 4) and place in gl.SPY_PLACES
    game = gl.mine_new(1000, 3, random.Random(7))
    safe = next(c for c in range(25) if c not in game["mines"])
    assert gl.mine_open(game, safe) == "safe"
    assert gl.mine_cashout(game) > 900
    assert gl.mine_open(game, game["mines"][0]) == "boom"
    assert gl.mine_multiplier(3, 5) > gl.mine_multiplier(3, 1) > 0


def test_noitu_move_and_win_gold_persists(tmp_path):
    from inky import neko_logic as nk
    path = tmp_path / "inky_store.json"
    store = JsonFileStore(path)
    user = store.user(42)
    nk.claim_daily(user, date(2026, 12, 23))
    store.save_user(user)
    assert nk.gold_of(store.user(42)) == 1000
    # Chơi bình thường: mỗi từ đúng +300. Từ thắng +300 của nước đúng
    # cộng +1.300 thưởng thắng = +1.600, ghi bền qua restart.
    user = store.user(42)
    assert nk.reward_noitu_move(user) == 300
    store.save_user(user)
    user = store.user(42)
    assert nk.reward_noitu_move(user, won=True) == 1600
    store.save_user(user)
    reopened = JsonFileStore(path).user(42)
    assert nk.MOVE_GOLD == 300 and nk.WIN_GOLD == 1300
    assert nk.gold_of(reopened) == 1000 + 300 + 1600
    assert reopened["noitu_moves"] == 2
    assert reopened["noitu_wins"] == 1
    assert reopened["noitu_gold_earned"] == 1900


def test_yan5_emoji_files():
    from inky.cogs_neko import ANIMATED_EMOJI, EMOJI_FALLBACK
    emoji_dir = Path(__file__).parent.parent / "inky" / "assets" / "emoji"
    files = {p.stem: p for p in emoji_dir.glob("yan*_*.*")}
    assert set(files) == set(EMOJI_FALLBACK), set(EMOJI_FALLBACK) ^ set(files)
    for name, path in files.items():
        assert path.stat().st_size < 256 * 1024, name
        if name in ANIMATED_EMOJI:
            assert path.suffix == ".gif", name


def test_noitu_repeat_self_and_wrong_syllable_rejected():
    from inky import neko_logic as nk
    dictionary = {"loài": ["loài người"], "người": ["người loài", "người nhà"],
                  "nhà": ["nhà hát"], "hát": ["hát hay"], "hay": []}
    game = {"waiting": "loài", "used": {"chủng loài"}, "last": None,
            "chain": 0}
    # Đúng âm đầu nhưng từ không có trong kho: wrong (chỉ X).
    assert nk.vn_move(game, "loài cá", 1, dictionary) == "wrong"
    # Sai âm đầu: wrong_start (X + nhắn âm đang chờ kiểu Neko).
    assert nk.vn_move(game, "loại cá", 1, dictionary) == "wrong_start"
    assert nk.vn_move(game, "Ám ảnh", 1, dictionary) == "wrong_start"
    assert game["waiting"] == "loài" and game["chain"] == 0
    assert nk.vn_move(game, "Loài Người", 1, dictionary) == "ok"
    # Cùng người nối tiếp từ hợp lệ: self (nhắc đợi đối thủ, không X).
    assert nk.vn_move(game, "người nhà", 1, dictionary) == "self"
    assert game["waiting"] == "người" and game["last"] == 1
    assert nk.vn_move(game, "người loài", 2, dictionary) == "win"  # loài người đã dùng, cụt
    # Lặp từ đã đặt trong ván: locked (không X), còn đợi 20 ván.
    assert nk.vn_move(game, "loài người", 1, dictionary) == "locked"
    assert game["locked_remaining"] == 20
    assert game["waiting"] == "loài" and game["chain"] == 2
    assert nk.vn_move(game, "chat thường thôi", 1, dictionary) == "ignore"
    # EN: tự nối là self; lặp từ/sai chữ là wrong.
    words = {"apple", "egg", "grape", "eagle", "emu"}
    game = {"waiting": "e", "used": {"apple"}, "last": None, "chain": 0}
    assert nk.en_move(game, "egg", 1, words) == "ok"
    assert nk.en_move(game, "grape", 1, words) == "self"  # tự nối: nhắc đợi, không X
    assert nk.en_move(game, "grape", 2, words) == "ok"
    assert nk.en_move(game, "egg", 1, words) == "locked"  # lặp từ: khóa 20 ván
    assert game["locked_remaining"] == 20
    assert game["waiting"] == "e" and game["chain"] == 2


def test_noi_tu_case_and_unicode_nfd():
    import unicodedata
    from inky import neko_logic as nk
    # Hoa đầu câu / hoa toàn bộ / NFD (dấu tổ hợp từ bàn phím điện thoại)
    # đều phải khớp kho viết thường NFC.
    for word in ["Đạc đẽo", "đạc đẽo", "ĐẠC ĐẼO", "Lắc lư", "LẮC LƯ",
                 unicodedata.normalize("NFD", "Đạc đẽo"),
                 unicodedata.normalize("NFD", "Lắc lư"),
                 "  Đạc   đẽo  "]:
        assert noi_tu.is_valid(word), word
    assert noi_tu.is_valid("lắc nhắc")
    assert noi_tu.is_valid("gọt bỏ")
    # Cụm dễ Kou screenshot bị X trước đây + vài cụm phổ thông bổ sung.
    for word in ["não đầu", "não tàn", "não chết", "đầu óc", "tàn phế",
                 "tàn tật", "tàn dư", "mắt khô", "tay đau", "chân mỏi",
                 "cơm phần", "áo xinh", "quần jean", "phòng ngủ",
                 "trường học", "lớp học"]:
        assert noi_tu.is_valid(word), word
    dictionary = noi_tu.load_dict()
    assert len(dictionary) == 6547
    assert sum(len(words) for words in dictionary.values()) == 154986
    # Mô phỏng ván: chứng mực -> mực thước -> thước đo -> đo đạc -> Đạc đẽo
    game = {"waiting": "mực", "used": {"chứng mực"}, "last": 1, "chain": 0}
    assert nk.vn_move(game, "mực thước", 2) == "ok"
    assert nk.vn_move(game, "Thước đo", 1) == "ok"
    assert nk.vn_move(game, "đo đạc", 2) == "ok"
    assert nk.vn_move(game, unicodedata.normalize("NFD", "Đạc đẽo"), 1) in ("ok", "win")


def test_noitu_cooldown_20_games_boundary():
    from inky import neko_logic as nk
    dictionary = {"loài": ["loài người"], "người": ["người nhà", "người loài"],
                  "nhà": ["nhà hát"], "hát": ["hát hay"], "hay": []}
    # Từ dùng ở ván 1: 19 ván sau (ván 20) còn khóa 1 ván, đủ 20 ván sau
    # (ván 21) và 21 ván sau (ván 22) dùng lại bình thường.
    for game_no, expected, remaining in [(20, "locked", 1), (21, "ok", None),
                                         (22, "ok", None)]:
        game = {"waiting": "loài", "used": {"chủng loài"}, "last": None,
                "chain": 0, "game_no": game_no}
        result = nk.vn_move(game, "loài người", 1, dictionary,
                            history={"loài người": 1})
        assert result == expected, game_no
        if remaining is not None:
            assert game["locked_remaining"] == remaining
            assert game["waiting"] == "loài" and game["chain"] == 0
        else:  # dùng lại được thì ghi lịch sử ván mới
            assert game["history"]["loài người"] == game_no
    # Đường nối duy nhất đang bị khóa thì nước trước đó thắng luôn.
    game = {"waiting": "người", "used": {"loài người"}, "last": 2,
            "chain": 1, "game_no": 5}
    assert nk.vn_move(game, "người loài", 1, dictionary,
                      history={"loài người": 5}) == "win"
    # EN cùng luật khóa 20 ván.
    words = {"apple", "egg", "grape"}
    game = {"waiting": "e", "used": {"apple"}, "last": None, "chain": 0,
            "game_no": 20}
    assert nk.en_move(game, "egg", 1, words, history={"egg": 1}) == "locked"
    assert game["locked_remaining"] == 1
    game["game_no"] = 21
    assert nk.en_move(game, "egg", 1, words, history={"egg": 1}) == "ok"
    # Từ mở ván không lấy từ đang khóa.
    big = {"a": ["a b", "a d"],
           "b": [f"b c{i}" for i in range(8)],
           "d": [f"d e{i}" for i in range(8)]}
    assert nk.vn_opening(big, rng=random.Random(0),
                         exclude={"a b"}) == "a d"


def test_xuxi_meono_spy_modes_farm_shop():
    from inky import games_logic as gl
    import random
    # Xù xì: thắng x2, hòa hoàn, thua mất.
    assert gl.xuxi_outcome("bua", "keo") == "win"
    assert gl.xuxi_outcome("keo", "bua") == "lose"
    assert gl.xuxi_outcome("bao", "bao") == "draw"
    assert gl.xuxi_payout(1000, "win") == 2000
    assert gl.xuxi_payout(1000, "draw") == 1000
    assert gl.xuxi_payout(1000, "lose") == 0
    # Mèo Nổ: chia bài, gỡ bom, nổ loại, sống cuối thắng.
    state = gl.ek_new([1, 2], random.Random(11))
    assert all(len(h) == 5 and "go_bom" in h
               for h in state["hands"].values())
    assert state["deck"].count("meo_no") == 1
    state["deck"] = ["meo_no"]  # ép rút mèo nổ, còn gỡ bom
    defuse_before = state["hands"]["1"].count("go_bom")
    err, event = gl.ek_draw(state, 1, random.Random(3))
    assert err is None and event == "defused"
    assert state["hands"]["1"].count("go_bom") == defuse_before - 1
    assert gl.ek_current(state) == 2
    state["hands"]["2"] = ["meo"]  # hết gỡ bom
    state["deck"] = ["meo_no"]
    err, event = gl.ek_draw(state, 2, random.Random(3))
    assert err is None and event == "win" and state["winner"] == 1
    # Bài hành động: bỏ lượt không rút, tấn công bắt người sau 2 lượt.
    state = gl.ek_new([1, 2, 3], random.Random(12))
    state["hands"]["1"] = ["bo_luot", "tan_cong", "xem_truoc", "xao_bai"]
    deck_before = len(state["deck"])
    err, info = gl.ek_play(state, 1, "xem_truoc")
    assert err is None and len(info) == 3
    err, _ = gl.ek_play(state, 1, "bo_luot")
    assert err is None and gl.ek_current(state) == 2
    assert len(state["deck"]) == deck_before
    state["hands"]["2"] = ["tan_cong"]
    err, _ = gl.ek_play(state, 2, "tan_cong")
    assert err is None and gl.ek_current(state) == 3
    assert state["turns_left"] == 2
    err, _ = gl.ek_play(state, 2, "xao_bai")
    assert err is not None  # chưa tới lượt
    # Spyfall 3 chế độ: đồng phạm + thời gian.
    classic = gl.spy_assign_mode([1, 2, 3, 4], "classic", random.Random(1))
    assert classic["accomplice"] is None and classic["seconds"] == 480
    csbd1 = gl.spy_assign_mode([1, 2, 3, 4], "csbd1", random.Random(1))
    assert csbd1["accomplice"] not in (None, csbd1["spy"])
    assert csbd1["seconds"] == 480
    csbd2 = gl.spy_assign_mode([1, 2, 3, 4], "csbd2", random.Random(1))
    assert csbd2["accomplice"] not in (None, csbd2["spy"])
    assert csbd2["seconds"] == 600
    # Ma sói tự chọn role vẫn cân bằng.
    roles = gl.ww_assign_prefs(
        list(range(8)), {0: "soi", 1: "soi", 2: "tien_tri"},
        random.Random(5))
    assert list(roles.values()).count("soi") == 2
    assert "dan" in roles.values() and "tien_tri" in roles.values()
    # Farm shop: 4 món/giờ, mua trừ tồn kho + Gold, hết giờ đổi shop.
    user = {"_id": "7", "gold": 100_000, "ticket_neko": 1}
    items = gl.farm_shop(user, 3600 * 50)
    assert len(items) == 4
    assert gl.farm_shop(user, 3600 * 50 + 60) == items
    slot = next(i for i, it in enumerate(items, 1) if it["stock"] > 0)
    price, stock = items[slot - 1]["price"], items[slot - 1]["stock"]
    assert gl.farm_shop_buy(user, slot, 1, 3600 * 50) is None
    assert user["gold"] == 100_000 - price
    assert items[slot - 1]["stock"] == stock - 1
    assert gl.farm_shop_buy(user, slot, 999, 3600 * 50) is not None
    assert gl.farm_shop(user, 3600 * 51) is not items
    # Đất mua bằng 1 ticket, tối đa 10 ô.
    assert gl.buy_land_ticket(user) is None
    assert user["ticket_neko"] == 0 and gl.farm_of(user)["land"] == 4
    assert gl.buy_land_ticket(user) is not None
    # Nhổ cây.
    farm = gl.farm_of(user)
    farm["seeds"]["lua"] = 1
    assert gl.plant(user, "lua", 1000) is None
    assert gl.uproot(user, 0) == "lua" and farm["plots"] == []
