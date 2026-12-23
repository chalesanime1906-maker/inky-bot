import random
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky import cards, noi_tu, util, xp
from inky.store import JsonFileStore, MemoryStore, default_store_path


def test_xp_curve_and_level_up():
    assert xp.xp_for_level(1) == 0
    assert xp.level_from_xp(0) == 1
    assert xp.level_from_xp(xp.xp_for_level(5)) == 5
    level, in_level, span, ratio = xp.level_progress(xp.xp_for_level(3))
    assert (level, in_level) == (3, 0) and 0 <= ratio < 1 and span > 0


def test_quest_multiplier_x2():
    user = {"xp": 0, "quest": {}}
    day = "2026-12-23"
    assert xp.xp_multiplier(user, day) == 1
    assert not xp.bump_quest(user, day, chat=xp.QUEST_CHAT_TARGET)
    assert xp.bump_quest(user, day, voice=xp.QUEST_VOICE_TARGET)  # vừa xong
    assert xp.xp_multiplier(user, day) == 2
    xp.apply_xp(user, 50, day)
    assert user["xp"] == 100  # x2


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


def test_giveaway_pick_respects_min_level():
    entrants = [{"user_id": 1, "level": 1}, {"user_id": 2, "level": 9},
                {"user_id": 3, "level": 10}]
    winners = util.pick_winners(entrants, 5, 5, random.Random(1))
    assert sorted(winners) == [2, 3]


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
    user["xp"] = 123
    store.save_user(user)
    assert store.user(42)["xp"] == 123
    store.put("config", "triggers", {"map": {"a": "b"}})
    assert store.get("config", "triggers")["map"] == {"a": "b"}
    store.delete("config", "triggers")
    assert store.get("config", "triggers") is None


def test_json_store_persists_across_restart(tmp_path):
    path = tmp_path / "dong-yan" / "data" / "inky_store.json"
    store = JsonFileStore(path)  # tự tạo thư mục data
    user = store.user(42)
    user["xp"] = 777
    store.save_user(user)
    store.put("config", "triggers", {"map": {"yan": "🖤"}})
    assert path.exists()
    assert not list(path.parent.glob("*.tmp"))  # ghi atomic, không sót file tạm

    reopened = JsonFileStore(path)  # mô phỏng restart bot
    assert reopened.user(42)["xp"] == 777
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
    rank = cards.render_rank_card("Inky", 12, 5000, 100, 800, 0.125, 3, 999, 60)
    welcome = cards.render_welcome_card("Thành viên mới", 70)
    assert rank.startswith(b"\x89PNG") and welcome.startswith(b"\x89PNG")
