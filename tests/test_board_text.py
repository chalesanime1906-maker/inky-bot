"""Đợt giảm chữ 2026-12-25: board chính tiêu đề + 2-4 dòng + nút
icon; chi tiết dài ở nút Chi tiết ephemeral; $ đủ mọi số tiền;
gacha sao băng wish/burst/reveal vật to."""
import random
from types import SimpleNamespace

from inky.cogs_earn import Earn
from inky.cogs_fishing import Fishing
from inky.cogs_gacha import Gacha, gacha_frame
from inky.cogs_hunt import Hunt
from inky.cogs_neko import Emoji
from inky.store import MemoryStore

MEMBER = SimpleNamespace(id=1377196723998556271, mention="<@Kou>",
                         display_name="Kou")


def make(cls):
    store = MemoryStore()
    user = store.user(MEMBER.id)
    user["gold"] = 12345
    store.save_user(user)
    bot = SimpleNamespace(
        store=store, user=SimpleNamespace(id=999000111222333444),
        get_user=lambda uid: None)
    emoji = Emoji(bot)
    # Cần/bẫy/mồi yan35/yan34 fallback rỗng (không unicode): seed
    # như đã attach xong trên Discord để nút có icon.
    from inky import fishing_data as _fd, hunt_data as _hd
    for _n in ([r["emoji"] for r in _fd.RODS.values()]
               + [b["emoji"] for b in _fd.BAITS.values()]
               + [t["emoji"] for t in _hd.TRAPS.values()]
               + [b["emoji"] for b in _hd.BAITS.values()]):
        emoji.app[_n] = f"<:{_n}:1>"
    bot.get_cog = lambda name: SimpleNamespace(emoji=emoji)
    cog = cls.__new__(cls)
    cog.bot, cog.store = bot, store
    cog.rng = random.Random(1)
    cog._locks = {}
    cog._roll_locks = {}
    cog._skip_events = {}
    return cog, store


def text_of(view):
    out = []
    for comp in view.to_components():
        for child in comp.get("components", []):
            if child["type"] == 10:
                out.append(child["content"])
    return "\n".join(out)


def assert_short(view, max_lines, max_chars=340):
    text = text_of(view)
    assert len(text.splitlines()) <= max_lines, text
    assert len(text) <= max_chars, text
    return text


def assert_buttons_have_icons(view):
    for item in view.items:
        if getattr(item, "label", None):
            assert item.emoji is not None, item.label


def test_fish_home_short_detail_has_chance_ev():
    cog, _store = make(Fishing)
    view = cog.home_view(MEMBER)
    text = assert_short(view, 5)
    assert "12,345 $" in text
    assert "Cơ hội" not in text and "Ước tính" not in text
    assert_buttons_have_icons(view)
    labels = [i.label for i in view.items]
    assert "Chi tiết" in labels and "Câu ngay" in labels
    detail = text_of(cog.detail_view(MEMBER))
    assert "Cơ hội:" in detail and "Ước tính" in detail
    assert "Thời tiết" in detail
    album_view = cog.album_view(MEMBER)
    album = text_of(album_view)
    # Giá từng loài nằm trong thẻ ảnh album, chữ chỉ còn tiêu đề
    assert getattr(album_view, "fish_file", None) is not None
    assert len(album.splitlines()) <= 10


def test_hunt_home_short_detail_and_fallback_emoji():
    cog, _store = make(Hunt)
    view = cog.home_view(MEMBER)
    text = assert_short(view, 5)
    assert "12,345 $" in text and "Cơ hội" not in text
    assert_buttons_have_icons(view)
    detail = text_of(cog.detail_view(MEMBER))
    assert "Cơ hội:" in detail and "Theo dấu" in detail
    # Loài chưa attach emoji: fallback thú cũ, không trống.
    from inky import hunt_data as hd
    slug = next(iter(hd.SPECIES))
    assert cog.animal_em(slug)
    album = text_of(cog.album_view(MEMBER))
    assert " $" in album


def test_work_board_short_jobs_on_buttons():
    cog, _store = make(Earn)
    view = cog.work_board(MEMBER)
    text = assert_short(view, 3, 220)
    assert "12,345 $" in text
    assert "Pha từng ly" not in text  # mô tả việc ở Chi tiết
    assert_buttons_have_icons(view)
    labels = [i.label for i in view.items]
    assert any("0.7k–1.25k" in l and "Lv1" in l for l in labels)
    assert "Chi tiết" in labels
    detail = text_of(cog.work_detail_view(MEMBER))
    assert "Pha từng ly" in detail and "700–1,250 $" in detail


def test_gacha_board_result_short_dollar_buttons():
    cog, _store = make(Gacha)
    view = cog.board_view(MEMBER)
    text = assert_short(view, 3, 240)
    assert "12,345 $" in text and "Tỉ lệ" not in text
    assert_buttons_have_icons(view)
    labels = [i.label for i in view.items]
    assert "Quay x1 500 $" in labels
    assert "Quay x10 4,500 $" in labels
    detail = text_of(cog.detail_view(MEMBER))
    assert "Tỉ lệ:" in detail and "500 $" in detail
    result = [{"slug": "giun_dat", "name": "Giun đất",
               "rarity": "N", "dup": False, "shards": 0}]
    rtext = text_of(cog.result_view(MEMBER, result))
    assert len(rtext.splitlines()) == 2
    assert "Giun đất" in rtext and "thẻ mới" in rtext
    assert "12,345 $" in rtext


def test_gacha_wish_burst_reveal_frames():
    result = [{"slug": "giun_dat", "name": "Giun đất",
               "rarity": "N", "dup": False, "shards": 0}]
    for phase in ("wish", "burst", "reveal", "egg", "glow"):
        data = gacha_frame(result, 1, phase)
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(data) < 400_000  # file nhẹ
    # Reveal: vật to, không nền đen trống — nhiều màu, sáng.
    from PIL import Image
    import io
    img = Image.open(io.BytesIO(gacha_frame(result, 1, "reveal")))
    assert img.size == (760, 760)
    colors = img.convert("RGB").getcolors(maxcolors=1_000_000)
    assert len(colors) > 500
    # x10 wish + reveal spotlight
    from inky import gacha_data
    ten = [{"slug": a[0], "name": a[1], "rarity": a[2],
            "dup": False, "shards": 0}
           for a in gacha_data.ALL_ANIMALS[:10]]
    assert gacha_frame(ten, 0, "wish")[:8] == b"\x89PNG\r\n\x1a\n"
    assert gacha_frame(ten, 10, "reveal")[:8] == b"\x89PNG\r\n\x1a\n"
