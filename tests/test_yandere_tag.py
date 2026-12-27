"""Tag Inky ra câu yandere; reply không tag thì không.

Kou 27/12/2026: thêm mấy trăm câu yandere khi tag Inky, reply
vào tin Inky đừng xem là tag.
"""
import asyncio
import random
from collections import deque
from types import SimpleNamespace

from inky.cogs_moderation import Moderation, explicit_tag, strip_bot_tag
from inky.store import MemoryStore
from inky.yandere_lines import YANDERE_LINES, pick_yandere_line

BOT_ID = 1585208511174938647


def make_cog():
    bot = SimpleNamespace(
        store=MemoryStore(),
        user=SimpleNamespace(id=BOT_ID, bot=True),
        all_commands={"fish": object(), "help": object()})
    return Moderation(bot)


def make_message(content, *, mentions_bot=False, reference=None,
                 author_id=111, channel_id=222):
    sent = {"replies": [], "channel": []}

    async def reply(text, **kwargs):
        sent["replies"].append(text)

    async def send(text, **kwargs):
        sent["channel"].append(text)

    msg = SimpleNamespace(
        content=content,
        author=SimpleNamespace(id=author_id, bot=False,
                               display_name="Kou"),
        guild=SimpleNamespace(id=333),
        channel=SimpleNamespace(id=channel_id, send=send),
        mentions=[SimpleNamespace(id=BOT_ID)] if mentions_bot else [],
        reference=reference,
        reply=reply)
    return msg, sent


def test_bank_at_least_300_unique_lines():
    assert len(YANDERE_LINES) >= 300
    assert len(set(YANDERE_LINES)) == len(YANDERE_LINES)
    assert all(line.strip() for line in YANDERE_LINES)


def test_pick_never_repeats_within_recent_window():
    rng = random.Random(42)
    recent = deque(maxlen=40)
    picked = [pick_yandere_line(rng, recent, "Kou")[0]
              for _ in range(40)]
    assert len(set(picked)) == 40


def test_pick_fills_name_and_neutralises_everyone():
    rng = random.Random(1)
    for _ in range(200):
        _, line = pick_yandere_line(rng, deque(maxlen=40),
                                    "@everyone Kou")
        assert "{name}" not in line
        assert "@everyone" not in line


def test_explicit_tag_detection():
    assert explicit_tag(f"<@{BOT_ID}> ơi", BOT_ID)
    assert explicit_tag(f"<@!{BOT_ID}>", BOT_ID)
    assert not explicit_tag("ơi Inky", BOT_ID)
    assert strip_bot_tag(f"<@{BOT_ID}>  ơi   nè", BOT_ID) == "ơi nè"


def test_empty_tag_gets_yandere_reply():
    cog = make_cog()
    msg, sent = make_message(f"<@{BOT_ID}>", mentions_bot=True)
    asyncio.run(cog.on_message(msg))
    assert len(sent["replies"]) == 1
    assert sent["replies"][0] in [
        line.replace("{name}", "Kou") for line in YANDERE_LINES]


def test_short_playful_tag_gets_yandere_reply():
    cog = make_cog()
    msg, sent = make_message(f"<@{BOT_ID}> ơi cậu đâu rồi",
                             mentions_bot=True)
    asyncio.run(cog.on_message(msg))
    assert len(sent["replies"]) == 1


def test_reply_without_tag_is_not_a_tag():
    # Reply vào tin Inky kèm ping: mentions có bot nhưng content
    # không có markup tag -> không ra câu yandere.
    cog = make_cog()
    reference = SimpleNamespace(
        resolved=SimpleNamespace(
            author=SimpleNamespace(id=BOT_ID, bot=True)))
    msg, sent = make_message("ừ", mentions_bot=True,
                             reference=reference)
    asyncio.run(cog.on_message(msg))
    assert sent["replies"] == []
    assert sent["channel"] == []


def test_tag_with_real_question_keeps_old_path():
    cog = make_cog()
    msg, sent = make_message(
        f"<@{BOT_ID}> làm sao để câu cá vậy Inky?",
        mentions_bot=True)
    asyncio.run(cog.on_message(msg))
    assert sent["replies"] == []


def test_tag_with_prefix_command_does_not_banter():
    cog = make_cog()
    msg, sent = make_message(f"<@{BOT_ID}> iyfish",
                             mentions_bot=True)
    asyncio.run(cog.on_message(msg))
    assert sent["replies"] == []


def test_bot_author_never_triggers():
    cog = make_cog()
    msg, sent = make_message(f"<@{BOT_ID}>", mentions_bot=True)
    msg.author.bot = True
    asyncio.run(cog.on_message(msg))
    assert sent["replies"] == []


def test_consecutive_tags_do_not_repeat_line():
    cog = make_cog()
    replies = []
    for _ in range(30):
        msg, sent = make_message(f"<@{BOT_ID}>", mentions_bot=True)
        asyncio.run(cog.on_message(msg))
        replies.extend(sent["replies"])
    assert len(replies) == 30
    assert len(set(replies)) == 30
