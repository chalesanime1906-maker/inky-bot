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
    # Đúng mẫu Neko, không trả theo bậc: Tài/Xỉu/Chẵn/Lẻ lời 1:1
    # (nhận x2 tổng), mọi số cụ thể 3-18 lời 1:10 (nhận x11 tổng),
    # kể cả tổng 3/18 hiếm nhất cũng không x150.
    for choice, dice in (("tai", [6, 6, 5]), ("xiu", [1, 2, 3]),
                         ("chan", [2, 2, 2]), ("le", [6, 6, 5])):
        assert nk.payout_for(choice, 100, dice) == 200, choice
    for total in range(3, 19):
        dice = [min(6, total - 2), 1, 1]
        dice[1] = min(6, total - dice[0] - 1)
        dice[2] = total - dice[0] - dice[1]
        assert sum(dice) == total and all(1 <= d <= 6 for d in dice)
        assert nk.payout_for(f"so{total}", 100, dice) == 1100, total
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
    assert game["win_reason"] == "dead_end"
    assert len(nk.load_english()) > 100000


def test_neko_en_race_first_to_ten_wins():
    """Word Chain đua điểm trong ván: ai nối đúng 10 từ trước thắng
    ngay dù chữ cuối vẫn còn đường nối; điểm riêng từng người."""
    from inky import neko_logic as nk
    p1 = ["eagle", "elope", "elite", "encode", "engine",
          "ensue", "escape", "estate", "evolve", "exile"]
    p2 = ["eerie", "emcee", "epitome", "erode", "evade",
          "excite", "excuse", "exhale", "expire"]
    words = set(p1 + p2 + ["apple", "extra"])
    game = {"waiting": "e", "used": {"apple"}, "last": None,
            "chain": 0, "scores": {}}
    for i, word in enumerate(p1):
        result = nk.en_move(game, word, 1, words)
        if i < 9:
            assert result == "ok" and game["score"] == i + 1
            assert nk.en_move(game, p2[i], 2, words) == "ok"
            assert game["score"] == i + 1
    assert result == "win" and game["win_reason"] == "race"
    assert game["scores"] == {"1": 10, "2": 9}
    assert nk.EN_RACE_TARGET == 10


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
    # Slot mặt bầu cua: đôi x2, ba giống x10.
    assert set(gl.SLOT_SYMBOLS) == set(gl.BAUCUA)
    for _ in range(200):
        reels, mult = gl.slot_spin(random.Random(_))
        expected = 10 if len(set(reels)) == 1 else \
            2 if len(set(reels)) == 2 else 0
        assert mult == expected
    # Txx một xúc xắc 1-6.
    face, won = gl.txx_roll(6, random.Random(2))
    assert 1 <= face <= 6 and won == (face == 6)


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
    # Mines OwO 3x3, 3 bom, cược 100k: hệ số/tiền khớp video
    assert [gl.mine_payout(100_000, 3, k) for k in range(5)] == [
        0, 141_000, 225_599, 394_800, 789_600]
    assert [f"{gl.mine_multiplier(3, k):.2f}" for k in range(5)] == [
        "0.00", "1.41", "2.26", "3.95", "7.90"]
    game = gl.mine_new(100_000, 3, random.Random(7))
    assert len(game["mines"]) == 3
    assert all(0 <= c < 9 for c in game["mines"])
    safe = [c for c in range(9) if c not in game["mines"]]
    assert gl.mine_next(game) == (141_000, gl.mine_multiplier(3, 1))
    for cell in safe[:3]:
        assert gl.mine_open(game, cell) == "safe"
    assert gl.mine_cashout(game) == 394_800
    assert gl.mine_next(game)[0] == 789_600
    assert gl.mine_open(game, game["mines"][0]) == "boom"
    assert game["done"] and game["result"] == "boom"
    # Mở hết ô an toàn: tự cash out, hết Next
    game = gl.mine_new(1000, 8, random.Random(1))
    only_safe = next(c for c in range(9) if c not in game["mines"])
    assert gl.mine_open(game, only_safe) == "safe"
    assert game["done"] and game["result"] == "cashed"
    assert game["payout"] == gl.mine_payout(1000, 8, 1) > 1000
    assert gl.mine_next(game) is None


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
    # Word Chain giảm một nửa đô: từ đúng +150, từ thắng tổng +800.
    en_user = {}
    assert nk.reward_noitu_move(en_user, mode="en") == 150
    assert nk.reward_noitu_move(en_user, won=True, mode="en") == 800
    assert nk.EN_MOVE_GOLD == 150 and nk.EN_WIN_GOLD == 650
    assert nk.gold_of(en_user) == 950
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
    assert sum(len(words) for words in dictionary.values()) == 154987
    for word in ["ong con", "ong chúa", "ong thợ", "ong mật", "mật ong"]:
        assert noi_tu.is_valid(word), word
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
    # Spyfall 3 chế độ đúng luật mới (chi tiết ở test riêng bên dưới).
    classic = gl.spy_assign_mode([1, 2, 3, 4], "classic", random.Random(1))
    assert classic["spies"] == [classic["spy"]]
    assert classic["discuss"] == 300 and classic["max_players"] == 12
    csbd1 = gl.spy_assign_mode([1, 2, 3, 4], "csbd1", random.Random(1))
    assert len(csbd1["spies"]) == 1 and csbd1["discuss"] == 300
    assert csbd1["keyword"] != csbd1["spy_keyword"]
    csbd2 = gl.spy_assign_mode(list(range(8)), "csbd2", random.Random(1))
    assert len(csbd2["spies"]) == 3 and csbd2["rounds"] == 8
    assert csbd2["discuss"] == 60 and csbd2["vote_seconds"] == 60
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


