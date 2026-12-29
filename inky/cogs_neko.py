"""Game của Inky copy kiểu Neko, chỉ đổi tên Inky + lệnh slash/`iy`.

Tài xỉu phòng cược 20 nút đếm ngược 45s, daily/bal text thường,
profile `/me`, nối từ VN/EN, Vua Tiếng Việt `start!`.
Emoji đẹp `yan5_*` trong assets/emoji/: bot tự gắn application emoji
khi khởi động và in đúng cú pháp <:tên:id> / <a:tên:id>.
"""
import asyncio
import io
import math
import os
import random
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import discord
from discord.ext import commands

from . import (cards, config, fishing_data, gacha_data,
               neko_logic as nk, noi_tu, util)
from .common import (BoardView, CasinoDetailButton, _btn_emoji,
                     ack_interaction, board_kwargs, casino_rows,
                     casino_summary_embed, casino_summary_view,
                     claim_response, embed, find_channel,
                     extend_restart_deadline, reply_ephemeral,
                     restart_notice_text, send_room_summary,
                     text_board, resolve_prefix_command)

EMOJI_FALLBACK = {name: "" for name in (
    "yan8_gold", "yan12_ticket", "yan12_bag", "yan10_tick", "yan10_cross", "yan12_loading", "yan13_dice", "yan14_baucua_roll", "yan15_coin_head", "yan15_coin_tail", "yan15_coin_spin", "yan5_dice", "yan5_trophy", "yan5_calendar", "yan5_heart", "yan12_nai", "yan12_bau", "yan12_ga", "yan12_ca", "yan12_cua", "yan12_tom", "yan5_cherry", "yan5_lemon", "yan5_bell", "yan5_star", "yan5_gem", "yan5_seedling", "yan5_wheat", "yan5_carrot", "yan5_corn", "yan5_rod", "yan5_fish", "yan5_shark", "yan5_wolf", "yan5_spy", "yan5_bomb", "yan5_coin", "yan5_sword", "yan5_shield", "yan5_moon", "yan5_sun",
    "yan16_lixi", "yan16_nohu", "yan16_bc", "yan16_bc1",
    "yan16_back_card")}
EMOJI_FALLBACK.update({f"yan12_dice{i}": "" for i in range(1, 7)})
EMOJI_FALLBACK.update({f"yan17_num{d}": "" for d in range(10)})
EMOJI_FALLBACK.update({
    "yan18_rocket": "🚀", "yan18_boom": "💥", "yan18_cards": "🂠",
    "yan18_ball": "🔴", "yan18_chip": "🎡", "yan18_horse": "🐎",
    "yan18_coin_red": "🔴", "yan18_coin_white": "⚪",
    "yan19_work": "👨‍🍳", "yan19_thief": "🥷", "yan19_police": "🚨",
    "yan19_ninja": "🥷", "yan19_deer": "🦌", "yan19_rabbit": "🐇",
    "yan19_pickaxe": "⛏️", "yan19_chest": "🧰", "yan19_wheel": "🎡",
    "yan20_lua": "🌾", "yan20_carot": "🥕", "yan20_ngo": "🌽",
    "yan20_bi": "🎃", "yan20_go_thuong": "🌳", "yan20_go_soi": "🪵",
    "yan20_carot_vang": "🥕", "yan20_go_than": "🌸",
    "yan20_soil": "🟫", "yan20_sprout": "🌱", "yan20_ripe": "✨",
    "yan20_wilt": "🥀", "yan20_seed": "🌰", "yan20_sow": "🌱",
    "yan20_basket": "🧺", "yan20_water": "💧", "yan20_fert": "🧪",
    "yan20_shop": "🛒", "yan20_ticket": "🎟️",
    "yan21_trophy": "🏆", "yan21_crown": "👑",
    "yan21_confetti": "🎉",
    "yan22_x": "❌", "yan22_o": "⭕", "yan22_empty": "·",
    "yan22_vs": "⚔️", "yan22_flag": "🏳️",
    "yan23_dealer": "🎩", "yan23_table": "🎲",
    "yan23_chip": "🪙", "yan23_chipstack": "🪙",
    "yan24_cage": "🎱", "yan24_ticket": "🎟️",
    "yan24_box": "🗳️", "yan26_hand": "", "yan27_hit": ""})
ANIMATED_EMOJI = {"yan8_gold", "yan12_loading", "yan13_dice", "yan14_baucua_roll", "yan15_coin_spin", "yan12_cua", "yan12_ga",
                  "yan10_tick", "yan10_cross", "yan5_coin",
                  "yan16_bc", "yan16_bc1",
                  *(f"yan17_num{d}" for d in range(10)),
                  "yan18_rocket", "yan18_boom", "yan18_cards",
                  "yan18_ball", "yan18_horse",
                  "yan18_coin_red", "yan18_coin_white",
                  "yan19_work", "yan19_thief", "yan19_police",
                  "yan19_ninja", "yan19_deer", "yan19_rabbit",
                  "yan19_pickaxe", "yan19_chest", "yan19_wheel",
                  "yan20_carot", "yan20_go_than", "yan20_sprout",
                  "yan20_ripe", "yan20_water", "yan20_shop",
                  "yan21_trophy", "yan21_crown", "yan21_confetti",
                  "yan22_flag", "yan24_cage", "yan24_ticket",
                  "yan24_box"}
# Gacha động vật yan25_*: fallback ❓ (không emoji unicode mặc định
# cho thẻ), gif thì animated.
EMOJI_FALLBACK.update({f"yan25_{slug}": ""
                       for slug, _n, _r, _e in gacha_data.ANIMALS})
EMOJI_FALLBACK.update({f"yan30_{slug}": "" for slug in
                       list(gacha_data.REPLACED)
                       + [a[0] for a in gacha_data.NEW_ANIMALS]})
ANIMATED_EMOJI.update(f"yan25_{slug}"
                      for slug, _n, _r, ext in gacha_data.ANIMALS
                      if ext == "gif")
# Câu cá yan28_*: 320 loài + icon UI, fallback rỗng (board tự dùng
# emoji họ cùng hình dáng khi loài chưa gắn xong).
EMOJI_FALLBACK.update({sp["emoji"]: ""
                       for sp in fishing_data.SPECIES.values()})
EMOJI_FALLBACK.update({f"yan28_ui_{n}": u for n, u in {
    "rod": "", "bait": "", "bag": "🎒", "bucket": "🪣",
    "basket": "🧺", "compass": "🧭", "sun": "☀️", "cloud": "☁️",
    "rainbow": "🌈", "anchor": "⚓", "wave": "🌊",
    "sparkles": "✨", "star": "⭐", "crown": "👑", "gem": "💎",
    "coral": "🪸", "hook": "🪝", "coin": "🪙"}.items()})
try:
    from . import hunt_data as _hunt_data
    EMOJI_FALLBACK.update({sp["emoji"]: ""
                           for sp in _hunt_data.SPECIES.values()})
    EMOJI_FALLBACK.update({f"yan29_ui_{n}": u for n, u in {
        "trap": "", "bait": "", "forest": "🌲",
        "tracks": "🐾", "album": "📖", "quest": "🎯",
        "crown": "👑", "bag": "🎒", "compass": "🧭",
        "sparkles": "✨", "leaf": "🍀", "moon": "🌙"}.items()})
except Exception:
    pass
try:
    from . import earn_data as _earn_data
    _yan31_fb = {
        "tea": "🧋", "delivery": "🛵", "mechanic": "🔧",
        "streamer": "🎙️", "chef": "👨‍🍳", "artist": "🎨",
        "drink": "🥤", "coder": "💻", "wheel": "🎡",
        "trophy": "🏆", "medal1": "🥇", "medal2": "🥈",
        "medal3": "🥉", "bag": "🎒", "clock": "🕐",
        "calendar": "📅", "star": "⭐", "sparkles": "✨",
        "party": "🎉", "briefcase": "💼", "moon": "🌙",
        "fire": "🔥", "check": "🏁", "refresh": "🔄"}
    EMOJI_FALLBACK.update({f"yan31_{n}": _yan31_fb.get(n, "⭐")
                           for n in _earn_data.ICONS})
except Exception:
    pass
_EMOJI_DIR = Path(__file__).parent / "assets" / "emoji"
# Icon tiền/túi dùng khắp board: fallback tạm khi chưa attach,
# custom gắn xong tự thay, không để trống cạnh số $.
# Nhẫn/quà kết hôn yan32_*: emoji nhẫn thật 3 bậc + hoa/socola/
# teddy; fallback rỗng (gắn ngay lúc load, không bulk) để dòng
# nhẫn không lọt unicode ✨👑💎 sai chủ thể.
EMOJI_FALLBACK.update({name: "" for name in (
    "yan32_ring_silver", "yan32_ring_gold", "yan32_ring_diamond",
    "yan32_rose", "yan32_chocolate", "yan32_teddy",
    # Tù và gọi boss: Fluent Postal horn đúng hình kèn/tù và,
    # thay yan31_fire lửa sai chủ thể; gắn ngay lúc load.
    "yan33_bosshorn")})
# Cần/bẫy từng bậc yan35_*: cần chéo đậm nền/viền theo bậc, bẫy
# silhouette riêng (giỏ gỗ/lồng thanh sắt/lưới thép/khung vàng/
# pha lê trong) đọc rõ ở 20px trong select; mồi yan34_* đúng chủ
# thể. Gắn ngay lúc load; fallback RỖNG để unicode 🎣🪱🦐🪤🍃🍯
# 🥩🍄 không bao giờ lọt ra board kể cả lúc chờ attach.
EMOJI_FALLBACK.update(
    {r["emoji"]: "" for r in fishing_data.RODS.values()})
EMOJI_FALLBACK.update(
    {b["emoji"]: "" for b in fishing_data.BAITS.values()})
try:
    EMOJI_FALLBACK.update(
        {t["emoji"]: "" for t in _hunt_data.TRAPS.values()})
    EMOJI_FALLBACK.update(
        {b["emoji"]: "" for b in _hunt_data.BAITS.values()})
except Exception:
    pass
# Cây chín thật (bông lúa vàng) thay yan20_ripe vốn là sparkles;
# tên mới yan35_ripe vì tên cũ đã gắn sparkles trên Discord.
EMOJI_FALLBACK.update({"yan35_ripe": "🌾"})
# Lịch sử chat quản trị yan36_*: Fluent Emoji 3D đúng chủ thể
# (thư tình/sách mở/memo/bút chì/kẹp giấy/liên kết/bong bóng
# chat/ghim), fallback RỖNG để unicode không lọt thẻ thông báo;
# không thuộc _BULK_PREFIXES nên gắn ngay lúc load.
EMOJI_FALLBACK.update({name: "" for name in (
    "yan36_love_letter", "yan36_open_book", "yan36_memo",
    "yan36_pencil", "yan36_paperclip", "yan36_link",
    "yan36_speech", "yan36_pin")})
EMOJI_FALLBACK.update({"yan8_gold": "💸", "yan12_bag": "🎒",
                       "yan12_ticket": "🎟️"})
_BULK_PREFIXES = ("yan28_", "yan29_", "yan30_", "yan31_")
BLUE = discord.Color.from_rgb(125, 211, 252)   # sky pastel
PINK = discord.Color.from_rgb(244, 114, 182)   # sakura pastel


