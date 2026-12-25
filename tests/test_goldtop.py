import asyncio
import time
from types import SimpleNamespace

import inky.cogs_neko as cogs_neko
from inky.cogs_neko import GoldTopButton, Neko, _podium_image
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


def _board_text(view):
    texts = []
    for comp in view.to_components():
        for child in comp.get("components", []):
            if child["type"] == 10:
                texts.append(child["content"])
    return "\n".join(texts)


def test_goldtop_first_page_prev_button_not_negative():
    # Regression 2026-12-25: mở iygoldtop trang 1, nút Trước mang
    # page=-1 -> ValueError template [0-9]+ -> "Có lỗi xảy ra".
    cog, store = make()
    cog.emoji = SimpleNamespace(get=lambda name, guild=None: "")
    for i in range(12):
        u = store.user(100000000000000000 + i)
        u["gold"] = 150361 - i * 1000
        store.save_user(u)
    member = SimpleNamespace(id=1377196723998556271, mention="<@x>",
                             display_name="Lyc")
    view, file = asyncio.run(cog.goldtop_view(member, None, page=0))
    assert file is not None
    assert "Trang 1/2" in _board_text(view)
    prev = [b for b in view.items if b.label == "Trước"][0]
    assert prev.disabled
    assert prev.custom_id.endswith(":prev:0")
    # Constructor tự clamp kể cả caller truyền âm.
    assert GoldTopButton(1, "prev", -1, "Trước").item.custom_id \
        .endswith(":prev:0")


def test_goldtop_dirty_store_and_broken_avatar_name():
    cog, store = make()
    cog.emoji = SimpleNamespace(get=lambda name, guild=None: "")
    base = 100000000000000000
    dirty = [(base, None), (base + 1, "abc"), (base + 2, "1,000"),
             (base + 3, float("nan")), (base + 4, float("inf")),
             (base + 5, 10**30), (base + 6, True)]
    for uid, gold in dirty:
        store.data.setdefault("users", {})[str(uid)] = {
            "_id": str(uid), "gold": gold}
    store.data["users"]["junk"] = {"gold": 999999}  # thiếu _id
    for i in range(10, 22):
        u = store.user(base + i)
        u["gold"] = 50000 - i * 100
        store.save_user(u)

    def fake_member(name, avatar):
        async def read():
            if isinstance(avatar, Exception):
                raise avatar
            return avatar
        return SimpleNamespace(
            display_name=name,
            display_avatar=SimpleNamespace(read=read))
    members = {
        base + 5: fake_member("Tên **dài**\n" + "x" * 90,
                              b"not an image"),
        base + 10: fake_member("", RuntimeError("cdn 404")),
        base + 11: fake_member(None, None),
    }
    guild = SimpleNamespace(get_member=lambda uid: members.get(uid),
                            emojis=[])
    member = SimpleNamespace(id=base + 21, mention="<@x>",
                             display_name="Me")
    view, file = asyncio.run(cog.goldtop_view(member, guild, page=0))
    text = _board_text(view)
    assert file is not None  # avatar hỏng -> chữ cái, podium vẫn ra
    assert "1000000000000000" not in text
    assert "**dài**" not in text  # markdown trong tên đã escape


def test_goldtop_fetch_hang_times_out_and_podium_fallback(monkeypatch):
    cog, store = make()
    cog.emoji = SimpleNamespace(get=lambda name, guild=None: "")

    async def hang(uid):
        await asyncio.sleep(30)
    cog.bot.fetch_user = hang
    for i in range(5):
        u = store.user(100000000000000000 + i)
        u["gold"] = 9000 - i * 100
        store.save_user(u)
    member = SimpleNamespace(id=100000000000000004, mention="<@x>",
                             display_name="Me")
    started = time.monotonic()
    view, file = asyncio.run(cog.goldtop_view(member, None, page=0))
    assert time.monotonic() - started < 6  # timeout 2.5s song song
    assert "Người chơi #" in _board_text(view)
    # Podium ném lỗi -> list container vẫn gửi, file None.
    monkeypatch.setattr(cogs_neko, "_podium_image",
                        lambda top3: (_ for _ in ()).throw(
                            RuntimeError("font hỏng")))
    cog.bot.fetch_user = lambda uid: (_ for _ in ()).throw(
        RuntimeError("gone"))
    view, file = asyncio.run(cog.goldtop_view(member, None, page=0))
    assert file is None
    assert "Đại Gia Đô" in _board_text(view)


def test_podium_name_sanitize_decorative_and_bal_dollar():
    from inky.cogs_neko import _podium_name
    # Tên Fai trang trí từng thành ô tofu trên podium.
    assert _podium_name("꧁☆𝓕𝓪𝓲☆꧂") == "Fai"
    assert _podium_name("★彡[Zena]彡★") == "Zena"
    assert _podium_name("𝒩𝓎𝓂 Bảo Mẫu") == "Nym Bảo Mẫu"
    assert _podium_name("Đặng Văn Đức") == "Đặng Văn Đức"
    assert _podium_name("♡♡♡") == "Người chơi"
    assert _podium_name("あいうえお") == "Người chơi"
    assert _podium_name("") == "Người chơi"
    # Avatar hỏng/không có đều ra vòng chữ cái, podium vẫn PNG.
    for avatar in (None, b"not an image"):
        png = _podium_image([("꧁☆𝓕𝓪𝓲☆꧂", 64567, avatar),
                             ("Zena", 150361, avatar),
                             ("Đặng Văn Đức dài thật là dài", 25800,
                              avatar)])
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
    # Nút Số dư goldtop ephemeral phải có $: "9,488 $".
    cog, store = make()
    cog.emoji = SimpleNamespace(get=lambda name, guild=None: "<:bag:1>")
    user = store.user(7)
    user["gold"] = 9488
    store.save_user(user)
    sent = {}
    async def defer(ephemeral=False):
        sent["deferred"] = ephemeral
    async def send(content, ephemeral=False):
        sent["content"] = content
        sent["ephemeral"] = ephemeral
    interaction = SimpleNamespace(
        user=SimpleNamespace(id=7, mention="<@7>"), guild=None,
        response=SimpleNamespace(is_done=lambda: False, defer=defer),
        followup=SimpleNamespace(send=send))
    asyncio.run(cog.goldtop_action(interaction, 7, "bal", 0))
    assert "9,488 $" in sent["content"]
    assert sent["ephemeral"] is True
