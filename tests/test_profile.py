"""iyme hồ sơ đẹp: đủ trường, người mới thiếu dữ liệu, danh hiệu,
viền theo rarity thú trưng bày, nút, xem người khác."""
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))

import discord

from inky.cogs_gacha import RARITY_COLORS, gacha_state
from inky.cogs_profile import (PINK, Profile, clean_profile_name,
                               profile_accent, profile_card_image,
                               profile_stats, profile_title)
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


def test_new_user_profile_compact_card_and_detail():
    cog, store = _cog()
    view, file = cog.profile_view(_member(), guild=None)
    text = _text(view)
    # Container tối đa 2 dòng: tên/danh hiệu/$ + pet/độc thân.
    assert len(text.splitlines()) == 2, text
    for needle in ("Kou", "Tân thủ", "$", "Chưa có pet",
                   "Độc thân"):
        assert needle in text, needle
    assert file.filename == "profile.png"
    payload = str(view.to_components())
    assert "attachment://profile.png" in payload
    labels = [i.label for i in view.items
              if getattr(i, "label", None)]
    assert labels == ["Số dư", "Pet", "Bộ sưu tập", "Shop",
                      "Daily", "Chi tiết"]
    assert view.children[0].accent_color == PINK
    # Chi tiết đầy đủ vẫn còn cho nút Chi tiết ephemeral.
    detail = cog.profile_text(_member(), guild=None)
    for needle in ("Tài sản", "Ticket", "Nối từ / Vua",
                   "Điểm danh", "nhận được ngay", "Nông trại",
                   "0/3", "Bộ sưu tập động vật", "0/200",
                   "Pity SSR+", "iygacha"):
        assert needle in detail, needle
    # Thẻ ảnh PNG thật, avatar lỗi fallback chữ cái không crash.
    card = profile_card_image("꧁☆Kou☆꧂", store.user(7),
                              avatar_bytes=b"hong")
    assert card[:4] == bytes([137, 80, 78, 71])
    assert clean_profile_name("꧁☆𝓕𝓪𝓲☆꧂") == "Fai"
    assert clean_profile_name("♡♡") == "Người chơi"
    assert profile_stats(store.user(7))["collection"] == (0, 200)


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
        "pet": {"slug": "rongden", "name": "Mochi", "xp": 500},
        "marry": {"partner": 7, "ring": "nhan_vang",
                  "since": time.time() - 86400 * 3},
        "fish": {"collection": {"a": 1, "b": 1}},
        "hunt": {"collection": {"c": 1}},
    })
    state = gacha_state(user)
    state["collection"] = {"rongden": 1, "meo": 2}
    state["featured"] = "rongden"
    state["shards"] = 777
    state["pity_ssr"] = 10
    state["pity_sss"] = 40
    store.save_user(user)
    guild = SimpleNamespace(id=555)
    # Xem người khác: ẩn Số dư/Shop/Daily của mình.
    view, file = cog.profile_view(_member(9, "Inky"), guild,
                                  viewer_id=7, partner_name="Kou")
    text = _text(view)
    assert len(text.splitlines()) == 2, text
    for needle in ("Inky", "Chúa tể SSS", "1,500,000 $",
                   "Mochi", "Đã cưới <@7>"):
        assert needle in text, needle
    labels = [i.label for i in view.items
              if getattr(i, "label", None)]
    assert labels == ["Pet", "Bộ sưu tập", "Chi tiết"]
    assert view.children[0].accent_color == RARITY_COLORS["SSS"]
    stats = profile_stats(user, guild_id=555)
    assert stats["gold"] == 1_500_000
    assert stats["collection"] == (2, 200)
    assert stats["fish"] == 2 and stats["hunt"] == 1
    assert stats["vn_wins"] == 60 and stats["streak"] == 5
    # Chi tiết vẫn đủ số cũ.
    detail = cog.profile_text(_member(9, "Inky"), guild)
    for needle in ("12", "777", "60", "900", "7", "88,000",
                   "5 ngày", "1/5", "Sẵn sàng thu **1**",
                   "2/200", "Pity SSR+ còn **21**", "SSS còn **51**",
                   "Rồng đen huyền thoại", "[SSS]"):
        assert needle in detail, needle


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


def test_profile_pet_button_unpacks_view_and_file():
    """Regression console Pika 2026-12-25: pet_view trả (view, file),
    nút Pet của iyme truyền nguyên tuple vào view= gây TypeError."""
    import asyncio
    store = MemoryStore()
    sentinel_view, sentinel_file = object(), object()
    pet_cog = SimpleNamespace(
        pet_view=lambda member, guild: (sentinel_view, sentinel_file))
    bot = SimpleNamespace(
        store=store,
        get_cog=lambda name: pet_cog if name == "PetLife" else None)
    cog = Profile(bot)
    sent = {}

    class Resp:
        def is_done(self):
            return False

        async def defer(self, ephemeral=False):
            sent["deferred"] = ephemeral

    class Followup:
        async def send(self, *args, **kwargs):
            sent.update(kwargs)

    interaction = SimpleNamespace(
        guild=None, user=_member(7), response=Resp(),
        followup=Followup())
    asyncio.run(cog.button(interaction, "pet"))
    assert sent["view"] is sentinel_view
    assert sent["file"] is sentinel_file
    assert sent["ephemeral"] is True