class Emoji:
    """Tra emoji theo tên: env ID > application emoji > emoji server > unicode."""

    def __init__(self, bot):
        self.bot = bot
        self.app: dict[str, str] = {}

    async def load(self):
        try:
            for e in await self.bot.fetch_application_emojis():
                self.app[e.name] = str(e)
        except Exception as exc:
            print(f"[inky] Không đọc được application emoji: {exc}")
        if not _EMOJI_DIR.is_dir():
            return
        paths = [p for p in sorted(_EMOJI_DIR.glob("yan*_*.*"))
                 if p.suffix in (".png", ".gif")
                 and p.stem in EMOJI_FALLBACK and p.stem not in self.app]
        # Emoji thường gắn ngay; bộ lớn yan28/29/30 (câu cá/săn thú/
        # việc làm, vài trăm cái) gắn NỀN theo lô ưu tiên khu đầu +
        # loài thường để không chặn bot online. Đã có thì bỏ qua nên
        # restart không gắn trùng.
        # Cần/bẫy/mồi yan35/yan34 + bông lúa gắn TRƯỚC mọi emoji
        # thường khác: board câu/săn mở ngay sau restart đã có
        # icon bậc đang trang bị, không chờ hàng dài phía trước.
        for path in sorted(
                (p for p in paths
                 if not p.stem.startswith(_BULK_PREFIXES)),
                key=lambda p: (0 if p.stem.startswith(
                    ("yan35_", "yan34_")) else 1, p.stem)):
            await self._attach(path)
        bulk = [p for p in paths if p.stem.startswith(_BULK_PREFIXES)]
        if bulk and not getattr(self, "_bulk_task", None):
            self._bulk_task = asyncio.create_task(
                self._attach_bulk(bulk))

    async def _attach(self, path):
        try:
            e = await self.bot.create_application_emoji(
                name=path.stem, image=path.read_bytes())
            self.app[e.name] = str(e)
            return True
        except Exception as exc:
            print(f"[inky] Gắn emoji {path.stem} lỗi: {exc}")
            return False

    async def _attach_bulk(self, paths):
        def priority(path):
            name = path.stem
            # Icon UI/tiêu đề/nút gắn TRƯỚC loài: board mở ngay sau
            # restart đã có icon, loài chờ fallback họ/cũ.
            if "_ui_" in name or name.startswith("yan31_"):
                return (0, 0, 0, 0, name)
            if name.startswith("yan28_"):
                sp = fishing_data.SPECIES.get(name[6:])
                if sp:
                    return (1, fishing_data.ZONE_ORDER.index(sp["zone"]),
                            fishing_data.RARITY_INDEX[sp["rarity"]],
                            sp["variant"], name)
            if name.startswith("yan29_"):
                return (2, 0, 0, 0, name)
            if name.startswith("yan30_"):
                return (3, 0, 0, 0, name)
            return (4, 0, 0, 0, name)
        todo = sorted(paths, key=priority)
        print(f"[inky] Gắn nền {len(todo)} emoji yan28/29/30/31 "
              f"(đang có {len(self.app)} application emoji)...")
        done = 0
        for path in todo:
            if path.stem in self.app:
                continue
            if len(self.app) >= 1950:
                print("[inky] Application emoji gần giới hạn "
                      f"({len(self.app)}), dừng gắn nền; board "
                      "dùng emoji họ thay thế cho phần còn lại.")
                break
            if await self._attach(path):
                done += 1
                if done % 50 == 0:
                    print(f"[inky] Emoji nền: {done}/{len(todo)} "
                          f"(tổng {len(self.app)}).")
            await asyncio.sleep(0.15)
        print(f"[inky] Gắn nền emoji xong: +{done}, "
              f"tổng {len(self.app)} application emoji.")

    def get(self, name: str, guild=None) -> str:
        env_id = os.environ.get(f"EMOJI_{name.upper()}_ID", "").strip()
        if env_id.isdigit():
            prefix = "a" if name in ANIMATED_EMOJI else ""
            return f"<{prefix}:{name}:{env_id}>"
        if name in self.app:
            return self.app[name]
        if guild:
            e = discord.utils.get(getattr(guild, "emojis", None) or [],
                                  name=name)
            if e:
                return str(e)
        return EMOJI_FALLBACK.get(name, "")


RANK_BLUE = discord.Color.from_rgb(0, 168, 255)  # xanh dương sáng kiểu Neko
TX_BLUE = RANK_BLUE  # accent container tài xỉu/bầu cua xanh dương
RANK_GAMES = [
    ("vn", "Nối Từ tiếng Việt", "Hiển thị bảng xếp hạng Nối Từ tiếng Việt"),
    ("en", "Word Chain (tiếng Anh)",
     "Hiển thị bảng xếp hạng Word Chain (tiếng Anh)"),
    ("vua", "Vua Tiếng Việt", "Hiển thị bảng xếp hạng Vua Tiếng Việt"),
    ("ladder", "Đổi Chữ (tiếng Anh)",
     "Hiển thị bảng xếp hạng Đổi Chữ (tiếng Anh)"),
]


def _actual_bot_ids(*sources) -> set[int]:
    """ID user thật của bot từ client/ctx/cog, không dùng application ID.

    Application ID (client_id mời bot) có thể khác bot user ID trong
    store, nên mọi đường rank phải lấy `bot.user.id`/`ctx.me.id` lúc
    chạy. Nhận nhiều nguồn dự phòng: user, me, bot.user, client.user.
    """
    ids = set()
    for source in sources:
        if source is None:
            continue
        # Không lấy source.user: với interaction đó là người bấm select,
        # lấy nhầm sẽ loại chính người chơi khỏi bảng.
        candidates = [getattr(source, "me", None)]
        for attr in ("bot", "client"):
            owner = getattr(source, attr, None)
            candidates += [getattr(owner, "user", None),
                           getattr(owner, "me", None)]
        for candidate in candidates:
            uid = getattr(candidate, "id", None)
            if isinstance(uid, int):
                ids.add(uid)
    return ids


def rank_embed(users, game: str = "vn", guild_id=None,
               exclude_ids=()) -> discord.Embed:
    """Bảng rank kiểu nrank Neko: top 20, dòng '1. <@id> - Wins: X, Total: Y'.

    Không huy chương/bold/phân trang; Vua chỉ Wins không Total;
    chưa có dữ liệu thì danh sách trống gọn. Footer là timestamp.
    `exclude_ids` phải là bot user ID thật truyền từ caller, không
    tự suy từ application ID/config.
    """
    label = next(lbl for key, lbl, _d in RANK_GAMES if key == game)
    lines = []
    rows = nk.ranking_rows(users, game, guild_id=guild_id,
                           exclude_ids=exclude_ids)
    for i, (uid, wins, total) in enumerate(rows, 1):
        line = f"{i}. <@{uid}> - Wins: {wins}"
        if total is not None:
            line += f", Total: {total}"
        lines.append(line)
    return discord.Embed(
        title=f"Ranking {label}",
        description="\n".join(lines) or "Chưa có dữ liệu xếp hạng.",
        color=RANK_BLUE, timestamp=datetime.now(timezone.utc))


class RankView(BoardView):
    """Select 4 game ranking trong Container, persistent qua restart.

    custom_id cố định + đăng ký trong setup_hook để select ở tin cũ
    vẫn bấm được sau restart; ai cũng bấm được. Ack defer ngay trước
    khi đọc store/sửa bảng để store chậm không gây timeout 3 giây.
    """

    def __init__(self, cog, author_id: int | None = None, board=None):
        super().__init__(timeout=None)
        self.cog, self.author_id = cog, author_id
        select = discord.ui.Select(
            custom_id="inky_rank_game",
            placeholder="Chọn game ranking để hiển thị",
            options=[discord.SelectOption(label=label, description=desc,
                                          value=key)
                     for key, label, desc in RANK_GAMES])
        select.callback = self._on_select
        self.set_board(board, text=None if board else
                       "## Ranking Nối Từ tiếng Việt",
                       accent=RANK_BLUE, rows=[[select]])

    async def _on_select(self, interaction: discord.Interaction):
        if not await ack_interaction(interaction):
            return  # dispatch đôi: không đọc store/render lần hai
        if interaction.guild_id is None:
            return await interaction.edit_original_response(
                **board_kwargs(text_board(
                    "Bảng rank tính riêng từng server, "
                    "cậu dùng `iyrank` trong server nhé.",
                    accent=RANK_BLUE)))
        game = interaction.data["values"][0]
        bot_ids = _actual_bot_ids(interaction, self.cog)
        self.set_board(rank_embed(self.cog.store.list_all("users"), game,
                                  guild_id=interaction.guild_id,
                                  exclude_ids=bot_ids))
        await interaction.edit_original_response(**board_kwargs(self))


class BetModal(discord.ui.Modal):
    """Modal nhập $ khi bấm một nút cược tài xỉu."""

    def __init__(self, cog, room_id: str, choice: str):
        super().__init__(title=f"Cược {nk.CHOICE_LABELS[choice]}")
        self.cog, self.room_id, self.choice = cog, room_id, choice
        self.amount = discord.ui.TextInput(
            label="Số $ muốn cược",
            placeholder=f"Tối đa {nk.TAIXIU_MAX_BET:,} $",
            max_length=9, required=True)
        self.add_item(self.amount)

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.place_bet(interaction, self.room_id, self.choice,
                                 self.amount.value)


class TaiXiuBetButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_taixiu_bet:(?P<room>[A-Za-z0-9_-]+):"
                 r"(?P<choice>tai|xiu|chan|le|so\d+)"):
    """Nút cược tài xỉu board mới: room_id nằm trong custom_id nên
    callback mở modal NGAY, không đọc store/tìm phòng theo
    message_id trước (đọc store + bot bận ghi JSON từng làm quá
    3 giây -> "không phản hồi kịp thời", người chơi không cược
    được). Phòng khóa/hết hạn kiểm lúc submit modal, báo ephemeral
    rõ. Sống qua restart, board cũ custom_id inky_taixiu:<cửa>
    vẫn do TaiXiuView persistent bên dưới nhận."""

    def __init__(self, room_id, choice, label, style, disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, disabled=disabled,
            custom_id=f"inky_taixiu_bet:{room_id}:{choice}"))
        self.room_id, self.choice = room_id, choice

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["room"], match["choice"], item.label,
                   item.style, item.disabled)

    async def callback(self, interaction):
        async with claim_response(interaction) as claimed:
            if not claimed:
                return
            cog = interaction.client.get_cog("Neko")
            if cog is None:
                return await interaction.response.send_message(
                    "Bot chưa sẵn sàng, bấm lại sau nhé.",
                    ephemeral=True)
            await interaction.response.send_modal(
                BetModal(cog, self.room_id, self.choice))


class TaiXiuLegacyBetButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_taixiu:(?P<choice>tai|xiu|chan|le|so\d+)"):
    """Nút cược board tài xỉu CŨ (custom_id không room_id) sau
    restart: DynamicItem dispatch không phụ thuộc view đã gửi
    trong process cũ. Ván còn mở -> modal; ván đã chốt/khóa ->
    ephemeral rõ "ván đã kết thúc" thay interaction failed."""

    def __init__(self, choice, label="Cược", style=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style or discord.ButtonStyle.primary,
            disabled=disabled, custom_id=f"inky_taixiu:{choice}"))
        self.choice = choice

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["choice"], item.label, item.style,
                   item.disabled)

    async def callback(self, interaction):
        async with claim_response(interaction) as claimed:
            if not claimed:
                return
            cog = interaction.client.get_cog("Neko")
            room = cog.room_by_message(interaction.message.id) \
                if cog and interaction.message else None
            if not room or room.get("status") != "open" \
                    or time.time() >= room["deadline"]:
                return await interaction.response.send_message(
                    "Ván tài xỉu này đã kết thúc/khóa cược rồi, "
                    "chưa trừ đồng nào. Bấm **Mở ván mới** dưới "
                    "tổng kết hoặc gõ `iytaixiu` nhé.",
                    ephemeral=True)
            await interaction.response.send_modal(
                BetModal(cog, room["_id"], self.choice))


class TaiXiuView(BoardView):
    """20 nút TRONG Container: Xỉu/Tài/Chẵn/Lẻ + Số 3–18 xếp đều
    hàng như Neko. Đếm ngược + xúc xắc lăn ở tin riêng ngoài bảng.
    Persistent qua restart (custom_id cố định)."""

    def __init__(self, cog, disabled: bool = False, board=None,
                 room_id=None):
        super().__init__(timeout=None)
        self.cog = cog
        styles = {"xiu": discord.ButtonStyle.success,
                  "tai": discord.ButtonStyle.success,
                  "chan": discord.ButtonStyle.danger,
                  "le": discord.ButtonStyle.danger}
        # Khoảng Tài/Xỉu ghi trong nội dung bảng; nút rút gọn để
        # hàng đầu 4 nút vừa mobile, số chia đều 4 nút/hàng.
        labels = {"xiu": "Xỉu", "tai": "Tài",
                  "chan": "Chẵn", "le": "Lẻ"}
        # Hàng: 1) Xỉu/Tài/Chẵn/Lẻ 2) Số 3-6 3) Số 7-10
        # 4) Số 11-14 5) Số 15-18 — không hàng lẻ rớt trên mobile.
        rows = {"xiu": 0, "tai": 0, "chan": 0, "le": 0,
                **{f"so{n}": 1 + (n - 3) // 4 for n in range(3, 19)}}
        grouped = [[] for _ in range(6)]
        for choice in nk.TAIXIU_CHOICES:
            label = labels.get(choice) or \
                f"Số {choice.removeprefix('so')}"
            style = styles.get(choice, discord.ButtonStyle.primary)
            if room_id:
                # Board mới: DynamicItem mang room_id, modal ngay.
                button = TaiXiuBetButton(room_id, choice, label,
                                         style, disabled=disabled)
                button.item.row = rows[choice]
            else:
                # Mẫu persistent cho board cũ inky_taixiu:<cửa>:
                # phải tìm phòng theo message_id mới mở modal.
                button = discord.ui.Button(
                    label=label, style=style,
                    custom_id=f"inky_taixiu:{choice}",
                    row=rows[choice], disabled=disabled)
                button.callback = self._make_callback(choice)
            grouped[rows[choice]].append(button)
        # Tỉ lệ/lưu ý dài vào nút Chi tiết ephemeral, board gọn.
        # Không set row=5: discord.py chỉ cho row 0-4, thứ tự
        # hàng do grouped quyết định trong LayoutView.
        grouped[5].append(CasinoDetailButton("taixiu",
                                             disabled=disabled))
        self.set_board(board, text=None if board else
                       "# 🎲 Tài Xỉu Inky - Nhà cái Châu Á",
                       accent=TX_BLUE, rows=grouped)

    def _make_callback(self, choice):
        async def callback(interaction: discord.Interaction):
            # Claim đồng bộ trước đọc store: dispatch trùng dừng
            # im lặng, không send_modal hai lần.
            async with claim_response(interaction) as claimed:
                if not claimed:
                    return
                room = self.cog.room_by_message(
                    interaction.message.id)
                if not room or room.get("status") != "open" \
                        or time.time() >= room["deadline"]:
                    return await interaction.response.send_message(
                        "Phòng này khóa cược rồi.", ephemeral=True)
                await interaction.response.send_modal(
                    BetModal(self.cog, room["_id"], choice))
        return callback


class GoldTopButton(discord.ui.DynamicItem[discord.ui.Button],
                    template=r"inky_goldtop:(?P<uid>[0-9]+):"
                             r"(?P<action>prev|next|refresh|bal):"
                             r"(?P<page>[0-9]+)"):
    """Nút phân trang/làm mới/số dư bảng Đại gia Đô, persistent."""

    def __init__(self, uid, action, page, label, emoji=None,
                 disabled=False):
        # Trang đầu nút Trước từng mang page=-1, template [0-9]+
        # ném ValueError làm iygoldtop lỗi ngay lần mở đầu.
        page = max(0, int(page))
        super().__init__(discord.ui.Button(
            label=label, emoji=_btn_emoji(emoji),
            style=discord.ButtonStyle.secondary,
            custom_id=f"inky_goldtop:{uid}:{action}:{page}",
            disabled=disabled))
        self.uid, self.action, self.page = int(uid), action, page

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]), match["action"],
                   int(match["page"]), item.label)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Neko")
        if cog:
            await cog.goldtop_action(interaction, self.uid,
                                     self.action, self.page)


