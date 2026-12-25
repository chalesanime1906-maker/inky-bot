import asyncio
from types import SimpleNamespace

from inky.cogs_neko import Neko, _podium_image
from inky.store import MemoryStore


def make():
    store = MemoryStore()
    bot = SimpleNamespace(store=store, user=SimpleNamespace(id=999000111222333444),
                          get_user=lambda uid: None,
                          get_cog=lambda name: None)
    async def fetch_user(uid):
        raise RuntimeError("gone")
    bot.fetch_user = fetch_user
    cog = Neko.__new__(Neko)
    cog.bot, cog.store = bot, store
    cog.emoji = SimpleNamespace(get=lambda name, guild=None: f"<:{name}:1>")
    return cog, store


def test_goldtop_no_raw_id_podium_pagination_own_rank():
    cog, store = make()
    for i in range(55):
        u = store.user(100000000000000000 + i)
        u["gold"] = 100000 - i * 100
        store.save_user(u)
    bot_u = store.user(999000111222333444); bot_u["gold"] = 999999999
    store.save_user(bot_u)
    junk = store.user(123); junk["gold"] = 888888; store.save_user(junk)
    member = SimpleNamespace(id=100000000000000054, mention="<@x>",
                             display_name="Me")
    view, file = asyncio.run(cog.goldtop_view(member, None, page=4))
    texts = []
    for comp in view.to_components():
        for child in comp.get("components", []):
            if child["type"] == 10:
                texts.append(child["content"])
            for sub in child.get("components", []):
                pass
    text = "\n".join(texts)
    assert "toàn cục" in text
    assert "Người chơi #" in text
    assert "1000000000000000" not in text  # không raw ID dài
    assert "Bạn hạng **55**" in text
    assert "Trang 5/5" in text
    assert file is not None
    assert _podium_image([("A", 100, None), ("B", 90, None),
                          ("C", 80, None)])[:8] == b"\x89PNG\r\n\x1a\n"


def test_no_gold_word_in_user_facing_code():
    import pathlib
    root = pathlib.Path(__file__).parent.parent / "inky"
    for path in root.glob("*.py"):
        text = path.read_text()
        # Chỉ còn tên class nội bộ GoldTopButton
        assert "Gold" not in text.replace("GoldTopButton", ""), path