def test_farm_water_fertilizer_wilt_sell():
    """Tưới -10% 1 lần, phân 500g -20% (cap -2h) 1 lần, héo sau
    24h giảm nửa sản lượng, bán hết đúng giá, plot cũ tương thích."""
    from inky import games_logic as gl
    user = {"_id": "9", "gold": 10_000, "ticket_neko": 1}
    farm = gl.farm_of(user)
    farm["seeds"]["ngo"] = 1
    assert gl.plant(user, "ngo", 1000) is None
    plot = farm["plots"][0]
    assert plot["ready"] == 1000 + 1800 and not plot["watered"]
    # Tưới: -10% của 1800s còn lại = -180s, lần hai bị chặn.
    cut, err = gl.water_plot(user, 0, 1000)
    assert err is None and cut == 180 and plot["ready"] == 2620
    cut, err = gl.water_plot(user, 0, 1000)
    assert cut == 0 and "đã tưới" in err
    # Chưa có phân: bón bị chặn; mua 2 bao trừ 1,000 Gold.
    cut, err = gl.fertilize_plot(user, 0, 1000)
    assert cut == 0 and "Hết phân" in err
    assert gl.buy_fertilizer(user, 2) is None
    assert user["gold"] == 9_000 and farm["fertilizer"] == 2
    # Bón: -20% của 1620s còn lại = -324s, trừ 1 bao, lần hai chặn.
    cut, err = gl.fertilize_plot(user, 0, 1000)
    assert err is None and cut == 324 and farm["fertilizer"] == 1
    assert plot["ready"] == 2296
    cut, err = gl.fertilize_plot(user, 0, 1000)
    assert cut == 0 and "đã bón" in err
    # Phân cap -2h: cây gỗ thần 48h chỉ rút 2h, không hơn.
    farm["seeds"]["go_than"] = 1
    assert gl.plant(user, "go_than", 1000) is None
    cut, err = gl.fertilize_plot(user, 1, 1000)
    assert err is None and cut == gl.FERTILIZER_CAP
    # Trạng thái + tiến trình, kể cả plot cũ chỉ có {crop, ready}.
    assert gl.plot_state(plot, 2000) == "growing"
    assert gl.plot_state(plot, 2296) == "ripe"
    assert gl.plot_state(plot, 2296 + gl.WILT_AFTER) == "wilted"
    old = {"crop": "lua", "ready": 1300}
    assert gl.plot_progress(old, 1150) == 0.5
    assert gl.plot_state(old, 1300) == "ripe"
    # Thu hoạch cây héo: ngô yield 2 -> 1; cây chưa chín ở lại.
    got = gl.harvest(user, 2296 + gl.WILT_AFTER)
    assert got == {"ngo": 1} and len(farm["plots"]) == 1
    # Bán hết: giá trị xem trước khớp tiền nhận, kho trống sau bán.
    assert gl.sell_value(user) == 750
    assert gl.sell_crops(user) == 750
    assert user["gold"] == 9_750 and gl.sell_value(user) == 0
    # Mua đất vẫn 1 ticket, mua phân quá tiền bị chặn.
    assert gl.buy_land_ticket(user) is None and farm["land"] == 4
    assert gl.buy_fertilizer(user, 999) is not None


