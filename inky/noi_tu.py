"""Nối từ: từ điển tái dùng từ Himari (assets/noi_tu_dict.json)."""
import json
import random
from pathlib import Path

_DICT_PATH = Path(__file__).parent / "assets" / "noi_tu_dict.json"
_cache: dict[str, list[str]] | None = None


def load_dict() -> dict[str, list[str]]:
    global _cache
    if _cache is None:
        _cache = json.loads(_DICT_PATH.read_text(encoding="utf-8"))
    return _cache


def normalize(word: str) -> str:
    return " ".join((word or "").strip().lower().split())


def is_valid(word: str, dictionary: dict | None = None) -> bool:
    word = normalize(word)
    parts = word.split()
    if len(parts) != 2:
        return False
    return word in (dictionary or load_dict()).get(parts[0], [])


def follows(word: str, waiting: str) -> bool:
    parts = normalize(word).split()
    return len(parts) == 2 and parts[0] == normalize(waiting)


def suggest(waiting: str, used: set[str] | None = None,
            dictionary: dict | None = None,
            rng: random.Random | None = None) -> str | None:
    """Từ bẫy: âm cuối có ít từ nối tiếp nhất (0 = cụt đường)."""
    dictionary = dictionary or load_dict()
    used = used or set()
    candidates = [w for w in dictionary.get(normalize(waiting), [])
                  if w not in used]
    if not candidates:
        return None
    rng = rng or random
    rng.shuffle(candidates)
    return min(candidates,
               key=lambda w: len(dictionary.get(w.split()[1], [])))


def random_opening(dictionary: dict | None = None,
                   rng: random.Random | None = None) -> str:
    dictionary = dictionary or load_dict()
    rng = rng or random
    starts = [s for s, words in dictionary.items() if words]
    return rng.choice(dictionary[rng.choice(starts)])
