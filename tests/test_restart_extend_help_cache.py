"""Restart không ăn giờ cược + help QR attachment/precompute."""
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



def test_help_qr_attachment_ignores_store_cache():
    # Cache URL Discord cũ trong store không được dùng nữa:
    # HelpView mới luôn attachment PNG nén + file upload.
    store = MemoryStore()
    store.put("meta", "donate_cdn",
              {"url": "https://media.discordapp.net/x/image.png",
               "expires": time.time() + 3600})
    view = HelpView(store=store)
    assert view.donate_source == "upload-attachment"
    assert [f.filename for f in view.donate_files] == [
        "donate_card_640.png"]
    payload = str(view.to_components())
    assert "attachment://donate_card_640.png" in payload
    assert "media.discordapp.net" not in payload
    assert "raw.githubusercontent.com" not in payload


def test_help_category_embed_precomputed_cache():
    botmod._HELP_EMBED_CACHE.clear()
    fake = lambda name, guild=None: f"<:{name}:1>"
    first = help_category_embed("minigame", fake)
    assert help_category_embed("minigame", fake) is first
    # Emoji chưa gắn markup khác: cache riêng, không lọt token.
    plain = help_category_embed("minigame", None)
    assert plain is not first and "{em:" not in plain.description
    botmod._HELP_EMBED_CACHE.clear()