def test_meono_favor_nope_combo_attack_surrender():
    from inky import games_logic as gl
    import random
    rng = random.Random(7)
    # Bộ bài đủ lá mới: Favor/Nope/5 loại mèo combo.
    state = gl.ek_new([1, 2, 3], random.Random(3), now=1000)
    assert state["direction"] == 1 and state["pending"] is None
    assert state["stats"]["1"] == {"draws": 0, "turns": 0}
    # Favor bị Nope chặn: không cướp được, lá Favor vào chồng bỏ.
    state["hands"] = {"1": ["favor", "go_bom"], "2": ["nope", "meo_dua"],
                      "3": ["bo_luot"]}
    assert gl.ek_declare(state, 1, "favor", target=2) is None
    assert gl.ek_draw(state, 1) [0] is not None  # đang chờ Nope
    assert gl.ek_nope(state, 2) is None
    assert gl.ek_nope(state, 2) is not None  # không tự chồng Nope
    event = gl.ek_resolve_pending(state, rng)
    assert event["blocked"] is True and event["info"] is None
    assert state["hands"]["2"] == ["meo_dua"]
    assert "favor" in state["discard"] and "nope" in state["discard"]
    # Nope chồng Nope: hiệu ứng sống lại, Favor cướp được lá.
    state["hands"] = {"1": ["favor", "nope"], "2": ["nope", "meo_taco"],
                      "3": ["bo_luot"]}
    assert gl.ek_declare(state, 1, "favor", target=2) is None
    assert gl.ek_nope(state, 2) is None
    assert gl.ek_nope(state, 1) is None  # người đánh chồng Nope lại
    event = gl.ek_resolve_pending(state, rng)
    assert event["blocked"] is False and event["info"] == "meo_taco"
    assert "meo_taco" in state["hands"]["1"]
    # Combo 2 mèo giống cướp lá ngẫu nhiên; 1 lá mèo không đánh được.
    state["hands"]["1"] = ["meo_dua", "meo_dua", "meo_taco"]
    state["hands"]["3"] = ["xao_bai", "go_bom"]
    assert gl.ek_declare(state, 1, "meo_taco", target=3) is not None
    assert gl.ek_declare(state, 1, "meo_dua", target=3) is None
    event = gl.ek_resolve_pending(state, rng)
    assert event["combo"] is True and event["info"] in ("xao_bai", "go_bom")
    assert len(state["hands"]["3"]) == 1
    assert state["discard"].count("meo_dua") == 2
    # Attack cộng lượt rút: 1 -> người kế nợ 2, bị Attack tiếp -> nợ 4.
    state["hands"]["1"] = ["tan_cong"]
    assert gl.ek_play(state, 1, "tan_cong", rng)[0] is None
    assert gl.ek_current(state) == 2 and state["turns_left"] == 2
    state["hands"]["2"] = ["tan_cong"]
    assert gl.ek_play(state, 2, "tan_cong", rng)[0] is None
    assert gl.ek_current(state) == 3 and state["turns_left"] == 4
    # Skip giảm nợ lượt rút thay vì qua người.
    state["hands"]["3"] = ["bo_luot"]
    assert gl.ek_play(state, 3, "bo_luot", rng)[0] is None
    assert gl.ek_current(state) == 3 and state["turns_left"] == 3
    # Rút bài ghi thống kê draws/turns.
    state["deck"] = ["xao_bai"]
    err, event = gl.ek_draw(state, 3, rng)
    assert err is None and event == "safe:xao_bai"
    assert state["stats"]["3"]["draws"] == 1
    assert state["stats"]["3"]["turns"] >= 1
    # Bỏ cuộc: rời ván, còn 1 người thì thắng; cấm chơi đếm ngược.
    assert gl.ek_surrender(state, 2) is None
    assert 2 not in state["alive"] and state["winner"] is None
    assert gl.ek_surrender(state, 3) is None
    assert state["winner"] == 1 and state["surrendered"] == [2, 3]
    user = {"_id": "2", "gold": 5000, "ek_ban_until": 1300}
    assert gl.ek_ban_left(user, 1000) == 300
    assert gl.ek_ban_left(user, 1400) == 0
    gl.ek_record_stats(user, state, 2)
    assert user["ek_stats"]["games"] == 1
    assert user["ek_stats"]["surrenders"] == 1
    assert user["ek_stats"]["wins"] == 0
    # Hằng số phạt/cấm/lượt đúng yêu cầu.
    assert gl.EK_SURRENDER_PENALTY == 2000
    assert gl.EK_BAN_SECONDS == 300 and gl.EK_TURN_SECONDS == 60


