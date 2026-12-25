"""Restart không ăn giờ cược + help QR cache bền/fetch học URL."""
import asyncio
import time
from types import SimpleNamespace

import inky.bot as botmod
from inky.bot import HelpView, help_category_embed
from inky.common import extend_restart_deadline, restart_notice_text
from inky.store import MemoryStore

NOW = 1_800_000_000.0
STARTED = NOW - 35  # process boot 35s mới online (restart ăn giờ)


def _room(deadline, opened):
    return {"_id": "r1", "status": "open", "deadline": deadline,
            "opened_at": opened, "bets": [{"user_id": 1,
                                           "amount": 10}]}


def test_extend_min_30s_after_restart_ate_betting_time():
    # Mở 40s trước khi process chết, restart ăn hết 45s cược
    # (deadline đã qua 30s lúc online): gia hạn còn tối thiểu
    # 30s, cược đã đặt giữ nguyên.
    store = MemoryStore()
    room = _room(STARTED + 5, STARTED - 40)
    added = extend_restart_deadline(
        store, "taixiu_rooms", room, round_seconds=45,
        now=NOW, process_started=STARTED)
    assert added == 60
    assert room["deadline"] == NOW + 30
    assert room["bets"] == [{"user_id": 1, "amount": 10}]
    assert store.get("taixiu_rooms", "r1")["deadline"] == NOW + 30
    # Thông báo gia hạn gọn kèm timestamp deadline mới.
    room["restart_notice_until"] = time.time() + 12
    room["deadline"] = time.time() + 30.9
    assert "Bot vừa restart, gia hạn cược còn 30 giây" in \
        restart_notice_text(room)


def test_extend_deadline_already_passed_and_boot_cap():
    store = MemoryStore()
    # Deadline qua 10 phút lúc offline, ván chưa khóa: hồi còn
    # tối thiểu 30s (không tặng trọn ván mới).
    room = _room(NOW - 600, NOW - 645)
    extend_restart_deadline(store, "taixiu_rooms", room,
                            round_seconds=45, now=NOW,
                            process_started=STARTED)
    assert room["deadline"] == NOW + 30
    # Mở 5s trước chết (còn 40s khi chết, online còn 5s): cộng
    # boot khôi phục ~40s còn lại, trần round_seconds.
    room2 = _room(STARTED + 40, STARTED - 5)
    room2["_id"] = "r2"
    extend_restart_deadline(store, "taixiu_rooms", room2,
                            round_seconds=45, now=NOW,
                            process_started=STARTED)
    assert room2["deadline"] == NOW + 40


def test_extend_once_per_process_and_not_current_process_room():
    store = MemoryStore()
    room = _room(STARTED + 5, STARTED - 40)
    extend_restart_deadline(store, "taixiu_rooms", room,
                            round_seconds=45, now=NOW,
                            process_started=STARTED)
    deadline = room["deadline"]
    # Reconnect on_ready bắn lại cùng process: không cộng dồn.
    assert extend_restart_deadline(
        store, "taixiu_rooms", room, round_seconds=45,
        now=NOW + 10, process_started=STARTED) == 0
    assert room["deadline"] == deadline
    # Phòng mở trong process này: reconnect không gia hạn.
    fresh = _room(NOW + 20, STARTED + 10)
    fresh["_id"] = "r3"
    assert extend_restart_deadline(
        store, "taixiu_rooms", fresh, round_seconds=45,
        now=NOW, process_started=STARTED) == 0
    assert fresh["deadline"] == NOW + 20
    # Restart nữa (process mới): gia hạn tiếp được.
    assert extend_restart_deadline(
        store, "taixiu_rooms", room, round_seconds=45,
        now=NOW + 40, process_started=NOW + 20) > 0
    assert room["deadline"] >= NOW + 70


def test_lobby_probe_shift_created_at():
    # Lobby ww/spy/ek + bài: deadline suy từ created_at+timeout,
    # gia hạn dịch created_at để còn tối thiểu 30s chờ.
    store = MemoryStore()
    timeout = 120
    lobby = {"_id": "spy:1", "channel_id": 1,
             "created_at": STARTED - 115}
    probe = dict(lobby, deadline=lobby["created_at"] + timeout,
                 opened_at=lobby["created_at"])
    added = extend_restart_deadline(
        store, "lobbies", probe, round_seconds=timeout,
        now=NOW, process_started=STARTED)
    assert added > 0
    assert probe["deadline"] - NOW >= 30


class _Resp:
    def __init__(self, events):
        self.events = events

    def is_done(self):
        return "defer" in self.events

    async def defer(self, **kw):
        self.events.append("defer")


