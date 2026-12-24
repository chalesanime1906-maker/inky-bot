"""Nối từ: từ điển tái dùng từ Himari (assets/noi_tu_dict.json)."""
import json
import random
import unicodedata
from pathlib import Path

_DICT_PATH = Path(__file__).parent / "assets" / "noi_tu_dict.json"
_cache: dict[str, list[str]] | None = None


def normalize(word: str) -> str:
    """Chuẩn hoá nước nối: NFC + casefold + gộp khoảng trắng.

    Bàn phím/điện thoại có thể gửi tiếng Việt dạng NFD (chữ + dấu tổ hợp,
    vd 'Đa\\u0323c đe\\u0303o') hoặc viết hoa đầu câu ('Đạc đẽo'); cả hai
    phải khớp kho viết thường NFC, nếu không từ đúng vẫn bị X.
    """
    text = unicodedata.normalize("NFC", word or "")
    return " ".join(text.strip().casefold().split())


def load_dict() -> dict[str, list[str]]:
    global _cache
    if _cache is None:
        raw = json.loads(_DICT_PATH.read_text(encoding="utf-8"))
        # Chuẩn hoá cả kho khi nạp: kho cũ/nguồn ngoài lẫn NFD hay hoa
        # thường vẫn khớp nước nối đã normalize().
        cache: dict[str, list[str]] = {}
        for start, words in raw.items():
            bucket = cache.setdefault(normalize(start), [])
            seen = set(bucket)
            for word in words:
                word = normalize(word)
                if len(word.split()) == 2 and word not in seen:
                    seen.add(word)
                    bucket.append(word)
        _cache = cache
        total = sum(len(v) for v in _cache.values())
        print(f"[inky] Kho nối từ: {len(_cache)} âm đầu / {total} từ",
              flush=True)
    return _cache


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
    used = {normalize(w) for w in (used or set())}
    candidates = [w for w in dictionary.get(normalize(waiting), [])
                  if normalize(w) not in used]
    if not candidates:
        return None
    rng = rng or random
    rng.shuffle(candidates)
    return min(candidates,
               key=lambda w: len(dictionary.get(normalize(w).split()[1], [])))


def random_opening(dictionary: dict | None = None,
                   rng: random.Random | None = None) -> str:
    dictionary = dictionary or load_dict()
    rng = rng or random
    starts = [s for s, words in dictionary.items() if words]
    return rng.choice(dictionary[rng.choice(starts)])
