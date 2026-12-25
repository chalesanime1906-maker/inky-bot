"""Bingo 75 số: phòng chờ mua vé, quay số mỗi 4 giây, thẻ 5x5
cột B/I/N/G/O ô giữa FREE. Quỹ = tổng vé, thắng nhận 90% quỹ chia
đều người cùng Bingo. State bền ``bingo_rooms`` (thẻ/số đã quay/
deadline/cờ trả tiền): restart giữa quay tiếp tục không quay trùng,
settlement idempotent. Một phòng Bingo mỗi kênh, không chặn casino.
"""
import asyncio
import io
import random
import time
import uuid

import discord
from discord.ext import commands

from . import neko_logic as nk
from .cards import render_bingo_card
from .common import (BoardView, CasinoBalButton, _btn_emoji,
                     ack_interaction, board_kwargs,
                     extend_restart_deadline,
                     restart_notice_text, send_room_summary)

TICKET_DEFAULT = 1_000
TICKET_MIN, TICKET_MAX = 100, 50_000
WAIT_SECONDS = 60
DRAW_SECONDS = 4
GRACE_SECONDS = 8
BINGO_LOCK_SECONDS = 15
COLUMNS = [("B", 1, 15), ("I", 16, 30), ("N", 31, 45),
           ("G", 46, 60), ("O", 61, 75)]
PINK = discord.Color.from_rgb(244, 114, 182)
GOLD = discord.Color.from_rgb(252, 211, 77)
GREY = discord.Color.from_rgb(127, 140, 141)
GREEN = discord.Color.from_rgb(46, 204, 113)


def make_card(rng=random) -> list[list[int]]:
    """Thẻ 5x5 theo hàng: cột B1-15 I16-30 N31-45 G46-60 O61-75,
    ô giữa FREE = 0."""
    cols = [rng.sample(range(lo, hi + 1), 5)
            for _name, lo, hi in COLUMNS]
    card = [[cols[c][r] for c in range(5)] for r in range(5)]
    card[2][2] = 0
    return card


def card_lines():
    lines = []
    for r in range(5):
        lines.append([(r, c) for c in range(5)])
    for c in range(5):
        lines.append([(r, c) for r in range(5)])
    lines.append([(i, i) for i in range(5)])
    lines.append([(i, 4 - i) for i in range(5)])
    return lines


def winning_line(card, drawn):
    """Hàng đủ 5 ô đầu tiên (ngang/dọc/chéo, FREE tính) hoặc None."""
    drawn = set(drawn)
    for line in card_lines():
        if all(card[r][c] == 0 or card[r][c] in drawn
               for r, c in line):
            return line
    return None


def best_progress(card, drawn) -> int:
    drawn = set(drawn)
    return max(sum(1 for r, c in line
                   if card[r][c] == 0 or card[r][c] in drawn)
               for line in card_lines())


def letter_of(number: int) -> str:
    for name, lo, hi in COLUMNS:
        if lo <= number <= hi:
            return name
    return "?"


class BingoButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_bingo:(?P<action>join|view|bingo):"
                 r"(?P<room>[a-z0-9]+)"):
    def __init__(self, action, room_id, label, style, emoji=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            disabled=disabled,
            custom_id=f"inky_bingo:{action}:{room_id}"))
        self.action, self.room_id = action, room_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], match["room"], item.label,
                   item.style, disabled=item.disabled)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Bingo")
        if cog is None:
            return await interaction.response.send_message(
                "Bot chưa sẵn sàng, bấm lại sau nhé.", ephemeral=True)
        await cog.action(interaction, self.action, self.room_id)


class BingoNewButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_bingo_new:(?P<price>[0-9]+)"):
    def __init__(self, price, emoji=None):
        super().__init__(discord.ui.Button(
            label="Mở ván mới", style=discord.ButtonStyle.success,
            emoji=_btn_emoji(emoji),
            custom_id=f"inky_bingo_new:{int(price)}"))
        self.price = int(price)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["price"]))

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Bingo")
        if cog is None:
            return await interaction.response.send_message(
                "Bot chưa sẵn sàng, bấm lại sau nhé.", ephemeral=True)
        await cog.open_room(interaction.channel, interaction.guild,
                            interaction.user.id, self.price,
                            interaction=interaction)


BINGO_DYNAMIC_ITEMS = (BingoButton, BingoNewButton)


class Bingo(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._tasks: dict[str, asyncio.Task] = {}
        self._open_locks: dict[int, asyncio.Lock] = {}
        self._settling: set[str] = set()

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def _gold(self, guild=None):
        return self.em("yan8_gold", guild)

    @commands.Cog.listener()
    async def on_ready(self):
        for room in self.store.list_all("bingo_rooms"):
            if room.get("status") in ("waiting", "drawing", "grace"):
                if room.get("status") == "waiting":
                    # Phòng chờ vắt restart: còn tối thiểu 30s
                    # vào vé, board sửa timestamp + dòng gia hạn.
                    if extend_restart_deadline(
                            self.store, "bingo_rooms", room,
                            round_seconds=WAIT_SECONDS):
                        room = self.store.get(
                            "bingo_rooms", room["_id"]) or room
                        asyncio.create_task(self._edit_board(room))
                self._schedule(room["_id"])
            elif room.get("status") == "done" \
                    and room.get("summary_sent"):
                self.store.delete("bingo_rooms", room["_id"])

    def _active_room(self, channel_id):
        for room in self.store.list_all("bingo_rooms"):
            if room.get("channel_id") == channel_id and \
                    room.get("status") in ("waiting", "drawing",
                                           "grace"):
                return room
        return None

    @commands.hybrid_command(
        name="bingo", description="Mở phòng Bingo 75 số cược $")
    @discord.app_commands.describe(
        ve="Giá vé 100-50.000 $ (mặc định 1.000)")
    async def bingo(self, ctx, ve: str = None):
        price = TICKET_DEFAULT if ve is None else \
            nk.parse_add_money_amount(ve)
        if price is None or not TICKET_MIN <= price <= TICKET_MAX:
            return await ctx.send(
                f"Giá vé Bingo từ **{TICKET_MIN:,}** tới "
                f"**{TICKET_MAX:,}** $ nhé, vd `iybingo 1000`.",
                ephemeral=bool(ctx.interaction))
        await self.open_room(ctx.channel, ctx.guild, ctx.author.id,
                             price, ctx=ctx)

    async def open_room(self, channel, guild, host_id, price,
                        ctx=None, interaction=None):
        lock = self._open_locks.setdefault(channel.id, asyncio.Lock())
        async with lock:
            room = self._active_room(channel.id)
            if room is not None:
                link = ""
                if room.get("message_id") and guild:
                    link = (f"\nhttps://discord.com/channels/"
                            f"{guild.id}/{channel.id}/"
                            f"{room['message_id']}")
                text = (f"{self.em('yan24_cage', guild)} Phòng "
                        f"Bingo đang chạy trong kênh này rồi, vào "
                        f"phòng đó chơi nhé.{link}")
                if interaction is not None:
                    await interaction.response.send_message(
                        text, ephemeral=True)
                elif ctx is not None:
                    await ctx.send(text,
                                   ephemeral=bool(ctx.interaction))
                return None
            room_id = uuid.uuid4().hex[:10]
            room = {
                "_id": room_id,
                "channel_id": channel.id,
                "guild_id": guild.id if guild else None,
                "host_id": host_id, "ticket_price": int(price),
                "status": "waiting", "players": {},
                "opened_at": time.time(),
                "drawn": [], "deadline": time.time() + WAIT_SECONDS,
                "next_draw_at": None, "grace_deadline": None,
                "complete_since": {}, "bingo_lock_until": {},
                "winners": [], "winners_paid": [],
                "payout_each": 0, "settled": False,
                "summary_sent": False, "refunded": False,
            }
            room = self.store.put("bingo_rooms", room_id, room)
            if interaction is not None:
                await ack_interaction(interaction)
                send = interaction.followup.send
            elif ctx is not None and ctx.interaction:
                await ctx.defer()
                send = ctx.send
            elif ctx is not None:
                send = ctx.send
            else:
                send = channel.send
            msg = await send(view=self.board_view(room, guild))
            room["message_id"] = msg.id
            self.store.put("bingo_rooms", room_id, room)
            self._schedule(room_id)
            return room

    # -- bảng -----------------------------------------------------------
    def board_embed(self, room, guild=None):
        cage = self.em("yan24_cage", guild)
        ticket = self.em("yan24_ticket", guild)
        gold = self._gold(guild)
        price = int(room["ticket_price"])
        players = room.get("players", {})
        pot = price * len(players)
        if room["status"] == "waiting":
            desc = (
                f"{ticket} Vé **{price:,}** {gold}/người • "
                f"Đã vào **{len(players)}** người • Quỹ "
                f"**{pot:,}** {gold} (thắng nhận **90%** quỹ)\n"
                f"⏳ Quay số <t:{int(room['deadline'])}:R> — cần "
                f"tối thiểu **2 người**, thiếu người hoàn vé 100%.\n"
                f"Bấm **Tham gia** mua vé nhận thẻ 5x5, đủ hàng "
                f"ngang/dọc/chéo thì hô **BINGO!**"
                + (f"\n{restart_notice_text(room)}"
                   if restart_notice_text(room) else ""))
            return discord.Embed(
                title=f"# {cage} BINGO — PHÒNG CHỜ",
                description=desc, color=PINK)
        drawn = room.get("drawn", [])
        last = drawn[-1] if drawn else None
        recent = " • ".join(f"**{letter_of(n)}{n}**"
                             for n in drawn[-5:][::-1]) or "—"
        head = f"# {cage} BINGO"
        if last is not None:
            head += f" — {letter_of(last)}-{last}!"
        desc = (
            f"🎱 Số vừa quay: **{letter_of(last)}-{last}**\n"
            if last is not None else "🎱 Chuẩn bị quay số đầu tiên...\n")
        desc += (
            f"5 số gần nhất: {recent}\n"
            f"Đã quay **{len(drawn)}/75** số • Quỹ **{pot:,}** "
            f"{gold} • **{len(players)}** người chơi • Vé "
            f"**{price:,}** {gold}\n"
            f"Đủ hàng thì bấm **BINGO!** ngay, bấm hụt khóa nút "
            f"{BINGO_LOCK_SECONDS} giây.")
        if room["status"] == "grace":
            desc += (f"\n🚨 **Có người đủ hàng rồi!** Hô BINGO "
                     f"trước <t:{int(room['grace_deadline'])}:R>, "
                     f"hết giờ bot tự chốt người đủ hàng đầu tiên.")
        return discord.Embed(title=head, description=desc,
                             color=GOLD if room["status"] == "grace"
                             else PINK)

    def board_view(self, room, guild=None):
        if room["status"] == "waiting":
            rows = [[
                BingoButton("join", room["_id"],
                            f"Tham gia ({room['ticket_price']:,})",
                            discord.ButtonStyle.success,
                            emoji=self.em("yan24_ticket", guild)),
                BingoButton("view", room["_id"], "Xem thẻ của tôi",
                            discord.ButtonStyle.primary,
                            emoji=self.em("yan24_box", guild)),
                CasinoBalButton(emoji=self.em("yan12_bag", guild)),
            ]]
        else:
            rows = [[
                BingoButton("view", room["_id"], "Xem thẻ của tôi",
                            discord.ButtonStyle.primary,
                            emoji=self.em("yan24_box", guild)),
                BingoButton("bingo", room["_id"], "BINGO!",
                            discord.ButtonStyle.danger,
                            emoji=self.em("yan24_cage", guild)),
                CasinoBalButton(emoji=self.em("yan12_bag", guild)),
            ]]
        return BoardView(timeout=None).set_board(
            self.board_embed(room, guild), rows=rows)

    async def _edit_board(self, room):
        channel = self.bot.get_channel(room["channel_id"])
        if channel is None or not room.get("message_id"):
            return None
        try:
            msg = await channel.fetch_message(room["message_id"])
            await msg.edit(**board_kwargs(
                self.board_view(room, channel.guild)))
            return msg
        except discord.HTTPException:
            return None

    async def _show_on_board(self, room, view, files=None):
        """Hiện tổng kết/thiếu người bằng cách sửa chính board gốc.

        Không gửi container mới: board phòng chờ phía trên còn
        đếm ngược + nút Tham gia mở sẽ mâu thuẫn với kết quả.
        Board gốc bị xóa thì mới gửi tin thay thế và ghi lại
        message_id.
        """
        channel = self.bot.get_channel(room["channel_id"])
        if channel is None:
            return None
        if room.get("message_id"):
            try:
                msg = await channel.fetch_message(room["message_id"])
                await msg.edit(**board_kwargs(view, files=files))
                return msg
            except discord.HTTPException:
                pass
        msg = await send_room_summary(
            channel, room.get("message_id"), view=view, files=files)
        latest = self.store.get("bingo_rooms", room["_id"]) or room
        latest["message_id"] = msg.id
        self.store.put("bingo_rooms", room["_id"], latest)
        room["message_id"] = msg.id
        return msg


    def _card_png(self, room, uid, name, win_line=None) -> bytes:
        player = room["players"][str(uid)]
        pot = int(room["ticket_price"]) * len(room.get("players", {}))
        return render_bingo_card(
            player["card"], room.get("drawn", []), win_line,
            player_name=name, ticket=int(room["ticket_price"]),
            pot=pot)

    def _card_file(self, room, uid, name, win_line=None,
                   filename="bingo-card.png"):
        return discord.File(
            io.BytesIO(self._card_png(room, uid, name, win_line)),
            filename)

    # -- nút bấm ----------------------------------------------------------
    async def action(self, interaction, action, room_id):
        room = self.store.get("bingo_rooms", room_id)
        if not room or room.get("status") == "done":
            return await interaction.response.send_message(
                "Phòng Bingo này kết thúc rồi.", ephemeral=True)
        uid = str(interaction.user.id)
        if action == "join":
            return await self._join(interaction, room)
        if action == "view":
            player = room.get("players", {}).get(uid)
            if player is None:
                return await interaction.response.send_message(
                    "Cậu chưa mua vé phòng này, bấm Tham gia trước "
                    "nhé.", ephemeral=True)
            card = player["card"]
            drawn = room.get("drawn", [])
            line = winning_line(card, drawn)
            text = (
                f"# {self.em('yan24_ticket', interaction.guild)} "
                f"Thẻ Bingo của {interaction.user.mention}\n"
                f"Hàng gần đủ nhất: "
                f"**{best_progress(card, drawn)}/5** • Đã quay "
                f"**{len(drawn)}/75** số"
                + ("\n🎉 **ĐỦ HÀNG RỒI — bấm BINGO! ngay!**"
                   if line else ""))
            name = getattr(interaction.user, "display_name", "") \
                or str(interaction.user)
            return await interaction.response.send_message(
                view=BoardView(timeout=None).set_board(
                    text=text, accent=GOLD if line else PINK,
                    image="bingo-card.png"),
                file=self._card_file(room, uid, name, line),
                ephemeral=True)
        if action == "bingo":
            return await self._call_bingo(interaction, room)

    async def _join(self, interaction, room):
        if room["status"] != "waiting" \
                or time.time() >= room["deadline"]:
            return await interaction.response.send_message(
                "Phòng này quay số rồi, chờ ván mới nhé.",
                ephemeral=True)
        uid = str(interaction.user.id)
        if uid in room.get("players", {}):
            return await interaction.response.send_message(
                "Cậu có vé rồi, bấm Xem thẻ của tôi để xem thẻ nhé.",
                ephemeral=True)
        price = int(room["ticket_price"])
        user = self.store.user(interaction.user.id)
        if nk.gold_of(user) < price:
            return await interaction.response.send_message(
                f"Không đủ $ mua vé: vé **{price:,} $**, cậu có "
                f"**{nk.gold_of(user):,} $**.", ephemeral=True)
        nk.add_gold(user, -price)
        self.store.save_user(user)
        # Thẻ khác nhau từng người: trùng hệt thì sinh lại.
        existing = {tuple(tuple(r) for r in p["card"])
                    for p in room["players"].values()}
        card = make_card()
        while tuple(tuple(r) for r in card) in existing:
            card = make_card()
        room["players"][uid] = {"card": card, "paid": True,
                                "refunded": False}
        self.store.put("bingo_rooms", room["_id"], room)
        name = getattr(interaction.user, "display_name", "") \
            or str(interaction.user)
        await interaction.response.send_message(
            f"{self.em('yan24_ticket', interaction.guild)} Đã mua "
            f"vé **{price:,}** {self._gold(interaction.guild)} — "
            f"thẻ của cậu đây, đủ hàng thì bấm **BINGO!** nhé.",
            file=self._card_file(room, uid, name),
            ephemeral=True)
        await self._edit_board(room)

    async def _call_bingo(self, interaction, room):
        uid = str(interaction.user.id)
        player = room.get("players", {}).get(uid)
        if player is None:
            return await interaction.response.send_message(
                "Cậu không có vé phòng này nên hô Bingo không "
                "tính nhé.", ephemeral=True)
        if room["status"] not in ("drawing", "grace"):
            return await interaction.response.send_message(
                "Chưa quay số, chưa hô Bingo được.", ephemeral=True)
        lock_until = float(room.get("bingo_lock_until", {})
                           .get(uid, 0))
        if time.time() < lock_until:
            return await interaction.response.send_message(
                f"Bấm hụt rồi, nút Bingo của cậu khóa thêm "
                f"**{int(lock_until - time.time()) + 1} giây** nữa.",
                ephemeral=True)
        if winning_line(player["card"], room.get("drawn", [])) \
                is None:
            room.setdefault("bingo_lock_until", {})[uid] = \
                time.time() + BINGO_LOCK_SECONDS
            self.store.put("bingo_rooms", room["_id"], room)
            return await interaction.response.send_message(
                f"Chưa đủ hàng đâu, hàng gần nhất mới "
                f"**{best_progress(player['card'], room['drawn'])}/5**. "
                f"Nút Bingo khóa {BINGO_LOCK_SECONDS} giây chống "
                f"spam nhé.", ephemeral=True)
        await ack_interaction(interaction)
        winners = self._complete_players(room)
        await self._settle(room["_id"], winners,
                           reason=f"<@{uid}> hô BINGO")

    def _complete_players(self, room):
        """Người đủ hàng, xếp theo thứ tự số quay làm đủ hàng."""
        out = []
        for uid, player in room.get("players", {}).items():
            if winning_line(player["card"], room.get("drawn", [])):
                since = room.get("complete_since", {}).get(
                    uid, len(room.get("drawn", [])))
                out.append((since, int(uid)))
        return [uid for _since, uid in sorted(out)]

    # -- vòng quay --------------------------------------------------------
    def _schedule(self, room_id):
        task = self._tasks.get(room_id)
        if task is None or task.done():
            self._tasks[room_id] = asyncio.create_task(
                self._watch(room_id))

    async def _watch(self, room_id):
        try:
            while True:
                room = self.store.get("bingo_rooms", room_id)
                if not room or room.get("status") == "done":
                    return
                if room["status"] == "waiting":
                    wait = room["deadline"] - time.time()
                    if wait > 0:
                        await asyncio.sleep(min(wait, 1))
                        continue
                    if len(room.get("players", {})) < 2:
                        await self._refund_room(room_id)
                        return
                    room["status"] = "drawing"
                    room["next_draw_at"] = time.time() + 1
                    self.store.put("bingo_rooms", room_id, room)
                    await self._edit_board(room)
                    continue
                if room["status"] == "grace":
                    wait = room["grace_deadline"] - time.time()
                    if wait > 0:
                        await asyncio.sleep(min(wait, 0.5))
                        continue
                    winners = self._complete_players(room)
                    # Tự chốt: chỉ người đủ hàng đầu tiên theo thứ
                    # tự quay (cùng lượt quay thì chia đều).
                    if winners:
                        since = room.get("complete_since", {})
                        first = min(since.get(str(w),
                                              len(room["drawn"]))
                                    for w in winners)
                        winners = [w for w in winners
                                   if since.get(str(w),
                                                len(room["drawn"]))
                                   == first]
                    await self._settle(
                        room_id, winners,
                        reason="Không ai hô, bot tự chốt người đủ "
                               "hàng đầu tiên")
                    return
                # drawing
                wait = (room.get("next_draw_at") or 0) - time.time()
                if wait > 0:
                    await asyncio.sleep(min(wait, 0.5))
                    continue
                await self._draw(room_id)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[inky] Task bingo {room_id} chết: "
                  f"{type(exc).__name__}: {exc}")

    async def _draw(self, room_id):
        room = self.store.get("bingo_rooms", room_id)
        if not room or room["status"] != "drawing":
            return
        remaining = [n for n in range(1, 76)
                     if n not in room.get("drawn", [])]
        if not remaining:
            # Quay hết 75 số chắc chắn mọi thẻ đủ hàng.
            await self._settle(room_id, self._complete_players(room),
                               reason="Quay hết 75 số")
            return
        number = random.choice(remaining)
        room["drawn"] = room.get("drawn", []) + [number]
        room["next_draw_at"] = time.time() + DRAW_SECONDS
        for uid, player in room.get("players", {}).items():
            if uid not in room.setdefault("complete_since", {}) and \
                    winning_line(player["card"], room["drawn"]):
                room["complete_since"][uid] = len(room["drawn"])
        if room["complete_since"] and not room.get("grace_deadline"):
            room["status"] = "grace"
            room["grace_deadline"] = time.time() + GRACE_SECONDS
        self.store.put("bingo_rooms", room_id, room)
        await self._edit_board(room)

    # -- chốt / hoàn vé -----------------------------------------------------
    def settle_money(self, room, winners):
        """Chia 90% quỹ cho winners, idempotent theo winners_paid."""
        price = int(room["ticket_price"])
        pot = price * len(room.get("players", {}))
        prize = pot * 90 // 100
        each = prize // len(winners) if winners else 0
        room["winners"] = [int(w) for w in winners]
        room["payout_each"] = each
        room["pot"] = pot
        paid = set(room.get("winners_paid", []))
        for uid in winners:
            if int(uid) in paid:
                continue
            user = self.store.user(int(uid))
            nk.add_gold(user, each)
            self.store.save_user(user)
            paid.add(int(uid))
            room["winners_paid"] = sorted(paid)
            self.store.put("bingo_rooms", room["_id"], room)
        room["settled"] = True
        self.store.put("bingo_rooms", room["_id"], room)
        return pot, each

    async def _settle(self, room_id, winners, reason):
        if room_id in self._settling:
            return
        self._settling.add(room_id)
        try:
            room = self.store.get("bingo_rooms", room_id)
            if not room or room.get("status") == "done":
                return
            if not winners:
                winners = self._complete_players(room)
            room["status"] = "done"
            room["settle_reason"] = reason
            self.store.put("bingo_rooms", room_id, room)
            pot, each = self.settle_money(room, winners)
            room = self.store.get("bingo_rooms", room_id) or room
            channel = self.bot.get_channel(room["channel_id"])
            if channel is not None and not room.get("summary_sent"):
                room["summary_sent"] = True
                self.store.put("bingo_rooms", room_id, room)
                try:
                    view, files = self.summary_view(
                        room, channel.guild)
                    await self._show_on_board(room, view, files=files)
                except Exception:
                    room["summary_sent"] = False
                    self.store.put("bingo_rooms", room_id, room)
                    raise
            self.store.delete("bingo_rooms", room_id)
            self._tasks.pop(room_id, None)
        finally:
            self._settling.discard(room_id)

    def summary_view(self, room, guild=None):
        gold = self._gold(guild)
        drawn = room.get("drawn", [])
        last = drawn[-1] if drawn else None
        winners = room.get("winners", [])
        lines = [
            f"# {self.em('yan21_trophy', guild)} BINGO! "
            f"{self.em('yan21_confetti', guild)}",
            f"{room.get('settle_reason', 'BINGO')} • Số chốt: "
            f"**{letter_of(last)}-{last}** sau **{len(drawn)}** "
            f"số quay.",
            f"Quỹ **{room.get('pot', 0):,}** {gold} • Thắng nhận "
            f"90% quỹ chia đều: mỗi người "
            f"**{room.get('payout_each', 0):,}** {gold}.",
        ]
        files, images = [], []
        for uid in winners:
            player = room["players"][str(uid)]
            line = winning_line(player["card"], drawn)
            lines.append(
                f"{self.em('yan21_crown', guild)} <@{uid}> nhận "
                f"**{room.get('payout_each', 0):,}** {gold}")
            member = guild.get_member(int(uid)) if guild else None
            name = (member.display_name if member
                    else f"Người chơi {uid}")
            filename = f"bingo-win-{uid}.png"
            files.append(self._card_file(room, uid, name, line,
                                         filename))
            images.append(filename)
        rows = [[
            BingoNewButton(room["ticket_price"],
                           emoji=self.em("yan24_cage", guild)),
            CasinoBalButton(emoji=self.em("yan12_bag", guild)),
        ]]
        view = BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=rows,
            image=images or None)
        return view, files

    async def _refund_room(self, room_id):
        room = self.store.get("bingo_rooms", room_id)
        if not room:
            return
        price = int(room["ticket_price"])
        for uid, player in room.get("players", {}).items():
            if player.get("refunded"):
                continue
            user = self.store.user(int(uid))
            nk.add_gold(user, price)
            self.store.save_user(user)
            player["refunded"] = True
            self.store.put("bingo_rooms", room_id, room)
        room["status"] = "done"
        room["refunded"] = True
        self.store.put("bingo_rooms", room_id, room)
        channel = self.bot.get_channel(room["channel_id"])
        if channel is not None:
            view = BoardView(timeout=None).set_board(
                text=(
                    f"# {self.em('yan24_cage', channel.guild)} "
                    f"BINGO — THIẾU NGƯỜI\nPhòng chờ hết giờ mà "
                    f"chưa đủ 2 người, vé **{price:,}** "
                    f"{self._gold(channel.guild)} đã hoàn 100% cho "
                    f"người đã mua."),
                accent=GREY,
                rows=[[BingoNewButton(
                    price, emoji=self.em("yan24_cage",
                                         channel.guild)),
                    CasinoBalButton(
                        emoji=self.em("yan12_bag", channel.guild))]])
            try:
                await self._show_on_board(room, view, files=[])
            except Exception:
                pass
        self.store.delete("bingo_rooms", room_id)
        self._tasks.pop(room_id, None)