def test_spyfall_modes_rules():
    from inky import games_logic as gl
    import random
    # Cổ Điển: tối đa 12, 1 gián điệp, hỏi 5p + vote 1p, 1 vòng.
    cfg = gl.SPY_MODES["classic"]
    assert (cfg["max"], cfg["discuss"], cfg["vote"], cfg["rounds"]) \
        == (12, 300, 60, 1)
    # CSBĐ1: từ khóa gần giống, gián điệp cầm từ lệch, 5p + vote 1 vòng.
    game = gl.spy_assign_mode(list(range(6)), "csbd1", random.Random(2))
    assert len(game["spies"]) == 1 and game["rounds"] == 1
    assert (game["keyword"], game["spy_keyword"]) in gl.SPY_KEYWORD_PAIRS
    # CSBĐ2: tối đa 10, gián điệp 4-5:1, 6-7:2, 8-10:3; 7-8 vòng.
    assert gl.SPY_MODES["csbd2"]["max"] == 10
    assert [gl.spy_spy_count("csbd2", n) for n in (4, 5, 6, 7, 8, 10)] \
        == [1, 1, 2, 2, 3, 3]
    assert gl.spy_rounds("csbd2", 4) == 7
    assert gl.spy_rounds("csbd2", 7) == 7
    assert gl.spy_rounds("csbd2", 8) == 8
    assert gl.spy_rounds("csbd2", 10) == 8
    for n in (4, 6, 10):
        game = gl.spy_assign_mode(list(range(n)), "csbd2",
                                  random.Random(n))
        assert len(game["spies"]) == gl.spy_spy_count("csbd2", n)
        assert game["discuss"] == 60 and game["vote_seconds"] == 60
    # Tally vote: nhiều phiếu nhất thắng, hòa thì không ai bị loại.
    assert gl.spy_tally({1: 3, 2: 3, 3: 1}, [1, 2, 3]) == 3
    assert gl.spy_tally({1: 3, 2: 1}, [1, 2, 3]) is None
    assert gl.spy_tally({}, [1, 2, 3]) is None
    assert gl.spy_tally({9: 3, 1: 2}, [1, 2, 3]) == 2  # phiếu người ngoài bỏ


