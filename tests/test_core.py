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
    assert nk.vn_move(game, "hát hay", 7, dictionary) == "wrong"  # tự nối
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
    assert nk.en_move(game, "hello", 1, words) == "ignore"
    assert nk.en_move(game, "elephant", 1, words) == "wrong"  # không trong kho
    assert nk.en_move(game, "egg", 1, words) == "ok"
    assert nk.en_move(game, "grape", 1, words) == "wrong"  # tự nối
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