NEKO_DYNAMIC_ITEMS = (GoldTopButton, TaiXiuBetButton,
                      TaiXiuLegacyBetButton)


def _podium_name(name):
    """Tên vẽ lên ảnh podium: bỏ ký tự trang trí font không có
    glyph (꧁☆𝓕𝓪𝓲☆꧂ -> Fai) thay vì ô tofu. NFKC đổi chữ fancy
    (𝓕->F, Ｆ->F), giữ chữ/số/dấu tiếng Việt + ._-\' cơ bản,
    bỏ symbol/emoji/ký tự điều khiển. Rỗng -> "Người chơi"."""
    import unicodedata
    text = unicodedata.normalize("NFKC", str(name or ""))
    # Coverage thật của font podium: ký tự là "chữ" nhưng font
    # không có glyph (彡, kana, hangul...) mask rỗng -> bỏ, tránh
    # ô tofu/khoảng trắng lạ. Dấu tổ hợp Mn mask có hình, giữ.
    probe = None
    try:
        from PIL import ImageFont
        probe = ImageFont.truetype(
            str(Path(__file__).parent / "assets" / "fonts"
                / "BeVietnamPro-Bold.ttf"), 25)
    except Exception:
        probe = None
    kept = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat[0] in "LMN" or ch in "._-\'":
            if probe is not None and probe.getmask(ch).size[1] == 0:
                continue
            kept.append(ch)
        elif cat == "Zs":
            kept.append(" ")
    cleaned = " ".join("".join(kept).split()).strip(" ._-\'")
    return cleaned or "Người chơi"


