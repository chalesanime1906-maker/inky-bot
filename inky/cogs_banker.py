"""Tài xỉu nhà cái người chơi: một người ôm quỹ làm cái, cả kênh
cược chống nhà cái. Quỹ giữ ngay khi mở sòng, cược bảo chứng theo
kịch bản trả nhiều nhất nên quỹ không bao giờ âm. Phòng dùng chung
khóa 1 casino/kênh với tài xỉu/bầu cua/xóc đĩa bot. State bền trong
``nhacai_rooms``: restart giữa quay/mở xúc xắc chốt tiếp không trả
đôi, ván tiếp/đóng rút quỹ idempotent qua cờ paid/pool_applied/
refunded.
"""
import asyncio
import random
import time
import traceback
import uuid

import discord
from discord.ext import commands

from . import neko_logic as nk, util
from .common import (BoardView, CasinoBalButton, CasinoDetailButton,
                     _btn_emoji, ack_interaction, board_kwargs,
                     casino_rows, casino_summary_embed,
                     claim_response, extend_restart_deadline,
                     reply_ephemeral, restart_notice_text,
                     send_room_summary, text_board)

POOL_MIN, POOL_MAX = 1_000, 1_000_000
MAX_BET_CAP = 250_000
ROUND_SECONDS = 45
NEXT_DELAY = 10
GOLD = discord.Color.from_rgb(252, 211, 77)
RED = discord.Color.from_rgb(231, 76, 60)
GREEN = discord.Color.from_rgb(46, 204, 113)
GREY = discord.Color.from_rgb(127, 140, 141)


def choice_wins_total(choice: str, total: int) -> bool:
    """Cửa thắng theo tổng 3-18 (bão 3/18: Tài/Xỉu đều thua)."""
    if choice == "tai":
        return 11 <= total <= 17
    if choice == "xiu":
        return 4 <= total <= 10
    if choice == "chan":
        return total % 2 == 0
    if choice == "le":
        return total % 2 == 1
    if choice.startswith("so"):
        return total == int(choice[2:])
    return False


def payout_mult(choice: str) -> int:
    return 11 if choice.startswith("so") else 2


def worst_net_obligation(bets) -> int:
    """Nghĩa vụ ròng xấu nhất nhà cái phải gánh: max theo tổng
    3-18 của (tổng trả - tổng cược). Quỹ >= số này thì mọi kết
    quả quỹ còn >= 0."""
    stakes = sum(int(b["amount"]) for b in bets or [])
    worst = -stakes
    for total in range(3, 19):
        payout = sum(int(b["amount"]) * payout_mult(b["choice"])
                     for b in bets or []
                     if choice_wins_total(b["choice"], total))
        worst = max(worst, payout - stakes)
    return worst


def max_additional_bet(bets, pool: int, choice: str) -> int:
    """Cược thêm tối đa vào ``choice`` mà quỹ vẫn bảo chứng nổi."""
    stakes = sum(int(b["amount"]) for b in bets or [])
    mult = payout_mult(choice)
    cap = None
    for total in range(3, 19):
        if not choice_wins_total(choice, total):
            continue
        payout = sum(int(b["amount"]) * payout_mult(b["choice"])
                     for b in bets or []
                     if choice_wins_total(b["choice"], total))
        # payout + mult*x - (stakes + x) <= pool
        room = (pool + stakes - payout) // (mult - 1)
        cap = room if cap is None else min(cap, room)
    return max(0, cap if cap is not None else 0)


class BankerBetModal(discord.ui.Modal):
    def __init__(self, cog, room_id, choice):
        super().__init__(title=f"Cược {nk.CHOICE_LABELS[choice]} "
                               "chống nhà cái")
        self.cog, self.room_id, self.choice = cog, room_id, choice
        self.amount = discord.ui.TextInput(
            label="Số $ muốn cược", placeholder="vd 10000 hoặc 10k",
            max_length=12, required=True)
        self.add_item(self.amount)

    async def on_submit(self, interaction):
        await self.cog.place_bet(interaction, self.room_id,
                                 self.choice, self.amount.value)


class BankerBetButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_nhacai_bet:(?P<room>[A-Za-z0-9_-]+):"
                 r"(?P<choice>tai|xiu|chan|le|so\d+)"):
    def __init__(self, room_id, choice, label, style, disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, disabled=disabled,
            custom_id=f"inky_nhacai_bet:{room_id}:{choice}"))
        self.room_id, self.choice = room_id, choice

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["room"], match["choice"], item.label,
                   item.style, item.disabled)

    async def callback(self, interaction):
        # Modal NGAY, không đọc store kiểm phòng/nhà cái trước:
        # place_bet lúc submit kiểm đủ khóa hạn/tự cược/bảo chứng
        # và báo ephemeral rõ. Claim chống dispatch đôi mở 2 modal.
        async with claim_response(interaction) as claimed:
            if not claimed:
                return
            cog = interaction.client.get_cog("Banker")
            if cog is None:
                return await interaction.response.send_message(
                    "Bot chưa sẵn sàng, bấm lại sau nhé.",
                    ephemeral=True)
            await interaction.response.send_modal(
                BankerBetModal(cog, self.room_id, self.choice))


class BankerActionButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_nhacai:(?P<action>roll|close|next):"
                 r"(?P<room>[A-Za-z0-9_-]+)"):
    def __init__(self, action, room_id, label, style, emoji=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            disabled=disabled,
            custom_id=f"inky_nhacai:{action}:{room_id}"))
        self.action, self.room_id = action, room_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], match["room"], item.label,
                   item.style, disabled=item.disabled)

    async def callback(self, interaction):
        # Ack ngay trước đọc store/đóng sòng (API sửa board chậm):
        # ack False = dispatch trùng, bản đầu đang xử lý.
        if not await ack_interaction(interaction, ephemeral=True):
            return
        cog = interaction.client.get_cog("Banker")
        if cog is None:
            return await interaction.followup.send(
                "Bot chưa sẵn sàng, bấm lại sau nhé.", ephemeral=True)
        await cog.action(interaction, self.action, self.room_id)


BANKER_DYNAMIC_ITEMS = (BankerBetButton, BankerActionButton)


class Banker(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._tasks: dict[str, asyncio.Task] = {}
        self._open_locks: dict[int, asyncio.Lock] = {}
        self._settling: set[str] = set()
        self._bet_lock = asyncio.Lock()  # serialize cược nhà cái

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def _gold(self, guild=None):
        return self.em("yan8_gold", guild)

    # -- khóa phòng casino chung kênh ---------------------------------
    def _active_casino_room(self, channel_id):
        for coll, label in (("nhacai_rooms", "tài xỉu nhà cái"),
                            ("taixiu_rooms", "tài xỉu"),
                            ("baucua_rooms", "bầu cua"),
                            ("xocdia_rooms", "xóc đĩa")):
            for room in self.store.list_all(coll):
                if room.get("channel_id") != channel_id:
                    continue
                if coll != "nhacai_rooms" and room.get("settled") \
                        and room.get("summary_sent"):
                    self.store.delete(coll, room["_id"])
                    continue
                if room.get("status") in ("open", "locked", "between"):
                    return label, room
        return None, None

    @commands.Cog.listener()
    async def on_ready(self):
        for room in self.store.list_all("nhacai_rooms"):
            if room.get("status") == "closed":
                if room.get("refunded"):
                    self.store.delete("nhacai_rooms", room["_id"])
                else:
                    self._schedule(room["_id"])
            elif room.get("status") in ("open", "locked", "between"):
                if room.get("status") == "open":
                    extend_restart_deadline(
                        self.store, "nhacai_rooms", room,
                        round_seconds=ROUND_SECONDS)
                self._schedule(room["_id"])

    # -- lệnh mở sòng ---------------------------------------------------
    @commands.hybrid_command(
        name="nhacai",
        description="Làm nhà cái tài xỉu ôm quỹ cho cả kênh cược")
    @discord.app_commands.describe(
        quy="Quỹ nhà cái 1.000-1.000.000 $ (vd 100k)",
        maxcuoc="Cược tối đa mỗi người/ván (mặc định 10% quỹ)")
    async def nhacai(self, ctx, quy: str, maxcuoc: str = None):
        async def reply(text):
            await ctx.send(text, ephemeral=bool(ctx.interaction))

        pool = nk.parse_add_money_amount(quy)
        if pool is None or not POOL_MIN <= pool <= POOL_MAX:
            return await reply(
                f"Quỹ nhà cái từ **{POOL_MIN:,}** tới "
                f"**{POOL_MAX:,}** $ nhé, vd `iynhacai 100k`.")
        if maxcuoc is None:
            max_bet = max(30, min(MAX_BET_CAP, pool // 10))
        else:
            max_bet = nk.parse_add_money_amount(maxcuoc)
            if max_bet is None or not 30 <= max_bet <= MAX_BET_CAP:
                return await reply(
                    f"Max cược mỗi người từ **30** tới "
                    f"**{MAX_BET_CAP:,}** $ nhé.")
        user = self.store.user(ctx.author.id)
        if nk.gold_of(user) < pool:
            return await reply(
                f"Không đủ $ làm quỹ: cậu có "
                f"**{nk.gold_of(user):,}**, quỹ cần **{pool:,}**.")
        lock = self._open_locks.setdefault(ctx.channel.id,
                                           asyncio.Lock())
        async with lock:
            label, room = self._active_casino_room(ctx.channel.id)
            if room is not None:
                link = ""
                if room.get("message_id") and ctx.guild:
                    link = (f"\nhttps://discord.com/channels/"
                            f"{ctx.guild.id}/{ctx.channel.id}/"
                            f"{room['message_id']}")
                return await reply(
                    f"{self.em('yan23_chip', ctx.guild)} Phòng "
                    f"{label} đang chạy trong kênh này rồi, chờ "
                    f"phòng đó xong đã nhé.{link}")
            # Trừ quỹ ngay, lưu phòng trước khi gửi bảng: gửi lỗi
            # thì hoàn quỹ, không mất tiền oan.
            nk.add_gold(user, -pool)
            self.store.save_user(user)
            room_id = uuid.uuid4().hex[:10]
            room = {
                "_id": room_id,
                "channel_id": ctx.channel.id,
                "guild_id": ctx.guild.id if ctx.guild else None,
                "banker_id": ctx.author.id,
                "pool": pool, "initial_pool": pool,
                "max_bet": max_bet, "round": 1,
                "status": "open", "phase": "open",
                "bets": [], "deadline": time.time() + ROUND_SECONDS,
                "empty_streak": 0, "close_after": False,
                "dice": None, "paid": False, "pool_applied": False,
                "summary_sent": False, "refunded": False,
            }
            room = self.store.put("nhacai_rooms", room_id, room)
            try:
                if ctx.interaction:
                    await ctx.defer()
                await self._send_round_board(ctx.channel, room,
                                             send=ctx.send)
            except Exception:
                print(f"[inky] Lỗi mở sòng nhà cái {room_id}:")
                traceback.print_exc()
                self.store.delete("nhacai_rooms", room_id)
                user = self.store.user(ctx.author.id)
                nk.add_gold(user, pool)
                self.store.save_user(user)
                return await reply(
                    "Mở sòng lỗi, quỹ đã hoàn lại đủ nhé.")
            self._schedule(room_id)

    # -- bảng phòng -----------------------------------------------------
    def board_embed(self, room, guild=None, locked=False):
        dealer = self.em("yan23_dealer", guild)
        chip = self.em("yan23_chip", guild)
        table = self.em("yan23_table", guild)
        gold = self._gold(guild)
        total_bet = sum(int(b["amount"]) for b in room.get("bets", []))
        oblig = max(0, worst_net_obligation(room.get("bets", [])))
        if locked:
            return discord.Embed(
                title=f"# {dealer} TÀI XỈU NHÀ CÁI — ĐÃ KHÓA CƯỢC",
                description=(
                    f"Nhà cái <@{room['banker_id']}> đang mở bát "
                    f"ván **{room['round']}**...\n"
                    f"{chip} Quỹ **{room['pool']:,}** {gold} • "
                    f"Tổng cược **{total_bet:,}** {gold}"),
                color=RED)
        left = int(room.get("deadline", 0))
        desc = (
            f"{table} Nhà cái **<@{room['banker_id']}>** ôm quỹ "
            f"**{room['pool']:,}** {gold} • Ván **{room['round']}**"
            f" • Max/người **{room['max_bet']:,}** {gold}\n"
            f"{chip} Tổng cược **{total_bet:,}** {gold} • Bảo "
            f"chứng **{oblig:,}/{room['pool']:,}** {gold} • "
            f"Khóa <t:{left}:R>\n"
            f"Chọn cửa nhập $: **Tài/Xỉu/Chẵn/Lẻ** x2 • "
            f"**Số cụ thể** x11")
        if room.get("close_after"):
            desc += ("\n🏁 Nhà cái đã báo **đóng sòng sau ván này**, "
                     "cược ván cuối đi nhé!")
        return discord.Embed(
            title=f"# {dealer} TÀI XỈU NHÀ CÁI",
            description=desc, color=GOLD)

    def board_view(self, room, guild=None, disabled=False):
        labels = {"xiu": "Xỉu", "tai": "Tài",
                  "chan": "Chẵn", "le": "Lẻ"}
        styles = {"xiu": discord.ButtonStyle.success,
                  "tai": discord.ButtonStyle.success,
                  "chan": discord.ButtonStyle.danger,
                  "le": discord.ButtonStyle.danger}
        grouped = [[] for _ in range(5)]
        for choice in nk.TAIXIU_CHOICES:
            row = 0 if choice in labels else 1 + (int(choice[2:]) - 3) // 4
            grouped[row].append(BankerBetButton(
                room["_id"], choice,
                labels.get(choice) or f"Số {choice[2:]}",
                styles.get(choice, discord.ButtonStyle.primary),
                disabled=disabled))
        has_bets = bool(room.get("bets"))
        grouped.append([
            BankerActionButton(
                "roll", room["_id"], "Quay sớm",
                discord.ButtonStyle.success,
                emoji=self.em("yan13_dice", guild),
                disabled=disabled or not has_bets),
            BankerActionButton(
                "close", room["_id"],
                "Đóng sòng sau ván này" if has_bets else "Rút quỹ",
                discord.ButtonStyle.danger,
                emoji=self.em("yan23_chipstack", guild),
                disabled=disabled),
            CasinoBalButton(emoji=self.em("yan12_bag", guild)),
            CasinoDetailButton("nhacai", disabled=disabled),
        ])
        return BoardView(timeout=None).set_board(
            self.board_embed(room, guild, locked=disabled),
            rows=grouped)

    async def _send_round_board(self, channel, room, send=None):
        send = send or channel.send
        # Deadline duy nhất tính từ lúc board lên kênh: board và
        # tin đếm ngược cùng một timestamp nên không lệch nhau
        # (trước đây deadline tính từ lúc gõ lệnh, gửi 3 tin mất
        # vài giây, đếm ngược số cứng lệch timestamp board).
        room["deadline"] = time.time() + ROUND_SECONDS
        room["opened_at"] = time.time()
        room.pop("restart_notice", None)
        room.pop("restart_notice_until", None)
        room.pop("restart_extended_at", None)
        self.store.put("nhacai_rooms", room["_id"], room)
        msg = await send(view=self.board_view(room, channel.guild))
        roll = self.em("yan13_dice", channel.guild)
        countdown = await channel.send(
            f"Đếm ngược: khóa cược <t:{int(room['deadline'])}:R>")
        dice_msg = await channel.send(f"{roll} {roll} {roll}")
        room = self.store.get("nhacai_rooms", room["_id"]) or room
        room.update(message_id=msg.id, countdown_id=countdown.id,
                    dice_id=dice_msg.id)
        self.store.put("nhacai_rooms", room["_id"], room)
        return room

    async def _edit_board(self, room, disabled=False):
        channel = self.bot.get_channel(room["channel_id"])
        if channel is None or not room.get("message_id"):
            return None
        try:
            msg = await channel.fetch_message(room["message_id"])
            await msg.edit(**board_kwargs(
                self.board_view(room, channel.guild,
                                disabled=disabled)))
            return msg
        except discord.HTTPException:
            return None

    async def _show_on_board(self, room, view):
        """Hiện trạng thái mới bằng cách sửa chính board gốc.

        Tổng kết/đóng sòng không gửi container mới nữa (board cũ
        phía trên còn đếm ngược + nút cược mở gây mâu thuẫn).
        Board gốc bị xóa thì mới gửi tin thay thế và ghi lại
        message_id để lần sửa sau vẫn đúng một board.
        """
        channel = self.bot.get_channel(room["channel_id"])
        if channel is None:
            return None
        if room.get("message_id"):
            try:
                msg = await channel.fetch_message(room["message_id"])
                await msg.edit(**board_kwargs(view))
                return msg
            except discord.HTTPException:
                pass
        msg = await send_room_summary(
            channel, room.get("message_id"), view=view)
        latest = self.store.get("nhacai_rooms", room["_id"]) or room
        latest["message_id"] = msg.id
        self.store.put("nhacai_rooms", room["_id"], latest)
        room["message_id"] = msg.id
        return msg

    # -- đặt cược -------------------------------------------------------
    async def place_bet(self, interaction, room_id, choice, raw):
        # Ack ephemeral NGAY khi submit modal trước đọc/ghi store
        # (ghi JSON fsync từng làm quá 3 giây). Dispatch trùng ack
        # False -> dừng chống trừ đôi; lock serialize cược song
        # song khỏi ghi đè bet/bảo chứng tính trên dữ liệu cũ.
        if not await ack_interaction(interaction, ephemeral=True):
            return
        async with self._bet_lock:
            room = self.store.get("nhacai_rooms", room_id)
            if not room or room.get("status") != "open" \
                    or time.time() >= room.get("deadline", 0):
                return await reply_ephemeral(
                    interaction, "Ván nhà cái này đã kết thúc/"
                    "khóa cược rồi, chưa trừ đồng nào nhé.")
            if interaction.user.id == room["banker_id"]:
                return await reply_ephemeral(
                    interaction,
                    "Nhà cái không tự cược phòng mình được, ngồi "
                    "ôm quỹ thôi nhé.")
            amount = nk.parse_add_money_amount(raw)
            if amount is None or amount <= 0:
                return await reply_ephemeral(
                    interaction,
                    "Nhập số $ nguyên nhé, vd `10000` hoặc `10k`.")
            mine = sum(int(b["amount"]) for b in room.get("bets", [])
                       if b["user_id"] == interaction.user.id)
            if mine + amount > room["max_bet"]:
                return await reply_ephemeral(
                    interaction,
                    f"Ván này mỗi người cược tối đa "
                    f"**{room['max_bet']:,}** $, cậu đã cược "
                    f"**{mine:,}** rồi.")
            cover = max_additional_bet(room.get("bets", []),
                                       room["pool"], choice)
            if amount > cover:
                return await reply_ephemeral(
                    interaction,
                    f"Quỹ nhà cái không bảo chứng nổi cửa này: quỹ "
                    f"**{room['pool']:,}** $ chỉ còn bảo chứng được "
                    f"**{cover:,}** $ cho cửa "
                    f"**{nk.CHOICE_LABELS[choice]}**. Cược ít lại "
                    f"hoặc chọn cửa khác nhé, chưa trừ đồng nào.")
            user = self.store.user(interaction.user.id)
            if nk.gold_of(user) < amount:
                return await reply_ephemeral(
                    interaction,
                    f"Không đủ $: cậu có **{nk.gold_of(user):,} $**.")
            nk.add_gold(user, -amount)
            bets = room.get("bets", [])
            for bet in bets:
                if bet["user_id"] == interaction.user.id \
                        and bet["choice"] == choice:
                    bet["amount"] += amount
                    break
            else:
                bets.append({"user_id": interaction.user.id,
                             "choice": choice, "amount": amount,
                             "paid": False, "net": 0})
            room["bets"] = bets
            # Trừ $ + ghi cược một lần persist.
            self.store.put_many([
                ("users", str(interaction.user.id), user),
                ("nhacai_rooms", room_id, room)])
            balance = nk.gold_of(user)
            banker_id = room["banker_id"]
        await reply_ephemeral(
            interaction,
            f"{self.em('yan10_tick', interaction.guild)} Đã cược "
            f"**{amount:,}** {self._gold(interaction.guild)} vào "
            f"**{nk.CHOICE_LABELS[choice]}** chống nhà cái "
            f"<@{banker_id}>. Số dư còn **{balance:,}** $.")
        # Sửa board cập nhật tổng cược ngoài lock (API chậm không
        # chặn cược người khác), đọc room mới nhất kẻo ghi đè.
        latest = self.store.get("nhacai_rooms", room_id)
        if latest and latest.get("status") == "open":
            await self._edit_board(latest)

    # -- nút nhà cái ------------------------------------------------------
    async def action(self, interaction, action, room_id):
        room = self.store.get("nhacai_rooms", room_id)
        if not room or room.get("status") == "closed":
            return await reply_ephemeral(
                interaction, "Sòng này đóng rồi.")
        if interaction.user.id != room["banker_id"]:
            return await reply_ephemeral(
                interaction,
                f"Nút này của nhà cái <@{room['banker_id']}> "
                f"thôi nhé.")
        if action == "roll":
            if room.get("status") != "open" or not room.get("bets"):
                return await reply_ephemeral(
                    interaction,
                    "Có ít nhất 1 cược mới quay sớm được.")
            room["deadline"] = time.time()
            room["status"] = room["phase"] = "locked"
            self.store.put("nhacai_rooms", room_id, room)
            await ack_interaction(interaction)
            self._schedule(room_id)
            return
        if action == "next":
            if room.get("status") != "between":
                return await reply_ephemeral(
                    interaction,
                    "Ván đang chạy, chưa tới ván tiếp được.")
            room["next_at"] = time.time()
            self.store.put("nhacai_rooms", room_id, room)
            await ack_interaction(interaction)
            self._schedule(room_id)
            return
        # close
        if room.get("status") == "open" and room.get("bets"):
            room["close_after"] = True
            self.store.put("nhacai_rooms", room_id, room)
            await reply_ephemeral(
                interaction,
                "Đã báo đóng sòng sau ván này, chốt ván xong quỹ "
                "còn lại tự hoàn về nhà cái.")
            await self._edit_board(room)
            return
        if room.get("status") == "locked":
            room["close_after"] = True
            self.store.put("nhacai_rooms", room_id, room)
            return await reply_ephemeral(
                interaction,
                "Đang chốt ván, xong ván này sòng tự đóng rút quỹ.")
        # open chưa cược / between: đóng rút quỹ ngay
        await ack_interaction(interaction)
        await self._close_room(room_id, reason="Nhà cái đóng sòng")

    # -- vòng đời phòng ---------------------------------------------------
    def _schedule(self, room_id):
        task = self._tasks.get(room_id)
        if task is None or task.done():
            self._tasks[room_id] = asyncio.create_task(
                self._watch(room_id))

    async def _watch(self, room_id):
        try:
            while True:
                room = self.store.get("nhacai_rooms", room_id)
                if not room:
                    return
                status = room.get("status")
                if status == "closed":
                    if not room.get("refunded"):
                        await self._close_room(
                            room_id, reason=room.get("close_reason")
                            or "Sòng đóng")
                    return
                if status == "open":
                    await self._countdown(room)
                    room = self.store.get("nhacai_rooms", room_id)
                    if not room or room.get("status") == "closed":
                        continue
                    if room.get("status") == "open":
                        room["status"] = room["phase"] = "locked"
                        self.store.put("nhacai_rooms", room_id, room)
                    await self._settle_round(room_id)
                    continue
                if status == "locked":
                    await self._settle_round(room_id)
                    continue
                if status == "between":
                    wait = room.get("next_at", 0) - time.time()
                    if wait > 0:
                        await asyncio.sleep(min(wait, 1))
                        continue
                    await self._open_next_round(room_id)
                    continue
                return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[inky] Task nhà cái {room_id} chết: "
                  f"{type(exc).__name__}: {exc}")

    async def _countdown(self, room):
        room_id = room["_id"]
        room = self.store.get("nhacai_rooms", room_id) or room
        if restart_notice_text(room):
            # Board/tin đếm ngược mang timestamp deadline mới.
            await self._edit_board(room)
            channel0 = self.bot.get_channel(room["channel_id"])
            if channel0 is not None and room.get("countdown_id"):
                try:
                    cmsg = await channel0.fetch_message(
                        room["countdown_id"])
                    await cmsg.edit(content=restart_notice_text(room))
                except discord.HTTPException:
                    pass
        channel = self.bot.get_channel(room["channel_id"])
        countdown_msg = None
        if channel is not None and room.get("countdown_id"):
            try:
                countdown_msg = await channel.fetch_message(
                    room["countdown_id"])
            except discord.HTTPException:
                countdown_msg = None

        async def tick(mark):
            current = self.store.get("nhacai_rooms", room_id)
            if not current or current.get("status") != "open":
                return False
            # Trước 10 giây cuối tin đếm ngược là timestamp tự
            # chạy cùng mốc board; 10 giây cuối mới sửa số từng
            # giây cho hồi hộp, vẫn khớp deadline đó.
            notice = restart_notice_text(current)
            if countdown_msg is not None and (mark <= 10 or notice):
                try:
                    await countdown_msg.edit(content=(
                        f"{notice}\nĐếm ngược: {mark} giây"
                        if notice else f"Đếm ngược: {mark} giây"))
                except discord.HTTPException:
                    pass
            return True

        # Poll deadline để Quay sớm/đóng rút quỹ ăn ngay, đồng thời
        # sửa tin đếm ngược theo mốc chuẩn.
        async def ticker():
            await util.countdown_ticks(room["deadline"],
                                       ROUND_SECONDS, tick)

        task = asyncio.create_task(ticker())
        try:
            while True:
                current = self.store.get("nhacai_rooms", room_id)
                if not current or current.get("status") != "open":
                    return
                if time.time() >= current.get("deadline", 0):
                    return
                await asyncio.sleep(0.5)
        finally:
            task.cancel()

    async def _open_next_round(self, room_id):
        room = self.store.get("nhacai_rooms", room_id)
        if not room or room.get("status") != "between":
            return
        channel = self.bot.get_channel(room["channel_id"])
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(
                    room["channel_id"])
            except discord.HTTPException:
                await asyncio.sleep(5)
                return
        room.update(status="open", phase="open", bets=[],
                    round=room["round"] + 1,
                    deadline=time.time() + ROUND_SECONDS,
                    dice=None, paid=False, pool_applied=False,
                    summary_sent=False, summary_id=None)
        self.store.put("nhacai_rooms", room_id, room)
        await self._send_round_board(channel, room)

    # -- chốt ván ---------------------------------------------------------
    def settle_bets(self, room, dice):
        """Trả tiền từng cược (cờ paid) + cập nhật quỹ một lần.

        Trả (tổng cược, tổng trả, lãi nhà cái ván). Restart gọi lại
        không trả đôi: cược paid bỏ qua, pool_applied chặn cộng quỹ
        lần hai.
        """
        total = sum(dice)
        stakes = sum(int(b["amount"]) for b in room.get("bets", []))
        payouts = 0
        for bet in room.get("bets", []):
            amount = int(bet["amount"])
            payout = amount * payout_mult(bet["choice"]) \
                if choice_wins_total(bet["choice"], total) else 0
            payouts += payout
            if bet.get("paid"):
                continue
            if payout:
                user = self.store.user(bet["user_id"])
                nk.add_gold(user, payout)
                self.store.save_user(user)
            bet.update(paid=True, net=payout - amount)
            self.store.put("nhacai_rooms", room["_id"], room)
        if not room.get("pool_applied"):
            room["pool"] = int(room["pool"]) + stakes - payouts
            room["pool_applied"] = True
            room["banker_net_round"] = stakes - payouts
            self.store.put("nhacai_rooms", room["_id"], room)
        return stakes, payouts, stakes - payouts

    def summary_view(self, room, dice, guild=None):
        total = sum(dice)
        faces = " ".join(self.em(f"yan12_dice{d}", guild)
                         for d in dice)
        side = {"tai": "TÀI", "xiu": "XỈU"}.get(
            nk.taixiu_side(dice), "BÃO")
        parity = "CHẴN" if total % 2 == 0 else "LẺ"
        trophy = self.em("yan21_trophy", guild)
        gold = self._gold(guild)
        board = casino_summary_embed(
            title=f"# {trophy} TÀI XỈU NHÀ CÁI — {side} • {parity}",
            result_line=(
                f"## {faces}  `Tổng {total}`\n"
                f"{self.em('yan23_dealer', guild)} Nhà cái "
                f"<@{room['banker_id']}> • Ván **{room['round']}**"),
            rows=casino_rows(room.get("bets"), nk.CHOICE_LABELS),
            gold=gold,
            crown=self.em("yan21_crown", guild),
            confetti=self.em("yan21_confetti", guild),
            cross=self.em("yan10_cross", guild),
            empty_text="Không ai cược ván này.")
        net = int(room.get("banker_net_round", 0))
        session = int(room["pool"]) - int(room["initial_pool"])
        board.add_field(
            name=f"{self.em('yan23_chip', guild)} Nhà cái",
            value=(
                f"<@{room['banker_id']}> ván này "
                f"{'lãi' if net >= 0 else 'lỗ'} "
                f"**{net:+,}** {gold} • Quỹ còn "
                f"**{room['pool']:,}** {gold}\n"
                f"Cả phiên {'lãi' if session >= 0 else 'lỗ'} "
                f"**{session:+,}** {gold} so quỹ đầu "
                f"**{room['initial_pool']:,}** {gold}"),
            inline=False)
        rows = [[
            BankerActionButton(
                "next", room["_id"], "Ván tiếp ngay",
                discord.ButtonStyle.success,
                emoji=self.em("yan13_dice", guild)),
            BankerActionButton(
                "close", room["_id"], "Đóng sòng rút quỹ",
                discord.ButtonStyle.danger,
                emoji=self.em("yan23_chipstack", guild)),
            CasinoBalButton(emoji=self.em("yan12_bag", guild)),
        ]]
        return BoardView(timeout=None).set_board(board, rows=rows)

    async def _settle_round(self, room_id):
        if room_id in self._settling:
            return
        self._settling.add(room_id)
        try:
            room = self.store.get("nhacai_rooms", room_id)
            if not room or room.get("status") != "locked":
                return
            channel = self.bot.get_channel(room["channel_id"])
            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(
                        room["channel_id"])
                except discord.HTTPException:
                    return
            if not room.get("bets"):
                # Ván trống: không quay, đếm AFK, tổng kết gọn.
                room["empty_streak"] = \
                    int(room.get("empty_streak", 0)) + 1
                room["banker_net_round"] = 0
                room["pool_applied"] = True
                self.store.put("nhacai_rooms", room_id, room)
                if not room.get("summary_sent"):
                    room["summary_sent"] = True
                    self.store.put("nhacai_rooms", room_id, room)
                    view = BoardView(timeout=None).set_board(
                        text=(
                            f"# {self.em('yan23_table', channel.guild)} "
                            f"TÀI XỈU NHÀ CÁI — VÁN {room['round']} "
                            f"TRỐNG\nKhông ai cược ván này "
                            f"({room['empty_streak']}/2 ván trống). "
                            f"Quỹ nhà cái <@{room['banker_id']}> còn "
                            f"**{room['pool']:,}** "
                            f"{self._gold(channel.guild)}."),
                        accent=GREY,
                        rows=[[
                            BankerActionButton(
                                "next", room_id, "Ván tiếp ngay",
                                discord.ButtonStyle.success,
                                emoji=self.em("yan13_dice",
                                              channel.guild)),
                            BankerActionButton(
                                "close", room_id, "Đóng sòng rút quỹ",
                                discord.ButtonStyle.danger,
                                emoji=self.em("yan23_chipstack",
                                              channel.guild)),
                            CasinoBalButton(
                                emoji=self.em("yan12_bag",
                                              channel.guild)),
                        ]])
                    try:
                        msg = await self._show_on_board(room, view)
                        room["summary_id"] = msg.id if msg else \
                            room.get("message_id")
                    except Exception:
                        room["summary_sent"] = False
                        self.store.put("nhacai_rooms", room_id, room)
                        raise
                await self._after_round(room_id, empty=True)
                return
            room["empty_streak"] = 0
            dice = room.get("dice") or [random.randint(1, 6)
                                         for _ in range(3)]
            room["dice"] = dice
            self.store.put("nhacai_rooms", room_id, room)
            await self._edit_board(room, disabled=True)
            # Đếm ngược về 0 + xúc xắc lăn ngoài container, mở 1-2-3.
            dice_msg = None
            for key in ("countdown_id", "dice_id"):
                if not room.get(key):
                    continue
                try:
                    msg = await channel.fetch_message(room[key])
                except discord.HTTPException:
                    msg = None
                if key == "countdown_id" and msg is not None:
                    try:
                        await msg.edit(content="Đếm ngược: 0 giây")
                    except discord.HTTPException:
                        pass
                if key == "dice_id":
                    dice_msg = msg
            if dice_msg is None:
                roll = self.em("yan13_dice", channel.guild)
                dice_msg = await channel.send(f"{roll} {roll} {roll}")
                room["dice_id"] = dice_msg.id
                self.store.put("nhacai_rooms", room_id, room)
            self.settle_bets(room, dice)
            room = self.store.get("nhacai_rooms", room_id) or room
            faces = [self.em(f"yan12_dice{d}", channel.guild)
                     for d in dice]
            roll = self.em("yan13_dice", channel.guild)
            frames = util.reveal_frames(faces, roll,
                                        f" = **{sum(dice)}**")
            await util.reveal_steps(dice_msg, frames)
            if not room.get("summary_sent"):
                room["summary_sent"] = True
                self.store.put("nhacai_rooms", room_id, room)
                try:
                    msg = await self._show_on_board(
                        room, self.summary_view(room, dice,
                                                channel.guild))
                    room["summary_id"] = msg.id if msg else \
                        room.get("message_id")
                    self.store.put("nhacai_rooms", room_id, room)
                except Exception:
                    room["summary_sent"] = False
                    self.store.put("nhacai_rooms", room_id, room)
                    raise
            await self._after_round(room_id, empty=False)
        finally:
            self._settling.discard(room_id)

    async def _after_round(self, room_id, empty):
        room = self.store.get("nhacai_rooms", room_id)
        if not room:
            return
        if room.get("close_after"):
            return await self._close_room(
                room_id, reason="Nhà cái đóng sòng sau ván")
        if int(room["pool"]) < POOL_MIN:
            return await self._close_room(
                room_id, reason="Quỹ cạn dưới mức chơi")
        if empty and int(room.get("empty_streak", 0)) >= 2:
            return await self._close_room(
                room_id, reason="2 ván liên tiếp không ai cược")
        room["status"] = room["phase"] = "between"
        room["next_at"] = time.time() + NEXT_DELAY
        self.store.put("nhacai_rooms", room_id, room)

    async def _close_room(self, room_id, reason):
        room = self.store.get("nhacai_rooms", room_id)
        if not room:
            return
        if room.get("status") != "closed":
            room["status"] = room["phase"] = "closed"
            room["close_reason"] = reason
            self.store.put("nhacai_rooms", room_id, room)
        final_pool = int(room["pool"])
        if not room.get("refunded"):
            if final_pool > 0:
                user = self.store.user(room["banker_id"])
                nk.add_gold(user, final_pool)
                self.store.save_user(user)
            room["refunded"] = True
            room["final_pool"] = final_pool
            self.store.put("nhacai_rooms", room_id, room)
        else:
            final_pool = int(room.get("final_pool", final_pool))
        channel = self.bot.get_channel(room["channel_id"])
        session = final_pool - int(room["initial_pool"])
        if channel is not None and not room.get("close_sent"):
            room["close_sent"] = True
            self.store.put("nhacai_rooms", room_id, room)
            gold = self._gold(channel.guild)
            last = ""
            if room.get("dice"):
                net = int(room.get("banker_net_round", 0))
                last = (f"\nVán cuối tổng **{sum(room['dice'])}**, "
                        f"nhà cái {'lãi' if net >= 0 else 'lỗ'} "
                        f"**{net:+,}** {gold}.")

            def closed_view():
                return BoardView(timeout=None).set_board(
                    text=(
                        f"# {self.em('yan23_dealer', channel.guild)} "
                        f"SÒNG NHÀ CÁI ĐÃ ĐÓNG\n"
                        f"{reason}. Nhà cái <@{room['banker_id']}> "
                        f"rút về **{final_pool:,}** {gold} sau "
                        f"**{room['round']}** ván.{last}\n"
                        f"Cả phiên {'lãi' if session >= 0 else 'lỗ'} "
                        f"**{session:+,}** {gold} so quỹ ban đầu "
                        f"**{room['initial_pool']:,}** {gold}."),
                    accent=GREY,
                    rows=[[CasinoBalButton(
                        emoji=self.em("yan12_bag", channel.guild))]])

            try:
                # Sửa chính board gốc thành đã đóng (nút cược biến
                # mất), không gửi container mới để board cũ còn
                # đếm ngược/nút mở phía trên.
                await self._show_on_board(room, closed_view())
                # Phòng cũ trước bản sửa có tổng kết tin riêng:
                # khóa luôn tin đó thành đã đóng, tránh hai board
                # mâu thuẫn.
                summary_id = room.get("summary_id")
                if summary_id and summary_id != room.get("message_id"):
                    try:
                        msg = await channel.fetch_message(summary_id)
                        await msg.edit(**board_kwargs(closed_view()))
                    except discord.HTTPException:
                        pass
                if room.get("countdown_id"):
                    try:
                        msg = await channel.fetch_message(
                            room["countdown_id"])
                        await msg.edit(
                            content="Đếm ngược: 0 giây — sòng đã đóng")
                    except discord.HTTPException:
                        pass
            except Exception:
                room["close_sent"] = False
                self.store.put("nhacai_rooms", room_id, room)
                raise
        self.store.delete("nhacai_rooms", room_id)
        self._tasks.pop(room_id, None)