def test_blackjack_logic():
    from inky import games_logic as gl
    import random
    # Điểm Át mềm/cứng, blackjack tự nhiên.
    assert gl.bj_value(["A♠", "K♥"]) == 21
    assert gl.bj_is_blackjack(["A♠", "K♥"])
    assert gl.bj_value(["A♠", "6♥"]) == 17
    assert gl.bj_value(["A♠", "6♥", "9♦"]) == 16
    assert gl.bj_value(["10♠", "6♥", "9♦"]) == 25
    # Chia bài: deck pop từ cuối, người 2 lá, dealer 2 lá (lá đầu úp).
    game = gl.bj_new(1000, deck=["5♠", "9♥", "6♦", "7♣", "10♠", "2♥"])
    assert game["player"] == ["2♥", "10♠"]
    assert game["dealer"] == ["7♣", "6♦"]
    # Hit tới 21 / bust.
    assert gl.bj_hit(game) == "21" and gl.bj_value(game["player"]) == 21
    game = gl.bj_new(1000, deck=["10♦", "9♦", "7♣", "6♥", "10♠"])
    assert gl.bj_hit(game) == "bust"
    assert gl.bj_outcome(game) == "lose"
    assert gl.bj_payout(1000, "lose") == 0
    # Dealer rút tới >=17, đứng ở 17.
    game = {"bet": 1000, "deck": ["5♠", "4♥"], "player": ["10♠", "9♥"],
            "dealer": ["6♦", "10♣"], "done": False, "outcome": None}
    gl.bj_dealer_play(game)
    assert gl.bj_value(game["dealer"]) == 20
    assert gl.bj_outcome(game) == "lose"  # 19 < 20
    game["dealer"] = ["A♦", "6♣"]  # soft 17 đứng
    game["deck"] = ["5♠"]
    gl.bj_dealer_play(game)
    assert game["dealer"] == ["A♦", "6♣"]
    assert gl.bj_outcome(game) == "win"  # 19 > 17
    # Dealer bust, hòa, blackjack x2.5, thắng x2, hòa hoàn vốn.
    game["dealer"] = ["10♦", "6♣", "9♠"]
    assert gl.bj_outcome(game) == "win"
    game["player"] = ["10♠", "8♥"]
    game["dealer"] = ["10♦", "8♣"]
    assert gl.bj_outcome(game) == "push"
    assert gl.bj_payout(1000, "push") == 1000
    assert gl.bj_payout(1000, "win") == 2000
    assert gl.bj_payout(1000, "blackjack") == 2500
    game["player"] = ["A♠", "K♥"]
    game["dealer"] = ["10♦", "7♣"]
    assert gl.bj_outcome(game) == "blackjack"
    game["dealer"] = ["A♦", "Q♣"]
    assert gl.bj_outcome(game) == "push"
    # Bộ bài đủ 52 lá không trùng.
    deck = gl.bj_deck(random.Random(1))
    assert len(deck) == 52 and len(set(deck)) == 52


