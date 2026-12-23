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