def test_help_qr_cache_fetch_after_edit_and_persistent_store():
    # Edit resource + original_response đều không candidate:
    # learn nền fetch_message tin thật, URL nằm trong component
    # MediaGallery (attachments rỗng), ghi bền store; lần hai
    # cdn-cache, restart (xóa cache bộ nhớ) vẫn dùng store.
    store = MemoryStore()
    botmod._DONATE_CDN.update(url=None, expires=0.0)
    url = ("https://cdn.discordapp.com/attachments/1/2/"
           f"donate_card.png?ex={int(time.time()) + 3600:x}&hm=x")
    media = SimpleNamespace(url=url, proxy_url=None)
    fetched = SimpleNamespace(
        attachments=[],
        components=[SimpleNamespace(children=[SimpleNamespace(
            items=[SimpleNamespace(media=media)])])])
    events = []

    class Resp:
        def is_done(self):
            return any(isinstance(e, tuple) for e in events)

        async def edit_message(self, **kwargs):
            events.append(("edit", kwargs.get("attachments")))
            return SimpleNamespace(resource=SimpleNamespace(
                attachments=[], components=[]))

    async def original_response():
        return SimpleNamespace(attachments=[], components=[])

    async def fetch_message(mid):
        events.append(("fetch", mid))
        return fetched

    def make_inter():
        return SimpleNamespace(
            data={"values": ["home"]}, response=Resp(),
            message=SimpleNamespace(
                id=777, attachments=[], components=[],
                flags=SimpleNamespace(
                    is_components_v2=lambda: True)),
            channel=SimpleNamespace(fetch_message=fetch_message),
            original_response=original_response,
            followup=SimpleNamespace(
                send=lambda *a, **k: asyncio.sleep(0)))

    async def run_once(view):
        await view.items[0].callback(make_inter())
        if botmod._DONATE_LEARN_TASKS:
            await asyncio.gather(*botmod._DONATE_LEARN_TASKS)

    try:
        view = HelpView(store=store)
        assert view.donate_files  # chưa cache: upload lần đầu
        assert view.donate_cache_reason == "store-empty"
        asyncio.run(run_once(view))
        assert ("fetch", 777) in events
        assert botmod._DONATE_CDN["url"] == url
        assert store.get("meta", "donate_cdn")["url"] == url
        assert botmod._DONATE_DIAG["learn"].startswith(
            "learned:component:")
        # Quay home lần hai: cdn-cache, edit không kèm file và
        # không fetch thêm.
        events.clear()
        asyncio.run(run_once(view))
        assert events == [("edit", None)], events
        # Restart: mất cache bộ nhớ, HelpView mới đọc cache bền,
        # callback home vẫn cdn-cache một edit.
        botmod._DONATE_CDN.update(url=None, expires=0.0)
        view2 = HelpView(store=store)
        assert view2.donate_files == []
        assert view2.donate_cache_reason.startswith("store-fresh")
        assert url in str(view2.to_components())
        events.clear()
        asyncio.run(run_once(view2))
        assert events == [("edit", None)], events
    finally:
        botmod._DONATE_CDN.update(url=None, expires=0.0)


def test_donate_cache_diag_miss_reasons():
    # Log diag phải phân biệt store trống / hết hạn / filename
    # lạ / URL chưa resolve, không còn miss im lặng.
    store = MemoryStore()
    botmod._DONATE_CDN.update(url=None, expires=0.0)
    try:
        _image, files, reason = botmod.donate_image_with_reason(store)
        assert files and reason == "store-empty"
        store.put("meta", "donate_cdn",
                  {"url": "https://cdn.discordapp.com/a/"
                          "donate_card.png?ex=1",
                   "expires": time.time() - 30})
        _image, files, reason = botmod.donate_image_with_reason(store)
        assert files and reason.startswith("store-expired:left=-")
        # Attachment tên lạ: không học, diag filename-mismatch.
        assert not botmod._remember_donate_url(SimpleNamespace(
            attachments=[SimpleNamespace(
                filename="anh-la.png",
                url="https://cdn.discordapp.com/a/anh-la.png?ex="
                    f"{int(time.time()) + 3600:x}")],
            components=[]))
        assert botmod._DONATE_DIAG["learn"].startswith(
            "filename-mismatch:anh-la.png")
        # Component attachment:// chưa resolve: diag unresolved.
        assert not botmod._remember_donate_url(SimpleNamespace(
            attachments=[],
            components=[SimpleNamespace(items=[SimpleNamespace(
                media=SimpleNamespace(
                    url="attachment://donate_card.png",
                    proxy_url=None))])]))
        assert botmod._DONATE_DIAG["learn"].startswith(
            "unresolved:component:donate_card.png")
        # Component Discord đổi tên file vẫn học (media duy nhất
        # trong board help là thẻ QR), diag ghi tên thật.
        url = ("https://media.discordapp.net/attachments/1/2/"
               f"image.png?ex={int(time.time()) + 3600:x}")
        assert botmod._remember_donate_url(SimpleNamespace(
            attachments=[],
            components=[SimpleNamespace(items=[SimpleNamespace(
                media=SimpleNamespace(url=url, proxy_url=None))])]))
        assert botmod._DONATE_DIAG["learn"].startswith(
            "learned:component:image.png")
    finally:
        botmod._DONATE_CDN.update(url=None, expires=0.0)


def test_help_category_embed_precomputed_cache():
    botmod._HELP_EMBED_CACHE.clear()
    fake = lambda name, guild=None: f"<:{name}:1>"
    first = help_category_embed("minigame", fake)
    assert help_category_embed("minigame", fake) is first
    # Emoji chưa gắn markup khác: cache riêng, không lọt token.
    plain = help_category_embed("minigame", None)
    assert plain is not first and "{em:" not in plain.description
    botmod._HELP_EMBED_CACHE.clear()