def test_lixi_monopoly_give_cap_learned_rmbg():
    import io as _io
    import random as _r
    from datetime import date as _date
    from PIL import Image as _Image
    from inky import games_logic as gl, neko_logic as nk
    from inky.cogs_extra import add_learned_word, remove_background
    from inky.store import MemoryStore
    # Lì xì: tổng không vượt bao, phần đầu kỳ vọng lớn hơn phần sau.
    for seed in range(50):
        remaining, total = 10_000, 0
        for i in range(30):
            share = gl.lixi_share(remaining, i, _r.Random(seed * 31 + i))
            assert 0 <= share <= remaining
            remaining -= share
            total += share
        assert total <= 10_000
    first = sum(gl.lixi_share(100_000, 0, _r.Random(i))
                for i in range(200)) / 200
    later = sum(gl.lixi_share(100_000, 5, _r.Random(i))
                for i in range(200)) / 200
    assert first > later
    # Monopoly: kỳ vọng nhà cái < cược, không âm, trần 999999.
    payouts = [gl.monopoly_payout(1000, _r.Random(i)) for i in range(4000)]
    assert all(0 <= p <= 999_999 for p in payouts)
    assert sum(payouts) / len(payouts) < 900
    # Give trần nhận 100k/ngày, sang ngày mới reset.
    sender = {"_id": "1", "gold": 500_000}
    receiver = {"_id": "2", "gold": 0}
    assert nk.transfer_gold(sender, receiver, 90_000,
                            today=_date(2026, 12, 24)) is None
    err = nk.transfer_gold(sender, receiver, 20_000,
                           today=_date(2026, 12, 24))
    assert err and "10,000" in err
    assert nk.gold_of(receiver) == 90_000
    assert nk.transfer_gold(sender, receiver, 20_000,
                            today=_date(2026, 12, 25)) is None
    # Thêm từ học: hợp lệ 2 âm tiết vào kho dùng ngay, sai dạng bị chặn.
    store = MemoryStore()
    assert add_learned_word(store, "Mèo Nổ") == "mèo nổ"
    from inky import noi_tu as _nt
    assert _nt.is_valid("mèo nổ")
    # Dọn khỏi kho cache để test đếm kho gốc không lệch thứ tự chạy.
    if "mèo nổ" in _nt.load_dict().get("mèo", []):
        _nt.load_dict()["mèo"].remove("mèo nổ")
    assert add_learned_word(store, "một") is None
    assert add_learned_word(store, "ba từ này") is None
    # Rmbg: nền trắng thành trong suốt, vật đỏ giữ alpha.
    img = _Image.new("RGB", (40, 40), (255, 255, 255))
    for x in range(15, 25):
        for y in range(15, 25):
            img.putpixel((x, y), (255, 0, 0))
    buf = _io.BytesIO()
    img.save(buf, "PNG")
    out = _Image.open(_io.BytesIO(remove_background(buf.getvalue())))
    assert out.mode == "RGBA"
    assert out.getpixel((0, 0))[3] == 0
    assert out.getpixel((20, 20))[3] == 255
    # Fish autosell mặc định bật, bán né cá khóa.
    user = {"_id": "9", "gold": 0}
    data = gl.fish_of(user)
    assert data["autosell"] is True
    data["bag"] = {"ca_chep": 2, "ca_ro": 1}
    data["locked"] = ["ca_chep"]
    assert gl.sell_fish(user) == gl.FISH["ca_ro"]["sell"]
    assert data["bag"] == {"ca_chep": 2}