def _podium_image(top3):
    """Ảnh podium top3 PIL: avatar tròn + huy chương yan31_medal* +
    tên/$. top3 = [(tên, gold, avatar_bytes|None)].
    Avatar fetch được thì hiện avatar; không có/hỏng thì vòng chữ
    cái đầu của tên đã sanitize, nhất quán mọi trường hợp."""
    import io as _io
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    img = Image.new("RGB", (900, 500), (24, 28, 42))
    d = ImageDraw.Draw(img)
    font_path = Path(__file__).parent / "assets" / "fonts" \
        / "BeVietnamPro-Bold.ttf"
    def font(size):
        try:
            return ImageFont.truetype(str(font_path), size)
        except Exception:
            try:
                return ImageFont.truetype(
                    "/usr/share/fonts/truetype/dejavu/"
                    "DejaVuSans-Bold.ttf", size)
            except Exception:
                return ImageFont.load_default()
    order = [(1, 210, 150), (0, 450, 105), (2, 690, 185)]
    colors = {0: (250, 204, 21), 1: (203, 213, 225),
              2: (217, 119, 6)}
    for rank, cx, top_y in order:
        if rank >= len(top3):
            continue
        raw_name, gold, avatar = top3[rank]
        name = _podium_name(raw_name)
        try:
            gold = int(gold)
        except (TypeError, ValueError):
            gold = 0
        drew_avatar = False
        if avatar:
            try:
                av = Image.open(_io.BytesIO(avatar)).convert("RGBA")
                av = ImageOps.fit(av, (110, 110))
                mask = Image.new("L", (110, 110), 0)
                ImageDraw.Draw(mask).ellipse([0, 0, 110, 110],
                                             fill=255)
                img.paste(av, (cx - 55, top_y), mask)
                drew_avatar = True
            except Exception:
                drew_avatar = False
        if not drew_avatar:
            d.ellipse([cx - 55, top_y, cx + 55, top_y + 110],
                      fill=(35, 40, 58))
            initial = next((c for c in name if c.isalnum()), "?")
            d.text((cx, top_y + 55), initial.upper(), font=font(44),
                   anchor="mm", fill=colors[rank])
        d.ellipse([cx - 55, top_y, cx + 55, top_y + 110],
                  outline=colors[rank], width=5)
        medal_path = _EMOJI_DIR / f"yan31_medal{rank + 1}.png"
        try:
            if medal_path.exists():
                medal = Image.open(medal_path).convert("RGBA")
                medal.thumbnail((54, 54))
                img.paste(medal, (cx + 28, top_y + 72), medal)
        except Exception:
            pass  # thiếu/hỏng file huy chương không chặn podium
        # Co chữ/cắt ellipsis theo bề ngang thật, không tràn cột.
        label, size = name, 25
        while size > 15 and d.textlength(label, font=font(size)) > 205:
            size -= 2
        while len(label) > 1 and \
                d.textlength(label + "…", font=font(size)) > 205:
            label = label[:-1].rstrip()
        if label != name:
            label += "…"
        d.text((cx, top_y + 138), label, font=font(size),
               anchor="mm", fill=(255, 255, 255))
        d.text((cx, top_y + 168), f"{gold:,} $", font=font(23),
               anchor="mm", fill=colors[rank])
        box_top = top_y + 195
        d.rounded_rectangle([cx - 105, box_top, cx + 105, 488], 14,
                            fill=(35, 40, 58),
                            outline=colors[rank], width=4)
        d.text((cx, (box_top + 488) // 2), str(rank + 1),
               font=font(52), anchor="mm", fill=colors[rank])
    buf = _io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()

_CHANNEL_LINK_RE = re.compile(
    r"(?:https?://)?(?:canary\.|ptb\.)?"
    r"(?:discord\.com|discordapp\.com)/channels/"
    r"(?P<guild>\d{17,20})/(?P<channel>\d{17,20})")
_CHANNEL_MENTION_RE = re.compile(r"<#(?P<channel>\d{17,20})>")
_CHANNEL_ID_RE = re.compile(r"^\d{17,20}$")


def parse_channel_ref(text):
    """Link/mention/ID kênh Discord -> (guild_id|None, channel_id).

    Nhận discord.com + canary/ptb + discordapp.com, mention <#id>
    và ID trần; không khớp trả None."""
    raw = str(text or "").strip()
    match = _CHANNEL_LINK_RE.search(raw)
    if match:
        return int(match.group("guild")), int(match.group("channel"))
    match = _CHANNEL_MENTION_RE.search(raw)
    if match:
        return None, int(match.group("channel"))
    if _CHANNEL_ID_RE.match(raw):
        return None, int(raw)
    return None


def noi_tu_move_word(content):
    """Từ trông như nước nối: đúng 2 âm chữ cái, không lệnh/link.

    Trả từ đã chuẩn hoá hoặc None (chat thường, lệnh iy/ly//,
    link, số, emoji đều bị loại)."""
    word = noi_tu.normalize(content)
    parts = word.split()
    if len(parts) != 2 or not all(p.isalpha() for p in parts):
        return None
    return word


class Neko(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        # Reset ranking gộp cũ -> tách theo guild, đúng một lần có cờ.
        if nk.migrate_ranking_reset(self.store):
            print("[inky] Đã reset bảng rank cũ, từ nay rank riêng từng server.")
        self.emoji = Emoji(bot)
        self._vua: dict[int, dict] = {}
        self._rooms: dict[str, asyncio.Task] = {}
        self._room_open_locks: dict[int, asyncio.Lock] = {}
        self._settling: set[str] = set()  # phòng đang chốt, chống chạy đôi
        self._game_locks: dict[int, asyncio.Lock] = {}
        self._stop_until: dict[int, float] = {}  # chống spam stop! đổi ván
        # Chống spam nhắc sai âm đầu: (kênh, người, âm chờ) -> mốc hết chờ
        self._wrong_start_until: dict[tuple, float] = {}
        # Khóa /goiy theo người + cooldown chống spam nhẹ 2 giây.
        self._goiy_locks: dict[int, asyncio.Lock] = {}
        self._goiy_until: dict[int, float] = {}
        # Serialize đặt cược tài xỉu: hai submit song song cùng
        # đọc room/user rồi ghi đè nhau từng làm mất cược đã trừ $.
        self._bet_lock = asyncio.Lock()
        # Canh kênh nối từ qua DM, chỉ owner: trạng thái lưu bền
        # trong store nên restart xong tự canh tiếp kênh cũ.
        self._watch_lock = asyncio.Lock()
        self._watch_seen_msgs: set[int] = set()
        self._watch = self._load_watch()

    # -- canh kênh nối từ qua DM (chỉ owner) ---------------------------
    _WATCH_COLL = "owner_watch"

    def _load_watch(self):
        try:
            doc = self.store.get(self._WATCH_COLL,
                                 str(nk.BOT_OWNER_ID)) or {}
        except Exception:
            doc = {}
        channel_id = doc.get("channel_id")
        if not channel_id:
            return None
        return {"guild_id": doc.get("guild_id"),
                "channel_id": int(channel_id),
                "used": {noi_tu.normalize(w)
                         for w in doc.get("used") or []
                         if isinstance(w, str)}}

    def _save_watch(self):
        if not self._watch:
            self.store.delete(self._WATCH_COLL, str(nk.BOT_OWNER_ID))
            return
        self.store.put(self._WATCH_COLL, str(nk.BOT_OWNER_ID), {
            "guild_id": self._watch.get("guild_id"),
            "channel_id": self._watch["channel_id"],
            "used": sorted(self._watch["used"])[-500:],
        })

    # -- tiện ích ---------------------------------------------------------
    def _gold(self, guild=None):
        return self.emoji.get("yan8_gold", guild)

    def _user(self, user_id: int) -> dict:
        return self.store.user(user_id)

    def _save(self, user: dict):
        self.store.save_user(user)

    async def _react_mark(self, message, ok: bool):
        """Tick xanh/X đỏ custom động cho nối từ, không unicode mặc định."""
        await self._react(message, "yan10_tick" if ok else "yan10_cross")

    async def _react_en_score(self, message, score: int):
        """Emoji số hồng yan17_* cạnh tick: điểm đua Word Chain của
        người vừa nối đúng (1-9 một emoji, 10 là hai emoji 1 rồi 0)."""
        for digit in str(max(0, int(score))):
            await self._react(message, f"yan17_num{digit}")

    async def _react(self, message, name):
        """Reaction emoji custom đẹp; retry rate-limit, lỗi không chặn thưởng."""
        for attempt in range(4):
            try:
                raw = self.emoji.get(name, message.guild)
                if not raw.startswith("<"):
                    await self.emoji.load()  # app emoji chưa gắn xong
                    raw = self.emoji.get(name, message.guild)
                if not raw.startswith("<"):
                    raise RuntimeError(f"chưa có application emoji {name}")
                await message.add_reaction(discord.PartialEmoji.from_str(raw))
                return
            except Exception as exc:
                if attempt == 3:
                    print(f"[inky] Reaction {name} lỗi: {exc}")
                else:
                    await asyncio.sleep(1.5 * (attempt + 1))

    @commands.Cog.listener()
    async def on_ready(self):
        await self.emoji.load()
        guild = self.bot.get_guild(config.GUILD_ID)
        channel = find_channel(guild, "noitu") if guild else None
        if channel and not self.store.get("games", str(channel.id)):
            await self._open_vn(channel, announce_blocked=False)
        # Phòng tài xỉu dở dang: open đếm tiếp, locked (restart giữa
        # reveal/trả tiền) chốt tiếp ngay, không để kẹt ở đếm ngược 0.
        for room in self.store.list_all("taixiu_rooms"):
            if room.get("settled") and room.get("summary_sent"):
                # Đã chốt + đã (claim) tổng kết: reconnect/on_ready
                # bắn lại không hẹn chốt nữa, chỉ dọn room.
                self.store.delete("taixiu_rooms", room["_id"])
            elif room.get("status") == "open":
                # Restart không ăn giờ cược: còn tối thiểu 30s
                # sau online, đếm ngược báo gia hạn.
                extend_restart_deadline(
                    self.store, "taixiu_rooms", room,
                    round_seconds=nk.TAIXIU_SECONDS)
                self._schedule_room(room["_id"])
            elif room.get("status") == "locked":
                self._schedule_room(room["_id"])

    # -- Daily / bal: text thường kiểu Neko --------------------------------
    @commands.hybrid_command(name="daily", description="Điểm danh nhận $")
    async def daily(self, ctx):
        now = datetime.now(util.TZ)
        user = self._user(ctx.author.id)
        result = nk.claim_daily(user, now.date())
        bag = self.emoji.get("yan12_bag", ctx.guild)
        cal = self.emoji.get("yan5_calendar", ctx.guild)
        load = self.emoji.get("yan12_loading", ctx.guild)
        if result is None:
            tomorrow = (now + timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0)
            left = tomorrow - now
            hours, minutes = divmod(int(left.total_seconds()) // 60, 60)
            return await ctx.send(
                f"{cal} {ctx.author.mention} hôm nay điểm danh rồi "
                f"(chuỗi **{int(user.get('daily_streak', 0))} ngày**).\n"
                f"{load} Lần nhận tiếp theo: sau **{hours} giờ {minutes} phút**.")
        reward, streak = result
        self._save(user)
        await ctx.send(
            f"{bag} {ctx.author.mention} nhận **{reward:,}** "
            f"{self._gold(ctx.guild)}\n"
            f"{cal} Điểm danh: **{streak} ngày**\n"
            f"{load} Lần nhận tiếp theo: **ngày mai**.")

    @commands.hybrid_command(name="bal", description="Xem số dư $",
                             aliases=["gold", "balance", "sodu"])
    async def bal(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        user = self._user(member.id)
        tickets = int(user.get("ticket_neko", user.get("tickets", 0)) or 0)
        await ctx.send(
            f"{self.emoji.get('yan12_bag', ctx.guild)} | "
            f"{member.mention}, bạn hiện có **{nk.gold_of(user):,} $** "
            f"{self._gold(ctx.guild)} và **{tickets:,}** "
            f"{self.emoji.get('yan12_ticket', ctx.guild)} "
            "trong tài khoản của mình.")

    @commands.hybrid_command(name="give", description="Tặng $ cho người khác")
    @discord.app_commands.describe(member="Người nhận $",
                                   amount="Số $ tặng (vd 2000 hoặc 2k)")
    async def give(self, ctx, member: discord.Member, amount: str):
        cross = self.emoji.get("yan10_cross", ctx.guild)
        if member.id == ctx.author.id:
            return await ctx.send(
                f"{cross} Tự tặng mình thì $ vẫn vậy thôi... "
                "chọn người khác nhé.", ephemeral=True)
        if member.bot:
            return await ctx.send(
                f"{cross} Bot không tiêu $ được đâu, tặng người thật nhé.",
                ephemeral=True)
        value = nk.parse_give_amount(amount)
        if value is None:
            return await ctx.send(
                f"{cross} Nhập số $ nguyên nhé, vd `iy give @user 2000`.",
                ephemeral=True)
        sender, receiver = self._user(ctx.author.id), self._user(member.id)
        error = nk.transfer_gold(sender, receiver, value)
        if error:
            return await ctx.send(f"{cross} {error}", ephemeral=True)
        self._save(sender)
        self._save(receiver)
        gold = self._gold(ctx.guild)
        await ctx.send(embed=embed(
            f"{self.emoji.get('yan12_bag', ctx.guild)} Chuyển $",
            f"{ctx.author.mention} tặng {member.mention} "
            f"**{value:,}** {gold} "
            f"{self.emoji.get('yan5_heart', ctx.guild)}",
            fields=[
                (f"{ctx.author.display_name} còn",
                 f"**{nk.gold_of(sender):,}** {gold}", True),
                (f"{member.display_name} có",
                 f"**{nk.gold_of(receiver):,}** {gold}", True),
            ]))

    async def _addmoney_notify(self, ctx, content=None, view=None):
        """Báo riêng cho chủ bot qua DM; DM đóng/lỗi mới hiện tạm
        trong kênh rồi tự xóa sau 5 giây, không để lộ lệnh."""
        try:
            await ctx.author.send(content, view=view)
        except Exception:
            await ctx.send(content, view=view, delete_after=5)

    # Lệnh ẩn của chủ bot: chỉ prefix iyaddmoney / iy addmoney,
    # KHÔNG hybrid nên không có slash, không ghi help, hidden=True.
    # *args để thiếu/thừa tham số cũng vào đây báo DM, không rơi
    # xuống on_command_error hiện công khai trong kênh.
    @commands.command(name="addmoney", hidden=True)
    async def addmoney(self, ctx, *args):
        # Khóa cứng ID chủ bot; người khác gõ thì im lặng hoàn toàn
        # để không lộ là có lệnh này, không cộng đồng nào.
        if ctx.author.id != nk.BOT_OWNER_ID:
            return
        # Đúng chủ bot: xóa ngay tin lệnh khỏi kênh (không có quyền
        # xóa, vd trong DM, thì bỏ qua), mọi xác nhận/lỗi qua DM.
        try:
            await ctx.message.delete()
        except Exception:
            pass
        cross = self.emoji.get("yan10_cross", ctx.guild)
        usage = (f"{cross} Cách dùng: `iyaddmoney @user <số>` hoặc "
                 "`iyaddmoney <id> <số>` (vd `1000`, `1.000`, `1k`, "
                 "`1m`; tối đa 100.000.000/lần).")
        if len(args) != 2:
            return await self._addmoney_notify(ctx, usage)
        nguoidung, sotien = args
        target_id = nk.parse_user_id(nguoidung)
        value = nk.parse_add_money_amount(sotien)
        if target_id is None or value is None:
            return await self._addmoney_notify(ctx, usage)
        # Đọc-cộng-ghi không await ở giữa: một tiến trình bot nên
        # không lệnh nào chen vào giữa làm lệch số dư. Người chưa
        # có record thì store.user tạo record trống rồi lưu luôn.
        receiver = self._user(target_id)
        balance, error = nk.admin_add_gold(receiver, value)
        if error:
            return await self._addmoney_notify(ctx, f"{cross} {error}")
        self._save(receiver)
        gold = self._gold(ctx.guild)
        bag = self.emoji.get("yan12_bag", ctx.guild)
        await self._addmoney_notify(ctx, view=text_board(
            f"# {bag} Thêm $\n"
            f"Đã thêm **{value:,}** {gold} cho <@{target_id}>\n"
            f"Số dư mới: **{balance:,}** {gold}",
            accent=discord.Color.gold()))

    @commands.hybrid_command(name="rank",
                             description="Bảng xếp hạng nối từ / Vua Tiếng Việt")
    async def rank(self, ctx):
        # /rank, iy rank, iyrank đều qua đây: bảng riêng server hiện
        # tại, loại bot user ID thật từ ctx.me/bot.user (không dựa
        # application ID). DM không có guild thì báo dùng trong server.
        if ctx.guild is None:
            return await ctx.send(
                "Bảng rank tính riêng từng server, "
                "cậu dùng `iyrank` trong server nhé.")
        await ctx.send(view=RankView(
            self, board=rank_embed(
                self.store.list_all("users"), "vn",
                guild_id=ctx.guild.id,
                exclude_ids=_actual_bot_ids(ctx, self))))

    @staticmethod
    def _safe_gold(user):
        """Số dư đọc an toàn: record bẩn (None/chuỗi/nan/inf) -> 0,
        không làm sập cả bảng. Không ghi lại, không đụng số dư."""
        try:
            raw = user.get("gold", 0)
            if isinstance(raw, bool):
                return 0
            if isinstance(raw, str):
                raw = raw.replace(",", "").strip()
            value = float(raw)
        except (TypeError, ValueError, AttributeError):
            return 0
        if value != value or value in (float("inf"), float("-inf")):
            return 0
        return int(value)

    def _gold_rows(self):
        """Bảng $ TOÀN CỤC (mọi server chung một kho user):
        loại bot + record rác/ID không hợp lệ/số dư <= 0."""
        bot_ids = set()
        if getattr(self.bot, "user", None):
            bot_ids.add(self.bot.user.id)
        rows = []
        for u in self.store.list_all("users"):
            try:
                uid = int(u["_id"])
            except (TypeError, ValueError, KeyError):
                continue
            gold = self._safe_gold(u)
            if uid in bot_ids or gold <= 0 or uid < 10**15:
                continue
            rows.append((uid, gold))
        rows.sort(key=lambda r: -r[1])
        return rows

    async def _resolve_name(self, uid, guild):
        """Nickname server hiện tại > user toàn cục > fetch > rút gọn.
        Không bao giờ hiện raw ID dài; fetch có timeout ngắn để một
        ID đã rời/không fetch được không treo cả bảng."""
        fallback = f"Người chơi #{str(uid)[-4:]}"
        obj = None
        if guild:
            obj = guild.get_member(uid)
        if obj is None:
            obj = self.bot.get_user(uid)
        if obj is None:
            try:
                obj = await asyncio.wait_for(
                    self.bot.fetch_user(uid), timeout=2.5)
            except Exception:
                return fallback, None
        name = str(getattr(obj, "display_name", "") or "")
        name = " ".join(name.split())[:40].strip()
        return (name or fallback), obj

    async def goldtop_view(self, member, guild=None, page=0):
        rows = self._gold_rows()[:50]
        pages = max(1, (len(rows) + 9) // 10)
        page = max(0, min(page, pages - 1))
        gold_em = self._gold(guild)
        lines = [f"# {self.emoji.get('yan31_trophy', guild)} "
                 f"Đại Gia Đô (toàn cục)"]
        chunk = rows[page * 10:(page + 1) * 10]
        # Resolve tên song song (fetch ID đã rời có timeout 2.5s,
        # chạy tuần tự 10 người từng đủ treo bảng).
        need = list(dict.fromkeys(
            [uid for uid, _g in rows[:3]]
            + [uid for uid, _g in chunk]))
        resolved = dict(zip(need, await asyncio.gather(
            *(self._resolve_name(uid, guild) for uid in need))))
        top3 = []
        for uid, gold in rows[:3]:
            name, obj = resolved[uid]
            avatar = None
            if obj is not None:
                try:
                    avatar = await asyncio.wait_for(
                        obj.display_avatar.read(), timeout=3)
                    if avatar and len(avatar) > 2_000_000:
                        avatar = None
                except Exception:
                    avatar = None
            top3.append((name, gold, avatar))
        medals = ["yan31_medal1", "yan31_medal2", "yan31_medal3"]
        for i, (uid, gold) in enumerate(chunk, page * 10 + 1):
            name = discord.utils.escape_markdown(resolved[uid][0])
            mark = (self.emoji.get(medals[i - 1], guild)
                    if i <= 3 else f"**{i}.**")
            lines.append(f"{mark} **{name}** — **{gold:,} $** {gold_em}")
        if not rows:
            lines.append("Chưa ai có $. Kiếm $ bằng nối từ, "
                         "`iywork`, `iyfish` nhé.")
        own_gold = self._safe_gold(self._user(member.id))
        own_rank = next((i for i, (uid, _g) in enumerate(rows, 1)
                         if uid == member.id), None)
        if own_rank:
            lines.append(f"Bạn hạng **{own_rank}** • "
                         f"**{own_gold:,} $** {gold_em}")
        else:
            all_rows = self._gold_rows()
            rank_all = next((i for i, (uid, _g)
                             in enumerate(all_rows, 1)
                             if uid == member.id), None)
            lines.append(
                f"Bạn hạng **{rank_all}** • **{own_gold:,} $** {gold_em}"
                if rank_all else
                f"Bạn chưa có hạng • **{own_gold:,} $** {gold_em}")
        lines[-1] += f" • Trang {page + 1}/{pages}"
        uid = member.id
        rows_btn = [[
            GoldTopButton(uid, "prev", max(0, page - 1), "Trước",
                          disabled=page <= 0),
            GoldTopButton(uid, "next", min(pages - 1, page + 1),
                          "Sau", disabled=page >= pages - 1),
            GoldTopButton(uid, "refresh", page, "Làm mới",
                          self.emoji.get("yan31_refresh", guild)),
            GoldTopButton(uid, "bal", page, "Số dư",
                          self.emoji.get("yan31_bag", guild)),
        ]]
        # Podium lỗi (avatar/font/file) thì vẫn gửi list container,
        # không để cả lệnh iygoldtop chết theo ảnh.
        file = None
        if top3:
            try:
                file = discord.File(
                    io.BytesIO(_podium_image(top3)),
                    filename="podium.png")
            except Exception as exc:
                print(f"[inky] Podium goldtop lỗi, gửi list: {exc}")
        view = BoardView(timeout=None).set_board(
            text="\n".join(lines),
            accent=discord.Color.from_rgb(250, 204, 21),
            rows=rows_btn, image="podium.png" if file else None)
        return view, file

    async def goldtop_action(self, interaction, uid, action, page):
        if action == "bal":
            await ack_interaction(interaction, ephemeral=True)
            user = self._user(interaction.user.id)
            return await interaction.followup.send(
                f"{self.emoji.get('yan31_bag', interaction.guild)} "
                f"{interaction.user.mention} đang có "
                f"**{self._safe_gold(user):,} $** "
                f"{self._gold(interaction.guild)}.", ephemeral=True)
        await ack_interaction(interaction)
        view, file = await self.goldtop_view(
            interaction.user, interaction.guild, page)
        await interaction.edit_original_response(
            **board_kwargs(view, files=[file] if file else []))

    @commands.hybrid_command(
        name="goldtop",
        description="Bảng xếp hạng Đô toàn cục, podium top 3")
    async def goldtop(self, ctx):
        if ctx.interaction:
            await ctx.defer()
        view, file = await self.goldtop_view(ctx.author, ctx.guild)
        if file:
            await ctx.send(view=view, file=file)
        else:
            await ctx.send(view=view)

    # -- Tài xỉu: phòng cược 20 nút, đếm ngược 45s ---------------------------
    def _active_casino_room(self, channel_id):
        """Phòng tài xỉu/bầu cua chưa chốt xong trong kênh, nếu có.

        Tính cả phòng locked đang reveal/chốt: mở phòng hai lúc đó
        từng cho hai tổng kết liên tiếp trong cùng kênh. Phòng đã
        settled + summary_sent thì dọn luôn, không chặn phòng mới.
        """
        for coll, label in (("taixiu_rooms", "tài xỉu"),
                            ("baucua_rooms", "bầu cua"),
                            ("xocdia_rooms", "xóc đĩa"),
                            ("nhacai_rooms", "tài xỉu nhà cái")):
            for room in self.store.list_all(coll):
                if room.get("channel_id") != channel_id:
                    continue
                if coll != "nhacai_rooms" and room.get("settled") \
                        and room.get("summary_sent"):
                    self.store.delete(coll, room["_id"])
                    continue
                if room.get("status") in ("open", "locked",
                                          "between"):
                    return label, room
        return None, None

    @commands.hybrid_command(name="taixiu",
                             description="Mở phòng tài xỉu cược $")
    async def taixiu(self, ctx):
        async def existing(text):
            # ephemeral chỉ hợp lệ với slash; prefix gửi thường.
            if ctx.interaction:
                await ctx.send(text, ephemeral=True)
            else:
                await ctx.send(text)

        async def prepare():
            if ctx.interaction:
                await ctx.defer()

        await self._open_taixiu(ctx.channel, ctx.guild,
                                send_board=ctx.send,
                                existing=existing, prepare=prepare)

    async def casino_reopen(self, interaction, kind):
        """Nút Mở ván mới dưới tổng kết tài xỉu (DynamicItem).
        CasinoNewButton đã ack defer ngay khi bấm nên mọi trả lời
        sau đó đi followup, không response.send_message nữa."""
        async def existing(text):
            await interaction.followup.send(text, ephemeral=True)

        async def prepare():
            await ack_interaction(interaction)

        await self._open_taixiu(
            interaction.channel, interaction.guild,
            send_board=interaction.followup.send,
            existing=existing, prepare=prepare)

    async def _open_taixiu(self, channel, guild, *, send_board,
                           existing, prepare):
        # Một kênh một phòng casino: khóa theo kênh suốt check+tạo+
        # gửi bảng để lệnh/nút bấm liên tiếp không lọt hai phòng.
        lock = self._room_open_locks.setdefault(channel.id,
                                                asyncio.Lock())
        async with lock:
            label, room = self._active_casino_room(channel.id)
            if room is not None:
                if label == "tài xỉu" and room.get("status") == "open":
                    self._schedule_room(room["_id"])
                left = max(0, int(room.get("deadline", 0) - time.time()))
                link = ""
                if room.get("message_id") and guild:
                    link = (f"\nhttps://discord.com/channels/"
                            f"{guild.id}/{channel.id}/"
                            f"{room['message_id']}")
                text = (f"{self.emoji.get('yan5_dice', guild)} "
                        f"Phòng {label} đang chạy rồi"
                        + (f", còn **{left} giây** để cược"
                           if room.get("status") == "open" and left
                           else ", đang chốt kết quả")
                        + f" ở tin phía trên nhé.{link}")
                return await existing(text)
            await prepare()
            room_id = uuid.uuid4().hex[:10]
            room = {"channel_id": channel.id, "status": "open",
                    "opened_at": time.time(),
                    "deadline": time.time() + nk.TAIXIU_SECONDS,
                    "bets": []}
            self.store.put("taixiu_rooms", room_id, room)
            # Mẫu Neko: nút chọn cửa/số TRONG container; đếm ngược +
            # 3 xúc xắc lăn jumbo ở tin riêng NGOÀI bảng.
            msg = await send_board(view=TaiXiuView(
                self, board=self.taixiu_embed(room, guild),
                room_id=room_id))
            roll = self.emoji.get("yan13_dice", guild)
            countdown = await channel.send(
                f"Đếm ngược: {nk.TAIXIU_SECONDS} giây")
            dice_msg = await channel.send(f"{roll} {roll} {roll}")
            # Đọc lại room (cược có thể đã vào qua nút DynamicItem
            # trong lúc gửi tin phụ) + deadline tính từ lúc board
            # đã lên kênh, không ăn mất giây gửi 3 tin.
            room = self.store.get("taixiu_rooms", room_id) or room
            room.update(message_id=msg.id, countdown_id=countdown.id,
                        dice_id=dice_msg.id,
                        deadline=time.time() + nk.TAIXIU_SECONDS)
            self.store.put("taixiu_rooms", room_id, room)
            self._schedule_room(room_id)

    def taixiu_embed(self, room: dict, guild=None,
                     locked: bool = False) -> discord.Embed:
        """Nội dung container tài xỉu (nút chọn nằm trong khung).

        Đếm ngược + xúc xắc lăn KHÔNG ở đây: tin riêng jumbo ngoài
        bảng như Neko gốc.
        """
        if locked:
            e = discord.Embed(
                title="# 🎲 Tài Xỉu Inky - Đã khóa cược!",
                description="Đã hết 45 giây đặt cược. Đang mở bát "
                            "và tính kết quả...",
                color=TX_BLUE)
            return e
        # Board chính 3 dòng: tỉ lệ/lưu ý đầy đủ ở nút Chi tiết.
        return discord.Embed(
            title="# 🎲 Tài Xỉu Inky - Nhà cái Châu Á",
            description="Chọn cửa bên dưới rồi nhập $ cược • "
                        f"Tối đa **{nk.TAIXIU_MAX_BET:,}** "
                        f"{self._gold(guild)}/cửa\n"
                        "**Tài** 11-18 • **Xỉu** 3-10 • "
                        "**Chẵn/Lẻ** nhận x2 • **Số cụ thể** x11",
            color=TX_BLUE)

    def room_by_message(self, message_id: int) -> dict | None:
        for room in self.store.list_all("taixiu_rooms"):
            if room.get("message_id") == message_id:
                return room
        return None

    async def place_bet(self, interaction: discord.Interaction,
                        room_id: str, choice: str, raw_amount: str):
        # Ack ephemeral NGAY khi submit modal, trước đọc/ghi store
        # (ghi JSON fsync toàn file từng làm modal quá 3 giây ->
        # timeout, tưởng không cược được). Ack False = dispatch
        # trùng, bản đầu đang xử lý, dừng chống trừ tiền đôi.
        if not await ack_interaction(interaction, ephemeral=True):
            return
        async with self._bet_lock:
            room = self.store.get("taixiu_rooms", room_id)
            if not room or room.get("status") != "open" \
                    or time.time() >= room["deadline"]:
                return await reply_ephemeral(
                    interaction, "Ván tài xỉu này đã kết thúc/"
                    "khóa cược rồi, chưa trừ đồng nào. Bấm "
                    "**Mở ván mới** dưới tổng kết hoặc gõ "
                    "`iytaixiu` nhé.")
            user = self._user(interaction.user.id)
            amount, error = nk.parse_bet(raw_amount,
                                         nk.gold_of(user))
            if error:
                return await reply_ephemeral(interaction, error)
            nk.add_gold(user, -amount)
            bets = room.get("bets", [])
            for bet in bets:
                if bet["user_id"] == interaction.user.id \
                        and bet["choice"] == choice:
                    bet["amount"] += amount
                    break
            else:
                bets.append({"user_id": interaction.user.id,
                             "choice": choice, "amount": amount})
            room["bets"] = bets
            # Trừ $ + ghi cược một lần persist: crash giữa chừng
            # không mất cược đã trừ tiền.
            self.store.put_many([
                ("users", str(interaction.user.id), user),
                ("taixiu_rooms", room_id, room)])
            balance = nk.gold_of(user)
        await reply_ephemeral(
            interaction,
            f"{self.emoji.get('yan10_tick', interaction.guild)} Đã cược "
            f"**{amount:,}** {self._gold(interaction.guild)} vào "
            f"**{nk.CHOICE_LABELS[choice]}**. Số dư còn "
            f"**{balance:,}** $.")

    def _schedule_room(self, room_id: str):
        if room_id not in self._rooms or self._rooms[room_id].done():
            self._rooms[room_id] = asyncio.create_task(
                self._room_countdown(room_id))

    async def _ensure_room_msgs(self, room, channel):
        """Đảm bảo đủ 2 tin ngoài bảng: đếm ngược + xúc xắc jumbo.

        Phòng tạo ở bản embed cũ (chưa có 2 tin này) hoặc tin bị xóa
        thì gửi bù và lưu ID, restart giữa ván vẫn đếm/lộ tiếp đúng
        tin cũ. Trả (countdown_msg, dice_msg), phần tử có thể None.
        """
        found = {}
        for key in ("countdown_id", "dice_id"):
            msg = None
            if room.get(key):
                try:
                    msg = await channel.fetch_message(room[key])
                except discord.HTTPException:
                    msg = None
            found[key] = msg
        left = max(0, int(room.get("deadline", 0) - time.time()))
        if found["countdown_id"] is None:
            found["countdown_id"] = await channel.send(
                f"Đếm ngược: {left} giây")
            room["countdown_id"] = found["countdown_id"].id
        if found["dice_id"] is None:
            roll = self.emoji.get("yan13_dice", channel.guild)
            found["dice_id"] = await channel.send(f"{roll} {roll} {roll}")
            room["dice_id"] = found["dice_id"].id
        return found["countdown_id"], found["dice_id"]

    async def _room_countdown(self, room_id: str):
        room = self.store.get("taixiu_rooms", room_id)
        if not room:
            return
        if room.get("status") == "locked":
            # Restart giữa reveal/trả tiền: chốt tiếp từ dice/cờ đã lưu.
            await self._lock_and_roll(room_id)
            return
        if room.get("status") != "open":
            return
        channel = self.bot.get_channel(room["channel_id"])
        countdown_msg = None
        if channel is not None:
            countdown_msg, _dice = await self._ensure_room_msgs(
                room, channel)
            self.store.put("taixiu_rooms", room_id, room)
            notice = restart_notice_text(room)
            if notice and countdown_msg is not None:
                try:
                    await countdown_msg.edit(content=notice)
                except discord.HTTPException:
                    pass

        async def tick(mark):
            # Sửa tin "Đếm ngược: N giây" NGOÀI container; tin xúc
            # xắc jumbo giữ nguyên cho GIF lăn, không đụng container.
            nonlocal countdown_msg
            current = self.store.get("taixiu_rooms", room_id)
            if not current or current.get("status") != "open":
                return False
            channel = self.bot.get_channel(current["channel_id"])
            if not channel:
                return True
            try:
                if countdown_msg is None:
                    countdown_msg, _d = await self._ensure_room_msgs(
                        current, channel)
                    self.store.put("taixiu_rooms", room_id, current)
                notice = restart_notice_text(current)
                await countdown_msg.edit(content=(
                    f"{notice}\nĐếm ngược: {mark} giây" if notice
                    else f"Đếm ngược: {mark} giây"))
            except discord.HTTPException:
                countdown_msg = None  # bỏ nhịp này, mốc sau thử lại
            return True

        # 5 giây/mốc tới 15, rồi 10, 9, ..., 1 từng giây.
        await util.countdown_ticks(room["deadline"], nk.TAIXIU_SECONDS,
                                   tick)
        room = self.store.get("taixiu_rooms", room_id)
        if not room or room.get("status") not in ("open", "locked"):
            return
        wait = room["deadline"] - time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        await self._lock_and_roll(room_id)

    async def _edit_room(self, room: dict, channel=None):
        """Khóa cược: container đổi tiêu đề + disable nút trong khung.

        Tin phòng cũ dạng embed thường cũng chuyển sang container ở
        lần sửa này (gỡ content/embed cũ).
        """
        channel = channel or self.bot.get_channel(room["channel_id"])
        if not channel or not room.get("message_id"):
            return None
        try:
            msg = await channel.fetch_message(room["message_id"])
            await msg.edit(**board_kwargs(TaiXiuView(
                self, disabled=True, room_id=room.get("_id"),
                board=self.taixiu_embed(room, channel.guild,
                                        locked=True))))
            return msg
        except discord.HTTPException:
            return None

    async def _lock_and_roll(self, room_id: str):
        """Khóa + chốt ván, idempotent qua restart ở mọi mốc.

        Mốc bền trong store: status=locked + dice lưu TRƯỚC reveal;
        từng cược có cờ paid (xem taixiu_result_text); payout_done +
        result_text lưu sau khi trả xong; summary_sent sau khi gửi
        tổng kết. Restart giữa chừng: on_ready gọi lại hàm này, dice
        cũ dùng lại, cược paid không trả đôi, tổng kết chưa gửi thì
        gửi, xong mới xóa room.
        """
        if room_id in self._settling:
            return
        self._settling.add(room_id)
        try:
            room = self.store.get("taixiu_rooms", room_id)
            if not room or room.get("status") not in ("open", "locked"):
                return
            if room.get("settled") and room.get("summary_sent"):
                self.store.delete("taixiu_rooms", room_id)
                self._rooms.pop(room_id, None)
                return
            channel = self.bot.get_channel(room["channel_id"])
            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(
                        room["channel_id"])
                except discord.HTTPException:
                    return  # giữ room, on_ready lần sau chốt tiếp
            fresh = room.get("status") == "open"
            dice = room.get("dice") or [random.randint(1, 6)
                                         for _ in range(3)]
            room.update(status="locked", dice=dice)
            self.store.put("taixiu_rooms", room_id, room)
            await self._edit_room(room, channel)
            countdown_msg, dice_msg = await self._ensure_room_msgs(
                room, channel)
            self.store.put("taixiu_rooms", room_id, room)
            try:
                await countdown_msg.edit(content="Đếm ngược: 0 giây")
            except discord.HTTPException:
                pass
            if fresh:
                await asyncio.sleep(1)
            if room.get("payout_done") and room.get("result_text"):
                result = room["result_text"]
            else:
                result = self.taixiu_result_text(room, dice,
                                                 channel.guild)
                room = self.store.get("taixiu_rooms", room_id) or room
                room.update(payout_done=True, settled=True,
                            result_text=result)
                self.store.put("taixiu_rooms", room_id, room)
            faces = [self.emoji.get(f"yan12_dice{d}", channel.guild)
                     for d in dice]
            roll = self.emoji.get("yan13_dice", channel.guild)
            frames = util.reveal_frames(faces, roll,
                                        f" = **{sum(dice)}**")
            revealed = dice_msg is not None and \
                await util.reveal_steps(dice_msg, frames)
            if not room.get("summary_sent"):
                # Claim tổng kết TRƯỚC khi gửi: crash/restart đúng
                # lúc gửi không gửi lại lần hai. Gửi lỗi rõ ràng thì
                # nhả claim, giữ room để on_ready chốt tiếp.
                room["summary_sent"] = True
                room["summary_claimed_at"] = time.time()
                self.store.put("taixiu_rooms", room_id, room)
                try:
                    await send_room_summary(
                        channel, room.get("message_id"),
                        view=self.taixiu_summary_view(
                            room, dice, channel.guild))
                except Exception:
                    room["summary_sent"] = False
                    self.store.put("taixiu_rooms", room_id, room)
                    raise
            self.store.delete("taixiu_rooms", room_id)
            self._rooms.pop(room_id, None)
        finally:
            self._settling.discard(room_id)

    def taixiu_summary_view(self, room, dice, guild=None):
        """Container tổng kết tài xỉu + nút Mở ván mới/Số dư.

        Dựng từ bets đã chốt (net lưu từng cược) nên restart giữa
        reveal vẫn ra đúng bảng, không trả tiền lần nữa.
        """
        total = sum(dice)
        faces = " ".join(self.emoji.get(f"yan12_dice{d}", guild)
                         for d in dice)
        side = {"tai": "TÀI", "xiu": "XỈU"}.get(
            nk.taixiu_side(dice), "BÃO")
        parity = "CHẴN" if total % 2 == 0 else "LẺ"
        trophy = self.emoji.get("yan21_trophy", guild)
        board = casino_summary_embed(
            title=f"# {trophy} TÀI XỈU — {side} • {parity}",
            result_line=(f"## {faces}  `Tổng {total}`\n"
                         f"{self.emoji.get('yan13_dice', guild)} "
                         f"**{side.title()}** • **{parity.title()}**"),
            rows=casino_rows(room.get("bets"), nk.CHOICE_LABELS),
            gold=self._gold(guild),
            crown=self.emoji.get("yan21_crown", guild),
            confetti=self.emoji.get("yan21_confetti", guild),
            cross=self.emoji.get("yan10_cross", guild),
            empty_text="Không ai cược ván này, nhà cái ngồi chơi "
                       "xơi nước. Bấm Mở ván mới làm ván nữa nhé!")
        return casino_summary_view(
            "taixiu", board,
            new_emoji=self.emoji.get("yan13_dice", guild),
            bag_emoji=self.emoji.get("yan12_bag", guild))

    def taixiu_result_text(self, room: dict, dice: list[int],
                           guild=None) -> str:
        total = sum(dice)
        faces = " ".join(self.emoji.get(f"yan12_dice{d}", guild) for d in dice)
        side = {"tai": "Tài", "xiu": "Xỉu"}.get(nk.taixiu_side(dice),
                                                 "Không Tài/Xỉu")
        parity = "Chẵn" if total % 2 == 0 else "Lẻ"
        lines = [f"{faces} = **{total}**",
                 f"**{side}** • **{parity}**"]
        bets = room.get("bets", [])
        if not bets:
            lines.append("Không ai cược ván này.")
            return "\n".join(lines)
        per_user: dict[int, dict] = {}
        for bet in bets:
            if bet.get("paid"):
                net = int(bet.get("net", 0))  # đã trả trước restart
            else:
                user = self._user(bet["user_id"])
                result = nk.settle_taixiu(user, bet["amount"],
                                          bet["choice"], dice)
                self._save(user)
                net = result["net"]
                bet.update(paid=True, net=net)
                if room.get("_id"):
                    self.store.put("taixiu_rooms", room["_id"], room)
            row = per_user.setdefault(bet["user_id"],
                                      {"net": 0, "detail": []})
            row["net"] += net
            row["detail"].append(
                f"{nk.CHOICE_LABELS[bet['choice']]} {bet['amount']:,}")
        lines.append("— Tổng kết —")
        for uid, row in per_user.items():
            detail = ", ".join(row["detail"])
            if row["net"] > 0:
                lines.append(
                    f"{self.emoji.get('yan10_tick', guild)} <@{uid}> "
                    f"({detail}) thắng **+{row['net']:,} $** "
                    f"{self._gold(guild)}")
            elif row["net"] < 0:
                lines.append(
                    f"{self.emoji.get('yan10_cross', guild)} <@{uid}> "
                    f"({detail}) toạch **{row['net']:,}** "
                    f"{self._gold(guild)}")
            else:
                lines.append(f"<@{uid}> ({detail}) hòa vốn")
        return "\n".join(lines)

    def taixiu_history_embed(self, author) -> discord.Embed:
        user = self._user(author.id)
        stats = user.get("taixiu") or {}
        lines = []
        for h in stats.get("history", []):
            dice = " ".join(str(d) for d in h["dice"])
            lines.append(
                f"{self.emoji.get('yan10_tick' if h['won'] else 'yan10_cross')} "
                f"{dice} = {h.get('total', sum(h['dice']))} • "
                f"cược {h['bet']:,} • chọn "
                f"{nk.CHOICE_LABELS.get(h['choice'], h['choice'])}")
        e = discord.Embed(title="Lịch sử tài xỉu",
                          description="\n".join(lines) or "Chưa chơi ván nào.",
                          color=BLUE)
        e.add_field(name="Đã chơi", value=str(stats.get("plays", 0)),
                    inline=True)
        e.add_field(name="Thắng", value=str(stats.get("wins", 0)),
                    inline=True)
        e.add_field(name="Lãi/lỗ",
                    value=f"{stats.get('net', 0):,} $", inline=True)
        return e

    @commands.hybrid_command(name="taixiustats",
                             description="Lịch sử + thống kê tài xỉu")
    async def taixiustats(self, ctx):
        await ctx.send(embed=self.taixiu_history_embed(ctx.author))

    # -- Nối từ VN / EN ------------------------------------------------------
    @commands.hybrid_group(name="noitu", description="Chơi nối từ",
                           invoke_without_command=True)
    async def noitu(self, ctx):
        await ctx.send("`/noitu start` nối từ tiếng Việt, `/noitu english` "
                       "nối từ tiếng Anh, gõ `stop!` đổi ván mới ngay, "
                       "`/goiy <âm>` gợi ý (tối đa 5 lần/ngày). "
                       "Tiếng Việt từ đúng +300 $, thắng khi không ai nối "
                       "lại được, từ thắng tổng +1.600 $. Tiếng Anh giảm "
                       "một nửa: từ đúng +150 $, đua ai nối đúng 10 từ "
                       "trong ván trước thì thắng, từ thắng tổng +800 $.")

    @noitu.command(name="start", description="Bắt đầu ván nối từ tiếng Việt")
    async def noitu_start(self, ctx):
        await self._open_vn(ctx.channel,
                            reference=ctx.reply_reference())

    @noitu.command(name="english",
                   description="Bắt đầu ván nối từ tiếng Anh, đua 10 từ đúng")
    async def noitu_english(self, ctx):
        opening = await self._try_begin_game(ctx.channel.id, "en")
        if opening is None:
            doc = self.store.get("games", str(ctx.channel.id)) or {}
            scores = doc.get("scores") or {}
            best = max((int(s or 0) for s in scores.values()), default=0)
            await ctx.send(
                f"Ván đang chạy rồi, nối **{doc.get('waiting', '?')}** "
                f"đi. Đua nối đúng {nk.EN_RACE_TARGET} từ trước để thắng"
                + (f", điểm cao nhất hiện tại **{best}/{nk.EN_RACE_TARGET}**"
                   if best else "")
                + ". Đợi vài giây nữa mới đổi ván được.")
            return
        await ctx.send(
            f"**{opening}** — **{opening[-1]}**\n"
            f"Đua nối đúng {nk.EN_RACE_TARGET} từ trước để thắng, "
            "mỗi từ đúng bot thả tick kèm emoji số điểm của bạn.")

    @noitu.command(name="stop", description="Đổi sang ván nối từ mới")
    async def noitu_stop(self, ctx):
        # Tương thích lệnh cũ: như gõ stop!, mở ngay từ mới nối luôn.
        if not await self._restart_noitu(
                ctx.channel, reference=ctx.reply_reference()):
            await ctx.send("Chưa có ván nối từ nào ở kênh này. "
                           "Gõ `/noitu start` để mở ván nhé.")

    GOIY_COOLDOWN = 2.0
    GOIY_DAILY_LIMIT = 5

    def _goiy_use(self, uid, syllable, today=None, now=None):
        """Gợi ý nối từ: owner vô hạn, người khác tối đa
        5/người/ngày (giờ VN, reset 00:00 Asia/Saigon).

        Cooldown chống spam 2 giây/người sau mỗi gợi ý thành công
        áp dụng cả owner. ``seen`` theo ngày để ưu tiên từ chưa
        gợi ý cho cùng người + âm; hết từ mới mới lặp từ cũ.
        ``count`` cũ của owner bị bỏ qua/xóa nên đã dùng hết 5 hôm
        nay vẫn dùng tiếp ngay sau deploy. Trả (word, còn_lại
        hoặc chờ cooldown, lỗi); owner còn_lại=None."""
        syllable = noi_tu.normalize(syllable)
        if not syllable or " " in syllable \
                or not syllable.replace("-", "").isalpha():
            return None, None, "syntax"
        now = time.monotonic() if now is None else now
        until_map = getattr(self, "_goiy_until", None)
        if until_map is None:
            until_map = self._goiy_until = {}
        wait = until_map.get(uid, 0) - now
        if wait > 0:
            return None, wait, "cooldown"
        today = today or datetime.now(util.TZ).date().isoformat()
        user = self._user(uid)
        state = user.get("goiy")
        if not isinstance(state, dict) or state.get("date") != today:
            state = {"date": today, "seen": {}}
        seen_map = state.get("seen")
        if not isinstance(seen_map, dict):
            seen_map = {}
        seen = [w for w in seen_map.get(syllable, [])
                if isinstance(w, str)]
        word = noi_tu.suggest(syllable, used=set(seen))
        if not word and seen:
            word = noi_tu.suggest(syllable)
        if not word:
            return None, None, "noword"
        owner = int(uid) == nk.BOT_OWNER_ID
        count = int(state.get("count", 0) or 0)
        if not owner and count >= self.GOIY_DAILY_LIMIT:
            return None, 0, "limit"
        if word not in seen:
            seen.append(word)
        seen_map[syllable] = seen[-50:]
        state["seen"] = seen_map
        if owner:
            state.pop("count", None)
            left = None
        else:
            state["count"] = count + 1
            left = self.GOIY_DAILY_LIMIT - state["count"]
        user["goiy"] = state
        self._save(user)
        until_map[uid] = now + self.GOIY_COOLDOWN
        return word, left, None

    @commands.hybrid_command(
        name="goiy",
        description="Gợi ý từ nối từ (tối đa 5 lần/ngày)")
    async def goiy(self, ctx, syllable: str):
        # Khóa theo người: spam song song xếp hàng, cooldown 2 giây
        # tính từ gợi ý thành công gần nhất.
        lock = self._goiy_locks.setdefault(ctx.author.id,
                                           asyncio.Lock())
        async with lock:
            word, left, error = self._goiy_use(ctx.author.id,
                                               syllable)
        owner = ctx.author.id == nk.BOT_OWNER_ID
        free_note = "" if owner else " Lượt này không bị trừ."
        if error == "syntax":
            return await ctx.send(
                "Gõ 1 âm thôi nhé: `/goiy <âm>` (vd `/goiy cá`)."
                + free_note)
        if error == "noword":
            return await ctx.send(
                f"Âm **{syllable}** cụt đường rồi, không có từ "
                "nối tiếp." + free_note)
        if error == "cooldown":
            msg = (f"Chờ {math.ceil(left)} giây nữa rồi gợi ý "
                   "tiếp nhé.")
            if ctx.interaction is not None:
                return await ctx.send(msg, ephemeral=True)
            return await ctx.send(msg)
        if error == "limit":
            msg = ("Hết 5 lượt gợi ý hôm nay rồi, mai 00:00 "
                   "(giờ Việt Nam) reset nhé.")
            if ctx.interaction is not None:
                return await ctx.send(msg, ephemeral=True)
            return await ctx.send(msg)
        if left is None:
            await ctx.send(f"Âm **{syllable}**: **{word}**")
        else:
            await ctx.send(f"Âm **{syllable}**: **{word}**\n"
                           f"Còn {left}/5 lượt gợi ý hôm nay.")

    # -- DM owner: gửi link kênh để bot canh + gợi ý từ bẫy -----------
    _WATCH_STOP = {"dừng", "dung", "stop", "tắt", "tat"}
    _WATCH_STATUS = {"trạng thái", "trang thai", "status", "xem"}

    @classmethod
    def _watch_dm_command(cls, content):
        """Chuẩn hoá lệnh DM: bỏ prefix iy/ly cách/dính nếu có."""
        text = noi_tu.normalize(content)
        for prefix in config.PREFIXES:
            if text == prefix:
                return ""
            if text.startswith(prefix + " "):
                return text[len(prefix) + 1:].strip()
            if text.startswith(prefix) and \
                    text[len(prefix):] in cls._WATCH_STOP | \
                    cls._WATCH_STATUS:
                return text[len(prefix):]
        return text

    async def _dm_owner(self, text):
        user = self.bot.get_user(nk.BOT_OWNER_ID)
        if user is None:
            try:
                user = await self.bot.fetch_user(nk.BOT_OWNER_ID)
            except Exception:
                return False
        try:
            await user.send(text)
            return True
        except Exception as exc:
            print(f"[inky] DM owner lỗi: {exc}")
            return False

    async def _handle_watch_dm(self, message):
        """DM của owner: link kênh = bắt đầu/đổi kênh canh, dừng/
        trạng thái tương ứng. Người khác: im lặng tuyệt đối."""
        if message.author.id != nk.BOT_OWNER_ID:
            return False
        content = message.content or ""
        command = self._watch_dm_command(content)
        if command in self._WATCH_STOP:
            async with self._watch_lock:
                was = self._watch
                self._watch = None
                self._watch_seen_msgs.clear()
                self._save_watch()
            await message.channel.send(
                "Đã dừng canh kênh." if was
                else "Đang không canh kênh nào.")
            return True
        if command in self._WATCH_STATUS:
            if self._watch:
                channel = self.bot.get_channel(
                    self._watch["channel_id"])
                name = getattr(channel, "name", None) or \
                    self._watch["channel_id"]
                await message.channel.send(
                    f"Đang canh #{name}. Gửi link khác để đổi kênh, "
                    "gửi `dừng` để tắt.")
            else:
                await message.channel.send(
                    "Đang không canh kênh nào. Gửi link kênh nối từ "
                    "vào đây để bắt đầu.")
            return True
        ref = parse_channel_ref(content)
        if ref is None:
            return False  # DM thường/lệnh khác: không chen vào
        guild_id, channel_id = ref
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(channel_id)
            except Exception:
                channel = None
        guild = getattr(channel, "guild", None)
        me = getattr(guild, "me", None) if guild else None
        perms = None
        if channel is not None and me is not None:
            try:
                perms = channel.permissions_for(me)
            except Exception:
                perms = None
        if channel is None or guild is None or \
                (guild_id and guild.id != guild_id) or perms is None \
                or not perms.view_channel \
                or not perms.read_message_history:
            await message.channel.send(
                "Bot chưa vào server đó hoặc không có quyền xem "
                "kênh này nên không canh được. Mời bot vào server "
                "và cấp quyền xem kênh + đọc lịch sử tin nhắn nhé.")
            return True
        async with self._watch_lock:
            self._watch = {"guild_id": guild.id,
                           "channel_id": channel.id, "used": set()}
            self._watch_seen_msgs.clear()
            self._save_watch()
        await message.channel.send(
            f"Đang canh #{channel.name} ({guild.name}). Cứ có "
            "người khác nối từ là tôi DM từ bẫy ngay. Gửi link "
            "khác để đổi kênh, gửi `dừng` để tắt.")
        return True

    async def _watch_trigger(self, message):
        """Tin trong kênh đang canh: người khác nối từ -> DM owner
        đúng 1 từ bẫy âm cuối (âm cuối ít đường nối nhất, ưu tiên
        cụt đường), tránh từ đã thấy trong phiên canh."""
        watch = getattr(self, "_watch", None)
        if not watch or message.channel.id != watch["channel_id"]:
            return
        if message.author.bot:
            return
        word = noi_tu_move_word(message.content or "")
        if word is None:
            return
        if (message.content or "").strip().startswith("/") or \
                resolve_prefix_command(
                    message.content, self.bot.all_commands,
                    prefixes=config.PREFIXES,
                    canonical=config.PREFIX) is not None:
            return
        async with self._watch_lock:
            # Kênh có thể đã đổi/dừng trong lúc chờ khóa.
            if not self._watch or \
                    self._watch["channel_id"] != message.channel.id:
                return
            if message.id in self._watch_seen_msgs:
                return
            self._watch_seen_msgs.add(message.id)
            if len(self._watch_seen_msgs) > 1000:
                self._watch_seen_msgs = set(
                    list(self._watch_seen_msgs)[-500:])
            self._watch["used"].add(word)
            if message.author.id == nk.BOT_OWNER_ID:
                self._save_watch()
                return  # từ của owner: chỉ ghi nhớ, không gợi ý
            waiting = word.split()[1]
            trap = noi_tu.suggest(waiting, used=self._watch["used"])
            if trap is None and self._watch["used"]:
                trap = noi_tu.suggest(waiting)
            if trap:
                self._watch["used"].add(trap)
            self._save_watch()
        await self._dm_owner(
            trap if trap else f"{waiting}: cụt đường, không có từ nối")

    @staticmethod
    def _message_reference(message):
        """Reference reply vào đúng tin của người chơi, không ping họ.

        ``fail_if_not_exists=False`` để tin gốc bị xóa ngay sau đó cũng
        không làm mất cảnh báo/kết quả.
        """
        to_reference = getattr(message, "to_reference", None)
        if to_reference is None:
            return None
        return to_reference(fail_if_not_exists=False)

    async def _reply_to_player(self, message, content=None, delete_after=None,
                               embed=None):
        """Gửi cảnh báo/kết quả nối từ reply thẳng vào tin gây ra nó.

        Cảnh báo (sai âm đầu/tự nối/từ khóa) truyền ``delete_after=5``
        để tự xóa sau 5 giây cho đỡ rối kênh; tin thắng/lượt mới không
        truyền nên ở lại. Discord tự lo việc xóa, lỗi xóa (tin đã bị
        xóa tay/thiếu quyền) không ảnh hưởng ván chơi.
        """
        return await message.channel.send(
            content, embed=embed,
            reference=self._message_reference(message),
            mention_author=False, delete_after=delete_after)

    # Lịch sử khóa từ 20 ván: collection riêng theo kênh + mode, sống qua
    # stop/mở ván mới/restart. Ván cũ chưa có lịch sử thì migrate: các từ
    # đã dùng trong ván hiện tại coi như dùng ở ván đó.
    def _load_history(self, channel_id, mode, doc=None):
        def norm(word):
            return (str(word).strip().lower() if mode == "en"
                    else noi_tu.normalize(str(word)))

        hist = self.store.get("noitu_history", f"{channel_id}:{mode}")
        if hist:
            last_used = {}
            for word, game_no in (hist.get("last_used") or {}).items():
                word = norm(word)
                last_used[word] = max(last_used.get(word, 0), int(game_no))
            # History thiếu entry (dữ liệu cũ/ghi dở) vẫn phải khóa exact
            # các từ đang nằm trong used set của ván hiện tại.
            if doc and doc.get("mode", mode) == mode:
                doc_game_no = int(doc.get("game_no", hist.get("game_no", 1)))
                for word in doc.get("used", []):
                    word = norm(word)
                    last_used[word] = max(last_used.get(word, 0),
                                          doc_game_no)
            return {"game_no": int(hist.get("game_no", 1)),
                    "last_used": last_used,
                    "active": bool(hist.get("active", True))}
        game_no = int((doc or {}).get("game_no", 1))
        return {"game_no": game_no,
                "last_used": {norm(w): game_no
                              for w in (doc or {}).get("used", [])},
                "active": bool(doc)}

    def _save_history(self, channel_id, mode, hist):
        self.store.put("noitu_history", f"{channel_id}:{mode}", hist)

    def _begin_game(self, channel_id, mode):
        """Mở ván mới: số ván +1, từ mở không lấy từ đang khóa 20 ván,
        ghi từ mở vào lịch sử. Trả từ mở ván."""
        doc = self.store.get("games", str(channel_id))
        if doc and doc.get("mode") != mode:
            doc = None
        hist = self._load_history(channel_id, mode, doc)
        had = self.store.get("noitu_history", f"{channel_id}:{mode}")
        game_no = hist["game_no"] + 1 if (had or doc) else 1
        locked = nk.locked_words(hist["last_used"], game_no)
        opening = nk.en_opening(exclude=locked) if mode == "en" \
            else nk.vn_opening(exclude=locked)
        hist = {"game_no": game_no, "active": True,
                "last_used": nk.record_word(hist["last_used"], opening,
                                            game_no)}
        self._save_history(channel_id, mode, hist)
        self.store.put("games", str(channel_id), {
            "mode": mode, "game_no": game_no,
            "waiting": opening[-1] if mode == "en" else opening.split()[1],
            "used": [opening], "last": None, "chain": 0, "scores": {}})
        return opening

    async def _try_begin_game(self, channel_id, mode):
        """Mở/đổi ván qua lệnh start/english dưới cùng khóa kênh với
        nước nối và stop!. Thay ván đang chạy cũng chịu chống spam
        10 giây chung, tránh spam start nhảy số ván để mở khóa exact
        trước đủ 20 ván. Trả None nếu đang trong thời gian chống spam."""
        lock = self._game_locks.setdefault(channel_id, asyncio.Lock())
        async with lock:
            doc = self.store.get("games", str(channel_id))
            now = time.monotonic()
            if doc and now < self._stop_until.get(channel_id, 0):
                return None
            if doc:
                self._stop_until[channel_id] = now + 10
            return self._begin_game(channel_id, mode)

    async def _open_vn(self, channel, reference=None,
                       announce_blocked=True):
        opening = await self._try_begin_game(channel.id, "vn")
        if opening is None:
            if announce_blocked:
                doc = self.store.get("games", str(channel.id)) or {}
                await channel.send(
                    f"Ván đang chạy rồi, nối **{doc.get('waiting', '?')}** "
                    f"đi. Đợi vài giây nữa mới đổi ván được.",
                    reference=reference, mention_author=False)
            return None
        await channel.send(f"**{opening}**\nNối **{opening.split()[1]}**",
                           reference=reference, mention_author=False)
        return opening

    async def _restart_noitu(self, channel, reference=None) -> bool:
        """stop!: kết thúc ván hiện tại, mở ngay từ mới cùng mode.

        _begin_game tăng số ván và tránh từ đang khóa 20 ván. Chống spam:
        mỗi kênh chỉ đổi ván bằng stop! một lần trong 10 giây, lần gõ
        dồn dập trong lúc chờ bị bỏ qua im lặng. Trả False nếu kênh
        không có ván nối từ đang active.
        """
        lock = self._game_locks.setdefault(channel.id, asyncio.Lock())
        async with lock:
            doc = self.store.get("games", str(channel.id))
            if not doc:
                return False
            now = time.monotonic()
            if now < self._stop_until.get(channel.id, 0):
                return True  # vừa đổi ván xong, bỏ qua stop! spam
            self._stop_until[channel.id] = now + 10
            mode = doc["mode"]
            opening = self._begin_game(channel.id, mode)
            nxt = (f"**{opening}** — **{opening[-1]}**" if mode == "en"
                   else f"**{opening}** — nối **{opening.split()[1]}**")
            await channel.send(f"Lượt mới: {nxt}", reference=reference,
                               mention_author=False)
            return True

    async def _win(self, message, word, mode, reason=None):
        user = self._user(message.author.id)
        total = nk.reward_noitu_move(
            user, won=True, mode=mode,
            guild_id=getattr(message.guild, "id", None))
        self._save(user)
        # Tin thắng thường đúng mẫu Neko: username plain không mention,
        # không số dư/breakdown, ngăn nghìn dấu phẩy (1,600 / 800).
        # Từ thắng đã được ghi lịch sử ở ván vừa kết thúc trong on_message;
        # _begin_game tăng số ván cho ván mới.
        opening = self._begin_game(message.channel.id, mode)
        self._stop_until[message.channel.id] = time.monotonic() + 10
        intro = (f"Đủ {nk.EN_RACE_TARGET} từ đúng."
                 if mode == "en" and reason == "race"
                 else "Không còn từ để nối tiếp.")
        await self._reply_to_player(
            message,
            f"{intro} **{message.author.name}** thắng "
            f"và nhận **{total:,}** {self._gold(message.guild)}!\n"
            f"Lượt mới bắt đầu với từ: **{opening}**")

    # -- Vua Tiếng Việt: start! / /vua / iy vua -------------------------------
    @commands.hybrid_command(name="vua",
                             description="Chơi Vua Tiếng Việt 5 hiệp",
                             aliases=["vuatiengviet"])
    async def vua_cmd(self, ctx):
        await self._start_vua(ctx.channel,
                              reference=ctx.reply_reference())

    async def _start_vua(self, channel, reference=None):
        if channel.id in self._vua:
            return await channel.send("Ván Vua Tiếng Việt đang chạy rồi.",
                                      reference=reference,
                                      mention_author=False)
        self._vua[channel.id] = {"round": 0, "scores": {}}
        await self._vua_round(channel, reference=reference)

    async def _vua_round(self, channel, reference=None):
        game = self._vua.get(channel.id)
        if not game:
            return
        game["round"] += 1
        if game["round"] > nk.VUA_ROUNDS:
            return await self._vua_finish(channel)
        answer = nk.vua_word()
        game["answer"] = answer
        png = cards.render_vua_card(nk.scramble(answer), game["round"],
                                    nk.VUA_ROUNDS)
        e = discord.Embed(
            title=f"Vua Tiếng Việt — Hiệp {game['round']}/{nk.VUA_ROUNDS}",
            description="Sắp xếp các chữ cái thành từ có nghĩa, "
                        "gõ đáp án vào kênh! Đúng +500 $.",
            color=PINK)
        e.set_image(url="attachment://vua.png")
        await channel.send(file=discord.File(io.BytesIO(png), "vua.png"),
                           embed=e, reference=reference,
                           mention_author=False)
        asyncio.create_task(self._vua_timeout(channel, game["round"]))

    async def _vua_timeout(self, channel, round_no):
        await asyncio.sleep(60)
        game = self._vua.get(channel.id)
        if game and game["round"] == round_no and game.get("answer"):
            await channel.send(f"⏰ Hết giờ! Đáp án là **{game['answer']}**.")
            game["answer"] = None
            await self._vua_round(channel)

    async def _vua_finish(self, channel):
        game = self._vua.pop(channel.id, {"scores": {}})
        scores = sorted(game["scores"].items(), key=lambda kv: kv[1],
                        reverse=True)
        if not scores:
            return await channel.send(
                "Vua Tiếng Việt kết thúc — không ai đúng hiệp nào.")
        lines = []
        for uid, score in scores:
            member = channel.guild.get_member(uid)
            lines.append(f"{member.display_name if member else uid} — "
                         f"{score} hiệp đúng")
        if len(scores) == 1 or scores[0][1] > scores[1][1]:
            winner = scores[0][0]
            user = self._user(winner)
            user["vua_wins"] = int(user.get("vua_wins", 0)) + 1
            self._save(user)
            lines.append(f"{self.emoji.get('yan5_trophy', channel.guild)} "
                         f"<@{winner}> là Vua Tiếng Việt!")
        e = discord.Embed(title="Vua Tiếng Việt — kết quả",
                          description="\n".join(lines), color=PINK)
        await channel.send(embed=e)

    # -- Chấm nước đi trong kênh ---------------------------------------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return
        if not message.guild:
            # DM: chỉ xử lý link kênh/lệnh canh của owner, còn lại
            # để prefix command routing của bot tự lo.
            if not hasattr(self, "_watch_lock"):
                self._watch_lock = asyncio.Lock()
                self._watch_seen_msgs = set()
                self._watch = self._load_watch()
            await self._handle_watch_dm(message)
            return
        # Kênh đang canh (nếu có): gợi ý DM chạy song song, không
        # chặn chấm ván nối từ của chính Inky ở kênh đó.
        if getattr(self, "_watch", None):
            await self._watch_trigger(message)
        content = message.content.strip()
        if content.lower() == "start!":
            return await self._start_vua(message.channel)
        if content.lower() == "stop!":
            # Phân biệt theo ván đang active trong kênh: Vua đang chạy
            # thì stop! dừng Vua; không thì đổi ván nối từ mới ngay,
            # không cần start!//noitu start.
            if message.channel.id in self._vua:
                self._vua.pop(message.channel.id, None)
                return await message.channel.send(
                    "Đã dừng Vua Tiếng Việt.")
            await self._restart_noitu(
                message.channel,
                reference=self._message_reference(message))
            return
        # Vua Tiếng Việt: đúng +500, sai im lặng.
        vua = self._vua.get(message.channel.id)
        if vua and vua.get("answer"):
            if noi_tu.normalize(content) == vua["answer"]:
                vua["answer"] = None
                uid = message.author.id
                vua["scores"][uid] = vua["scores"].get(uid, 0) + 1
                user = self._user(uid)
                nk.add_gold(user, nk.VUA_ROUND_GOLD)
                user["vua_round_wins"] = \
                    int(user.get("vua_round_wins", 0)) + 1
                nk.record_vua_rank_win(user, guild_id=getattr(message.guild, "id", None))
                self._save(user)
                await self._react(message, "yan10_tick")
                await message.channel.send(
                    f"{self.emoji.get('yan10_tick', message.guild)} "
                    f"{message.author.mention} đúng rồi! "
                    f"+{nk.VUA_ROUND_GOLD:,} {self._gold(message.guild)}")
                return await self._vua_round(message.channel)
            if len(content.split()) == 2:
                return  # đoán sai: im, không chấm nối từ chen vào
        # Kênh Đổi Chữ vô tận đang có ván: từ trần 4 chữ thuộc
        # Đổi Chữ, nối từ không chấm trùng.
        copy_cog = self.bot.get_cog("CopyGames")
        if copy_cog is not None and copy_cog.ladder_owns_bare(
                message.channel.id, content):
            return
        # Nối từ VN/EN. Lệnh iy/ly (cách/dính khớp lệnh thật) và
        # slash không phải nước nối; "ly hôn" vẫn là nước nối thường.
        if content.startswith("/") or resolve_prefix_command(
                content, self.bot.all_commands,
                prefixes=config.PREFIXES,
                canonical=config.PREFIX) is not None:
            return
        # Khóa theo kênh + lưu ván TRƯỚC khi thả reaction: trước đây reaction
        # await xong mới lưu, tin gửi nhanh đọc trạng thái cũ nên lặp từ /
        # cùng người nối liên tiếp vẫn lọt.
        lock = self._game_locks.setdefault(message.channel.id,
                                           asyncio.Lock())
        async with lock:
            doc = self.store.get("games", str(message.channel.id))
            if not doc:
                return
            last = doc.get("last")
            hist = self._load_history(message.channel.id, doc["mode"], doc)
            game = {"waiting": doc["waiting"], "used": set(doc["used"]),
                    "last": int(last) if last is not None else None,
                    "chain": doc.get("chain", 0),
                    "scores": dict(doc.get("scores") or {}),
                    "game_no": int(doc.get("game_no", hist["game_no"]))}
            if doc["mode"] == "en":
                result = nk.en_move(game, content, message.author.id,
                                    history=hist["last_used"])
                word = content.strip().lower()
            else:
                result = nk.vn_move(game, content, message.author.id,
                                    history=hist["last_used"])
                word = noi_tu.normalize(content)
            if result == "ignore":
                return
            if result == "locked":
                # Từ đã dùng trong 20 ván gần nhất: kiểu Neko, không X,
                # nhắn rõ còn bao nhiêu ván nữa. Âm chờ giữ nguyên,
                # không cộng $.
                await self._reply_to_player(
                    message,
                    f"Từ **{word}** đã dùng rồi, đợi thêm "
                    f"**{game['locked_remaining']} ván** nữa mới dùng "
                    f"lại được!", delete_after=5)
                return
            if result == "self":
                # Tự nối từ hợp lệ: kiểu Neko, không X, nhắc đợi đối thủ.
                # Âm chờ giữ nguyên, không cộng $.
                await self._reply_to_player(
                    message,
                    "Bạn đã trả lời lượt trước rồi, hãy đợi đối thủ!",
                    delete_after=5)
                return
            if result == "wrong_start":
                # Sai âm đầu: kiểu Neko, X kèm nhắn rõ âm đang chờ.
                # Âm chờ giữ nguyên, không cộng $. Nhắc trùng cùng
                # người + cùng âm trong 5 giây thì chỉ X, không nhắn lại.
                await self._react_mark(message, ok=False)
                waiting = noi_tu.normalize(game["waiting"])
                key = (message.channel.id, message.author.id, waiting)
                now = time.monotonic()
                if now >= self._wrong_start_until.get(key, 0):
                    self._wrong_start_until = {
                        k: v for k, v in self._wrong_start_until.items()
                        if v > now}
                    self._wrong_start_until[key] = now + 5
                    await self._reply_to_player(
                        message,
                        f"Từ này không bắt đầu với tiếng: **{waiting}**",
                        delete_after=5)
                return
            if result == "wrong":
                # Đúng âm đầu nhưng từ không có trong kho: chỉ X,
                # chain giữ nguyên.
                await self._react_mark(message, ok=False)
                return
            # Từ đúng (ok/win): ghi lịch sử khóa 20 ván trước mọi thứ khác.
            hist["game_no"] = game["game_no"]
            hist["last_used"] = game["history"]
            hist["active"] = True
            self._save_history(message.channel.id, doc["mode"], hist)
            if result == "win":
                await self._win(message, word, doc["mode"],
                                reason=game.get("win_reason"))
                await self._react_mark(message, ok=True)
                if doc["mode"] == "en":
                    await self._react_en_score(message,
                                               game.get("score", 0))
                return
            self.store.put("games", str(message.channel.id), {
                "mode": doc["mode"], "game_no": game["game_no"],
                "waiting": game["waiting"],
                "used": sorted(game["used"]), "last": game["last"],
                "chain": game["chain"],
                "scores": game.get("scores") or {}})
            user = self._user(message.author.id)
            nk.reward_noitu_move(user, mode=doc["mode"],
                                 guild_id=getattr(message.guild, "id", None))
            self._save(user)
            await self._react_mark(message, ok=True)
            if doc["mode"] == "en":
                await self._react_en_score(message, game.get("score", 0))
