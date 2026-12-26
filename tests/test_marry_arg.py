"""Regression lỗi /marry 26/12: custom_id nút Đồng ý vượt 100 ký tự
với ID 19 số + nhẫn kim cương (Discord 50035). Arg mới phải ngắn,
parse được cả arg cũ trên board còn trong kênh."""
import asyncio
import time
from types import SimpleNamespace

from inky.cogs_pet import (PetButton, PetLife, marry_arg,
                           parse_marry_arg, parse_pet_battle_arg,
                           pet_battle_arg)
from inky.store import MemoryStore

ID19_A = 1234567890123456789
ID19_B = 9876543210987654321


def test_marry_custom_id_under_100_with_19_digit_ids():
    ts = time.time()
    arg = marry_arg(ID19_A, "nhan_kimcuong", ts)
    btn = PetButton(ID19_B, "marryaccept", "Đồng ý", arg=arg)
    assert len(btn.item.custom_id) <= 100
    assert parse_marry_arg(arg, ID19_B) == (
        ID19_A, ID19_B, "nhan_kimcuong", int(ts))
    # Arg cũ vẫn parse đúng
    old = f"{ID19_A}_{ID19_B}_nhan_kimcuong_{int(ts)}"
    assert parse_marry_arg(old, ID19_B) == (
        ID19_A, ID19_B, "nhan_kimcuong", int(ts))
    old_bac = f"{ID19_A}_{ID19_B}_nhan_bac_{int(ts)}"
    assert parse_marry_arg(old_bac, ID19_B)[2] == "nhan_bac"


def test_pet_battle_custom_id_under_100_and_parse():
    ts = time.time()
    arg = pet_battle_arg(ID19_A, 250000, ts)
    btn = PetButton(ID19_B, "petaccept", "Chấp nhận", arg=arg)
    assert len(btn.item.custom_id) <= 100
    assert parse_pet_battle_arg(arg, ID19_B) == (
        ID19_A, ID19_B, 250000, int(ts))
    old = f"{ID19_A}_{ID19_B}_250000_{int(ts)}"
    assert parse_pet_battle_arg(old, ID19_B) == (
        ID19_A, ID19_B, 250000, int(ts))


def test_marry_accept_new_arg_applies_and_charges_ring():
    store = MemoryStore()
    store.save_user({"_id": str(ID19_A), "gold": 200000})
    store.save_user({"_id": str(ID19_B), "gold": 0})
    emoji = SimpleNamespace(get=lambda name, guild=None: f"<:{name}:1>")
    bot = SimpleNamespace(
        store=store, get_cog=lambda n: SimpleNamespace(emoji=emoji))
    cog = PetLife(bot)
    edited = {}

    async def defer(ephemeral=False):
        return None

    async def edit_original_response(**kwargs):
        edited.update(kwargs)

    interaction = SimpleNamespace(
        user=SimpleNamespace(id=ID19_B), guild=None,
        response=SimpleNamespace(is_done=lambda: False, defer=defer),
        edit_original_response=edit_original_response)
    arg = marry_arg(ID19_A, "nhan_kimcuong", time.time())
    asyncio.run(cog._handle_invite(interaction, ID19_B,
                                   "marryaccept", arg))
    proposer = store.user(ID19_A)
    target = store.user(ID19_B)
    assert proposer["gold"] == 100000  # trừ nhẫn kim cương 100.000
    assert str(proposer["marry"]["partner"]) == str(ID19_B)
    assert str(target["marry"]["partner"]) == str(ID19_A)
    assert "Chúc mừng cưới" in str(edited["view"].to_components())
