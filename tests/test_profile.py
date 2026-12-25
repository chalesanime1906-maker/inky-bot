"""iyme hồ sơ đẹp: đủ trường, người mới thiếu dữ liệu, danh hiệu,
viền theo rarity thú trưng bày, nút, xem người khác."""
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

import discord

from inky.cogs_gacha import RARITY_COLORS, gacha_state
from inky.cogs_profile import PINK, Profile, profile_accent, \
    profile_title
from inky.store import MemoryStore


def _cog():
    store = MemoryStore()
    bot = SimpleNamespace(store=store, get_cog=lambda name: None)
    return Profile(bot), store


def _member(uid=7, name="Kou"):
    return SimpleNamespace(
        id=uid, display_name=name, mention=f"<@{uid}>",
        display_avatar=SimpleNamespace(
            url="https://cdn.example/avatar.png"))


def _text(view):
    parts = []

    def walk(item):
        content = getattr(item, "content", None)
        if content:
            parts.append(content)
        for child in getattr(item, "children", []) or []:
            walk(child)
    for child in view.children:
        walk(child)
    return "\n".join(parts)


def test_new_user_profile_renders_all_fields():
    cog, store = _cog()
    view = cog.profile_view(_member(), guild=None)
    text = _text(view)
    for needle in ("Kou", "Tân thủ", "Tài sản", "Gold",
                   "Ticket", "Nối từ / Vua", "Điểm danh",
                   "nhận được ngay", "Nông trại", "0/3",
                   "Bộ sưu tập động vật", "0/200", "Pity SSR+",
                   "iygacha"):
        assert needle in text, needle
    labels = [i.label for i in view.items
              if getattr(i, "label", None)]
    assert labels == ["Số dư", "Bộ sưu tập", "Quay gacha",
                      "Daily", "Nông trại"]
    container = view.children[0]
    assert container.accent_color == PINK


def test_full_profile_and_other_user():
    cog, store = _cog()
    user = store.user(9)
    user.update({
        "gold": 1_500_000, "ticket_neko": 12,
        "noitu_gold_earned": 88_000, "daily_streak": 5,
        "rank_stats": {"555": {"vn_wins": 60, "vn_moves": 900,
                               "vua_wins": 7}},
        "farm": {"land": 5, "plots": [
            {"crop": "lua", "planted": time.time() - 99999,
             "ready": time.time() - 10}]},
    })
    state = gacha_state(user)
    state["collection"] = {"rongden": 1, "meo": 2}
    state["featured"] = "rongden"
    state["shards"] = 777
    state["pity_ssr"] = 10
    state["pity_sss"] = 40
    store.save_user(user)
    guild = SimpleNamespace(id=555)
    view = cog.profile_view(_member(9, "Inky"), guild)
    text = _text(view)
    for needle in ("Inky", "Chúa tể SSS", "1,500,000", "12",
                   "777", "60", "900", "7", "88,000",
                   "5 ngày", "1/5", "Sẵn sàng thu **1**",
                   "2/200", "Pity SSR+ còn **21**", "SSS còn **51**",
                   "Rồng đen huyền thoại", "[SSS]"):
        assert needle in text, needle
    assert view.children[0].accent_color == RARITY_COLORS["SSS"]


def test_titles_and_accent_by_rarity():
    assert profile_title({"gold": 0}) == "Tân thủ"
    assert profile_title({"gold": 20_000}) == "Người chơi"
    assert profile_title({"gold": 300_000}) == "Phú hộ"
    assert profile_title({"gold": 2_000_000}) == "Đại gia"
    user = {"gold": 0}
    state = gacha_state(user)
    from inky import gacha_data
    state["collection"] = {slug: 1 for slug, _n, r, _e
                           in gacha_data.ANIMALS if r != "SSS"}
    assert profile_title(user) == "Nhà sưu tầm huyền thoại"
    state["collection"]["phuonghoanglua"] = 1
    assert profile_title(user) == "Chúa tể SSS"
    state["featured"] = "rongbang"          # UR
    assert profile_accent(user) == RARITY_COLORS["UR"]
    state["featured"] = "meothantai"        # SSR
    assert profile_accent(user) == RARITY_COLORS["SSR"]
    assert isinstance(profile_accent({"gold": 0}), discord.Color)
