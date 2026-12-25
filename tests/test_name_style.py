"""Display Name Style Medieval xanh băng: payload/quyền/marker/join."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).parent.parent))

from inky.bot import NAME_STYLE_PAYLOAD, InkyBot


def _guild(gid, change_nickname=True, administrator=False):
    return SimpleNamespace(
        id=gid,
        me=SimpleNamespace(guild_permissions=SimpleNamespace(
            change_nickname=change_nickname,
            administrator=administrator)))


def _bot():
    bot = InkyBot()
    bot.http.request = AsyncMock(return_value={})
    return bot


def test_payload_medieval_xanh_bang():
    assert NAME_STYLE_PAYLOAD == {
        "display_name_font_id": 7,
        "display_name_effect_id": 4,
        "display_name_colors": [9361663],
    }
    bot = _bot()
    result = asyncio.run(bot._apply_name_style(_guild(111)))
    assert result == "ok"
    route, kwargs = bot.http.request.call_args.args[0], \
        bot.http.request.call_args.kwargs
    assert route.method == "PATCH"
    assert route.url.endswith("/guilds/111/members/@me")
    assert kwargs["json"] == NAME_STYLE_PAYLOAD
    assert "nick" not in kwargs["json"]


def test_thieu_quyen_bo_qua_administrator_van_ap():
    bot = _bot()
    assert asyncio.run(bot._apply_name_style(
        _guild(222, change_nickname=False))) == "noperm"
    bot.http.request.assert_not_awaited()
    assert asyncio.run(bot._apply_name_style(
        _guild(333, change_nickname=False,
               administrator=True))) == "ok"
    bot.http.request.assert_awaited_once()


def test_marker_reconnect_khong_goi_trung_va_loi_khong_sap():
    bot = _bot()
    guild = _guild(444)
    asyncio.run(bot._apply_name_styles([guild]))
    asyncio.run(bot._apply_name_styles([guild]))  # on_ready lại
    bot.http.request.assert_awaited_once()

    bot.http.request = AsyncMock(side_effect=RuntimeError("api"))
    assert asyncio.run(bot._apply_name_style(_guild(555))) == "error"
    # Lỗi cũng đánh dấu đã thử: reconnect không gọi lại spam.
    assert asyncio.run(bot._apply_name_style(_guild(555))) == "skip"
    bot.http.request.assert_awaited_once()


def test_guild_join_ap_style_blacklist_bo_qua():
    bot = _bot()
    bot.store = SimpleNamespace(
        get=lambda *a: {"ids": [777]})
    asyncio.run(bot.on_guild_join(_guild(666)))
    bot.http.request.assert_awaited_once()
    asyncio.run(bot.on_guild_join(_guild(777)))
    bot.http.request.assert_awaited_once()  # blacklist: không gọi thêm