def test_minigames_logic_crash_hilo_plinko_roulette_race_xocdia():
    import random as _r
    from inky import games_logic as gl
    # Crash: hệ số 0.60 -> qua 1.63x/2x/5x/10x lần lượt
    # ~36,8%/30%/12%/6%, trung vị ~1.2x; vẫn ~4% nổ ngay 1.00x, hệ số
    # tăng 1.03 mỗi 0,5s (kịp rút)
    pts = [gl.crash_point(_r.Random(i)) for i in range(4000)]
    assert 0.02 < sum(p == 1.0 for p in pts) / len(pts) < 0.07
    assert 0.33 < sum(p >= 1.63 for p in pts) / len(pts) < 0.40
    assert 0.27 < sum(p >= 2 for p in pts) / len(pts) < 0.33
    assert 0.095 < sum(p >= 5 for p in pts) / len(pts) < 0.145
    assert 0.04 < sum(p >= 10 for p in pts) / len(pts) < 0.08
    assert 1.1 < sorted(pts)[len(pts) // 2] < 1.3
    assert all(1.0 <= p <= 100.0 for p in pts)
    assert abs(gl.crash_mult(0) - 1.0) < 1e-9
    assert abs(gl.crash_mult(0.5) - 1.03) < 1e-9
    assert gl.crash_mult(5) < 1.4  # 5s mới ~1.34x, bấm rút kịp
    assert gl.crash_payout(1000, 2.5) == 2500
    # Hi-Lo bộ bài thật 52 lá: lá đã ra không ra lại, xác suất
    # theo lá còn lại (thấy một lá 2: cao 48/51, bằng 3/51).
    deck = gl.hilo_deck(_r.Random(7))
    assert len(deck) == 52
    assert len({(r, s_) for r, s_ in deck}) == 52
    drawn = [gl.hilo_draw(_r.Random(i), deck) for i in range(52)]
    assert len(set(drawn)) == 52 and deck == []
    game = {"bet": 1000, "rank": 2, "suit": "♠", "mult": 1.0,
            "streak": 0, "done": False, "prev_rank": None}
    remaining = gl.hilo_remaining(game)
    assert len(remaining) == 51
    assert [2, "♠"] not in remaining
    assert abs(gl.hilo_prob(2, "cao", remaining) - 48 / 51) < 1e-9
    assert abs(gl.hilo_step_mult(2, "cao", remaining)
               - 0.94 * 51 / 48) < 1e-9
    assert gl.hilo_prob(2, "thap", remaining) == 0
    class _R:
        def choice(self, seq):
            return [14, "♣"]
    assert gl.hilo_guess(game, "cao", _R()) is True
    assert game["rank"] == 14 and game["streak"] == 1
    assert len(game["deck"]) == 50 and [14, "♣"] not in game["deck"]
    assert gl.hilo_payout(game) == int(1000 * 0.94 * 51 / 48)
    # Ván cũ không deck: loại cả lá hiện tại lẫn lá trước.
    old_game = {"rank": 2, "suit": "♥", "prev_rank": 10,
                "prev_suit": "♠"}
    old_deck = gl.hilo_remaining(old_game)
    assert len(old_deck) == 50
    assert [2, "♥"] not in old_deck and [10, "♠"] not in old_deck
    # Plinko: bảng hệ số spec, ô giữa 0.4x, rìa 5.6x
    assert gl.PLINKO_MULTS == (5.6, 2.1, 1.1, 0.6, 0.4, 0.6, 1.1, 2.1, 5.6)
    assert gl.plinko_payout(1000, 0) == 5600
    assert gl.plinko_payout(1000, 4) == 400
    assert len(gl.plinko_path(_r.Random(1))) == 8
    # Roulette châu Âu: 18 đỏ, 0 xanh; parse + trả x2/x14/x36
    assert len(gl.ROULETTE_RED) == 18
    assert gl.roulette_color(0) == "xanh"
    assert gl.roulette_parse("đỏ") == ("do", None)
    assert gl.roulette_parse("đen") == ("den", None)
    assert gl.roulette_parse("xanh") == ("xanh", None)
    assert gl.roulette_parse("0") == ("so", 0)
    assert gl.roulette_parse("37") is None
    assert gl.roulette_payout(100, "do", None, 1) == 200
    assert gl.roulette_payout(100, "den", None, 1) == 0
    assert gl.roulette_payout(100, "xanh", None, 0) == 1400
    assert gl.roulette_payout(100, "so", 0, 0) == 3600
    assert gl.roulette_payout(100, "so", 7, 7) == 3600
    # Đua thú x4.5 (giảm từ x5.4), tick tới đích có winner
    assert gl.race_payout(1000, 2, 2) == 4500
    assert gl.race_payout(200_000, 0, 0) == 900_000
    assert gl.race_payout(1000, 2, 3) == 0
    pos = [11, 0, 0, 0, 0, 0]
    class _R2:
        def randrange(self, n):
            return 2
        def choice(self, seq):
            return seq[0]
    assert gl.race_tick(pos, _R2()) == 0
    # Xóc đĩa: Chẵn/Lẻ x2, 3-1 x3, 4-0 x15
    assert gl.xocdia_payout("chan", 100, 2) == 200
    assert gl.xocdia_payout("chan", 100, 3) == 0
    assert gl.xocdia_payout("le", 100, 1) == 200
    assert gl.xocdia_payout("do3", 100, 3) == 300
    assert gl.xocdia_payout("trang3", 100, 1) == 300
    assert gl.xocdia_payout("do4", 100, 4) == 1500
    assert gl.xocdia_payout("trang4", 100, 0) == 1500
    assert gl.xocdia_payout("do4", 100, 3) == 0
