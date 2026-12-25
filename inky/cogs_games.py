"""Game Neko còn lại copy sang Inky: bầu cua, slot/cf/txx, farm, fish/army,
boss tuần, pvp, ma sói, spyfall, mine. Lệnh slash + prefix `iy`.
Phòng/lobby/ván lưu store bền trên Pika, nút persistent qua restart."""
import asyncio
import copy
import io
import random
import time
import uuid
from datetime import datetime

import discord
from discord.ext import commands

from . import cards, games_logic as gl, neko_logic as nk, util
from .common import (BoardView, CasinoBalButton, ack_interaction,
                     board_kwargs, casino_rows, casino_summary_embed,
                     casino_summary_view, embed,
                     send_room_summary, text_board)

BLUE = discord.Color.from_rgb(125, 211, 252)
TX_BLUE = discord.Color.from_rgb(0, 168, 255)  # accent container xanh dương
GREEN = discord.Color.from_rgb(46, 204, 113)
RED = discord.Color.from_rgb(231, 76, 60)
PURPLE = discord.Color.from_rgb(155, 89, 182)
ORANGE = discord.Color.from_rgb(230, 126, 34)
YELLOW = discord.Color.from_rgb(241, 196, 15)
CF_SPIN_SECONDS = 10  # xu quay kiểu OwO 10 giây trước khi sửa tin ra kết quả
# Emoji riêng Farm bộ yan20_* (emoji.gg, đã xem ảnh kiểm chủ thể).
FARM_CROP_EMOJI = {"lua": "yan20_lua", "carot": "yan20_carot",
                   "ngo": "yan20_ngo", "bi": "yan20_bi",
                   "go_thuong": "yan20_go_thuong",
                   "go_soi": "yan20_go_soi",
                   "carot_vang": "yan20_carot_vang",
                   "go_than": "yan20_go_than"}


def _btn_emoji(text):
    """Chuỗi emoji bot -> PartialEmoji cho nút/select; rỗng -> None."""
    text = (text or "").strip()
    return discord.PartialEmoji.from_str(text) if text else None
# Monopoly: sửa tin đổi dãy số nhiều nhịp ~2 giây cho thấy quay rõ
# trên mobile (GIF số động nhẹ, nhìn như tĩnh ở cỡ nhỏ).
MONOPOLY_SPIN_FRAMES = 7
MONOPOLY_SPIN_INTERVAL = 0.3

# Lobby party: tối thiểu/tối đa/tự đóng (giây) theo mẫu Neko/Kitsune.
LOBBY_RULES = {
    "ww": {"min": 8, "max": 35, "timeout": 300, "label": "Ma Sói"},
    "spy": {"min": 3, "max": 12, "timeout": 120, "label": "Spyfall"},
    "ek": {"min": gl.EK_MIN, "max": gl.EK_MAX,
           "timeout": gl.EK_LOBBY_SECONDS, "label": "Mèo Nổ"},
}


def parse_amount(raw, balance, maximum=250_000):
    text = str(raw or "").replace(",", "").replace(".", "").strip()
    if not text.isdigit() or int(text) <= 0:
        return None, "Nhập số Gold nguyên lớn hơn 0 nhé."
    amount = int(text)
    if amount > maximum:
        return None, f"Cược tối đa {maximum:,} Gold thôi."
    if amount > balance:
        return None, f"Không đủ Gold: cậu có {balance:,} Gold."
    return amount, None


_STATE_COLL = {"ek": "ek_games", "spy": "spy_games", "ww": "ww_games"}


def _serialize_state(kind, state):
    """State game -> document JSON/Mongo được (set->list, khóa int->str)."""
    doc = copy.deepcopy(state)
    if kind == "ww":
        doc["alive"] = sorted(doc.get("alive", []))
        for key in ("roles", "prefs", "wolf_votes", "day_votes"):
            if isinstance(doc.get(key), dict):
                doc[key] = {str(k): v for k, v in doc[key].items()}
    elif kind == "spy" and isinstance(doc.get("votes"), dict):
        doc["votes"] = {str(k): v for k, v in doc["votes"].items()}
    return doc


def _deserialize_state(kind, doc):
    """Document store -> state chạy được (khóa id về int, alive ma sói set)."""
    state = {k: v for k, v in doc.items() if k != "_id"}
    if kind == "ww":
        state["alive"] = set(state.get("alive", []))
        for key in ("roles", "prefs", "wolf_votes", "day_votes"):
            if isinstance(state.get(key), dict):
                state[key] = {int(k): v for k, v in state[key].items()}
    elif kind == "spy" and isinstance(state.get("votes"), dict):
        state["votes"] = {int(k): v for k, v in state["votes"].items()}
    return state


class _StateDict(dict):
    """Cache state game theo kênh, tự load từ store khi cache trống
    (sau restart) và ghi store khi gán/xóa. Đột biến bên trong state
    do cog gọi ``_save_state`` ở các mốc hành động."""

    def __init__(self, cog, kind):
        super().__init__()
        self.cog, self.kind = cog, kind

    def get(self, channel_id, default=None):
        if not dict.__contains__(self, channel_id):
            doc = self.cog.store.get(_STATE_COLL[self.kind],
                                     str(channel_id))
            if doc:
                dict.__setitem__(self, channel_id,
                                 _deserialize_state(self.kind, doc))
        return dict.get(self, channel_id, default)

    def __getitem__(self, channel_id):
        state = self.get(channel_id)
        if state is None:
            raise KeyError(channel_id)
        return state

    def __contains__(self, channel_id):
        return self.get(channel_id) is not None

    def __setitem__(self, channel_id, state):
        dict.__setitem__(self, channel_id, state)
        self.cog._save_state(self.kind, channel_id, state)

    def pop(self, channel_id, default=None):
        state = self.get(channel_id)
        dict.pop(self, channel_id, None)
        self.cog.store.delete(_STATE_COLL[self.kind], str(channel_id))
        return state if state is not None else default


class Games(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._tasks: dict[str, asyncio.Task] = {}
        self._lixi_locks: dict[str, asyncio.Lock] = {}
        self._room_open_locks: dict[int, asyncio.Lock] = {}
        self._settling: set[str] = set()  # phòng đang chốt, chống chạy đôi
        self._restored = False
        self._ww = _StateDict(self, "ww")    # ma sói đang chạy theo kênh
        self._spy = _StateDict(self, "spy")
        self._ek = _StateDict(self, "ek")    # mèo nổ đang chạy theo kênh
        self._bj_avatars: dict[int, bytes] = {}  # avatar vẽ bàn Blackjack

    def _save_state(self, kind, channel_id, state=None):
        if state is None:
            state = {"ek": self._ek, "spy": self._spy,
                     "ww": self._ww}[kind].get(channel_id)
        if state is None:
            return
        state["channel_id"] = channel_id
        self.store.put(_STATE_COLL[kind], str(channel_id),
                       _serialize_state(kind, state))

    async def _fetch_channel(self, channel_id):
        channel = self.bot.get_channel(channel_id)
        if channel is not None:
            return channel
        try:
            return await self.bot.fetch_channel(channel_id)
        except discord.HTTPException:
            return None

    # Ack interaction ngay (defer) rồi mới đọc store/sửa tin: store chậm
    # hay restart xong cache nguội cũng không bị "không phản hồi kịp thời".
    async def _ack(self, interaction, ephemeral=False):
        # Nút chỉ trả ephemeral (lì xì): defer ephemeral ngay từ đầu.
        # Defer thường rồi followup ephemeral có lúc chỉ hiện loading
        # rồi mất, người bấm không thấy lý do bị chặn.
        await ack_interaction(interaction, ephemeral=ephemeral)

    async def _ephemeral(self, interaction, text, view=None):
        # Bảng container (LayoutView) không gửi kèm content được:
        # chữ đã nằm trong container, chỉ gửi view.
        # view=None thì KHÔNG truyền kwarg view: followup.send
        # (Webhook.send) ném TypeError expected View/LayoutView not
        # NoneType, response.send_message cũng vỡ ở view.is_finished.
        if isinstance(view, discord.ui.LayoutView):
            text = None
        kwargs = {"ephemeral": True}
        if view is not None:
            kwargs["view"] = view
        if interaction.response.is_done():
            await interaction.followup.send(text, **kwargs)
        else:
            await interaction.response.send_message(text, **kwargs)

    async def _edit(self, interaction, **kwargs):
        if interaction.response.is_done():
            await interaction.edit_original_response(**kwargs)
        else:
            await interaction.response.edit_message(**kwargs)

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def gold(self, guild=None):
        return self.em("yan8_gold", guild)

    def _baucua_shake(self, guild=None, offset=0):
        """3 GIF bầu cua gốc bc_nk/bc1_nk xen kẽ lúc đếm ngược
        (tin jumbo ngoài container); offset lật cặp mỗi nhịp."""
        bc = self.em("yan16_bc", guild) or self.em("yan14_baucua_roll", guild)
        bc1 = self.em("yan16_bc1", guild) or bc
        trio = [bc, bc1, bc] if offset % 2 == 0 else [bc1, bc, bc1]
        return " ".join(trio)

    def _user(self, uid):
        return self.store.user(uid)

    def _save(self, user):
        self.store.save_user(user)

    def _schedule(self, key, coro):
        old = self._tasks.get(key)
        if old and not old.done():
            old.cancel()
        self._tasks[key] = asyncio.create_task(coro)

    def _schedule_once(self, key, coro):
        """Hẹn khôi phục sau restart/reconnect: task đang chạy thì giữ,
        không cancel giữa reveal/chốt (on_ready có thể bắn lại)."""
        old = self._tasks.get(key)
        if old and not old.done():
            coro.close()
            return
        self._tasks[key] = asyncio.create_task(coro)

    @commands.Cog.listener()
    async def on_ready(self):
        for room in self.store.list_all("baucua_rooms"):
            if room.get("settled") and room.get("summary_sent"):
                # Đã chốt + đã (claim) tổng kết: reconnect không hẹn
                # chốt lại, chỉ dọn room.
                self.store.delete("baucua_rooms", room["_id"])
            elif room.get("status") in ("open", "locked"):
                # locked = restart giữa reveal/trả tiền: chốt tiếp ngay.
                self._schedule_once(f"bc:{room['_id']}",
                                    self._baucua_countdown(room["_id"]))
        # Lobby còn treo qua restart: hẹn tự đóng theo thời gian còn lại.
        for lobby in self.store.list_all("lobbies"):
            kind = str(lobby.get("_id", "")).split(":")[0]
            if kind in LOBBY_RULES and lobby.get("channel_id"):
                left = LOBBY_RULES[kind]["timeout"] - (
                    time.time() - float(lobby.get("created_at", 0)))
                self._schedule_once(f"lobby:{kind}:{lobby['channel_id']}",
                               self._lobby_timeout(kind,
                                                   lobby["channel_id"],
                                                   max(0, left)))
        for record in self.store.list_all("lixi_events"):
            if not record.get("done"):
                self._schedule_once(
                    f"lixi:{record['_id']}",
                    self._lixi_timeout(
                        record["_id"],
                        float(record.get("deadline", 0)) - time.time()))
        for record in self.store.list_all("anxin_requests"):
            if not record.get("done"):
                self._schedule_once(
                    f"anxin:{record['_id']}",
                    self._anxin_timeout(
                        record["_id"],
                        float(record.get("deadline", 0)) - time.time()))
        if not self._restored:
            self._restored = True
            self._restore_games()

    def _restore_games(self):
        """Khôi phục timer ván đang dở sau restart theo deadline đã lưu:
        còn hạn đếm tiếp, hết hạn chốt ngay (tự rút/chốt vote/hoàn cược)."""
        now = time.time()
        for doc in self.store.list_all("ek_games"):
            channel_id = int(doc["_id"])
            state = self._ek.get(channel_id)
            if not state or state.get("winner") is not None:
                if state and not state.get("stats_recorded"):
                    for uid in state["players"]:
                        user = self._user(uid)
                        gl.ek_record_stats(user, state, uid)
                        self._save(user)
                self._ek.pop(channel_id, None)
            elif state.get("pending"):
                left = float(state.get("nope_deadline", 0)) - now
                self._ek_schedule_nope(channel_id, delay=max(0, left),
                                       keep_deadline=True)
            else:
                left = float(state.get("turn_deadline", 0)) - now
                self._ek_schedule_turn(channel_id, delay=max(0, left),
                                       keep_deadline=True)
        for doc in self.store.list_all("spy_games"):
            channel_id = int(doc["_id"])
            game = self._spy.get(channel_id)
            if game and not game.get("done"):
                self._schedule(f"spy:{channel_id}",
                               self._spy_resume(channel_id,
                                                game["token"]))
            else:
                self._spy.pop(channel_id, None)
        for doc in self.store.list_all("ww_games"):
            channel_id = int(doc["_id"])
            game = self._ww.get(channel_id)
            if game:
                self._schedule(f"ww:{channel_id}",
                               self._ww_resume(channel_id))
        for coll, key, fn in (("xuxi_games", "xuxi", self._xuxi_timeout),
                              ("bj_games", "bj", self._bj_timeout)):
            for doc in self.store.list_all(coll):
                left = float(doc.get("deadline", 0)) - now
                self._schedule(f"{key}:{doc['_id']}",
                               fn(doc["_id"], max(0, left)))

    async def _spy_resume(self, channel_id, token):
        channel = await self._fetch_channel(channel_id)
        if channel is not None:
            await self._spy_run(channel, token, resume=True)

    async def _ww_resume(self, channel_id):
        channel = await self._fetch_channel(channel_id)
        game = self._ww.get(channel_id)
        if channel is None or not game:
            return
        phase = game.get("phase", "night")
        if phase == "pick":
            await self._ww_finish_pick(channel, game.get("players", []),
                                       resume=True)
        elif phase == "day":
            await self._ww_day(channel, resume=True)
        else:
            await self._ww_night(channel, resume=True)

    # -- Bầu cua: phòng 30s, 6 nút, modal Gold --------------------------------
    def _active_casino_room(self, channel_id):
        """Phòng bầu cua/tài xỉu chưa chốt xong trong kênh, nếu có
        (kể cả locked đang chốt; settled+summary_sent thì dọn)."""
        for coll, label in (("baucua_rooms", "bầu cua"),
                            ("taixiu_rooms", "tài xỉu"),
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

    @commands.hybrid_command(name="baucua", description="Mở phòng bầu cua")
    async def baucua(self, ctx):
        async def existing(text):
            if ctx.interaction:
                await ctx.send(text, ephemeral=True)
            else:
                await ctx.send(text)

        async def prepare():
            if ctx.interaction:
                await ctx.defer()

        await self._open_baucua(ctx.channel, ctx.guild,
                                send_board=ctx.send,
                                existing=existing, prepare=prepare)

    async def casino_reopen(self, interaction, kind):
        """Nút Mở ván mới dưới tổng kết bầu cua (DynamicItem)."""
        async def existing(text):
            await interaction.response.send_message(
                text, ephemeral=True)

        async def prepare():
            await ack_interaction(interaction)

        await self._open_baucua(
            interaction.channel, interaction.guild,
            send_board=interaction.followup.send,
            existing=existing, prepare=prepare)

    async def _open_baucua(self, channel, guild, *, send_board,
                           existing, prepare):
        # Một kênh một phòng casino, khóa suốt check+tạo+gửi bảng:
        # lệnh/nút bấm liên tiếp không lọt hai phòng.
        lock = self._room_open_locks.setdefault(channel.id,
                                                asyncio.Lock())
        async with lock:
            label, room = self._active_casino_room(channel.id)
            if room is not None:
                if label == "bầu cua" and room.get("status") == "open":
                    self._schedule_once(
                        f"bc:{room['_id']}",
                        self._baucua_countdown(room["_id"]))
                left = max(0, int(room.get("deadline", 0) - time.time()))
                link = ""
                if room.get("message_id") and guild:
                    link = (f"\nhttps://discord.com/channels/"
                            f"{guild.id}/{channel.id}/"
                            f"{room['message_id']}")
                text = (f"{self.em('yan12_cua', guild)} "
                        f"Phòng {label} đang chạy rồi"
                        + (f", còn **{left} giây** để cược"
                           if room.get("status") == "open" and left
                           else ", đang chốt kết quả")
                        + f" ở tin phía trên nhé.{link}")
                return await existing(text)
            await prepare()
            room_id = uuid.uuid4().hex[:10]
            room = {"channel_id": channel.id, "status": "open",
                    "deadline": time.time() + gl.BAUCUA_SECONDS,
                    "bets": []}
            self.store.put("baucua_rooms", room_id, room)
            # Mẫu Neko: nút 6 con TRONG container; đếm ngược + 3 GIF
            # bc/bc1 jumbo ở tin riêng NGOÀI bảng.
            msg = await send_board(view=BauCuaView(
                self, guild, board=self.baucua_embed(room, guild)))
            countdown = await channel.send(
                f"Đếm ngược: {gl.BAUCUA_SECONDS} giây")
            dice_msg = await channel.send(self._baucua_shake(guild))
            room.update(message_id=msg.id, countdown_id=countdown.id,
                        dice_id=dice_msg.id)
            self.store.put("baucua_rooms", room_id, room)
            self._schedule(f"bc:{room_id}",
                           self._baucua_countdown(room_id))

    def baucua_embed(self, room, guild=None, locked=False):
        """Nội dung container bầu cua (nút 6 con trong khung).

        Đếm ngược + GIF bc/bc1 KHÔNG ở đây: tin riêng jumbo ngoài
        bảng như Neko gốc.
        """
        cua = self.em("yan12_cua", guild)
        cua = f"{cua} " if cua else ""
        if locked:
            e = discord.Embed(
                title=f"# {cua}Bầu Cua Inky - Đã khóa cược!",
                description="Đã hết thời gian đặt cược. Đang lắc "
                            "bầu cua...",
                color=TX_BLUE)
            return e
        faces = " ".join(
            f"{self.em('yan12_' + c, guild)} **{gl.BAUCUA_LABELS[c]}**"
            for c in gl.BAUCUA)
        e = discord.Embed(
            title=f"# {cua}Bầu Cua Inky - Nhà cái Việt Nam",
            description="Chọn con bên dưới rồi nhập số Gold muốn "
                        "cược!\n"
                        f"Tối đa **{gl.BAUCUA_MAX_BET:,}** "
                        f"{self.gold(guild)} / con.",
            color=TX_BLUE)
        e.add_field(name="🎲 Sáu con", value=faces, inline=False)
        e.add_field(
            name="🏆 Trả thưởng",
            value="Trúng **1/2/3** con nhận lại tiền cược "
                  "+ **1/2/3 lần** tiền cược.",
            inline=False)
        e.add_field(
            name="⚠️ Lưu ý",
            value="Không spam bấm nút để tránh lập form làm độn "
                  "tiền cược!",
            inline=False)
        return e

    def baucua_room_by_message(self, message_id):
        for room in self.store.list_all("baucua_rooms"):
            if room.get("message_id") == message_id:
                return room
        return None

    async def place_baucua_bet(self, interaction, room_id, choice, raw):
        room = self.store.get("baucua_rooms", room_id)
        if not room or room.get("status") != "open" \
                or time.time() >= room["deadline"]:
            return await interaction.response.send_message(
                "Phòng này khóa cược rồi.", ephemeral=True)
        user = self._user(interaction.user.id)
        amount, error = parse_amount(raw, nk.gold_of(user),
                                     gl.BAUCUA_MAX_BET)
        if error:
            return await interaction.response.send_message(error,
                                                           ephemeral=True)
        nk.add_gold(user, -amount)
        self._save(user)
        bets = room.get("bets", [])
        for bet in bets:
            if bet["user_id"] == interaction.user.id \
                    and bet["choice"] == choice:
                bet["amount"] += amount
                break
        else:
            bets.append({"user_id": interaction.user.id, "choice": choice,
                         "amount": amount})
        room["bets"] = bets
        self.store.put("baucua_rooms", room_id, room)
        await interaction.response.send_message(
            f"{self.em('yan10_tick', interaction.guild)} Đã cược "
            f"**{amount:,}** {self.gold(interaction.guild)} vào "
            f"{self.em('yan12_' + choice, interaction.guild)} "
            f"**{gl.BAUCUA_LABELS[choice]}**.", ephemeral=True)

    async def _ensure_baucua_msgs(self, room, channel):
        """Đảm bảo đủ 2 tin ngoài bảng: đếm ngược + GIF bc/bc1 jumbo.

        Phòng bản cũ chưa có 2 tin này hoặc tin bị xóa thì gửi bù
        và lưu ID; restart giữa ván đếm/lộ tiếp đúng tin cũ.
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
            found["dice_id"] = await channel.send(
                self._baucua_shake(channel.guild, offset=left))
            room["dice_id"] = found["dice_id"].id
        return found["countdown_id"], found["dice_id"]

    async def _baucua_countdown(self, room_id):
        room = self.store.get("baucua_rooms", room_id)
        if not room:
            return
        if room.get("status") == "locked":
            await self._baucua_roll(room_id)
            return
        if room.get("status") != "open":
            return
        channel = self.bot.get_channel(room["channel_id"])
        countdown_msg = dice_msg = None
        if channel is not None:
            countdown_msg, dice_msg = await self._ensure_baucua_msgs(
                room, channel)
            self.store.put("baucua_rooms", room_id, room)

        async def tick(mark):
            # Sửa tin "Đếm ngược: N giây" NGOÀI container và lật cặp
            # GIF bc/bc1 ở tin jumbo; không đụng container nút cược.
            nonlocal countdown_msg, dice_msg
            current = self.store.get("baucua_rooms", room_id)
            if not current or current.get("status") != "open":
                return False
            channel = self.bot.get_channel(current["channel_id"])
            if not channel:
                return True
            try:
                if countdown_msg is None or dice_msg is None:
                    countdown_msg, dice_msg = \
                        await self._ensure_baucua_msgs(current, channel)
                    self.store.put("baucua_rooms", room_id, current)
                await countdown_msg.edit(
                    content=f"Đếm ngược: {mark} giây")
                await dice_msg.edit(content=self._baucua_shake(
                    channel.guild, offset=mark))
            except discord.HTTPException:
                countdown_msg = dice_msg = None  # bỏ nhịp, mốc sau thử lại
            return True

        # 5 giây/mốc tới 15, rồi 10, 9, ..., 1 từng giây.
        await util.countdown_ticks(room["deadline"], gl.BAUCUA_SECONDS,
                                   tick)
        room = self.store.get("baucua_rooms", room_id)
        if not room or room.get("status") not in ("open", "locked"):
            return
        wait = room["deadline"] - time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        await self._baucua_roll(room_id)

    async def _baucua_roll(self, room_id):
        """Khóa + chốt ván bầu cua, idempotent qua restart mọi mốc:
        locked+dice lưu trước reveal, cược paid từng bet, payout_done
        + result_text sau khi trả, summary_sent sau tổng kết, xong
        mới xóa room. Restart giữa chừng gọi lại hàm này chốt tiếp."""
        if room_id in self._settling:
            return
        self._settling.add(room_id)
        try:
            room = self.store.get("baucua_rooms", room_id)
            if not room or room.get("status") not in ("open", "locked"):
                return
            if room.get("settled") and room.get("summary_sent"):
                self.store.delete("baucua_rooms", room_id)
                return
            channel = await self._fetch_channel(room["channel_id"])
            if channel is None:
                return  # giữ room, on_ready lần sau chốt tiếp
            fresh = room.get("status") == "open"
            dice = room.get("dice") or [random.choice(gl.BAUCUA)
                                         for _ in range(3)]
            room.update(status="locked", dice=dice)
            self.store.put("baucua_rooms", room_id, room)
            if room.get("message_id"):
                try:
                    msg = await channel.fetch_message(room["message_id"])
                    await msg.edit(**board_kwargs(BauCuaView(
                        self, channel.guild, disabled=True,
                        board=self.baucua_embed(room, channel.guild,
                                                locked=True))))
                except discord.HTTPException:
                    pass
            countdown_msg, dice_msg = await self._ensure_baucua_msgs(
                room, channel)
            self.store.put("baucua_rooms", room_id, room)
            try:
                await countdown_msg.edit(content="Đếm ngược: 0 giây")
            except discord.HTTPException:
                pass
            if fresh:
                await asyncio.sleep(1)
            if room.get("payout_done") and room.get("result_text"):
                result = room["result_text"]
            else:
                result = self.baucua_result(room, dice, channel.guild)
                room = self.store.get("baucua_rooms", room_id) or room
                room.update(payout_done=True, settled=True,
                            result_text=result)
                self.store.put("baucua_rooms", room_id, room)
            faces = [self.em("yan12_" + d, channel.guild) for d in dice]
            roll = self.em("yan16_bc", channel.guild) or \
                self.em("yan14_baucua_roll", channel.guild)
            frames = util.reveal_frames(faces, roll)
            revealed = dice_msg is not None and \
                await util.reveal_steps(dice_msg, frames)
            if not room.get("summary_sent"):
                # Claim trước khi gửi chống tổng kết đôi khi crash/
                # restart đúng lúc gửi; gửi lỗi rõ thì nhả claim.
                room["summary_sent"] = True
                room["summary_claimed_at"] = time.time()
                self.store.put("baucua_rooms", room_id, room)
                try:
                    await send_room_summary(
                        channel, room.get("message_id"),
                        view=self.baucua_summary_view(
                            room, dice, channel.guild))
                except Exception:
                    room["summary_sent"] = False
                    self.store.put("baucua_rooms", room_id, room)
                    raise
            self.store.delete("baucua_rooms", room_id)
        finally:
            self._settling.discard(room_id)

    def baucua_summary_view(self, room, dice, guild=None):
        """Container tổng kết bầu cua + nút Mở ván mới/Số dư.

        Dựng từ bets đã chốt (net từng cược) nên restart giữa
        reveal vẫn đúng bảng, không trả tiền lần nữa.
        """
        faces = " ".join(self.em("yan12_" + d, guild) for d in dice)
        names = " • ".join(f"**{gl.BAUCUA_LABELS[d]}**" for d in dice)
        trophy = self.em("yan21_trophy", guild)
        board = casino_summary_embed(
            title=f"# {trophy} BẦU CUA — "
                  + " • ".join(gl.BAUCUA_LABELS[d].upper()
                               for d in dice),
            result_line=f"## {faces}\n{names}",
            rows=casino_rows(room.get("bets"), gl.BAUCUA_LABELS),
            gold=self.gold(guild),
            crown=self.em("yan21_crown", guild),
            confetti=self.em("yan21_confetti", guild),
            cross=self._bj_em("yan10_cross", guild),
            empty_text="Không ai cược ván này, sáu con về chuồng "
                       "hết. Bấm Mở ván mới làm ván nữa nhé!")
        return casino_summary_view(
            "baucua", board,
            new_emoji=self.em("yan16_bc", guild),
            bag_emoji=self._bj_em("yan12_bag", guild))

    def baucua_result(self, room, dice, guild=None):
        faces = " ".join(f"{self.em('yan12_' + d, guild)} "
                         f"**{gl.BAUCUA_LABELS[d]}**" for d in dice)
        lines = [f"Kết quả: {faces}"]
        bets = room.get("bets", [])
        if not bets:
            lines.append("Không ai cược ván này.")
            return "\n".join(lines)
        per_user = {}
        for bet in bets:
            if bet.get("paid"):
                net = int(bet.get("net", 0))  # đã trả trước restart
            else:
                user = self._user(bet["user_id"])
                payout = gl.baucua_payout(bet["choice"],
                                          bet["amount"], dice)
                if payout:
                    nk.add_gold(user, payout)
                    self._save(user)
                net = payout - bet["amount"]
                bet.update(paid=True, net=net)
                if room.get("_id"):
                    self.store.put("baucua_rooms", room["_id"], room)
            row = per_user.setdefault(bet["user_id"], {"net": 0, "d": []})
            row["net"] += net
            row["d"].append(f"{gl.BAUCUA_LABELS[bet['choice']]} "
                            f"{bet['amount']:,}")
        lines.append("**Tổng kết:**")
        for uid, row in per_user.items():
            detail = ", ".join(row["d"])
            if row["net"] > 0:
                lines.append(f"{self.em('yan10_tick', guild)} <@{uid}> "
                             f"({detail}) thắng **+{row['net']:,}** "
                             f"{self.gold(guild)}")
            elif row["net"] < 0:
                lines.append(f"{self.em('yan10_cross', guild)} <@{uid}> "
                             f"({detail}) toạch **{row['net']:,}** "
                             f"{self.gold(guild)}")
            else:
                lines.append(f"<@{uid}> ({detail}) hòa vốn")
        return "\n".join(lines)

    # -- Slot / cf / txx ---------------------------------------------------------
    async def _take_bet(self, ctx, raw):
        user = self._user(ctx.author.id)
        amount, error = parse_amount(raw, nk.gold_of(user))
        if error:
            await ctx.send(error)
            return None, None
        nk.add_gold(user, -amount)
        return user, amount

    @commands.hybrid_command(name="slot", description="Quay slot cược Gold")
    async def slot(self, ctx, cuoc: int):
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        self._save(user)
        spin = " | ".join([self.em("yan14_baucua_roll", ctx.guild)] * 3)
        e = discord.Embed(
            title="Slot Game",
            description=f"{ctx.author.mention} cược **{amount:,}** "
                        f"{self.gold(ctx.guild)}\n## {spin}\nĐang quay...",
            color=GREEN)
        view = BoardView().set_board(e)
        message = await ctx.send(view=view)
        await asyncio.sleep(1.2)
        reels, mult = gl.slot_spin()
        payout = amount * mult
        user = self._user(ctx.author.id)
        if payout:
            nk.add_gold(user, payout)
        self._save(user)
        icons = " | ".join(self.em(f"yan12_{r}", ctx.guild) for r in reels)
        result = (f"Bạn **TRÚNG x{mult}** ⇒ lụm **{payout:,}** "
                  f"{self.gold(ctx.guild)}" if mult else
                  f"Bạn thua **{amount:,}** {self.gold(ctx.guild)}")
        e = discord.Embed(
            title="Slot Game",
            description=f"{ctx.author.mention} cược **{amount:,}** "
                        f"{self.gold(ctx.guild)}\n## {icons}\n{result}"
                        "\nĐôi x2 • Ba giống x10",
            color=GREEN)
        try:
            await message.edit(**board_kwargs(BoardView().set_board(e)))
        except discord.HTTPException:
            await ctx.send(view=BoardView().set_board(e))

    @commands.hybrid_command(name="cf", description="Lật xu Ngửa/Úp kiểu OwO")
    @discord.app_commands.describe(
        cuoc="Số Gold cược hoặc all",
        chon="ngua/heads hoặc up/tails (mặc định ngửa)")
    async def cf(self, ctx, cuoc: str = "", chon: str = ""):
        # Nhận cả hai chiều cho prefix: iy cf 1000 ngua / iy cf up 1000;
        # slash là /cf cuoc:<số/all> chon:<mặt>. Mặc định ngửa.
        user = self._user(ctx.author.id)
        amount, choice, error = gl.parse_cf_args(
            (cuoc, chon), nk.gold_of(user))
        if error:
            return await ctx.send(error)
        nk.add_gold(user, -amount)
        self._save(user)  # trừ ngay trước khi quay, tránh cược chồng số dư
        label = {"up": "Úp", "ngua": "Ngửa"}
        head = (f"{ctx.author.mention} đã cược **{amount:,}** "
                f"{self.gold(ctx.guild)} và chọn **{label[choice]}**")
        # Tin đầu reply vào tin lệnh (InkyContext); xu quay GIF lật dọc
        # head/tail gốc OwO, rồi sửa chính tin này ra mặt kết quả.
        message = await ctx.send(
            f"{head}\nXu đang quay... "
            f"{self.em('yan15_coin_spin', ctx.guild)}")
        await asyncio.sleep(CF_SPIN_SECONDS)
        result, won = gl.coinflip(choice)
        if won:
            # Đọc lại user: số dư có thể đổi trong lúc xu quay.
            user = self._user(ctx.author.id)
            nk.add_gold(user, amount * 2)
            self._save(user)
        face = self.em("yan15_coin_head" if result == "ngua"
                       else "yan15_coin_tail", ctx.guild)
        final = (f"{head}\n{face} và thắng **{amount * 2:,}** "
                 f"{self.gold(ctx.guild)}!" if won else
                 f"{head}\n{face} và mất hết... :c")
        try:
            await message.edit(content=final)
        except discord.HTTPException:
            await ctx.send(final)

    @commands.hybrid_command(name="txx", description="Đoán mặt 1 xúc xắc 1-6")
    @discord.app_commands.describe(so="Mặt đoán 1-6", cuoc="Số Gold cược")
    async def txx(self, ctx, so: int, cuoc: int):
        # Mẫu thật: iytxx <mặt> <cược>; gõ ngược <cược> <mặt> cũng nhận
        # khi số đầu > 6 và số sau là mặt hợp lệ.
        face_guess, bet = so, cuoc
        if so > 6 and 1 <= cuoc <= 6:
            face_guess, bet = cuoc, so
        if not 1 <= face_guess <= 6:
            return await ctx.send(
                "Đoán mặt từ 1 đến 6: `iytxx 6 1000`")
        user, amount = await self._take_bet(ctx, bet)
        if user is None:
            return
        self._save(user)
        roll = self.em("yan13_dice", ctx.guild)
        message = await ctx.send(
            f"{roll} {ctx.author.mention} đã cược **{amount:,}** "
            f"{self.gold(ctx.guild)} và chọn mặt **{face_guess}**. "
            "Đang tung xúc xắc...")
        await asyncio.sleep(1.2)
        face, won = gl.txx_roll(face_guess)
        user = self._user(ctx.author.id)
        if won:
            nk.add_gold(user, amount * 6)
        self._save(user)
        final = (f"{self.em(f'yan12_dice{face}', ctx.guild)} Xúc xắc ra "
                 f"mặt **{face}**! {ctx.author.mention} "
                 + (f"đã thắng **{amount * 6:,}** {self.gold(ctx.guild)} "
                    f"(lời +{amount * 5:,})" if won else
                    f"đã thua **{amount:,}** {self.gold(ctx.guild)}"))
        try:
            await message.edit(content=final)
        except discord.HTTPException:
            await ctx.send(final)

    # -- Lì xì ---------------------------------------------------------------------
    @commands.hybrid_command(name="lixi", description="Tung bao lì xì 1 phút")
    @discord.app_commands.describe(amount="Tổng Gold trong bao, tối đa 250,000")
    async def lixi(self, ctx, amount: int):
        user = self._user(ctx.author.id)
        value, error = parse_amount(amount, nk.gold_of(user),
                                    maximum=gl.LIXI_MAX)
        if error:
            return await ctx.send(error, ephemeral=True)
        nk.add_gold(user, -value)
        self._save(user)
        deadline = time.time() + gl.LIXI_SECONDS
        view = LixiView(self, board=self.lixi_board(
            ctx.author.id, value, deadline, ctx.guild))
        message = await ctx.send(view=view)
        self.store.put("lixi_events", str(message.id), {
            "owner": ctx.author.id, "total": value, "remaining": value,
            "claimed": {}, "channel_id": ctx.channel.id,
            "deadline": deadline, "done": False})
        self._schedule(f"lixi:{message.id}",
                       self._lixi_timeout(str(message.id),
                                          gl.LIXI_SECONDS))
        if ctx.interaction:
            await ctx.send(
                f"Bạn đã tung bao lì xì trị giá {value:,} "
                f"{self.gold(ctx.guild)}", ephemeral=True)

    def lixi_board(self, owner_id, total, deadline, guild=None,
                   claimed_count=None, done=False, remaining=None):
        if done:
            text = (f"Sự kiện lì xì của <@{owner_id}> đã kết thúc! "
                    f"Có {claimed_count or 0} người đã nhận lì xì")
        else:
            text = (f"<@{owner_id}> đã tung bao lì xì, hãy mau vào nhận "
                    f"lì xì nào! {self.em('yan16_lixi', guild)}\n"
                    "Nhấn nút dưới đây để nhận.\n"
                    f"Thời gian còn lại: <t:{int(deadline)}:R>")
            if claimed_count:
                text += (f"\nĐã có **{claimed_count}** người nhận"
                         + (f" • Bao còn **{int(remaining):,}** Gold"
                            if remaining is not None else ""))
        return discord.Embed(description=text, color=RED)

    async def _lixi_record(self, interaction, message_id):
        """Record bao theo message_id; bấm quá nhanh lúc bot vừa gửi
        bảng (record chưa kịp lưu) thì chờ tra lại vài nhịp. Bảng cũ
        lệch id (slash) thì vớt bao duy nhất đang chạy cùng kênh."""
        for attempt in range(7):
            record = self.store.get("lixi_events", message_id)
            if record:
                return message_id, record
            if attempt < 6:
                await asyncio.sleep(0.15)
        channel_id = getattr(interaction, "channel_id", None) or getattr(
            getattr(interaction, "channel", None), "id", None)
        now = time.time()
        candidates = [
            r for r in self.store.list_all("lixi_events")
            if not r.get("done")
            and float(r.get("deadline", 0)) > now
            and channel_id is not None
            and int(r.get("channel_id", 0)) == int(channel_id)]
        if len(candidates) == 1:
            return str(candidates[0]["_id"]), candidates[0]
        return message_id, None

    async def lixi_claim(self, interaction):
        # Trả ephemeral TRỰC TIẾP (không defer): defer thường rồi
        # followup ephemeral có lúc chỉ loading rồi mất, người bấm
        # tưởng nút lỗi. Nhận xong sửa bảng hiện số người đã nhận.
        message = getattr(interaction, "message", None)
        message_id = str(message.id) if message else ""
        lock = self._lixi_locks.setdefault(message_id, asyncio.Lock())
        text = "Nhận lì xì lỗi rồi, thử bấm lại nhé."
        board_record = None
        async with lock:
            try:
                key, record = await self._lixi_record(
                    interaction, message_id)
                if not record or record.get("done") \
                        or time.time() >= float(record.get("deadline", 0)):
                    text = "Bao lì xì này kết thúc rồi."
                elif interaction.user.id == int(record["owner"]):
                    text = "Bạn không thể tự nhận lì xì của chính mình!"
                else:
                    uid = interaction.user.id
                    claimed = record.setdefault("claimed", {})
                    if str(uid) in claimed:
                        text = ("Bạn nhận lì xì này rồi, "
                                "mỗi người 1 lần thôi!")
                    else:
                        share = gl.lixi_share(record["remaining"],
                                              len(claimed))
                        if share <= 0:
                            text = "Bao lì xì hết Gold rồi!"
                            board_record = record
                        else:
                            record["remaining"] = \
                                int(record["remaining"]) - share
                            claimed[str(uid)] = share
                            self.store.put("lixi_events", key, record)
                            user = self._user(uid)
                            nk.add_gold(user, share)
                            self._save(user)
                            board_record = record
                            text = (
                                f"{self.em('yan16_lixi', interaction.guild)} "
                                f"Bạn nhận được **{share:,}** "
                                f"{self.gold(interaction.guild)} "
                                f"từ bao lì xì! "
                                f"Số dư **{nk.gold_of(user):,}** Gold.")
            except Exception as exc:
                print(f"[inky] Lì xì claim lỗi: {exc!r}")
        try:
            await self._ephemeral(interaction, text)
        except Exception as exc:
            print(f"[inky] Lì xì ephemeral lỗi: {exc!r}")
        if board_record is not None and message is not None:
            # Sửa bảng cho cả kênh thấy đã có người nhận/bao còn bao
            # nhiêu; lỗi sửa bảng không làm mất phần đã nhận.
            try:
                latest = self.store.get(
                    "lixi_events",
                    str(board_record.get("_id") or message_id)) \
                    or board_record
                view = LixiView(self, board=self.lixi_board(
                    latest["owner"], latest["total"], latest["deadline"],
                    interaction.guild,
                    claimed_count=len(latest.get("claimed", {})),
                    remaining=latest.get("remaining")))
                if int(latest.get("remaining", 0)) <= 0:
                    view.disable_all()
                await message.edit(**board_kwargs(view))
            except Exception as exc:
                print(f"[inky] Lì xì sửa bảng lỗi: {exc!r}")

    async def _lixi_timeout(self, message_id, delay):
        await asyncio.sleep(max(0, delay))
        record = self.store.get("lixi_events", message_id)
        if not record or record.get("done"):
            return
        record["done"] = True
        self.store.put("lixi_events", message_id, record)
        channel = await self._fetch_channel(record["channel_id"])
        if channel is None:
            return
        try:
            msg = await channel.fetch_message(int(message_id))
            view = LixiView(self, board=self.lixi_board(
                record["owner"], record["total"], record["deadline"],
                channel.guild,
                claimed_count=len(record.get("claimed", {})), done=True))
            await msg.edit(**board_kwargs(view.disable_all()))
        except discord.HTTPException:
            pass

    # -- Monopoly ------------------------------------------------------------------
    def _num_faces(self, guild=None):
        """Bộ số yan17_num0..9 (kimbe, emoji.gg) hồng gradient động;
        emoji chưa gắn xong thì tạm số unicode để không vỡ tin."""
        faces = [self.em(f"yan17_num{d}", guild) for d in range(10)]
        if all(faces):
            return faces
        return ["0️⃣", "1️⃣", "2️⃣", "3️⃣", "4️⃣",
                "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"]

    def monopoly_board(self, mention, amount, faces, digits,
                       guild=None, result=None):
        """Bảng Monopoly Components V2: dãy 6 số yan17 nằm trong
        container ở heading `#` cho to nhất có thể, không footer mờ."""
        shown = " ".join(faces[d] for d in digits)
        gold = self.gold(guild)
        text = (f"# 🎰 Monopoly\n"
                f"{mention} cược **{amount:,}** {gold}\n"
                f"# {shown} {gold}\n"
                f"{result or 'Đang quay...'}")
        return BoardView().set_board(
            text=text, accent=discord.Color.from_rgb(236, 72, 153))

    @commands.hybrid_command(
        name="monopoly", aliases=["mnpl"],
        description="Monopoly quay 6 số nhận Gold")
    async def monopoly(self, ctx, cuoc: int):
        if cuoc < gl.MONOPOLY_MIN:
            return await ctx.send(
                "Số cược không hợp lệ. Số cược tối thiểu là 100 gold.")
        user, amount = await self._take_bet(
            ctx, cuoc) if cuoc <= gl.MONOPOLY_MAX else (None, None)
        if cuoc > gl.MONOPOLY_MAX:
            return await ctx.send(
                f"Cược tối đa {gl.MONOPOLY_MAX:,} Gold thôi.")
        if user is None:
            return
        self._save(user)
        faces = self._num_faces(ctx.guild)
        # Tin đầu là container reply vào lệnh (prefix) / interaction
        # (slash); quay sửa chính container này tại chỗ.
        previous = [random.randrange(10) for _ in range(6)]
        message = await ctx.send(view=self.monopoly_board(
            ctx.author.mention, amount, faces, previous, ctx.guild))
        payout = gl.monopoly_payout(amount)
        # Quay: đổi dãy 6 số ngẫu nhiên mỗi nhịp, nhịp sau khác nhịp
        # trước, rồi mới chốt dãy = tiền nhận ở edit cuối.
        for _ in range(MONOPOLY_SPIN_FRAMES):
            await asyncio.sleep(MONOPOLY_SPIN_INTERVAL)
            digits = [random.randrange(10) for _ in range(6)]
            if digits == previous:
                digits[0] = (digits[0] + 1) % 10
            previous = digits
            try:
                await message.edit(**board_kwargs(self.monopoly_board(
                    ctx.author.mention, amount, faces, digits,
                    ctx.guild)))
            except discord.HTTPException:
                pass
        user = self._user(ctx.author.id)
        if payout:
            nk.add_gold(user, payout)
        self._save(user)
        result = (f"Nhận **{payout:,}** {self.gold(ctx.guild)}"
                  + (f" • Lời **+{payout - amount:,}** "
                     f"{self.gold(ctx.guild)}" if payout > amount
                     else f" • Lỗ **{amount - payout:,}** "
                     f"{self.gold(ctx.guild)}" if payout < amount
                     else " • Hòa vốn"))
        final_view = self.monopoly_board(
            ctx.author.mention, amount, faces,
            [int(d) for d in f"{payout:06d}"], ctx.guild,
            result=result)
        try:
            await message.edit(**board_kwargs(final_view))
        except discord.HTTPException:
            await ctx.send(view=final_view)

    # -- Ăn xin ----------------------------------------------------------------------
    @commands.hybrid_command(
        name="anxin", description="Xin Gold/ticket của người khác")
    @discord.app_commands.describe(
        member="Người bị xin", loai="gold hoặc ticket",
        amount="Số muốn xin")
    @discord.app_commands.choices(loai=[
        discord.app_commands.Choice(name="Gold", value="gold"),
        discord.app_commands.Choice(name="Ticket", value="ticket")])
    async def anxin(self, ctx, member: discord.Member = None,
                    loai: str = "gold", amount: int = 0):
        if member is None:
            return await ctx.send("Bạn cần tag người muốn xin!")
        if member.id == ctx.author.id:
            return await ctx.send("Bro ăn xin chính bản thân mình à?")
        if member.bot:
            return await ctx.send("Bot không có Gold cho xin đâu.")
        kind = loai.strip().lower()
        if kind not in ("gold", "ticket") or amount <= 0:
            return await ctx.send(
                "Cú pháp: `iyanxin @user gold 1000` hoặc "
                "`iyanxin @user ticket 1`")
        unit = self.gold(ctx.guild) if kind == "gold" else \
            self.em("yan12_ticket", ctx.guild)
        e = discord.Embed(
            title="🙏 Ăn Xin",
            description=f"{ctx.author.mention} xin {member.mention} "
                        f"**{amount:,}** {unit}.\n"
                        f"{member.mention} đồng ý không? (60 giây)",
            color=YELLOW)
        view = AnxinView(self, board=e)
        message = await ctx.send(view=view)
        self.store.put("anxin_requests", str(message.id), {
            "asker": ctx.author.id, "target": member.id, "kind": kind,
            "amount": amount, "channel_id": ctx.channel.id,
            "deadline": time.time() + 60, "done": False})
        self._schedule(f"anxin:{message.id}",
                       self._anxin_timeout(str(message.id), 60))

    async def anxin_answer(self, interaction, accepted: bool):
        await self._ack(interaction)
        record = self.store.get("anxin_requests",
                                str(interaction.message.id))
        if not record or record.get("done"):
            return await self._ephemeral(
                interaction, "Lời xin này kết thúc rồi.")
        if interaction.user.id != record["target"]:
            return await self._ephemeral(
                interaction, "Chỉ người bị xin mới bấm được.")
        record["done"] = True
        self.store.put("anxin_requests",
                       str(interaction.message.id), record)
        asker, target = record["asker"], record["target"]
        amount, kind = int(record["amount"]), record["kind"]
        unit = self.gold(interaction.guild) if kind == "gold" else \
            self.em("yan12_ticket", interaction.guild)
        if not accepted:
            text = (f"{self.em('yan10_cross', interaction.guild)} "
                    f"<@{target}> từ chối cho <@{asker}> "
                    f"**{amount:,}** {unit}.")
            color = RED
        else:
            giver, receiver = self._user(target), self._user(asker)
            if kind == "gold":
                # Ăn xin không tính trần give/ngày: chuyển thẳng nếu đủ.
                error = None
                if nk.gold_of(giver) < amount:
                    error = (f"<@{target}> chỉ có "
                             f"{nk.gold_of(giver):,} Gold, không đủ cho.")
                else:
                    nk.add_gold(giver, -amount)
                    nk.add_gold(receiver, amount)
            else:
                have = int(giver.get("ticket_neko",
                                     giver.get("tickets", 0)) or 0)
                if have < amount:
                    error = f"<@{target}> chỉ có {have:,} ticket."
                else:
                    giver["ticket_neko"] = have - amount
                    receiver["ticket_neko"] = int(
                        receiver.get("ticket_neko",
                                     receiver.get("tickets", 0)) or 0) \
                        + amount
                    error = None
            if error:
                text = (f"{self.em('yan10_cross', interaction.guild)} "
                        f"{error}")
                color = RED
            else:
                self._save(giver)
                self._save(receiver)
                text = (f"{self.em('yan10_tick', interaction.guild)} "
                        f"<@{target}> đã cho <@{asker}> "
                        f"**{amount:,}** {unit}!")
                color = GREEN
        e = discord.Embed(title="🙏 Ăn Xin", description=text, color=color)
        view = AnxinView(self, board=e)
        await self._edit(interaction,
                         **board_kwargs(view.disable_all()))

    async def _anxin_timeout(self, message_id, delay):
        await asyncio.sleep(max(0, delay))
        record = self.store.get("anxin_requests", message_id)
        if not record or record.get("done"):
            return
        record["done"] = True
        self.store.put("anxin_requests", message_id, record)
        channel = await self._fetch_channel(record["channel_id"])
        if channel is None:
            return
        try:
            msg = await channel.fetch_message(int(message_id))
            e = discord.Embed(
                title="🙏 Ăn Xin",
                description=f"⏰ Hết 60 giây, <@{record['target']}> "
                            "không trả lời lời xin.",
                color=YELLOW)
            view = AnxinView(self, board=e)
            await msg.edit(**board_kwargs(view.disable_all()))
        except discord.HTTPException:
            pass

    # -- Xù xì (kéo búa bao) -------------------------------------------------------
    @commands.hybrid_command(
        name="xu-xi", aliases=["xuxi", "xx"],
        description="Xù xì kéo búa bao cược Gold với bot")
    async def xuxi(self, ctx, cuoc: int = 0):
        if cuoc:
            if not gl.XUXI_MIN <= cuoc <= gl.XUXI_MAX:
                return await ctx.send(
                    f"Cược xù xì từ {gl.XUXI_MIN:,} đến "
                    f"{gl.XUXI_MAX:,} Gold: `iy xuxi 1000`")
            user = self._user(ctx.author.id)
            if nk.gold_of(user) < cuoc:
                return await ctx.send(
                    f"Không đủ Gold: cậu có {nk.gold_of(user):,}.")
            nk.add_gold(user, -cuoc)
            self._save(user)
            e = discord.Embed(
                title="✌️ Xù Xì 1vs1 Với Bot Inky",
                description=f"{ctx.author.mention} thách đấu kéo búa bao "
                            "với Inky!",
                color=YELLOW)
            e.add_field(name="💰 Mức cược",
                        value=f"**{cuoc:,}** {self.gold(ctx.guild)}",
                        inline=True)
            e.add_field(name="⏳ Thời gian", value="**30 giây**",
                        inline=True)
            e.add_field(name="👉 Cách chơi",
                        value="Chỉ người gọi lệnh được chọn. Bấm "
                              "**Búa / Kéo / Bao** bên dưới!",
                        inline=False)
            view = XuxiView(self, ctx.author.id, cuoc, board=e)
            seconds = gl.XUXI_SECONDS
        else:
            e = discord.Embed(
                title="✌️ Xù Xì Đấu Người",
                description=f"{ctx.author.mention} thách đấu kéo búa bao!",
                color=YELLOW)
            e.add_field(name="👉 Cách chơi",
                        value="Người thách chọn trước (giấu), người khác "
                              "bấm chọn sau để phân thắng thua. "
                              "Không cược Gold.",
                        inline=False)
            view = XuxiView(self, ctx.author.id, 0, board=e)
            seconds = 120
        view.message = await ctx.send(view=view)
        # Lưu bền theo tin: restart xong nút cũ vẫn bấm được, hết hạn
        # thì timer khôi phục hoàn cược/hủy ván.
        self.store.put("xuxi_games", str(view.message.id), {
            "owner": ctx.author.id, "bet": cuoc, "first": None,
            "done": False, "channel_id": ctx.channel.id,
            "deadline": time.time() + seconds})
        self._schedule(f"xuxi:{view.message.id}",
                       self._xuxi_timeout(str(view.message.id), seconds))

    async def _xuxi_timeout(self, message_id, delay):
        await asyncio.sleep(delay)
        record = self.store.get("xuxi_games", message_id)
        if not record or record.get("done"):
            return
        self.store.delete("xuxi_games", message_id)
        if record.get("bet"):
            user = self._user(record["owner"])
            nk.add_gold(user, record["bet"])
            self._save(user)
            text = (f"⏰ Hết giờ không chọn, hoàn lại "
                    f"**{record['bet']:,}** Gold cho "
                    f"<@{record['owner']}>.")
        else:
            text = "⏰ Hết giờ, ván xù xì đấu người đã hủy."
        channel = await self._fetch_channel(record["channel_id"])
        if channel is not None:
            try:
                msg = await channel.fetch_message(int(message_id))
                view = XuxiView(self, record["owner"], record["bet"])
                view.set_board(text=text, accent=YELLOW)
                await msg.edit(**board_kwargs(view.disable_all()))
            except discord.HTTPException:
                pass

    async def xuxi_pick(self, interaction, view, choice):
        await self._ack(interaction)
        uid = interaction.user.id
        record = self.store.get("xuxi_games",
                                str(interaction.message.id))
        if record is None:
            return await self._ephemeral(
                interaction, "Ván xù xì này kết thúc/hết hạn rồi.")
        owner, bet = record["owner"], record["bet"]
        if bet:
            if uid != owner:
                return await self._ephemeral(
                    interaction,
                    "Ván cược này chỉ người gọi lệnh được chọn.")
            if record.get("done"):
                return await self._ephemeral(interaction,
                                             "Ván kết thúc rồi.")
            self.store.delete("xuxi_games", str(interaction.message.id))
            bot_choice = random.choice(gl.XUXI)
            outcome = gl.xuxi_outcome(choice, bot_choice)
            payout = gl.xuxi_payout(bet, outcome)
            user = self._user(uid)
            if payout:
                nk.add_gold(user, payout)
            self._save(user)
            if outcome == "win":
                result = (f"🏆 Chúc mừng! Bạn đã thắng Bot và nhận được "
                          f"**+{payout:,}** {self.gold(interaction.guild)}")
                color = GREEN
            elif outcome == "draw":
                result = (f"🤝 Hòa với Bot! Bạn được hoàn trả lại "
                          f"**{payout:,}** {self.gold(interaction.guild)}")
                color = YELLOW
            else:
                result = (f"💀 Bot đã thắng bạn! Bạn bị mất "
                          f"**{bet:,}** {self.gold(interaction.guild)} "
                          "đã cược.")
                color = RED
            e = discord.Embed(title="✌️ Kết Quả Xù Xì 1vs1 Với Bot",
                              description=result, color=color)
            e.add_field(name=f"<@{uid}> chọn",
                        value=f"{gl.XUXI_EMOJI[choice]} "
                              f"**{gl.XUXI_LABELS[choice]}**",
                        inline=True)
            e.add_field(name="Inky chọn",
                        value=f"{gl.XUXI_EMOJI[bot_choice]} "
                              f"**{gl.XUXI_LABELS[bot_choice]}**",
                        inline=True)
            e.add_field(name="💰 Mức cược", value=f"**{bet:,}**",
                        inline=True)
            done_view = XuxiView(self, owner, bet, board=e)
            return await self._edit(
                interaction, **board_kwargs(done_view.disable_all()))
        # Đấu người không cược: chủ phòng chọn trước, người khác chọn sau.
        if record.get("first") is None:
            if uid != owner:
                return await self._ephemeral(
                    interaction, "Người thách đấu chọn trước đã.")
            record["first"] = choice
            self.store.put("xuxi_games", str(interaction.message.id),
                           record)
            return await self._ephemeral(
                interaction,
                f"Đã chọn {gl.XUXI_LABELS[choice]} (giấu). "
                "Chờ đối thủ bấm chọn!")
        if uid == owner:
            return await self._ephemeral(
                interaction, "Cậu chọn rồi, chờ đối thủ.")
        if record.get("done"):
            return await self._ephemeral(interaction, "Ván kết thúc rồi.")
        self.store.delete("xuxi_games", str(interaction.message.id))
        first = record["first"]
        outcome = gl.xuxi_outcome(first, choice)
        if outcome == "draw":
            text = "🤝 Hòa nhau!"
        elif outcome == "win":
            text = f"🏆 <@{owner}> thắng!"
        else:
            text = f"🏆 <@{uid}> thắng!"
        e = discord.Embed(title="✌️ Kết Quả Xù Xì Đấu Người",
                          description=text,
                          color=GREEN if outcome != "draw" else YELLOW)
        e.add_field(name=f"<@{owner}> chọn",
                    value=f"{gl.XUXI_EMOJI[first]} "
                          f"**{gl.XUXI_LABELS[first]}**", inline=True)
        e.add_field(name=f"<@{uid}> chọn",
                    value=f"{gl.XUXI_EMOJI[choice]} "
                          f"**{gl.XUXI_LABELS[choice]}**", inline=True)
        done_view = XuxiView(self, owner, 0, board=e)
        await self._edit(interaction,
                         **board_kwargs(done_view.disable_all()))

    # -- Blackjack -------------------------------------------------------------------
    # Bàn ảnh PNG nỉ tím Inky (cards.render_blackjack_table), container
    # chữ gọn 1 dòng, nút một hàng emoji custom. Luật/tiền giữ nguyên:
    # dealer đứng soft 17, thắng x2, blackjack x2.5, hòa hoàn, 60s tự
    # Stand, ván lưu store theo message_id sống qua restart.
    @commands.hybrid_command(
        name="bj", aliases=["blackjack"],
        description="Blackjack cược Gold: rút thêm/dằn bài đấu dealer")
    @discord.app_commands.describe(cuoc="Số Gold cược (1 - 250,000)")
    async def bj(self, ctx, cuoc: int):
        user = self._user(ctx.author.id)
        balance = nk.gold_of(user)
        if cuoc < 1 or cuoc > gl.BJ_MAX_BET or cuoc > balance:
            gold = self.gold(ctx.guild)
            cross = self._bj_em("yan10_cross", ctx.guild)
            if cuoc > balance and 1 <= cuoc <= gl.BJ_MAX_BET:
                text = (f"# {cross} Không đủ Gold\n"
                        f"Cậu có **{balance:,}** {gold}, ván này cược "
                        f"**{cuoc:,}** {gold}. Cược từ **1** tới "
                        f"**{min(balance, gl.BJ_MAX_BET):,}** Gold nhé.")
            else:
                text = (f"# {cross} Cược chưa hợp lệ\n"
                        f"Cược Blackjack từ **1** tới "
                        f"**{gl.BJ_MAX_BET:,}** Gold, cậu đang có "
                        f"**{balance:,}** {gold}.")
            kwargs = {"view": text_board(text, accent=RED)}
            if ctx.interaction is not None:
                kwargs["ephemeral"] = True
            return await ctx.send(**kwargs)
        nk.add_gold(user, -cuoc)
        self._save(user)  # giữ cược ngay, tránh cược chồng số dư
        avatar = await self._bj_avatar(ctx.author)
        await self._bj_open(ctx.channel, ctx.author, cuoc, avatar,
                            send=lambda view, file: ctx.send(
                                view=view, file=file))

    def _bj_em(self, name, guild=None):
        """Emoji Blackjack chỉ custom: chưa gắn application emoji thì
        bỏ trống, không lọt emoji unicode mặc định lên bàn/nút."""
        e = self.em(name, guild)
        return e if e.startswith("<") else ""

    async def _bj_avatar(self, user) -> bytes:
        """Avatar 128px vẽ lên bàn, cache theo user; lỗi -> chữ cái đầu."""
        cache = getattr(self, "_bj_avatars", None)
        if cache is None:
            cache = self._bj_avatars = {}
        cached = cache.get(user.id)
        if cached is not None:
            return cached
        try:
            data = await user.display_avatar.with_size(128).read()
        except Exception:
            data = b""
        if len(cache) > 128:
            cache.clear()
        cache[user.id] = data
        return data

    def _bj_board(self, owner, name, game, guild=None, reveal=False,
                  outcome=None, payout=0, balance=None, avatar=b"",
                  highlight=None):
        """(view, file ảnh bàn) — chữ container chỉ tiêu đề + 1 dòng,
        bài/tổng/banner nằm trong ảnh, không lặp hai nơi."""
        gold = self.gold(guild)
        dealer_emoji = self._bj_em("yan18_cards", guild)
        bet = game["bet"]
        if outcome == "blackjack":
            line = (f"<@{owner}> **Blackjack!** Nhận **{payout:,}** "
                    f"{gold} (lời +{payout - bet:,}) • Số dư "
                    f"**{balance:,}** Gold")
            accent = YELLOW
        elif outcome == "win":
            line = (f"<@{owner}> **Thắng!** Nhận **{payout:,}** {gold} "
                    f"(lời +{payout - bet:,}) • Số dư "
                    f"**{balance:,}** Gold")
            accent = GREEN
        elif outcome == "push":
            line = (f"<@{owner}> **Hòa!** Hoàn cược **{payout:,}** "
                    f"{gold} • Số dư **{balance:,}** Gold")
            accent = discord.Color.from_rgb(148, 163, 184)
        elif outcome == "lose":
            line = (f"<@{owner}> **Thua!** Mất **{bet:,}** {gold} • "
                    f"Số dư **{balance:,}** Gold")
            accent = RED
        else:
            line = (f"<@{owner}> cược **{bet:,}** {gold} — rút thêm "
                    f"hay dằn bài? 60 giây tự dằn.")
            accent = PURPLE
        view = BlackjackView(
            self, owner, game, done=outcome is not None,
            hit_emoji=self._bj_em("yan27_hit", guild),
            stand_emoji=self._bj_em("yan26_hand", guild),
            bag_emoji=self._bj_em("yan12_bag", guild),
            vs_emoji=self._bj_em("yan22_vs", guild))
        view.set_board(
            text=f"# {dealer_emoji} Blackjack Inky\n{line}",
            accent=accent, image="blackjack.png")
        png = cards.render_blackjack_table(
            game["dealer"], game["player"], name, reveal=reveal,
            outcome=outcome, highlight=highlight, avatar=avatar)
        return view, discord.File(io.BytesIO(png),
                                  filename="blackjack.png")

    async def _bj_open(self, channel, author, bet, avatar, send):
        """Mở ván đã giữ cược: blackjack tự nhiên chốt luôn một tin,
        còn lại lưu store + hẹn 60s tự Stand."""
        game = gl.bj_new(bet)
        name = author.display_name
        if gl.bj_is_blackjack(game["player"]) \
                or gl.bj_is_blackjack(game["dealer"]):
            outcome = gl.bj_outcome(game)
            payout = gl.bj_payout(bet, outcome)
            user = self._user(author.id)
            if payout:
                nk.add_gold(user, payout)
            self._save(user)
            game["done"], game["outcome"] = True, outcome
            view, file = self._bj_board(
                author.id, name, game, channel.guild, reveal=True,
                outcome=outcome, payout=payout,
                balance=nk.gold_of(user), avatar=avatar)
            view.message = await send(view, file)
            return view.message
        view, file = self._bj_board(author.id, name, game,
                                    channel.guild, avatar=avatar)
        view.message = await send(view, file)
        self.store.put("bj_games", str(view.message.id), {
            "owner": author.id, "name": name, "game": game,
            "channel_id": channel.id,
            "deadline": time.time() + 60})
        self._schedule(f"bj:{view.message.id}",
                       self._bj_timeout(str(view.message.id), 60))
        return view.message

    async def bj_again(self, interaction, owner, bet):
        """Nút Chơi lại cùng cược dưới bàn đã xong (DynamicItem nên
        sống qua restart); chỉ chủ ván bấm, thiếu Gold báo ephemeral."""
        await self._ack(interaction)
        if interaction.user.id != owner:
            return await self._ephemeral(
                interaction, "Ván này của người khác, gõ `iybj <cược>` "
                             "mở ván của cậu nhé.")
        user = self._user(owner)
        balance = nk.gold_of(user)
        if bet > balance:
            gold = self.gold(interaction.guild)
            cross = self._bj_em("yan10_cross", interaction.guild)
            return await self._ephemeral(interaction, "", view=text_board(
                f"# {cross} Không đủ Gold\nCậu có **{balance:,}** "
                f"{gold}, chơi lại cần **{bet:,}** {gold}.",
                accent=RED))
        nk.add_gold(user, -bet)
        self._save(user)
        avatar = await self._bj_avatar(interaction.user)
        await self._bj_open(
            interaction.channel, interaction.user, bet, avatar,
            send=lambda view, file: interaction.followup.send(
                view=view, file=file))

    async def _bj_timeout(self, message_id, delay):
        await asyncio.sleep(delay)
        record = self.store.get("bj_games", message_id)
        if not record or record["game"].get("done"):
            return
        channel = await self._fetch_channel(record["channel_id"])
        message = None
        if channel is not None:
            try:
                message = await channel.fetch_message(int(message_id))
            except discord.HTTPException:
                message = None
        owner = record["owner"]
        user = self.bot.get_user(owner)
        avatar = await self._bj_avatar(user) if user else b""
        await self.bj_finish(owner, record.get("name", ""), record["game"],
                             message=message, avatar=avatar)

    async def bj_action(self, interaction, view, action):
        # Ack trước render ảnh: bấm nút không chờ vẽ bàn.
        await self._ack(interaction)
        record = self.store.get("bj_games", str(interaction.message.id))
        if record is not None:
            owner, game = record["owner"], record["game"]
            name = record.get("name") or getattr(
                interaction.user, "display_name", "")
        elif view is not None and view.game is not None:
            owner, game = view.owner, view.game
            name = getattr(interaction.user, "display_name", "")
        else:
            return await self._ephemeral(interaction, "Ván kết thúc rồi.")
        if interaction.user.id != owner:
            return await self._ephemeral(
                interaction, "Ván Blackjack này của người khác.")
        if game["done"]:
            return await self._ephemeral(interaction, "Ván kết thúc rồi.")
        avatar = await self._bj_avatar(interaction.user)
        if action == "hit":
            state = gl.bj_hit(game)
            if state == "ok":
                if record is not None:
                    record["game"] = game
                    record["deadline"] = time.time() + 60
                    self.store.put("bj_games",
                                   str(interaction.message.id), record)
                    self._schedule(
                        f"bj:{interaction.message.id}",
                        self._bj_timeout(str(interaction.message.id), 60))
                board, file = self._bj_board(
                    owner, name, game, interaction.guild, avatar=avatar,
                    highlight="player")
                return await self._edit(
                    interaction, **board_kwargs(board, files=[file]))
            # Bust hoặc đúng 21: chốt ván luôn.
        await self.bj_finish(owner, name, game,
                             message=interaction.message, avatar=avatar,
                             edit=lambda **kw: self._edit(interaction, **kw))

    async def bj_finish(self, owner, name, game, message=None,
                        avatar=b"", edit=None):
        if game["done"]:
            return
        game["done"] = True
        # Xóa record trước khi trả thưởng: restart/bấm đôi không trả đôi.
        if message is not None:
            self.store.delete("bj_games", str(message.id))
        dealer_drew = False
        if gl.bj_value(game["player"]) <= 21 \
                and not gl.bj_is_blackjack(game["player"]):
            before = len(game["dealer"])
            gl.bj_dealer_play(game)
            dealer_drew = len(game["dealer"]) > before
        outcome = gl.bj_outcome(game)
        game["outcome"] = outcome
        payout = gl.bj_payout(game["bet"], outcome)
        user = self._user(owner)
        if payout:
            nk.add_gold(user, payout)
        self._save(user)
        if message is None:
            return
        highlight = ("dealer" if dealer_drew else
                     "player" if gl.bj_value(game["player"]) > 21
                     else None)
        board, file = self._bj_board(
            owner, name, game, message.guild, reveal=True,
            outcome=outcome, payout=payout, balance=nk.gold_of(user),
            avatar=avatar, highlight=highlight)
        try:
            if edit is not None:
                await edit(**board_kwargs(board, files=[file]))
            else:
                await message.edit(**board_kwargs(board, files=[file]))
        except discord.HTTPException:
            pass

    # -- Mèo Nổ (neko bùm) -----------------------------------------------------------
    @commands.hybrid_command(name="meono", aliases=["meo-no"],
                             description="Mở phòng chờ Mèo Nổ 2-10 người, "
                                         "hoặc stop để dừng khẩn")
    @discord.app_commands.describe(
        hanh_dong="Để trống mở phòng chờ, gõ stop để dừng khẩn ván")
    async def meono(self, ctx, hanh_dong: str = ""):
        # Không dùng hybrid_group: slash /meono phải gọi thẳng mở lobby,
        # `iy meono stop` / `/meono hanh-dong:stop` dừng khẩn.
        if hanh_dong.strip().lower() == "stop":
            return await ctx.send(
                await self._ek_stop(ctx.channel, ctx.author))
        await self._open_lobby(ctx, "ek")

    @commands.Cog.listener()
    async def on_message(self, message):
        # `nmn stop` kiểu Neko: dừng khẩn ván Mèo Nổ trong kênh.
        if message.author.bot or message.content.strip().lower() != "nmn stop":
            return
        if message.channel.id in self._ek:
            await message.channel.send(
                await self._ek_stop(message.channel, message.author))

    async def _ek_stop(self, channel, author):
        state = self._ek.get(channel.id)
        if not state:
            return "Kênh này không có ván Mèo Nổ nào đang chạy."
        is_host = author.id == state.get("host")
        is_staff = isinstance(author, discord.Member) and (
            author.guild_permissions.administrator
            or author.guild_permissions.manage_messages)
        if not (is_host or is_staff):
            return "Chỉ chủ phòng hoặc Ban kỷ luật dừng khẩn được."
        self._ek.pop(channel.id, None)
        for key in (f"ekturn:{channel.id}", f"eknope:{channel.id}"):
            task = self._tasks.pop(key, None)
            if task and not task.done():
                task.cancel()
        await self._ek_edit_board(channel, state, stopped=True)
        return "🛑 Đã dừng khẩn ván Mèo Nổ, không tính thắng thua/thống kê."

    def _lobby_board(self, title, welcome, lobby, guild, minimum,
                     maximum, minutes, label, color, extra=None):
        """Bố cục lobby đẹp kiểu Kitsune dùng chung Mèo Nổ/Spyfall/Ma sói:
        title lớn, chào mừng, field người chơi đánh số + 👑 chủ phòng,
        yêu cầu nghiêng, blockquote thời gian đóng, footer kênh."""
        players = "\n".join(
            f"{i + 1}. <@{uid}>"
            + (" 👑 [Chủ phòng]" if uid == lobby["host"] else "")
            for i, uid in enumerate(lobby["players"]))
        e = discord.Embed(title=title, description=welcome, color=color)
        e.add_field(
            name=f"👥 Người chơi hiện tại "
                 f"({len(lobby['players'])}/{maximum}):",
            value=players or "Chưa có ai", inline=False)
        if extra:
            for name, value in extra:
                e.add_field(name=name, value=value, inline=False)
        e.add_field(
            name="​",
            value=f"*(Yêu cầu tối thiểu {minimum} người, hỗ trợ tối đa "
                  f"{maximum} người chơi)*\n"
                  f"> ⏳ Phòng sẽ tự đóng sau **{minutes} phút** "
                  "nếu không bắt đầu.",
            inline=False)
        channel = guild.get_channel(lobby["channel_id"]) if guild else None
        where = f"#{channel.name}" if channel else "kênh này"
        e.add_field(
            name="​",
            value=f"*Phòng tự đóng sau {minutes} phút • {label} "
                  f"• Kênh: {where}*",
            inline=False)
        return e

    def ek_lobby_embed(self, lobby, guild=None):
        return self._lobby_board(
            "💣 PHÒNG CHỜ MÈO NỔ (EXPLODING KITTENS)",
            "Chào mừng đến với trò chơi sinh tồn đầy kịch tính "
            "**Mèo Nổ**!",
            lobby, guild, gl.EK_MIN, gl.EK_MAX, 2, "Mèo Nổ", ORANGE)

    def _ek_name(self, guild, uid):
        member = guild.get_member(uid) if guild else None
        return member.display_name if member else str(uid)

    def ek_embed(self, channel_id, guild=None, stopped=False):
        """Bàn Mèo Nổ: 1 embed sửa tại chỗ, field tách rõ có khoảng thở."""
        state = self._ek[channel_id]
        current = gl.ek_current(state)
        winner = state.get("winner")
        if stopped:
            title = "💣 Mèo Nổ - Đã dừng khẩn"
        elif winner is not None:
            title = f"💣 Mèo Nổ - 🏆 {self._ek_name(guild, winner)} thắng!"
        else:
            title = (f"💣 Mèo Nổ - Lượt của "
                     f"{self._ek_name(guild, current)}")
        e = discord.Embed(title=title, color=ORANGE)
        discard = state["discard"]
        top = gl.EK_CARDS[discard[-1]] if discard else "trống"
        e.add_field(
            name="🃏 Bộ bài",
            value=f"Còn **{len(state['deck'])}** lá • Hướng vòng ↻ "
                  f"theo thứ tự dưới\nChồng bỏ **{len(discard)}** lá "
                  f"(trên cùng: {top})",
            inline=False)
        if winner is None and not stopped:
            e.add_field(
                name="🎯 Lượt rút",
                value=f"<@{current}> còn phải rút "
                      f"**{state['turns_left']}** lượt "
                      "*(60 giây/lượt, hết giờ tự rút)*",
                inline=False)
        pending = state.get("pending")
        if pending and winner is None and not stopped:
            e.add_field(
                name=f"⏳ Chờ Nope ({gl.EK_NOPE_SECONDS}s)",
                value=f"<@{pending['actor']}> đánh "
                      f"**{gl.EK_CARDS[pending['card']]}**"
                      + (" x2 combo" if pending["combo"] else "")
                      + (f" → <@{pending['target']}>"
                         if pending["target"] else "")
                      + (f" • đã Nope x{pending['nopes']}"
                         if pending["nopes"] else "")
                      + "\nAi có lá Chặn bấm **Nope**!",
                inline=False)
        roster = []
        for uid in state["players"]:
            hand = state["hands"].get(str(uid), [])
            if uid not in state["alive"]:
                mark = "🏳️" if uid in state.get("surrendered", []) else "💥"
                roster.append(f"{mark} ~~<@{uid}>~~ đã loại")
                continue
            arrow = "▶️ " if uid == current and winner is None else ""
            roster.append(
                f"{arrow}<@{uid}> — **{len(hand)}** lá • "
                f"Gỡ Bom x{hand.count('go_bom')}")
        e.add_field(name="👥 Người chơi", value="\n".join(roster),
                    inline=False)
        if state.get("log"):
            e.add_field(
                name="📜 Gần đây",
                value="\n".join(f"• {entry}"
                                 for entry in state["log"][-5:]),
                inline=False)
        if winner is not None:
            duration = max(0, int(time.time()
                                  - float(state.get("started_at", 0))))
            stats = []
            for uid in state["players"]:
                mine = state.get("stats", {}).get(str(uid), {})
                note = (" • bỏ cuộc" if uid in state.get("surrendered", [])
                        else " • AFK" if uid in state.get("afk", []) else "")
                stats.append(
                    f"<@{uid}>: rút {mine.get('draws', 0)} • "
                    f"{mine.get('turns', 0)} lượt{note}")
            e.add_field(
                name="🎉 Kết quả",
                value=f"<@{winner}> là người sống sót cuối cùng và "
                      f"CHIẾN THẮNG! (không thưởng Gold)\n"
                      f"⏱️ Thời gian ván: "
                      f"{duration // 60}p{duration % 60:02d}s",
                inline=False)
            e.add_field(name="📊 Thống kê", value="\n".join(stats),
                        inline=False)
            if len(state["players"]) == 2 and (
                    state.get("surrendered") or state.get("afk")):
                e.add_field(
                    name="🛡️ Anti-abuse",
                    value="Ván 1v1 đầu hàng/AFK: không thưởng, "
                          "chỉ ghi thống kê.",
                    inline=False)
        e.add_field(
            name="📌 Lưu ý",
            value="Xem bài/Đánh bài riêng tư • Bỏ cuộc phạt "
                  "2,000 Gold + cấm 5 phút • `iymeono stop` dừng khẩn",
            inline=False)
        return e

    async def _ek_begin(self, channel, players, host=None):
        state = gl.ek_new(players)
        state["host"] = host if host is not None else players[0]
        state["channel_id"] = channel.id
        self._ek[channel.id] = state
        msg = await channel.send(view=EkView(
            self, channel.id, state,
            board=self.ek_embed(channel.id, channel.guild)))
        state["message_id"] = msg.id
        self._save_state("ek", channel.id, state)
        self._ek_schedule_turn(channel.id)

    async def _ek_edit_board(self, channel, state, stopped=False):
        """Sửa embed bàn tại chỗ; tin bị xóa thì gửi bàn mới."""
        if channel.id in self._ek:
            embed = self.ek_embed(channel.id, channel.guild,
                                  stopped=stopped)
        else:  # dừng khẩn: state đã gỡ khỏi _ek/store
            dict.__setitem__(self._ek, channel.id, state)
            embed = self.ek_embed(channel.id, channel.guild, stopped=True)
            dict.pop(self._ek, channel.id, None)
        view = EkView(self, channel.id, state, board=embed)
        if stopped or state.get("winner") is not None:
            view.disable_all()
        try:
            msg = await channel.fetch_message(state["message_id"])
            await msg.edit(**board_kwargs(view))
        except (discord.HTTPException, KeyError):
            msg = await channel.send(view=view)
            state["message_id"] = msg.id
        if not stopped and state.get("winner") is None:
            self._save_state("ek", channel.id, state)

    def _ek_schedule_turn(self, channel_id, delay=None,
                          keep_deadline=False):
        state = self._ek.get(channel_id)
        if not state or state.get("winner") is not None:
            return
        wait = gl.EK_TURN_SECONDS if delay is None else delay
        if not keep_deadline:
            state["turn_deadline"] = time.time() + wait
        state["turn_token"] = state.get("turn_token", 0) + 1
        self._save_state("ek", channel_id, state)
        self._schedule(f"ekturn:{channel_id}",
                       self._ek_turn_timeout(channel_id,
                                             state["turn_token"], wait))

    async def _ek_turn_timeout(self, channel_id, token,
                               delay=gl.EK_TURN_SECONDS):
        await asyncio.sleep(delay)
        state = self._ek.get(channel_id)
        if not state or state.get("turn_token") != token \
                or state.get("winner") is not None or state.get("pending"):
            return
        channel = await self._fetch_channel(channel_id)
        if channel is None:
            return
        uid = gl.ek_current(state)
        if uid is None:
            return
        if uid not in state.setdefault("afk", []):
            state["afk"].append(uid)
        gl._ek_log(state, f"⏰ <@{uid}> AFK hết 60s, bot tự rút hộ.")
        gl.ek_draw(state, uid)
        await self._ek_after_action(channel, state)

    def _ek_schedule_nope(self, channel_id, delay=None,
                          keep_deadline=False):
        state = self._ek.get(channel_id)
        if not state or not state.get("pending"):
            return
        wait = gl.EK_NOPE_SECONDS if delay is None else delay
        if not keep_deadline:
            state["nope_deadline"] = time.time() + wait
        state["nope_token"] = state.get("nope_token", 0) + 1
        self._save_state("ek", channel_id, state)
        self._schedule(
            f"eknope:{channel_id}",
            self._ek_nope_timeout(channel_id, state["nope_token"], wait))

    async def _ek_nope_timeout(self, channel_id, token, delay):
        await asyncio.sleep(delay)
        state = self._ek.get(channel_id)
        if not state or state.get("nope_token") != token \
                or not state.get("pending"):
            return
        channel = await self._fetch_channel(channel_id)
        if channel is None:
            return
        event = gl.ek_resolve_pending(state)
        self._save_state("ek", channel_id, state)
        await self._ek_event_side_effects(channel, event)
        await self._ek_after_action(channel, state)

    async def _ek_event_side_effects(self, channel, event):
        """Xem Trước gửi DM riêng; lá cướp được chỉ báo riêng cho người cướp."""
        if not event or event["blocked"] or event["info"] is None:
            return
        if event["card"] == "xem_truoc":
            cards = ", ".join(f"**{gl.EK_CARDS[c]}**"
                              for c in event["info"]) or "bộ bài trống"
            await self._dm(event["actor"],
                           f"👀 3 lá trên cùng bộ bài Mèo Nổ "
                           f"(gần nhất trước): {cards}")
        elif event["combo"] or event["card"] == "favor":
            await self._dm(event["actor"],
                           f"🃏 Cậu cướp được lá "
                           f"**{gl.EK_CARDS[event['info']]}** của "
                           f"<@{event['target']}>.")

    async def _ek_after_action(self, channel, state):
        """Sau mỗi hành động: sửa bàn, hẹn lượt mới, kết ván thì ghi stats."""
        if state.get("winner") is not None:
            if not state.get("stats_recorded"):
                state["stats_recorded"] = True
                self._save_state("ek", channel.id, state)
                for uid in state["players"]:
                    user = self._user(uid)
                    gl.ek_record_stats(user, state, uid)
                    self._save(user)
            await self._ek_edit_board(channel, state)
            self._ek.pop(channel.id, None)
            return
        await self._ek_edit_board(channel, state)
        if not state.get("pending"):
            self._ek_schedule_turn(channel.id)

    async def _ek_refresh(self, interaction, note=None):
        state = self._ek.get(interaction.channel.id)
        if not state:
            return
        if note:
            gl._ek_log(state, note)
        view = EkView(
            self, interaction.channel.id, state,
            board=self.ek_embed(interaction.channel.id,
                                interaction.guild))
        if state.get("winner") is not None:
            view.disable_all()
        else:
            self._save_state("ek", interaction.channel.id, state)
        await self._edit(interaction, **board_kwargs(view))
        if state.get("winner") is not None:
            if not state.get("stats_recorded"):
                state["stats_recorded"] = True
                self._save_state("ek", interaction.channel.id, state)
                for uid in state["players"]:
                    user = self._user(uid)
                    gl.ek_record_stats(user, state, uid)
                    self._save(user)
            self._ek.pop(interaction.channel.id, None)
        elif not state.get("pending"):
            self._ek_schedule_turn(interaction.channel.id)

    def _ek_hand_text(self, state, uid):
        hand = state["hands"].get(str(uid), [])
        counts = {}
        for card in hand:
            counts[card] = counts.get(card, 0) + 1
        return ", ".join(f"**{gl.EK_CARDS[c]}** x{q}"
                         for c, q in counts.items()) or "hết bài"

    async def ek_action(self, interaction, action):
        channel_id = interaction.channel.id
        # Rút/Nope sửa bàn: ack defer ngay, lỗi báo followup ephemeral.
        if action in ("draw", "nope"):
            await self._ack(interaction)
        state = self._ek.get(channel_id)
        if not state:
            return await self._ephemeral(
                interaction, "Ván Mèo Nổ kết thúc rồi.")
        uid = interaction.user.id
        if action == "hand":
            if uid not in state["players"]:
                return await self._ephemeral(
                    interaction, "Cậu không ở trong ván này.")
            return await self._ephemeral(
                interaction,
                f"🎴 Bài của cậu: {self._ek_hand_text(state, uid)}\n"
                "Bấm **Đánh bài** để chọn lá (combo 2 mèo giống nhau "
                "cướp lá, Favor xin lá).")
        if action == "play":
            if gl.ek_current(state) != uid:
                return await self._ephemeral(interaction,
                                             "Chưa tới lượt cậu.")
            if state.get("pending"):
                return await self._ephemeral(
                    interaction, "Đang chờ Nope cho lá trước.")
            view = EkPlayView(self, channel_id, uid, state)
            if not view.children:
                return await self._ephemeral(
                    interaction,
                    "Cậu không có lá nào đánh được, rút bài thôi.")
            return await self._ephemeral(
                interaction,
                f"🎴 Bài của cậu: {self._ek_hand_text(state, uid)}\n"
                "Chọn lá muốn đánh:", view=view)
        if action == "nope":
            error = gl.ek_nope(state, uid)
            if error:
                return await self._ephemeral(interaction, error)
            self._save_state("ek", channel_id, state)
            # Chồng Nope thì mở thêm cửa sổ ngắn cho người khác chặn tiếp.
            self._ek_schedule_nope(channel_id, delay=5)
            return await self._ek_refresh(interaction)
        if action == "surrender":
            if uid not in state["alive"]:
                return await self._ephemeral(
                    interaction, "Cậu không còn trong ván.")
            return await self._ephemeral(
                interaction, "",
                view=EkSurrenderView(
                    self, channel_id, uid,
                    text=f"🏳️ Bỏ cuộc bị phạt "
                         f"**{gl.EK_SURRENDER_PENALTY:,}** "
                         f"{self.gold(interaction.guild)} và cấm "
                         "chơi Mèo Nổ 5 phút. Chắc chưa?"))
        if action == "draw":
            error, event = gl.ek_draw(state, uid)
            if error:
                return await self._ephemeral(interaction, error)
            self._save_state("ek", channel_id, state)
            return await self._ek_refresh(interaction)
        return await self._ephemeral(
            interaction, "Nút này cũ rồi, bấm **Đánh bài** chọn lá nhé.")

    async def ek_play_pick(self, interaction, card):
        """Chọn lá ở menu ephemeral (kể cả menu cũ sau restart)."""
        channel_id = interaction.channel.id
        uid = interaction.user.id
        state = self._ek.get(channel_id)
        if not state:
            return await self._ephemeral(
                interaction, "Ván Mèo Nổ kết thúc rồi.")
        if gl.ek_current(state) != uid:
            return await self._ephemeral(interaction,
                                         "Chưa tới lượt cậu.")
        if card in gl.EK_CATS or card in gl.EK_TARGETED:
            targets = [u for u in state["alive"]
                       if u != uid and state["hands"].get(str(u))]
            return await self._edit(
                interaction,
                content=f"**{gl.EK_CARDS[card]}**"
                        + (" x2 combo" if card in gl.EK_CATS else "")
                        + " — chọn người bị nhắm:",
                view=EkTargetView(self, channel_id, uid, card, targets,
                                  interaction.guild))
        await self.ek_play_card(interaction, card)

    async def ek_play_card(self, interaction, card, target=None):
        """Đánh lá từ menu ephemeral -> tuyên bố + mở cửa sổ Nope."""
        channel_id = interaction.channel.id
        state = self._ek.get(channel_id)
        if not state:
            return await self._ephemeral(
                interaction, "Ván Mèo Nổ kết thúc rồi.")
        error = gl.ek_declare(state, interaction.user.id, card,
                              target=target)
        if error:
            return await self._ephemeral(interaction, error)
        self._save_state("ek", channel_id, state)
        await self._ephemeral(
            interaction,
            f"Đã đánh **{gl.EK_CARDS[card]}**"
            + (" x2 combo" if card in gl.EK_CATS else "")
            + f", chờ Nope {gl.EK_NOPE_SECONDS} giây...")
        channel = interaction.channel
        await self._ek_edit_board(channel, state)
        self._ek_schedule_nope(channel_id)

    async def ek_surrender_confirm(self, interaction):
        channel_id = interaction.channel.id
        state = self._ek.get(channel_id)
        uid = interaction.user.id
        if not state or uid not in state["alive"]:
            return await self._ephemeral(
                interaction, "Ván không còn hoặc cậu đã bị loại.")
        error = gl.ek_surrender(state, uid)
        if error:
            return await self._ephemeral(interaction, error)
        self._save_state("ek", channel_id, state)
        user = self._user(uid)
        before = nk.gold_of(user)
        nk.add_gold(user, -gl.EK_SURRENDER_PENALTY)
        user["ek_ban_until"] = time.time() + gl.EK_BAN_SECONDS
        self._save(user)
        paid = before - nk.gold_of(user)
        await self._ephemeral(
            interaction,
            f"🏳️ Đã bỏ cuộc: phạt **{paid:,}** "
            f"{self.gold(interaction.guild)}, cấm Mèo Nổ 5 phút.")
        await self._ek_after_action(interaction.channel, state)

    # -- Farm -------------------------------------------------------------------
    def _grow_text(self, seconds):
        if seconds >= 3600:
            return f"{seconds // 3600}h" + (f"{seconds % 3600 // 60}p" if seconds % 3600 else "")
        return f"{max(1, seconds // 60)} phút"

    def _crop_em(self, crop, guild=None):
        return self.em(FARM_CROP_EMOJI[crop], guild)

    def farm_embed(self, user, author=None, guild=None, note=None):
        """Nội dung bảng nông trại (dựng embed rồi FarmView bọc
        container Components V2, nút nằm trong khung)."""
        farm = gl.farm_of(user)
        now = time.time()
        tickets = int(user.get("ticket_neko", user.get("tickets", 0)) or 0)
        name = author.display_name if author else "bạn"
        ripe = sum(1 for p in farm["plots"]
                   if gl.plot_state(p, now) == "ripe")
        wilted = sum(1 for p in farm["plots"]
                     if gl.plot_state(p, now) == "wilted")
        lines = []
        if note:
            lines.append(note)
        if wilted:
            lines.append(
                f"{self.em('yan20_wilt', guild)} **{wilted} cây héo** "
                "(chín quá 24h, sản lượng giảm nửa) — thu hoạch ngay!")
        elif ripe:
            lines.append(
                f"{self.em('yan20_ripe', guild)} **{ripe} cây chín "
                "rồi**, bấm **Thu hoạch**!")
        lines.append(
            f"{self.gold(guild)} **{nk.gold_of(user):,}** Gold • "
            f"{self.em('yan20_ticket', guild)} **{tickets}** ticket • "
            f"{self.em('yan20_soil', guild)} "
            f"**{len(farm['plots'])}/{farm['land']}** ô đang trồng • "
            f"{self.em('yan20_fert', guild)} "
            f"**{int(farm.get('fertilizer', 0))}** bao phân")
        plots = []
        for i in range(int(farm["land"])):
            if i >= len(farm["plots"]):
                plots.append(f"{self.em('yan20_soil', guild)} "
                             f"**Ô {i + 1}** · Đất trống")
                continue
            plot = farm["plots"][i]
            crop = gl.CROPS[plot["crop"]]
            em = self._crop_em(plot["crop"], guild)
            state = gl.plot_state(plot, now)
            if state == "wilted":
                plots.append(
                    f"{self.em('yan20_wilt', guild)} **Ô {i + 1} · "
                    f"{crop['label']}** · **Héo rồi** — thu ngay!")
            elif state == "ripe":
                plots.append(
                    f"{em} **Ô {i + 1} · {crop['label']}** "
                    f"{self.em('yan20_ripe', guild)} **Chín rồi!** "
                    "`▓▓▓▓▓▓` 100%")
            else:
                pct = int(gl.plot_progress(plot, now) * 100)
                filled = round(pct / 100 * 6)
                bar = "▓" * filled + "░" * (6 - filled)
                marks = ""
                if plot.get("watered"):
                    marks += f" {self.em('yan20_water', guild)}"
                if plot.get("fertilized"):
                    marks += f" {self.em('yan20_fert', guild)}"
                plots.append(
                    f"{em} **Ô {i + 1} · {crop['label']}** "
                    f"{self.em('yan20_sprout', guild)} Đang lớn "
                    f"`{bar}` {pct}% • chín "
                    f"<t:{int(plot['ready'])}:R>{marks}")
        seeds = " • ".join(
            f"{self._crop_em(c, guild)} {gl.CROPS[c]['label']} x{q}"
            for c, q in farm["seeds"].items() if q and c in gl.CROPS)
        crops = " • ".join(
            f"{self._crop_em(c, guild)} {gl.CROPS[c]['label']} x{q} "
            f"(≈{gl.CROPS[c]['sell'] * int(q):,})"
            for c, q in farm["crops"].items() if q and c in gl.CROPS)
        value = gl.sell_value(user)
        e = discord.Embed(
            title=f"{self.em('yan20_sprout', guild)} Nông trại của {name}",
            description="\n".join(lines),
            color=ORANGE if wilted else GREEN)
        e.add_field(name="Khu vườn", value="\n".join(plots), inline=False)
        e.add_field(
            name=f"{self.em('yan20_seed', guild)} Kho hạt giống",
            value=seeds or "*(trống — bấm Cửa hàng)*", inline=False)
        e.add_field(
            name=f"{self.em('yan20_basket', guild)} Kho nông sản",
            value=(crops + f"\nBán hết được **≈{value:,}** "
                           f"{self.gold(guild)}") if crops
                  else "*(trống)*",
            inline=False)
        return e

    def farm_view(self, user, author, guild=None, note=None):
        return FarmView(self, author.id if author else 0, user, guild,
                        board=self.farm_embed(user, author, guild, note))

    @commands.hybrid_group(name="farm", description="Trồng trọt kiếm Gold",
                           invoke_without_command=True)
    async def farm(self, ctx):
        user = self._user(ctx.author.id)
        gl.farm_shop(user, time.time())  # sinh shop giờ này nếu chưa có
        self._save(user)
        await ctx.send(view=self.farm_view(user, ctx.author, ctx.guild))

    def farm_shop_embed(self, user, guild=None):
        farm = gl.farm_of(user)
        items = gl.farm_shop(user, time.time())
        e = discord.Embed(
            title=f"{self.em('yan20_shop', guild)} Cửa hàng hạt giống",
            description=(
                f"{self.gold(guild)} **{nk.gold_of(user):,}** Gold • "
                f"{self.em('yan20_fert', guild)} "
                f"**{int(farm.get('fertilizer', 0))}** bao phân\n"
                "Shop đổi mới mỗi giờ. Tưới cây miễn phí -10% thời "
                "gian còn lại, bón phân -20% (tối đa -2 giờ), mỗi "
                "cây 1 lần."),
            color=GREEN)
        for i, item in enumerate(items, 1):
            crop = gl.CROPS[item["key"]]
            e.add_field(
                name=f"[{i}] {self._crop_em(item['key'], guild)} "
                     f"{crop['label']} — còn {item['stock']} hạt",
                value=f"Giá **{item['price']:,}** {self.gold(guild)}"
                      f" • Lớn {self._grow_text(crop['grow'])}"
                      f" • Bán {crop['sell']:,}/cái x{crop['yield']}",
                inline=False)
        e.add_field(
            name=f"{self.em('yan20_fert', guild)} Phân bón — "
                 f"{gl.FERTILIZER_PRICE:,} Gold/bao",
            value="Bón 1 bao/cây: -20% thời gian còn lại "
                  "(tối đa -2 giờ).",
            inline=False)
        return e

    def farm_shop_view(self, user, uid, guild=None):
        return FarmShopView(self, uid, user, guild,
                            board=self.farm_shop_embed(user, guild))

    @farm.command(name="help", description="Hướng dẫn nông trại/câu cá/boss 9 trang")
    async def farm_help(self, ctx):
        await ctx.send(view=FarmHelpView(self, 0))

    @farm.command(name="shop", description="Shop hạt đổi mới mỗi giờ")
    async def farm_shop(self, ctx):
        user = self._user(ctx.author.id)
        gl.farm_shop(user, time.time())
        self._save(user)
        await ctx.send(view=self.farm_shop_view(user, ctx.author.id,
                                                ctx.guild))

    async def farm_shop_action(self, interaction, action, slot=None, qty=1):
        """Nút/modal shop: mua hạt/phân, refresh 10k, về nông trại."""
        uid = interaction.user.id
        user = self._user(uid)
        guild = interaction.guild
        if action == "back":
            return await self._edit(
                interaction, **board_kwargs(
                    self.farm_view(user, interaction.user, guild)))
        if action == "refresh":
            if nk.gold_of(user) < gl.FARM_REFRESH_COST:
                return await self._ephemeral(
                    interaction,
                    f"Refresh shop cần {gl.FARM_REFRESH_COST:,} Gold, "
                    f"cậu có {nk.gold_of(user):,}.")
            nk.add_gold(user, -gl.FARM_REFRESH_COST)
            farm = gl.farm_of(user)
            farm["shop_refreshes"] = int(farm.get("shop_refreshes", 0)) + 1
            gl.farm_shop(user, time.time(), rng=random, refresh=True)
            self._save(user)
            return await self._edit(
                interaction, **board_kwargs(
                    self.farm_shop_view(user, uid, guild)))
        if action == "fert":
            error = gl.buy_fertilizer(user, qty)
            if error:
                return await self._ephemeral(interaction, error)
            self._save(user)
            await self._edit(interaction, **board_kwargs(
                self.farm_shop_view(user, uid, guild)))
            return await self._ephemeral(
                interaction,
                f"{self.em('yan20_fert', guild)} Đã mua **{qty} bao "
                f"phân bón** (-{gl.FERTILIZER_PRICE * qty:,} Gold). "
                "Về nông trại bấm **Bón phân**.")
        error = gl.farm_shop_buy(user, slot, qty, time.time())
        if error:
            return await self._ephemeral(interaction, error)
        self._save(user)
        items = gl.farm_shop(user, time.time())
        item = items[int(slot) - 1] if str(slot).isdigit() else \
            next(i for i in items if i["key"] == slot)
        await self._edit(interaction, **board_kwargs(
            self.farm_shop_view(user, uid, guild)))
        await self._ephemeral(
            interaction,
            f"{self._crop_em(item['key'], guild)} Đã mua **{qty} hạt "
            f"{gl.CROPS[item['key']]['label']}**. Về nông trại bấm "
            "**Trồng cây**.")

    @farm.command(name="buy", description="Mua hạt ở shop giờ này (1-4) hoặc phân bón (fert)")
    async def farm_buy(self, ctx, hat: str, soluong: int = 1):
        user = self._user(ctx.author.id)
        if hat.lower() in ("fert", "phan", "phân", "phanbon"):
            error = gl.buy_fertilizer(user, soluong)
            if error:
                return await ctx.send(error)
            self._save(user)
            return await ctx.send(
                f"{self.em('yan20_fert', ctx.guild)} Đã mua "
                f"**{soluong} bao phân bón** "
                f"(-{gl.FERTILIZER_PRICE * soluong:,} Gold).")
        error = gl.farm_shop_buy(user, hat, soluong, time.time())
        if error:
            return await ctx.send(error)
        self._save(user)
        items = gl.farm_shop(user, time.time())
        item = items[int(hat) - 1] if hat.isdigit() else \
            next(i for i in items if i["key"] == hat)
        await ctx.send(
            f"{self._crop_em(item['key'], ctx.guild)} Đã mua "
            f"**{soluong} hạt {gl.CROPS[item['key']]['label']}** "
            f"(-{item['price'] * soluong:,} Gold).")

    @farm.command(name="plant", description="Trồng hạt xuống ô đất")
    async def farm_plant(self, ctx, hat: str):
        user = self._user(ctx.author.id)
        error = gl.plant(user, hat, time.time())
        if error:
            return await ctx.send(error)
        self._save(user)
        await ctx.send(
            f"{self._crop_em(hat, ctx.guild)} Đã trồng "
            f"**{gl.CROPS[hat]['label']}**! Chín sau "
            f"{self._grow_text(gl.CROPS[hat]['grow'])}.")

    async def _farm_select(self, interaction, action, options, prompt):
        view = FarmSelectView(self, interaction.user.id, action,
                              options, interaction.guild, prompt)
        await self._ephemeral(interaction, None, view=view)

    async def farm_button(self, interaction, action, value=None):
        """Nút/select nông trại trong container; chủ vườn mới bấm
        được (owner nằm trong custom_id, bền qua restart)."""
        uid = interaction.user.id
        user = self._user(uid)
        farm = gl.farm_of(user)
        guild = interaction.guild
        now = time.time()

        async def show(note=None):
            await self._edit(interaction, **board_kwargs(
                self.farm_view(user, interaction.user, guild, note)))

        if action == "shop":
            gl.farm_shop(user, now)
            self._save(user)
            return await self._edit(interaction, **board_kwargs(
                self.farm_shop_view(user, uid, guild)))
        if action == "plant_quick":
            planted = []
            for crop in list(farm["seeds"]):
                while int(farm["seeds"].get(crop, 0)) > 0 \
                        and len(farm["plots"]) < int(farm["land"]):
                    if gl.plant(user, crop, now):
                        break
                    planted.append(crop)
            if not planted:
                return await self._ephemeral(
                    interaction,
                    "Không trồng được: hết hạt hoặc hết ô đất trống.")
            self._save(user)
            text = ", ".join(
                f"{self._crop_em(c, guild)} {gl.CROPS[c]['label']} "
                f"x{planted.count(c)}" for c in dict.fromkeys(planted))
            return await show(f"{self.em('yan20_sow', guild)} Đã trồng "
                              f"nhanh: **{text}**.")
        if action == "plant_menu":
            seeds = [(c, q) for c, q in farm["seeds"].items()
                     if q and c in gl.CROPS]
            if not seeds:
                return await self._ephemeral(
                    interaction,
                    f"{self.em('yan10_cross', guild)} Chưa có hạt "
                    "giống nào! Bấm **Cửa hàng** để mua.")
            if len(farm["plots"]) >= int(farm["land"]):
                return await self._ephemeral(
                    interaction, "Hết ô đất trống rồi.")
            return await self._farm_select(
                interaction, "plant",
                [(f"{gl.CROPS[c]['label']} (còn {q})", c,
                  self._crop_em(c, guild)) for c, q in seeds[:25]],
                "Chọn hạt giống để trồng")
        if action == "plant":
            error = gl.plant(user, value, now)
            if error:
                return await self._ephemeral(interaction, error)
            self._save(user)
            return await show(
                f"{self._crop_em(value, guild)} Đã trồng "
                f"**{gl.CROPS[value]['label']}**, chín sau "
                f"{self._grow_text(gl.CROPS[value]['grow'])}.")
        if action in ("water_menu", "fert_menu"):
            kind = "watered" if action == "water_menu" else "fertilized"
            if kind == "fertilized" \
                    and int(farm.get("fertilizer", 0)) <= 0:
                return await self._ephemeral(
                    interaction,
                    f"Hết phân bón, mua ở **Cửa hàng** "
                    f"({gl.FERTILIZER_PRICE:,} Gold/bao).")
            options = [
                (f"Ô {i + 1}: {gl.CROPS[p['crop']]['label']} "
                 f"(còn {self._grow_text(max(0, int(p['ready'] - now)))})",
                 str(i), self._crop_em(p["crop"], guild))
                for i, p in enumerate(farm["plots"])
                if gl.plot_state(p, now) == "growing" and not p.get(kind)]
            if not options:
                return await self._ephemeral(
                    interaction,
                    "Không có cây đang lớn nào chưa tưới."
                    if kind == "watered" else
                    "Không có cây đang lớn nào chưa bón phân.")
            return await self._farm_select(
                interaction, "water" if kind == "watered" else "fert",
                options[:25],
                "Chọn cây để tưới (-10% thời gian còn lại, miễn phí)"
                if kind == "watered" else
                "Chọn cây để bón phân (-20% còn lại, tối đa -2 giờ)")
        if action in ("water", "fert"):
            fn = gl.water_plot if action == "water" \
                else gl.fertilize_plot
            cut, error = fn(user, int(value), now)
            if error:
                return await self._ephemeral(interaction, error)
            self._save(user)
            plot = farm["plots"][int(value)]
            em = self.em("yan20_water" if action == "water"
                         else "yan20_fert", guild)
            verb = "Đã tưới" if action == "water" else "Đã bón phân cho"
            return await show(
                f"{em} {verb} **{gl.CROPS[plot['crop']]['label']}** "
                f"ô {int(value) + 1}, chín sớm hơn "
                f"**{self._grow_text(int(cut))}** "
                f"(<t:{int(plot['ready'])}:R>).")
        if action == "harvest":
            got = gl.harvest(user, now)
            if not got:
                return await self._ephemeral(
                    interaction, "Chưa có cây nào chín.")
            self._save(user)
            text = ", ".join(
                f"{self._crop_em(c, guild)} {gl.CROPS[c]['label']} x{q}"
                for c, q in got.items())
            return await show(
                f"{self.em('yan20_basket', guild)} Thu hoạch: "
                f"**{text}**. Bấm **Bán hết** để bán.")
        if action == "uproot_menu":
            if not farm["plots"]:
                return await self._ephemeral(
                    interaction, "Chưa trồng cây nào để nhổ.")
            return await self._farm_select(
                interaction, "uproot",
                [(f"Ô {i + 1}: {gl.CROPS[p['crop']]['label']}", str(i),
                  self._crop_em(p["crop"], guild))
                 for i, p in enumerate(farm["plots"][:25])],
                "Chọn ô cây muốn nhổ (không hoàn hạt)")
        if action == "uproot":
            crop = gl.uproot(user, int(value))
            if crop is None:
                return await self._ephemeral(
                    interaction, "Ô này không có cây.")
            self._save(user)
            return await show(
                f"{self.em('yan20_wilt', guild)} Đã nhổ "
                f"**{gl.CROPS[crop]['label']}** ở ô {int(value) + 1}.")
        if action == "sell":
            value_total = gl.sell_value(user)
            if not value_total:
                return await self._ephemeral(
                    interaction, "Không có nông sản để bán.")
            items = " • ".join(
                f"{self._crop_em(c, guild)} {gl.CROPS[c]['label']} x{q}"
                for c, q in farm["crops"].items()
                if q and c in gl.CROPS)
            view = FarmConfirmView(
                self, uid, guild,
                f"## {self.em('yan20_basket', guild)} Bán hết nông sản?\n"
                f"{items}\nNhận **+{value_total:,}** "
                f"{self.gold(guild)} • Số dư sau bán "
                f"**{nk.gold_of(user) + value_total:,}** Gold")
            return await self._ephemeral(interaction, None, view=view)
        if action == "sell_yes":
            total = gl.sell_crops(user)
            if not total:
                return await self._ephemeral(
                    interaction, "Không có nông sản để bán.")
            self._save(user)
            return await show(
                f"{self.em('yan12_bag', guild)} Đã bán hết nông sản: "
                f"**+{total:,}** {self.gold(guild)} • Số dư "
                f"**{nk.gold_of(user):,}** Gold.")
        if action == "sell_no":
            return await self._edit(
                interaction, **board_kwargs(text_board(
                    "Đã hủy bán, nông sản vẫn trong kho.", accent=GREEN)))
        if action == "land":
            error = gl.buy_land_ticket(user)
            if error:
                return await self._ephemeral(interaction, error)
            self._save(user)
            return await show(
                f"{self.em('yan20_ticket', guild)} Đã mua đất bằng "
                f"1 ticket, giờ có **{farm['land']} ô**.")

    @farm.command(name="harvest", description="Thu hoạch cây đã chín")
    async def farm_harvest(self, ctx):
        user = self._user(ctx.author.id)
        got = gl.harvest(user, time.time())
        if not got:
            return await ctx.send("Chưa có cây nào chín.")
        self._save(user)
        text = ", ".join(
            f"{self._crop_em(c, ctx.guild)} {gl.CROPS[c]['label']} x{q}"
            for c, q in got.items())
        await ctx.send(
            f"{self.em('yan20_basket', ctx.guild)} Thu hoạch: "
            f"**{text}**. Bán bằng nút **Bán hết** trong `iy farm`.")

    @farm.command(name="water", description="Tưới cây ở ô số mấy (-10% thời gian)")
    async def farm_water(self, ctx, o: int = 1):
        user = self._user(ctx.author.id)
        cut, error = gl.water_plot(user, o - 1, time.time())
        if error:
            return await ctx.send(error)
        self._save(user)
        await ctx.send(
            f"{self.em('yan20_water', ctx.guild)} Đã tưới ô {o}, "
            f"chín sớm hơn **{self._grow_text(int(cut))}**.")

    @farm.command(name="fert", description="Bón phân cây ở ô số mấy (-20% thời gian)")
    async def farm_fert(self, ctx, o: int = 1):
        user = self._user(ctx.author.id)
        cut, error = gl.fertilize_plot(user, o - 1, time.time())
        if error:
            return await ctx.send(error)
        self._save(user)
        await ctx.send(
            f"{self.em('yan20_fert', ctx.guild)} Đã bón phân ô {o}, "
            f"chín sớm hơn **{self._grow_text(int(cut))}**.")

    @farm.command(name="uproot", description="Nhổ cây ở ô số mấy")
    async def farm_uproot(self, ctx, o: int = 1):
        user = self._user(ctx.author.id)
        crop = gl.uproot(user, o - 1)
        if crop is None:
            return await ctx.send("Ô này không có cây. Xem `iy farm`.")
        self._save(user)
        await ctx.send(
            f"{self.em('yan20_wilt', ctx.guild)} Đã nhổ "
            f"**{gl.CROPS[crop]['label']}** ở ô {o}.")

    @farm.command(name="sell", description="Bán hết nông sản")
    async def farm_sell(self, ctx):
        user = self._user(ctx.author.id)
        total = gl.sell_crops(user)
        if not total:
            return await ctx.send("Không có nông sản để bán.")
        self._save(user)
        await ctx.send(
            f"{self.em('yan12_bag', ctx.guild)} Bán nông sản được "
            f"**+{total:,}** {self.gold(ctx.guild)}. Số dư "
            f"**{nk.gold_of(user):,}** Gold.")

    @farm.command(name="land", description="Mua thêm ô đất bằng 1 ticket")
    async def farm_land(self, ctx):
        user = self._user(ctx.author.id)
        error = gl.buy_land_ticket(user)
        if error:
            return await ctx.send(error)
        self._save(user)
        farm = gl.farm_of(user)
        await ctx.send(
            f"{self.em('yan20_ticket', ctx.guild)} Đã mua đất bằng "
            f"1 ticket, giờ có **{farm['land']} ô**.")


    # -- Craft cần / Fish ---------------------------------------------------------
    @commands.hybrid_command(name="craft", description="Chế tạo/mua cần câu")
    async def craft(self, ctx, can: str = ""):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
        if can not in gl.RODS:
            lines = [f"`{k}` {r['label']}: {r['price']:,} Gold • cá hiếm "
                     f"x{r['rare']} • chờ {r['cd']}s"
                     + (f" {self.em('yan10_tick', ctx.guild)} đang dùng" if data["rod"] == k else
                        " (đã có)" if k in data["rods"] else "")
                     for k, r in gl.RODS.items()]
            return await ctx.send(embed=embed(
                f"{self.em('yan5_rod', ctx.guild)} Craft cần câu",
                "\n".join(lines) + "\n`iy craft go` để chế tạo/đổi cần."))
        rod = gl.RODS[can]
        if can not in data["rods"]:
            if nk.gold_of(user) < rod["price"]:
                return await ctx.send(f"Cần {rod['price']:,} Gold, cậu có "
                                      f"{nk.gold_of(user):,}.")
            nk.add_gold(user, -rod["price"])
            data["rods"].append(can)
        data["rod"] = can
        self._save(user)
        await ctx.send(f"{self.em('yan5_rod', ctx.guild)} Đang dùng "
                       f"**{rod['label']}**.")

    @commands.hybrid_group(name="fish", description="Câu cá kiếm Gold",
                           invoke_without_command=True)
    async def fish(self, ctx):
        user = self._user(ctx.author.id)
        kind, error = gl.catch_fish(user, time.time())
        if error:
            return await ctx.send(error)
        self._save(user)
        data = gl.fish_of(user)
        fish = gl.FISH[kind]
        icon = self.em("yan5_shark" if kind == "ca_map" else "yan5_fish",
                       ctx.guild)
        sold = data.get("autosell") or \
            sum(int(q) for q in data["bag"].values()) >= gl.BAG_MAX
        tail = (f"bán luôn **+{fish['sell']:,}** {self.gold(ctx.guild)}"
                if sold else
                f"vào túi ({sum(int(q) for q in data['bag'].values())}"
                f"/{gl.BAG_MAX})")
        await ctx.send(f"{self.em('yan5_rod', ctx.guild)} "
                       f"{ctx.author.mention} câu được {icon} "
                       f"**{fish['label']}** (sức mạnh {fish['power']}), "
                       f"{tail}.")

    @fish.command(name="bag", aliases=["inv"], description="Xem kho cá")
    async def fish_bag(self, ctx):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
        locked = set(data.get("locked", []))
        lines = [f"{self.em('yan5_fish', ctx.guild)} "
                 f"**{gl.FISH[k]['label']}** x{q} — bán "
                 f"{gl.FISH[k]['sell']:,}/con • sức mạnh "
                 f"{gl.FISH[k]['power']}"
                 + (" 🔒 đã khóa" if k in locked else "")
                 for k, q in data["bag"].items() if q]
        e = discord.Embed(
            title="📦 Kho Cá — Fish Inventory",
            description=("Auto-sell: "
                         + (f"{self.em('yan10_tick', ctx.guild)} **Bật**"
                            if data.get("autosell") else
                            f"{self.em('yan10_cross', ctx.guild)} **Tắt**")
                         + " (`iy fish autosell on/off`)"),
            color=BLUE)
        e.add_field(name="🐟 Cá trong kho",
                    value="\n".join(lines) or "*(Kho trống — gõ "
                          "`iy fish` câu cá nhé. Muốn giữ cá cho đội "
                          "thì tắt autosell trước)*",
                    inline=False)
        e.add_field(name="🎣 Cần câu",
                    value=f"**{gl.RODS[data['rod']]['label']}**",
                    inline=True)
        await ctx.send(embed=e)

    @fish.command(name="lock", description="Khóa cá khỏi bị bán")
    async def fish_lock(self, ctx, ca: str):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
        locked = set(data.get("locked", []))
        if ca == "all":
            locked |= {k for k, q in data["bag"].items() if q}
        elif ca in gl.FISH:
            locked.add(ca)
        else:
            return await ctx.send("Cá: " + " ".join(
                f"`{k}`" for k in gl.FISH) + " hoặc `all`")
        data["locked"] = sorted(locked)
        self._save(user)
        await ctx.send(f"🔒 Đã khóa: {', '.join(sorted(locked)) or '—'}")

    @fish.command(name="unlock", description="Mở khóa cá")
    async def fish_unlock(self, ctx, ca: str):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
        locked = set(data.get("locked", []))
        if ca == "all":
            locked = set()
        elif ca in gl.FISH:
            locked.discard(ca)
        else:
            return await ctx.send("Cá: " + " ".join(
                f"`{k}`" for k in gl.FISH) + " hoặc `all`")
        data["locked"] = sorted(locked)
        self._save(user)
        await ctx.send(f"🔓 Còn khóa: {', '.join(sorted(locked)) or '—'}")

    @fish.command(name="sell", description="Bán hết cá trong túi")
    async def fish_sell(self, ctx):
        user = self._user(ctx.author.id)
        total = gl.sell_fish(user)
        if not total:
            return await ctx.send("Túi cá trống.")
        self._save(user)
        await ctx.send(f"{self.em('yan12_bag', ctx.guild)} Bán cá được "
                       f"**+{total:,}** {self.gold(ctx.guild)}. "
                       f"Số dư **{nk.gold_of(user):,}** Gold.")

    @fish.command(name="autosell", description="Bật/tắt tự bán cá")
    async def fish_autosell(self, ctx, trang_thai: str = ""):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
        state = trang_thai.strip().lower()
        if state in ("on", "bat", "bật"):
            data["autosell"] = True
        elif state in ("off", "tat", "tắt"):
            data["autosell"] = False
        else:
            data["autosell"] = not data.get("autosell")
        self._save(user)
        await ctx.send(f"Autosell: **{'bật' if data['autosell'] else 'tắt'}**"
                       " — câu được cá là bán luôn lấy Gold.")

    # -- Army đội cá ----------------------------------------------------------------
    @commands.hybrid_group(name="army", description="Đội cá chiến đấu",
                           invoke_without_command=True)
    async def army(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        user = self._user(member.id)
        data = gl.fish_of(user)
        slots = []
        for i in range(5):
            if i < len(data["army"]):
                k = data["army"][i]
                slots.append(
                    f"{i + 1}. {self.em('yan5_fish', ctx.guild)} "
                    f"**{gl.FISH[k]['label']}** — ⚔️ {gl.FISH[k]['power']} "
                    f"ATK | ❤️ {gl.FISH[k]['power'] * 10} HP")
            else:
                slots.append(f"{i + 1}. 🟧 Slot trống")
        power = gl.army_power(user)
        e = discord.Embed(
            title=f"⚔️ ĐỘI QUÂN CỦA {member.display_name.upper()} "
                  "[ĐỘI 1/3]",
            color=BLUE)
        e.set_thumbnail(url=member.display_avatar.url)
        e.add_field(name="🐟 Đội hình", value="\n".join(slots),
                    inline=False)
        e.add_field(name="Tổng Lực Chiến (Đội 1)",
                    value=f"⚔️ **{power}** ATK | ❤️ **{power * 10}** HP",
                    inline=True)
        e.add_field(name="Thành tích Boss",
                    value=f"**{int(user.get('boss_wins', 0))}W / "
                          f"{int(user.get('boss_losses', 0))}L**",
                    inline=True)
        await ctx.send(embed=e)

    @army.command(name="add", description="Cho cá vào đội")
    async def army_add(self, ctx, ca: str):
        user = self._user(ctx.author.id)
        error = gl.army_add(user, ca)
        if error:
            return await ctx.send(error + " Cá: " +
                                  " ".join(f"`{k}`" for k in gl.FISH))
        self._save(user)
        await ctx.send(f"{self.em('yan5_shield', ctx.guild)} "
                       f"**{gl.FISH[ca]['label']}** vào đội! Sức mạnh đội: "
                       f"**{gl.army_power(user)}**")

    @army.command(name="remove", description="Gỡ cá khỏi đội")
    async def army_remove(self, ctx, ca: str):
        user = self._user(ctx.author.id)
        error = gl.army_remove(user, ca)
        if error:
            return await ctx.send(error)
        self._save(user)
        await ctx.send(f"Đã gỡ **{gl.FISH[ca]['label']}** về túi. "
                       f"Sức mạnh đội: **{gl.army_power(user)}**")

    # -- Boss tuần --------------------------------------------------------------------
    def _boss(self):
        now = datetime.now(util.TZ)
        boss = self.store.get("boss", "current")
        if not boss or boss.get("week") != gl.week_key(now):
            boss = gl.new_boss(now)
            self.store.put("boss", "current", boss)
        return boss

    @commands.hybrid_group(name="boss", description="Boss tuần",
                           invoke_without_command=True)
    async def boss(self, ctx):
        boss = self._boss()
        top = sorted(boss["damage"].items(),
                     key=lambda kv: -int(kv[1]))[:5]
        pool = int(boss.get("reward_pool", 0))
        pct = min(100, pool * 100 // 5_000_000)
        bar = "█" * (pct // 10) + "░" * (10 - pct // 10)
        e = discord.Embed(
            title="🐉 Boss Hôm Nay",
            description=(f"{self.em('yan5_trophy', ctx.guild)} Đã bị hạ "
                         f"bởi <@{boss['killed_by']}>."
                         if boss.get("killed_by") else
                         "Tập hợp đội cá, hạ boss chia quỹ thưởng!"),
            color=ORANGE)
        e.add_field(
            name="Boss",
            value=f"**{boss['name']}**\nHP **{boss['hp']:,}/"
                  f"{boss['max_hp']:,}** | ATK **{boss.get('atk', 450)}** "
                  f"| DEF **{boss.get('def', 150)}** | Element: "
                  f"**{boss.get('element', 'Fire')}**",
            inline=False)
        e.add_field(
            name="Quỹ Gold Server",
            value=f"{bar} **{pool:,} / 5,000,000 ({pct}%)** "
                  f"{self.gold(ctx.guild)} chia theo sát thương",
            inline=False)
        e.add_field(
            name="Điểm yếu / Kháng",
            value=f"Yếu: **{boss.get('weak', 'Water')} (+50% DMG)** • "
                  f"Kháng: **{boss.get('resist', 'Fire')} (-30% DMG)**",
            inline=False)
        if top:
            e.add_field(
                name="🏆 Top sát thương",
                value="\n".join(
                    f"**{i}.** <@{uid}> — {int(dmg):,} sát thương"
                    for i, (uid, dmg) in enumerate(top, 1)),
                inline=False)
        await ctx.send(embed=e)

    @boss.command(name="fight", description="Đánh boss tuần")
    async def boss_fight(self, ctx):
        boss = self._boss()
        user = self._user(ctx.author.id)
        dmg, error = gl.boss_hit(boss, user, time.time())
        if error:
            return await ctx.send(error)
        self._save(user)
        self.store.put("boss", "current", boss)
        text = (f"{self.em('yan5_sword', ctx.guild)} {ctx.author.mention} "
                f"gây **{dmg:,}** sát thương lên **{boss['name']}**! "
                f"HP còn **{boss['hp']:,}/{boss['max_hp']:,}**")
        if boss.get("killed_by"):
            rewards = gl.boss_rewards(boss)
            lines = []
            for uid, gold in rewards.items():
                winner = self._user(int(uid))
                winner["boss_wins"] = int(winner.get("boss_wins", 0)) + 1
                nk.add_gold(winner, gold)
                self._save(winner)
                lines.append(f"<@{uid}> +**{gold:,}** {self.gold(ctx.guild)}")
            text += (f"\n{self.em('yan5_trophy', ctx.guild)} **Boss đã bị "
                     f"hạ!** Chia thưởng:\n" + "\n".join(lines))
        await ctx.send(text)

    # -- PvP elo -------------------------------------------------------------------------
    @commands.hybrid_command(name="pvp", description="Đấu đội cá với người khác")
    async def pvp(self, ctx, member: discord.Member):
        if member.bot or member.id == ctx.author.id:
            return await ctx.send("Chọn người chơi khác để đấu nhé.")
        a, b = self._user(ctx.author.id), self._user(member.id)
        a_wins, delta = gl.pvp_fight(a, b)
        self._save(a); self._save(b)
        winner, loser = (ctx.author, member) if a_wins else (member, ctx.author)
        await ctx.send(
            f"{self.em('yan5_sword', ctx.guild)} {ctx.author.mention} "
            f"(đội {gl.army_power(a)}) vs {member.mention} "
            f"(đội {gl.army_power(b)})\n"
            f"{self.em('yan5_trophy', ctx.guild)} {winner.mention} thắng! "
            f"Elo **+{delta}** (giờ {gl.pvp_of(a if a_wins else b)['elo']}), "
            f"{loser.mention} **-{delta}** elo.")

    @commands.hybrid_command(name="pvptop", description="Bảng xếp hạng PvP elo")
    async def pvptop(self, ctx):
        rows = sorted((u for u in self.store.list_all("users")
                       if u.get("pvp")),
                      key=lambda u: -u["pvp"]["elo"])[:10]
        lines = []
        for i, u in enumerate(rows, 1):
            member = ctx.guild.get_member(int(u["_id"]))
            name = member.display_name if member else u["_id"]
            lines.append(f"**{i}.** {name} — elo **{u['pvp']['elo']}** "
                         f"(thắng {u['pvp']['wins']}/thua {u['pvp']['losses']})")
        await ctx.send(embed=embed(
            f"{self.em('yan5_trophy', ctx.guild)} Top PvP",
            "\n".join(lines) or "Chưa ai đấu PvP."))

    @commands.hybrid_command(name="pvpinfo", description="Xem hồ sơ PvP")
    async def pvpinfo(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        user = self._user(member.id)
        stats = gl.pvp_of(user)
        await ctx.send(embed=embed(
            f"{self.em('yan5_sword', ctx.guild)} PvP của {member.display_name}",
            f"Elo: **{stats['elo']}** • Thắng **{stats['wins']}** • "
            f"Thua **{stats['losses']}**\nSức mạnh đội cá: "
            f"**{gl.army_power(user)}**"))

    # -- Lobby party dùng chung: ma sói / spyfall / mèo nổ -------------------
    @commands.hybrid_command(name="masoi", description="Mở lobby ma sói 8-35 người")
    async def masoi(self, ctx):
        await self._open_lobby(ctx, "ww")

    async def _open_lobby(self, ctx, kind):
        if kind == "ek":
            left = gl.ek_ban_left(self._user(ctx.author.id), time.time())
            if left:
                return await ctx.send(
                    f"🏳️ Cậu đang bị cấm Mèo Nổ vì bỏ cuộc, còn "
                    f"{left // 60}p{left % 60:02d}s nữa mới chơi được.")
        if self.store.get("lobbies", f"{kind}:{ctx.channel.id}"):
            return await ctx.send(
                f"Lobby {LOBBY_RULES[kind]['label']} đang mở ở kênh này rồi.")
        lobby = {"host": ctx.author.id, "players": [ctx.author.id],
                 "channel_id": ctx.channel.id, "created_at": time.time(),
                 "mode": "classic", "self_pick": False,
                 "show_roles": False}
        self.store.put("lobbies", f"{kind}:{ctx.channel.id}", lobby)
        msg = await ctx.send(view=LobbyView(
            self, kind, lobby,
            board=self.lobby_embed(kind, lobby, ctx.guild)))
        lobby["message_id"] = msg.id
        self.store.put("lobbies", f"{kind}:{ctx.channel.id}", lobby)
        self._schedule(f"lobby:{kind}:{ctx.channel.id}",
                       self._lobby_timeout(kind, ctx.channel.id,
                                           LOBBY_RULES[kind]["timeout"]))

    def lobby_embed(self, kind, lobby, guild=None):
        if kind == "ww":
            return self.ww_lobby_embed(lobby, guild)
        if kind == "spy":
            return self.spy_lobby_embed(lobby, guild)
        return self.ek_lobby_embed(lobby, guild)

    async def _lobby_timeout(self, kind, channel_id, delay):
        await asyncio.sleep(delay)
        lobby = self.store.get("lobbies", f"{kind}:{channel_id}")
        if not lobby:
            return
        self.store.delete("lobbies", f"{kind}:{channel_id}")
        channel = await self._fetch_channel(channel_id)
        if channel is None:
            return
        minutes = LOBBY_RULES[kind]["timeout"] // 60
        if kind == "ww":
            text = (f"Lobby timeout! Game đã bị hủy do không bắt đầu "
                    f"trong vòng {minutes} phút.")
        elif kind == "spy":
            text = (f"Phòng Spyfall đã tự đóng do không bắt đầu sau "
                    f"{minutes} phút.")
        else:
            text = (f"Phòng Mèo Nổ đã tự đóng do không bắt đầu sau "
                    f"{minutes} phút.")
        try:
            msg = await channel.fetch_message(lobby["message_id"])
            await msg.edit(**board_kwargs(text_board(
                text, accent={"ww": PURPLE, "spy": PURPLE,
                              "ek": ORANGE}[kind])))
        except (discord.HTTPException, KeyError):
            await channel.send(text)

    def ww_lobby_embed(self, lobby, guild=None):
        wolf = self.em("yan5_wolf", guild)
        return self._lobby_board(
            f"{wolf} PHÒNG CHỜ MA SÓI",
            "Chào mừng đến với ngôi làng đầy bí ẩn **Ma Sói**! "
            "Đêm xuống, sói sẽ đi săn...",
            lobby, guild, 8, 35, 5, "Ma Sói", PURPLE,
            extra=[("⚙️ Cài đặt",
                    f"🎲 Tự chọn role: "
                    f"**{'BẬT' if lobby.get('self_pick') else 'TẮT'}**\n"
                    f"📜 Hiện các role: "
                    f"**{'BẬT' if lobby.get('show_roles') else 'TẮT'}**")])

    async def _lobby_refresh(self, interaction, kind, lobby):
        await self._edit(interaction, **board_kwargs(LobbyView(
            self, kind, lobby,
            board=self.lobby_embed(kind, lobby, interaction.guild))))

    async def lobby_join(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby:
            return await self._ephemeral(interaction, 
                "Lobby đóng rồi.")
        uid = interaction.user.id
        if kind == "ek":
            left = gl.ek_ban_left(self._user(uid), time.time())
            if left:
                return await self._ephemeral(interaction, 
                    f"🏳️ Cậu đang bị cấm Mèo Nổ vì bỏ cuộc, còn "
                    f"{left // 60}p{left % 60:02d}s nữa mới chơi được.",
                    )
        if uid in lobby["players"]:
            return await self._ephemeral(interaction, 
                "Cậu đã ở trong phòng rồi.")
        if len(lobby["players"]) >= LOBBY_RULES[kind]["max"]:
            return await self._ephemeral(interaction, 
                f"Phòng đủ {LOBBY_RULES[kind]['max']} người rồi.",
                )
        lobby["players"].append(uid)
        self.store.put("lobbies", f"{kind}:{interaction.channel.id}", lobby)
        await self._lobby_refresh(interaction, kind, lobby)

    async def lobby_leave(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby:
            return await self._ephemeral(interaction, 
                "Lobby đóng rồi.")
        uid = interaction.user.id
        if uid not in lobby["players"]:
            return await self._ephemeral(interaction, 
                "Cậu chưa ở trong phòng.")
        if uid == lobby["host"]:
            return await self._ephemeral(interaction, 
                "Chủ phòng muốn giải tán thì bấm Hủy Phòng.",
                )
        lobby["players"].remove(uid)
        self.store.put("lobbies", f"{kind}:{interaction.channel.id}", lobby)
        await self._lobby_refresh(interaction, kind, lobby)

    async def lobby_cancel(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby or interaction.user.id != lobby["host"]:
            return await self._ephemeral(interaction, 
                "Chỉ chủ phòng hủy được.")
        self.store.delete("lobbies", f"{kind}:{interaction.channel.id}")
        text = {"ww": "Lobby Ma Sói đã bị hủy!",
                "spy": "🛑 Phòng chờ Spyfall đã bị hủy!",
                "ek": "Phòng Mèo Nổ đã bị hủy!"}[kind]
        await self._edit(interaction, **board_kwargs(text_board(
            text, accent={"ww": PURPLE, "spy": PURPLE,
                          "ek": ORANGE}[kind])))

    async def lobby_option(self, interaction, kind, action):
        """Nút phụ: chế độ Spyfall (chủ phòng), toggle/hiện role/shop ma sói."""
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby:
            return await self._ephemeral(interaction, 
                "Lobby đóng rồi.")
        if action.startswith("mode_"):
            if interaction.user.id != lobby["host"]:
                return await self._ephemeral(interaction, 
                    "Chỉ chủ phòng đổi chế độ được.")
            lobby["mode"] = action.removeprefix("mode_")
            self.store.put("lobbies",
                           f"{kind}:{interaction.channel.id}", lobby)
            return await self._lobby_refresh(interaction, kind, lobby)
        if action in ("self_pick", "show_roles"):
            if interaction.user.id != lobby["host"]:
                return await self._ephemeral(interaction, 
                    "Chỉ chủ phòng bật/tắt được.")
            lobby[action] = not lobby.get(action)
            self.store.put("lobbies",
                           f"{kind}:{interaction.channel.id}", lobby)
            await self._lobby_refresh(interaction, kind, lobby)
            if action == "self_pick" and lobby[action]:
                await interaction.followup.send(
                    "Vote tự chọn role **BẬT**: khi bắt đầu, mỗi người "
                    "nhận DM 3 lựa chọn role trong 60 giây, hệ thống cân "
                    "bằng đảm bảo ít nhất 1 Dân thường và 1 Sói thường.",
                    )
            return
        if action == "roles_info":
            wolves = max(1, len(lobby["players"]) // 4)
            return await self._ephemeral(interaction, 
                f"Role trong trận ({len(lobby['players'])} người): "
                f"**Ma Sói x{wolves}**, **Tiên Tri x1**, "
                f"**Bảo Vệ x{1 if len(lobby['players']) >= 6 else 0}**, "
                "còn lại **Dân Làng**.")
        if action == "shop":
            return await self._ephemeral(interaction, 
                "🛒 Cửa Hàng Ma Sói: dùng Gold ở `/bal`, `/daily`, "
                "`/give` — vật phẩm trong ván chưa mở bán.",
                )

    async def lobby_start(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby or interaction.user.id != lobby["host"]:
            return await self._ephemeral(interaction, 
                "Chỉ chủ phòng bắt đầu được.")
        minimum = LOBBY_RULES[kind]["min"]
        if kind == "spy":
            cfg = gl.SPY_MODES[lobby.get("mode", "classic")]
            minimum = cfg["min"]
            if len(lobby["players"]) > cfg["max"]:
                return await self._ephemeral(interaction, 
                    f"Chế độ {cfg['label']} tối đa {cfg['max']} người, "
                    f"phòng đang có {len(lobby['players'])}.",
                    )
        if kind == "ek":
            banned = [uid for uid in lobby["players"]
                      if gl.ek_ban_left(self._user(uid), time.time())]
            if banned:
                return await self._ephemeral(interaction, 
                    "Có người đang bị cấm Mèo Nổ vì bỏ cuộc: "
                    + ", ".join(f"<@{uid}>" for uid in banned),
                    )
        if len(lobby["players"]) < minimum:
            return await self._ephemeral(interaction, 
                f"Cần ít nhất {minimum} người.")
        self.store.delete("lobbies", f"{kind}:{interaction.channel.id}")
        await self._edit(interaction, **board_kwargs(text_board(
            "🎮 **Game bắt đầu!**",
            accent={"ww": PURPLE, "spy": PURPLE, "ek": ORANGE}[kind])))
        if kind == "ww":
            await self._ww_begin(interaction.channel, lobby["players"],
                                 self_pick=bool(lobby.get("self_pick")))
        elif kind == "spy":
            await self._spy_begin(interaction.channel, lobby["players"],
                                  lobby.get("mode", "classic"))
        else:
            await self._ek_begin(interaction.channel, lobby["players"],
                                 host=lobby["host"])

    async def _dm(self, uid, text, view=None):
        try:
            user = self.bot.get_user(uid) or await self.bot.fetch_user(uid)
            kwargs = {"view": view} if view is not None else {}
            await user.send(text, **kwargs)
            return True
        except discord.HTTPException:
            return False

    async def _ww_begin(self, channel, players, self_pick=False):
        if self_pick:
            game = {"roles": {}, "alive": set(players),
                    "players": list(players), "night": 0,
                    "channel_id": channel.id, "prefs": {},
                    "phase": "pick",
                    "phase_deadline": time.time() + 60}
            self._ww[channel.id] = game
            for uid in players:
                options = random.sample(
                    ["soi", "tien_tri", "bao_ve", "dan"], 3)
                if "dan" not in options:
                    options[-1] = "dan"
                await self._dm(
                    uid, "🎲 Tự chọn role: chọn 1 trong 3 vai cậu muốn "
                         "(60 giây, hệ thống cân bằng ít nhất 1 Dân "
                         "thường và 1 Sói thường).",
                    view=RolePickView(self, channel.id, options))
            await channel.send(
                f"{self.em('yan5_wolf', channel.guild)} **Ma sói**: "
                "tự chọn role đang mở trong DM 60 giây...")
            self._schedule(f"wwpick:{channel.id}",
                           self._ww_finish_pick(channel, players))
            return
        await self._ww_start_roles(channel, players, gl.ww_assign(players))

    async def _ww_finish_pick(self, channel, players, resume=False):
        game = self._ww.get(channel.id)
        if resume and game:
            await asyncio.sleep(max(
                0, float(game.get("phase_deadline", 0)) - time.time()))
        else:
            await asyncio.sleep(60)
        game = self._ww.get(channel.id)
        if not game or game.get("roles"):
            return
        players = players or game.get("players", [])
        roles = gl.ww_assign_prefs(players, game.get("prefs", {}))
        await self._ww_start_roles(channel, players, roles)

    async def _ww_start_roles(self, channel, players, roles):
        game = {"roles": roles, "alive": set(players),
                "players": list(players), "night": 0,
                "channel_id": channel.id, "phase": "night",
                "phase_deadline": time.time() + 60}
        self._ww[channel.id] = game
        wolves = [u for u, r in roles.items() if r == "soi"]
        for uid, role in roles.items():
            extra = ""
            if role == "soi":
                mates = ", ".join(f"<@{u}>" for u in wolves if u != uid)
                extra = f"\nĐồng đội sói: {mates or 'chỉ mình cậu'}"
            await self._dm(uid, f"{self.em('yan5_wolf')} Vai của cậu: "
                                f"**{gl.WW_LABELS[role]}**{extra}\n"
                                "Giữ bí mật nhé!")
        await channel.send(
            f"{self.em('yan5_wolf', channel.guild)} **Ma sói bắt đầu!** "
            f"{len(players)} người chơi, vai đã gửi DM. Đêm đầu tiên buông "
            "xuống...")
        self._schedule(f"ww:{channel.id}", self._ww_night(channel))

    async def _ww_night(self, channel, resume=False):
        game = self._ww.get(channel.id)
        if not game:
            return
        if not resume:
            game["night"] += 1
            game["wolf_votes"], game["protected"] = {}, None
            game["seer_done"] = False
            game["phase"] = "night"
            game["phase_deadline"] = time.time() + 60
            self._save_state("ww", channel.id, game)
            alive = sorted(game["alive"])
            for uid in alive:
                role = game["roles"][uid]
                if role == "soi":
                    await self._dm(
                        uid, f"{self.em('yan5_moon')} Đêm "
                             f"{game['night']}: chọn người để cắn.",
                        view=TargetView(
                            self, channel.id, "wolf",
                            [u for u in alive if u != uid],
                            guild=channel.guild))
                elif role == "tien_tri":
                    await self._dm(
                        uid, "🔮 Đêm nay soi ai?",
                        view=TargetView(
                            self, channel.id, "seer",
                            [u for u in alive if u != uid],
                            guild=channel.guild))
                elif role == "bao_ve":
                    await self._dm(
                        uid, f"{self.em('yan5_shield')} Đêm nay bảo "
                             "vệ ai?",
                        view=TargetView(self, channel.id, "guard", alive,
                                        guild=channel.guild))
            await channel.send(
                f"{self.em('yan5_moon', channel.guild)} "
                f"**Đêm {game['night']}** — sói/tiên tri/bảo vệ "
                "hành động trong DM (60 giây).")
        await asyncio.sleep(max(
            0, float(game.get("phase_deadline", 0)) - time.time()))
        await self._ww_dawn(channel)

    async def ww_action(self, interaction, channel_id, action, target):
        game = self._ww.get(channel_id)
        if not game or interaction.user.id not in game["alive"]:
            return await self._ephemeral(
                interaction, "Ván không còn hoặc cậu đã chết.")
        if action == "wolf":
            game.setdefault("wolf_votes", {})[interaction.user.id] = target
            text = f"🐺 Đã chọn cắn <@{target}>."
        elif action == "guard":
            game["protected"] = target
            text = f"🛡️ Đã bảo vệ <@{target}> đêm nay."
        else:  # seer
            if game.get("seer_done"):
                return await self._ephemeral(interaction,
                                             "Đêm nay soi rồi.")
            game["seer_done"] = True
            is_wolf = game["roles"].get(target) == "soi"
            text = (f"{self.em('yan5_spy', interaction.guild)} "
                    f"<@{target}> là "
                    f"**{'MA SÓI' if is_wolf else 'người tốt'}**.")
        self._save_state("ww", channel_id, game)
        await self._ephemeral(interaction, text)

    async def ww_target_pick(self, interaction, channel_id, action,
                             target):
        """Chọn mục tiêu ma sói (select cũ sau restart vẫn chạy)."""
        if channel_id is None:  # custom_id cũ không chứa kênh: tìm theo người
            channel_id = self._ww_find_by_user(interaction.user.id)
            if channel_id is None:
                return await self._ephemeral(
                    interaction, "Ván Ma sói không còn nữa.")
        if action == "day":
            game = self._ww.get(channel_id)
            if not game or interaction.user.id not in game["alive"]:
                return await self._ephemeral(
                    interaction, "Cậu không còn trong ván.")
            game.setdefault("day_votes", {})[interaction.user.id] = target
            self._save_state("ww", channel_id, game)
            return await self._ephemeral(
                interaction, f"🗳️ Đã vote treo cổ <@{target}>.")
        await self.ww_action(interaction, channel_id, action, target)

    def _ww_find_by_user(self, uid, phase=None):
        for doc in self.store.list_all("ww_games"):
            game = self._ww.get(int(doc["_id"]))
            if game and uid in game.get("players", []) and (
                    phase is None or game.get("phase") == phase):
                return int(doc["_id"])
        return None

    async def ww_role_pick(self, interaction, channel_id, role):
        if channel_id is None:
            channel_id = self._ww_find_by_user(interaction.user.id,
                                               phase="pick")
        game = self._ww.get(channel_id) if channel_id else None
        if not game or game.get("roles"):
            return await self._ephemeral(
                interaction, "Hết giờ tự chọn role rồi.")
        game.setdefault("prefs", {})[interaction.user.id] = role
        self._save_state("ww", channel_id, game)
        await self._edit(
            interaction,
            content=f"Đã chọn muốn làm **{gl.WW_LABELS[role]}** "
                    "(hệ thống cân bằng, chưa chắc được đúng vai).",
            view=None)

    async def _ww_dawn(self, channel):
        game = self._ww.get(channel.id)
        if not game:
            return
        victim = gl.ww_night_kill(game.get("wolf_votes", {}),
                                  game.get("protected"))
        if victim and victim in game["alive"]:
            game["alive"].discard(victim)
            await channel.send(
                f"{self.em('yan5_sun', channel.guild)} Trời sáng. "
                f"**<@{victim}>** ({gl.WW_LABELS[game['roles'][victim]]}) "
                "đã bị sói cắn đêm qua.")
        else:
            await channel.send(f"{self.em('yan5_sun', channel.guild)} Trời "
                               "sáng, đêm qua không ai chết!")
        if await self._ww_check_end(channel):
            return
        game["day_votes"] = {}
        game["phase"] = "day"
        game["phase_deadline"] = time.time() + 60
        self._save_state("ww", channel.id, game)
        await channel.send(
            f"{self.em('yan5_sun', channel.guild)} **Ban ngày**: "
            "thảo luận rồi chọn người vote treo cổ "
            "(60 giây, hòa phiếu thì không ai chết).",
            view=TargetView(self, channel.id, "day", sorted(game["alive"]),
                            public=True, guild=channel.guild))
        await self._ww_day(channel, resume=True)

    async def _ww_day(self, channel, resume=False):
        game = self._ww.get(channel.id)
        if not game:
            return
        await asyncio.sleep(max(
            0, float(game.get("phase_deadline", 0)) - time.time()))
        await self._ww_dusk(channel)

    async def _ww_dusk(self, channel):
        game = self._ww.get(channel.id)
        if not game:
            return
        victim = gl.ww_day_vote(game.get("day_votes", {}))
        if victim and victim in game["alive"]:
            game["alive"].discard(victim)
            self._save_state("ww", channel.id, game)
            await channel.send(
                f"{self.em('yan5_shield', channel.guild)} Dân làng treo "
                f"cổ **<@{victim}>** — vai thật: "
                f"**{gl.WW_LABELS[game['roles'][victim]]}**.")
        else:
            await channel.send("Hòa phiếu, không ai bị treo cổ hôm nay.")
        if await self._ww_check_end(channel):
            return
        await self._ww_night(channel)

    async def _ww_check_end(self, channel):
        game = self._ww.get(channel.id)
        if not game:
            return True
        winner = gl.ww_winner(game["roles"], game["alive"])
        if not winner:
            return False
        self._ww.pop(channel.id, None)
        reveal = "\n".join(f"<@{u}> — {gl.WW_LABELS[r]}"
                           for u, r in game["roles"].items())
        if winner == "soi":
            text = f"{self.em('yan5_wolf', channel.guild)} **Ma sói thắng!**"
        else:
            text = "☀️ **Dân làng thắng!** Sói bị diệt sạch."
            for uid, role in game["roles"].items():
                if role != "soi":
                    user = self._user(uid)
                    nk.add_gold(user, 500)
                    self._save(user)
            text += " Người tốt còn sống/đã ngã xuống đều +500 Gold."
        await channel.send(text + f"\n{reveal}")
        return True

    # -- Spyfall -----------------------------------------------------------------------
    @commands.hybrid_command(name="spyfall", description="Mở lobby Spyfall 3 chế độ")
    async def spyfall(self, ctx):
        await self._open_lobby(ctx, "spy")

    def spy_lobby_embed(self, lobby, guild=None):
        mode = lobby.get("mode", "classic")
        cfg = gl.SPY_MODES[mode]
        if mode == "classic":
            desc = ("1 gián điệp **không biết địa điểm**, dân thường "
                    "biết. Hỏi đáp **5 phút** rồi vote **1 phút**; "
                    "gián điệp đoán đúng địa điểm là thắng ngay.")
        elif mode == "csbd1":
            desc = ("Mọi người nhận **từ khóa gần giống nhau**, 1 gián "
                    "điệp cầm từ lệch. Thảo luận **5 phút** rồi vote "
                    "**1 vòng duy nhất** tìm người cầm từ khác.")
        else:
            desc = ("Gián điệp theo số người (4-5: **1**, 6-7: **2**, "
                    "8-10: **3**) không biết địa điểm. **7-8 vòng**, "
                    "mỗi vòng **1 phút** thảo luận + **1 phút** vote "
                    "loại 1 người. Dân thắng khi loại hết gián điệp, "
                    "gián điệp thắng khi số gián điệp bằng số dân.")
        return self._lobby_board(
            f"🕵️ PHÒNG CHỜ SPYFALL - {cfg['label']}",
            "Chào mừng đến với **Spyfall**! Ai là gián điệp trà trộn "
            "trong nhóm?",
            lobby, guild, cfg["min"], cfg["max"], 2, "Spyfall",
            PURPLE if mode != "classic" else YELLOW,
            extra=[("🎯 Luật chế độ này", desc)])

    async def _spy_begin(self, channel, players, mode="classic"):
        assigned = gl.spy_assign_mode(players, mode)
        game = {**assigned, "players": list(players),
                "alive": list(players), "votes": {}, "done": False,
                "phase": "discuss", "round": 1,
                "phase_deadline": time.time() + assigned["discuss"],
                "token": uuid.uuid4().hex[:8]}
        self._spy[channel.id] = game
        spies = set(game["spies"])
        for uid in players:
            if mode == "csbd1":
                word = game["spy_keyword"] if uid in spies \
                    else game["keyword"]
                await self._dm(
                    uid, f"🔑 Từ khóa của cậu: **{word}**\n"
                         "Đừng nói thẳng từ khóa! Thảo luận gợi ý để "
                         "tìm người cầm từ lệch (gián điệp).")
            elif uid in spies:
                await self._dm(
                    uid, f"{self.em('yan5_spy')} Cậu là **GIÁN ĐIỆP**! "
                         "Không biết địa điểm, nghe hỏi đáp mà đoán, "
                         "đừng để lộ."
                         + (f" Đồng đội gián điệp: "
                            + ", ".join(f"<@{u}>" for u in game["spies"]
                                        if u != uid)
                            if len(spies) > 1 else ""))
            else:
                await self._dm(uid, f"📍 Địa điểm: **{game['place']}**. "
                                    "Tìm gián điệp trong nhóm nhé!")
        cfg = gl.SPY_MODES[mode]
        if mode == "csbd1":
            intro = ("Từ khóa đã gửi DM (gián điệp cầm từ lệch). "
                     f"Thảo luận **{cfg['discuss'] // 60} phút**, sau đó "
                     "vote 1 vòng duy nhất.")
        elif mode == "csbd2":
            intro = (f"Địa điểm đã gửi DM, có **{len(spies)} gián "
                     f"điệp** không biết địa điểm. **{game['rounds']} "
                     "vòng**, mỗi vòng 1 phút thảo luận + 1 phút vote "
                     "loại 1 người.")
        else:
            intro = ("Địa điểm đã gửi DM (gián điệp không biết). "
                     f"Hỏi đáp **{cfg['discuss'] // 60} phút**, sau đó "
                     "vote 1 phút. Gián điệp đoán đúng địa điểm bằng "
                     "nút **Đoán địa điểm** là thắng.")
        await channel.send(view=SpyView(
            self, channel.id, players, guild=channel.guild,
            show_guess=(mode != "csbd1"),
            text=f"## {self.em('yan5_spy', channel.guild)} Spyfall "
                 f"{cfg['label']} bắt đầu!\n{intro}"))
        self._schedule(f"spy:{channel.id}",
                       self._spy_run(channel, game["token"]))

    async def _spy_run(self, channel, token, resume=False):
        """Vòng pha: thảo luận -> vote -> chốt loại/thắng thua.
        ``resume`` sau restart: đếm tiếp theo phase_deadline đã lưu,
        hết hạn thì chuyển pha/chốt ngay."""
        first = True
        while True:
            game = self._spy.get(channel.id)
            if not game or game["done"] or game["token"] != token:
                return
            if first and resume and game.get("phase") == "vote":
                pass  # đang vote dở: chờ hết deadline rồi chốt ở dưới
            elif first and resume and game.get("phase") == "discuss":
                await asyncio.sleep(max(
                    0, float(game.get("phase_deadline", 0)) - time.time()))
                game = self._spy.get(channel.id)
                if not game or game["done"] or game["token"] != token:
                    return
                await self._spy_open_vote(channel, game)
            else:
                game["phase"] = "discuss"
                game["votes"] = {}
                game["phase_deadline"] = time.time() + game["discuss"]
                self._save_state("spy", channel.id, game)
                await asyncio.sleep(game["discuss"])
                game = self._spy.get(channel.id)
                if not game or game["done"] or game["token"] != token:
                    return
                await self._spy_open_vote(channel, game)
            first = False
            game = self._spy.get(channel.id)
            await asyncio.sleep(max(
                0, float(game.get("phase_deadline", 0)) - time.time()))
            game = self._spy.get(channel.id)
            if not game or game["done"] or game["token"] != token:
                return
            decided = gl.spy_tally(game["votes"], game["alive"])
            if await self._spy_resolve_round(channel, game, decided):
                return
            game["round"] += 1
            self._save_state("spy", channel.id, game)

    async def _spy_open_vote(self, channel, game):
        game["phase"] = "vote"
        game["votes"] = {}
        game["phase_deadline"] = time.time() + game["vote_seconds"]
        self._save_state("spy", channel.id, game)
        e = discord.Embed(
            title=f"🗳️ Spyfall - Vòng {game['round']}/{game['rounds']} "
                  "Vote!",
            description="Bấm nút tố cáo người cậu nghi là gián điệp "
                        "(đổi phiếu được tới hết giờ).",
            color=PURPLE)
        e.add_field(name="👥 Còn sống",
                    value="\n".join(f"• <@{uid}>"
                                     for uid in game["alive"]),
                    inline=False)
        await channel.send(view=SpyView(
            self, channel.id, game["alive"], guild=channel.guild,
            show_guess=(game["mode"] != "csbd1"), board=e))

    async def _spy_resolve_round(self, channel, game, decided) -> bool:
        """Chốt 1 vòng vote. True = ván kết thúc."""
        spies = set(game["spies"])
        if game["mode"] != "csbd2":
            # Cổ điển / CSBĐ1: một vòng vote quyết định luôn.
            if decided is not None and decided in spies:
                await self._spy_finish(
                    channel, True,
                    f"{self.em('yan5_trophy', channel.guild)} Bắt đúng "
                    f"gián điệp <@{decided}>!")
            elif decided is not None:
                await self._spy_finish(
                    channel, False,
                    f"{self.em('yan10_cross', channel.guild)} Tố cáo "
                    f"sai! <@{decided}> không phải gián điệp. "
                    "Gián điệp thắng!")
            else:
                await self._spy_finish(
                    channel, False,
                    "Vote hòa/không ai bị tố cáo đủ phiếu. "
                    "Gián điệp thắng vì không bị bắt!")
            return True
        # CSBĐ2: loại dần từng người qua 7-8 vòng.
        if decided is None:
            if game["round"] >= game["rounds"]:
                await self._spy_finish(
                    channel, False,
                    f"Hết {game['rounds']} vòng mà gián điệp vẫn còn. "
                    "Phe gián điệp thắng!")
                return True
            await channel.send(
                f"Vote hòa, vòng {game['round']} không ai bị loại. "
                f"Còn {len(game['alive'])} người, thảo luận vòng "
                f"{game['round'] + 1}!")
            return False
        game["alive"].remove(decided)
        self._save_state("spy", channel.id, game)
        role = "GIÁN ĐIỆP" if decided in spies else "dân thường"
        alive_spies = [u for u in game["alive"] if u in spies]
        alive_citizens = [u for u in game["alive"] if u not in spies]
        if not alive_spies:
            await self._spy_finish(
                channel, True,
                f"{self.em('yan5_trophy', channel.guild)} Loại "
                f"<@{decided}> ({role}) — gián điệp bị loại hết, "
                "dân thắng!")
            return True
        if len(alive_spies) >= len(alive_citizens):
            await self._spy_finish(
                channel, False,
                f"Loại <@{decided}> ({role}) — số gián điệp đã bằng "
                "số dân, phe gián điệp thắng!")
            return True
        if game["round"] >= game["rounds"]:
            await self._spy_finish(
                channel, False,
                f"Loại <@{decided}> ({role}) nhưng hết "
                f"{game['rounds']} vòng mà gián điệp vẫn còn. "
                "Phe gián điệp thắng!")
            return True
        await channel.send(
            f"Loại <@{decided}> — vai thật: **{role}**. Còn "
            f"{len(game['alive'])} người ({len(alive_spies)} gián điệp "
            f"ẩn), thảo luận vòng {game['round'] + 1}!")
        return False

    def _spy_evil(self, game):
        return set(game.get("spies") or [game["spy"]])

    async def _spy_finish(self, channel, citizens_win, headline):
        game = self._spy.pop(channel.id, None)
        if not game:
            return
        game["done"] = True
        spies = self._spy_evil(game)
        if citizens_win:
            for pid in game["players"]:
                if pid not in spies:
                    user = self._user(pid)
                    nk.add_gold(user, 500)
                    self._save(user)
            headline += " Dân thường +500 Gold."
        evil_text = ", ".join(f"<@{u}>" for u in game["spies"])
        secret = (f"Từ khóa dân **{game['keyword']}** • từ gián điệp "
                  f"**{game['spy_keyword']}**"
                  if game["mode"] == "csbd1"
                  else f"Địa điểm **{game['place']}**")
        await channel.send(
            f"{headline}\nGián điệp: {evil_text} • {secret}.")

    async def spy_vote(self, interaction, channel_id, target):
        game = self._spy.get(channel_id)
        if not game or game["done"] \
                or interaction.user.id not in game["alive"]:
            return await self._ephemeral(
                interaction, "Ván không còn hoặc cậu đã bị loại.")
        if game.get("phase") != "vote":
            return await self._ephemeral(
                interaction, "Đang thảo luận, chưa tới pha vote đâu.")
        if target not in game["alive"]:
            return await self._ephemeral(
                interaction, "Người này đã bị loại rồi.")
        game["votes"][interaction.user.id] = target
        self._save_state("spy", channel_id, game)
        await self._ephemeral(
            interaction,
            f"Đã tố cáo <@{target}> là gián điệp "
            f"({len(game['votes'])}/{len(game['alive'])} phiếu).")

    async def spy_guess(self, interaction, channel_id, guess):
        game = self._spy.get(channel_id)
        if not game or game["done"] \
                or interaction.user.id not in self._spy_evil(game) \
                or game["mode"] == "csbd1":
            return await self._ephemeral(
                interaction, "Chỉ gián điệp đoán địa điểm được.")
        channel = interaction.channel
        if guess.strip().lower() == game["place"].lower():
            user = self._user(interaction.user.id)
            nk.add_gold(user, 1000)
            self._save(user)
            await interaction.response.send_message(
                f"{self.em('yan5_spy', interaction.guild)} Gián điệp "
                f"<@{interaction.user.id}> đoán đúng địa điểm và thắng "
                "+1,000 Gold!")
            await self._spy_finish(channel, False,
                                   "Gián điệp đoán đúng địa điểm!")
        else:
            await interaction.response.send_message(
                f"{self.em('yan10_cross', interaction.guild)} Gián điệp "
                f"<@{interaction.user.id}> đoán sai (**{guess}**). "
                "Dân thắng!")
            await self._spy_finish(channel, True,
                                   "Gián điệp đoán sai địa điểm!")

    # -- Mines kiểu OwO --------------------------------------------------------
    @commands.hybrid_command(
        name="mines", aliases=["mine"],
        description="Dò mìn 3x3: mở ô tránh bom, rút tiền bất cứ lúc nào")
    @discord.app_commands.describe(
        cuoc="Số Gold cược", so_bom="Số bom trong lưới 3x3 (mặc định 3)")
    async def mines(self, ctx, cuoc: int, so_bom: int = 3):
        if not 1 <= so_bom <= gl.MINE_MAX:
            return await ctx.send(
                f"Số bom phải từ 1 đến {gl.MINE_MAX}: "
                "`iymines 100000 3`")
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        self._save(user)
        game = gl.mine_new(amount, so_bom)
        game["owner"] = ctx.author.id
        game_id = uuid.uuid4().hex[:10]
        # Lưu trước khi gửi bảng: bấm ô ngay cũng tra được ván, và
        # restart giữa ván nút cũ vẫn chơi tiếp theo game_id.
        self.store.put("mine_games", game_id, game)
        msg = await ctx.send(view=MinesView(self, game_id, game,
                                            ctx.guild))
        game["message_id"] = msg.id
        self.store.put("mine_games", game_id, game)

    def _mine_by_message(self, message_id, game_id=None):
        if game_id:
            game = self.store.get("mine_games", game_id)
            return (game_id, game) if game else (None, None)
        for game in self.store.list_all("mine_games"):
            if message_id in (game.get("message_id"),
                              game.get("cashout_message_id")):
                return game["_id"], game
        return None, None

    async def _mine_load(self, interaction, game_id):
        """Ván mines từ nút bấm; ván mine 5x5 cũ (trước bản OwO)
        hoàn cược + đóng ván thay vì sửa thành lưới 3x3 sai bom."""
        game_id, game = self._mine_by_message(interaction.message.id,
                                              game_id)
        if game and game.get("v") != 2:
            self.store.delete("mine_games", game_id)
            if not game.get("done"):
                user = self._user(game["owner"])
                nk.add_gold(user, game["bet"])
                self._save(user)
            await self._edit(interaction, **board_kwargs(text_board(
                f"💣 Dò mìn đã đổi sang bảng 3x3 — đã hoàn "
                f"**{game['bet']:,}** {self.gold(interaction.guild)} "
                f"tiền cược cho <@{game['owner']}>. "
                "Mở ván mới bằng `iymines <cược> [bom]`.",
                accent=BLUE)))
            return game_id, None
        return game_id, game

    async def _mine_guard(self, interaction, game):
        """None nếu được chơi tiếp; không thì đã báo ephemeral."""
        if not game or game["done"]:
            await self._ephemeral(interaction,
                                  "Ván dò mìn này đã kết thúc rồi.")
            return False
        if interaction.user.id != game["owner"]:
            await self._ephemeral(
                interaction,
                f"Đây là ván dò mìn của <@{game['owner']}>.")
            return False
        return True

    async def mine_open_cell(self, interaction, cell, game_id=None):
        await self._ack(interaction)
        game_id, game = await self._mine_load(interaction, game_id)
        if game is None and game_id is not None:
            return  # ván mine cũ đã hoàn cược + sửa bảng ở _mine_load
        if not await self._mine_guard(interaction, game):
            return
        result = gl.mine_open(game, cell)
        if result == "done":
            return await self._ephemeral(interaction,
                                         "Ô này mở rồi.")
        if game["done"]:
            # Trúng bom (payout 0) hoặc mở hết ô an toàn (tự cash out):
            # chốt tiền đúng một lần rồi xóa ván, bảng cuối lộ hết lưới.
            payout = game.get("payout", 0)
            if payout:
                user = self._user(game["owner"])
                nk.add_gold(user, payout)
                self._save(user)
            self.store.delete("mine_games", game_id)
        else:
            self.store.put("mine_games", game_id, game)
        await self._edit(interaction, **board_kwargs(
            MinesView(self, game_id, game, interaction.guild)))

    async def mine_cashout(self, interaction, game_id=None):
        await self._ack(interaction)
        game_id, game = await self._mine_load(interaction, game_id)
        if game is None and game_id is not None:
            return
        if not await self._mine_guard(interaction, game):
            return
        payout = gl.mine_cashout(game)
        game["done"] = True
        game["result"] = "cashed"
        game["payout"] = payout
        if payout:
            user = self._user(game["owner"])
            nk.add_gold(user, payout)
            self._save(user)
        self.store.delete("mine_games", game_id)
        await self._edit(interaction, **board_kwargs(
            MinesView(self, game_id, game, interaction.guild)))

    def mines_board_text(self, game, guild=None):
        """Chữ bảng dò mìn tiếng Việt gọn như OwO: tiêu đề cỡ
        thường đậm (không heading # to), thông tin code chip
        Cược/Bom cùng hàng, không footer mờ."""
        mention = f"<@{game['owner']}>"
        opened = len(game["opened"])
        lines = []
        if game.get("result") == "boom":
            lines.append(f"💥 **{mention} đạp trúng bom!**")
        elif game.get("result") == "cashed":
            lines.append(f"💎 **{mention} đã rút tiền!**")
        elif opened:
            lines.append(f"**{mention} đang chơi ván dò mìn.**")
        else:
            lines.append(f"**{mention} đã bắt đầu ván dò mìn.**")
        lines.append(f"Cược: `{game['bet']:,}`  "
                     f"Bom: `{len(game['mines'])}`")
        if game["done"]:
            mult = gl.mine_multiplier(len(game["mines"]), opened) \
                if game.get("result") == "cashed" else 0.0
            lines.append(f"Tiền thắng: `{game.get('payout', 0):,}` "
                         f"`({mult:.2f}x)`")
        else:
            cash = gl.mine_cashout(game)
            mult = gl.mine_multiplier(len(game["mines"]), opened)
            lines.append(f"Rút tiền: `{cash:,}` `({mult:.2f}x)`")
            nxt = gl.mine_next(game)
            if nxt:
                lines.append(f"Ô tiếp theo: `{nxt[0]:,}` "
                             f"`({nxt[1]:.2f}x)`")
        return "\n".join(lines)


class BauCuaModal(discord.ui.Modal):
    def __init__(self, cog, room_id, choice):
        super().__init__(title=f"Cược {gl.BAUCUA_LABELS[choice]}")
        self.cog, self.room_id, self.choice = cog, room_id, choice
        self.amount = discord.ui.TextInput(
            label="Số Gold muốn cược",
            placeholder=f"Tối đa {gl.BAUCUA_MAX_BET:,} Gold",
            max_length=9, required=True)
        self.add_item(self.amount)

    async def on_submit(self, interaction):
        await self.cog.place_baucua_bet(interaction, self.room_id,
                                        self.choice, self.amount.value)


class BauCuaView(BoardView):
    """6 nút Nai Bầu Gà Cá Cua Tôm TRONG Container, persistent."""

    def __init__(self, cog, guild=None, disabled=False, board=None):
        super().__init__(timeout=None)
        self.cog = cog
        grouped = [[], []]
        for i, choice in enumerate(gl.BAUCUA):
            raw = cog.em("yan12_" + choice, guild)
            emoji = discord.PartialEmoji.from_str(raw) \
                if raw.startswith("<") else raw
            button = discord.ui.Button(
                label=gl.BAUCUA_LABELS[choice], emoji=emoji,
                style=discord.ButtonStyle.primary,
                custom_id=f"yan5_baucua:{choice}",
                row=i // 3, disabled=disabled)
            button.callback = self._make(choice)
            grouped[i // 3].append(button)
        self.set_board(board, text=None if board else
                       "# 🦀 Bầu Cua Inky - Nhà cái Việt Nam",
                       accent=TX_BLUE, rows=grouped)

    def _make(self, choice):
        async def callback(interaction):
            room = self.cog.baucua_room_by_message(interaction.message.id)
            if not room or room.get("status") != "open" \
                    or time.time() >= room["deadline"]:
                return await interaction.response.send_message(
                    "Phòng này khóa cược rồi.", ephemeral=True)
            await interaction.response.send_modal(
                BauCuaModal(self.cog, room["_id"], choice))
        return callback


class LobbyView(BoardView):
    """Lobby party nút 2 cột kiểu Kitsune: Tham Gia | Rời Phòng /
    Bắt Đầu | Hủy Phòng (+ hàng phụ theo game).

    Persistent qua restart (custom_id cố định, đăng ký setup_hook);
    ``lobby`` chỉ để vẽ trạng thái nút khi tạo mới, callback luôn đọc
    lobby từ store và ack defer ngay.
    """

    def __init__(self, cog, kind, lobby=None, board=None):
        super().__init__(timeout=None)
        self.cog, self.kind = cog, kind
        self._btns = []
        players = lobby["players"] if lobby else []
        enough = len(players) >= LOBBY_RULES[kind]["min"]

        def btn(label, style, action, row=0, disabled=False):
            b = discord.ui.Button(
                label=label, style=style, row=row, disabled=disabled,
                custom_id=f"inky_lobby_{kind}:{action}")
            b.callback = self._make(action)
            self._btns.append(b)

        if kind == "ww":
            btn(f"🎮 Tham gia ({len(players)}/35)",
                discord.ButtonStyle.success, "join", row=0)
            btn("🚪 Rời khỏi", discord.ButtonStyle.danger, "leave", row=0)
            btn(f"▶️ Bắt đầu ({len(players)}/8)",
                discord.ButtonStyle.primary, "start", row=1,
                disabled=not enough)
            btn("❌ Hủy Phòng", discord.ButtonStyle.danger, "cancel",
                row=1)
            pick = bool(lobby and lobby.get("self_pick"))
            show = bool(lobby and lobby.get("show_roles"))
            btn(f"🎲 Tự chọn role: {'BẬT' if pick else 'TẮT'}",
                discord.ButtonStyle.primary if pick
                else discord.ButtonStyle.secondary, "self_pick", row=2)
            btn(f"📜 Hiện role: {'BẬT' if show else 'TẮT'}",
                discord.ButtonStyle.primary if show
                else discord.ButtonStyle.secondary, "show_roles", row=2)
            btn("🛒 Cửa Hàng", discord.ButtonStyle.secondary, "shop",
                row=3)
            btn("🐺 Role trong trận", discord.ButtonStyle.secondary,
                "roles_info", row=3)
        elif kind == "spy":
            btn("🎮 Tham Gia", discord.ButtonStyle.primary, "join", row=0)
            btn("🚪 Rời Phòng", discord.ButtonStyle.secondary, "leave",
                row=0)
            btn("▶️ Bắt Đầu", discord.ButtonStyle.success, "start",
                row=1, disabled=not enough)
            btn("❌ Hủy Phòng", discord.ButtonStyle.danger, "cancel",
                row=1)
            mode = lobby.get("mode", "classic") if lobby else "classic"
            for key, label in (("classic", "Cổ Điển"),
                               ("csbd1", "CSBĐ 1 (1 Vòng)"),
                               ("csbd2", "CSBĐ 2 (Nhiều Vòng)")):
                btn(("✓ " if mode == key else "") + label,
                    discord.ButtonStyle.primary if mode == key
                    else discord.ButtonStyle.secondary,
                    f"mode_{key}", row=2)
        else:  # ek mèo nổ
            btn("🎮 Tham Gia", discord.ButtonStyle.primary, "join", row=0)
            btn("🚪 Rời Phòng", discord.ButtonStyle.secondary, "leave",
                row=0)
            btn("▶️ Bắt Đầu", discord.ButtonStyle.success, "start",
                row=1, disabled=not enough)
            btn("❌ Hủy Phòng", discord.ButtonStyle.danger, "cancel",
                row=1)
        grouped = {}
        for b in self._btns:
            grouped.setdefault(b.row or 0, []).append(b)
        accent = {"ww": PURPLE, "spy": PURPLE, "ek": ORANGE}[kind]
        self.set_board(board, text=None if board else
                       f"## Phòng chờ {LOBBY_RULES[kind]['label']}",
                       accent=accent,
                       rows=[grouped[r] for r in sorted(grouped)])

    def _make(self, action):
        async def callback(interaction):
            await self.cog._ack(interaction)
            if action == "join":
                await self.cog.lobby_join(interaction, self.kind)
            elif action == "leave":
                await self.cog.lobby_leave(interaction, self.kind)
            elif action == "start":
                await self.cog.lobby_start(interaction, self.kind)
            elif action == "cancel":
                await self.cog.lobby_cancel(interaction, self.kind)
            else:
                await self.cog.lobby_option(interaction, self.kind, action)
        return callback


class TargetView(discord.ui.View):
    """Select chọn mục tiêu (tới 35 người): sói/tiên tri/bảo vệ/vote ngày."""

    def __init__(self, cog, channel_id, action, targets, public=False,
                 guild=None):
        super().__init__(timeout=None)
        self.cog, self.channel_id, self.action = cog, channel_id, action
        options = []
        for uid in targets[:25]:
            member = guild.get_member(uid) if guild else None
            label = member.display_name if member else f"Người {uid}"
            options.append(discord.SelectOption(label=label[:100],
                                                value=str(uid)))
        select = discord.ui.Select(
            placeholder="Chọn mục tiêu...", options=options,
            custom_id=f"inky_ww:{action}:{channel_id}")
        select.callback = self._pick
        self.add_item(select)

    async def _pick(self, interaction):
        target = int(interaction.data["values"][0])
        await self.cog.ww_target_pick(interaction, self.channel_id,
                                      self.action, target)


class RolePickView(discord.ui.View):
    """DM tự chọn role ma sói: 3 lựa chọn trong 60 giây."""

    def __init__(self, cog, channel_id, options):
        super().__init__(timeout=None)
        self.cog, self.channel_id = cog, channel_id
        for role in options:
            button = discord.ui.Button(
                label=gl.WW_LABELS[role],
                style=discord.ButtonStyle.primary,
                custom_id=f"inky_wwpick:{role}")
            button.callback = self._make(role)
            self.add_item(button)

    def _make(self, role):
        async def callback(interaction):
            await self.cog.ww_role_pick(interaction, self.channel_id,
                                        role)
        return callback


class SpyGuessModal(discord.ui.Modal):
    def __init__(self, cog, channel_id):
        super().__init__(title="Đoán địa điểm")
        self.cog, self.channel_id = cog, channel_id
        self.guess = discord.ui.TextInput(label="Địa điểm cậu đoán",
                                          max_length=50, required=True)
        self.add_item(self.guess)

    async def on_submit(self, interaction):
        await self.cog.spy_guess(interaction, self.channel_id,
                                 self.guess.value)


class SpyView(BoardView):
    """Nút tố cáo từng người còn sống + đoán địa điểm (gián điệp)."""

    def __init__(self, cog, channel_id, players, guild=None,
                 show_guess=True, board=None, text=None):
        super().__init__(timeout=None)
        self.cog, self.channel_id = cog, channel_id
        grouped = {}
        for i, uid in enumerate(players[:20]):
            member = guild.get_member(uid) if guild else None
            name = member.display_name if member else str(uid)
            button = discord.ui.Button(
                label=f"Tố cáo {name}"[:80],
                style=discord.ButtonStyle.danger,
                custom_id=f"yan5_spy:vote:{uid}", row=i // 4)
            button.callback = self._make_vote(uid)
            grouped.setdefault(i // 4, []).append(button)
        if show_guess:
            guess = discord.ui.Button(
                label="Đoán địa điểm (gián điệp)",
                style=discord.ButtonStyle.primary,
                custom_id="yan5_spy:guess", row=4)
            guess.callback = self._guess
            grouped.setdefault(4, []).append(guess)
        self.set_board(board, text=text if board is None else None,
                       accent=PURPLE,
                       rows=[grouped[r] for r in sorted(grouped)])

    def _make_vote(self, target):
        async def callback(interaction):
            await self.cog.spy_vote(interaction, self.channel_id, target)
        return callback

    async def _guess(self, interaction):
        await interaction.response.send_modal(
            SpyGuessModal(self.cog, self.channel_id))


class XuxiView(BoardView):
    """3 nút Búa/Kéo/Bao một hàng. Persistent: trạng thái + deadline
    lưu store theo message_id, cog hẹn timer hoàn cược/hủy ván."""

    def __init__(self, cog, owner, bet, board=None):
        super().__init__(timeout=None)
        self.cog, self.owner, self.bet = cog, owner, bet
        self.done = False
        self.first = None
        self.message = None
        btns = []
        for choice in gl.XUXI:
            button = discord.ui.Button(
                label=f"{gl.XUXI_EMOJI[choice]} {gl.XUXI_LABELS[choice].title()}",
                style=discord.ButtonStyle.primary, row=0,
                custom_id=f"inky_xuxi:{choice}")
            button.callback = self._make(choice)
            btns.append(button)
        self.set_board(board, text=None if board else "## ✌️ Xù Xì Inky",
                       accent=YELLOW, rows=[btns])

    def _make(self, choice):
        async def callback(interaction):
            await self.cog.xuxi_pick(interaction, self, choice)
        return callback


class EkView(BoardView):
    """Nút bàn Mèo Nổ: Xem bài/Đánh bài (ephemeral), Rút bài, Nope,
    Bỏ cuộc. Nhãn Rút bài hiện số lượt rút còn nợ."""

    def __init__(self, cog, channel_id, state=None, board=None):
        super().__init__(timeout=None)
        self.cog, self.channel_id = cog, channel_id
        grouped = {}
        left = state["turns_left"] if state else 1
        pending = bool(state and state.get("pending"))
        buttons = (
            ("🎴 Xem bài", discord.ButtonStyle.secondary, "hand", 0, False),
            ("🃏 Đánh bài", discord.ButtonStyle.primary, "play", 0, pending),
            (f"⬇️ Rút bài (còn {left} lượt)", discord.ButtonStyle.success,
             "draw", 1, pending),
            ("🚫 Nope", discord.ButtonStyle.danger, "nope", 1, not pending),
            ("🏳️ Bỏ cuộc", discord.ButtonStyle.secondary, "surrender",
             2, False),
        )
        for label, style, action, row, disabled in buttons:
            button = discord.ui.Button(
                label=label, style=style, row=row, disabled=disabled,
                custom_id=f"inky_ek:{action}")
            button.callback = self._make(action)
            grouped.setdefault(row, []).append(button)
        self.set_board(board, text=None if board else "## 💣 Mèo Nổ",
                       accent=ORANGE,
                       rows=[grouped[r] for r in sorted(grouped)])

    def _make(self, action):
        async def callback(interaction):
            await self.cog.ek_action(interaction, action)
        return callback


class EkPlayView(discord.ui.View):
    """Menu ephemeral chọn lá đánh: bài hành động + combo 2 mèo giống."""

    def __init__(self, cog, channel_id, uid, state):
        super().__init__(timeout=None)
        self.cog, self.channel_id, self.uid = cog, channel_id, uid
        hand = state["hands"].get(str(uid), [])
        options = []
        for card in gl.EK_PLAYABLE:
            if card in hand:
                options.append(discord.SelectOption(
                    label=f"{gl.EK_CARDS[card]} x{hand.count(card)}",
                    value=card))
        for cat in gl.EK_CATS:
            if hand.count(cat) >= 2:
                options.append(discord.SelectOption(
                    label=f"Combo 2x {gl.EK_CARDS[cat]} — cướp lá",
                    value=cat))
        if options:
            select = discord.ui.Select(
                placeholder="Chọn lá muốn đánh...", options=options[:25],
                custom_id="inky_ek_play")
            select.callback = self._pick
            self.add_item(select)

    async def _pick(self, interaction):
        if self.uid and interaction.user.id != self.uid:
            return await self.cog._ephemeral(
                interaction, "Menu này của người khác.")
        await self.cog.ek_play_pick(
            interaction, interaction.data["values"][0])


class EkTargetView(discord.ui.View):
    """Menu ephemeral chọn mục tiêu cho Favor/combo mèo."""

    def __init__(self, cog, channel_id, uid, card, targets, guild=None):
        super().__init__(timeout=None)
        self.cog, self.channel_id, self.uid, self.card = \
            cog, channel_id, uid, card
        options = []
        for target in targets[:25]:
            member = guild.get_member(target) if guild else None
            options.append(discord.SelectOption(
                label=(member.display_name if member else str(target))[:100],
                value=str(target)))
        select = discord.ui.Select(
            placeholder="Chọn mục tiêu...", options=options,
            custom_id=f"inky_ek_target:{card}")
        select.callback = self._pick
        self.add_item(select)

    async def _pick(self, interaction):
        if self.uid and interaction.user.id != self.uid:
            return await self.cog._ephemeral(
                interaction, "Menu này của người khác.")
        await self.cog.ek_play_card(
            interaction, self.card,
            target=int(interaction.data["values"][0]))


class EkSurrenderView(BoardView):
    """Xác nhận bỏ cuộc Mèo Nổ (phạt Gold + cấm 5 phút)."""

    def __init__(self, cog, channel_id, uid, text=None):
        super().__init__(timeout=None)
        self.cog, self.channel_id, self.uid = cog, channel_id, uid
        button = discord.ui.Button(
            label="🏳️ Chắc chắn bỏ cuộc",
            style=discord.ButtonStyle.danger,
            custom_id="inky_ek_surrender_confirm")
        button.callback = self._confirm
        self.set_board(text=text or "🏳️ Chắc chắn bỏ cuộc?",
                       accent=ORANGE, rows=[[button]])

    async def _confirm(self, interaction):
        if self.uid and interaction.user.id != self.uid:
            return await self.cog._ephemeral(
                interaction, "Nút này của người khác.")
        await self.cog.ek_surrender_confirm(interaction)


class BjAgainButton(discord.ui.DynamicItem[discord.ui.Button],
                    template=r"inky_bj:again:(?P<owner>[0-9]+)"
                             r":(?P<bet>[0-9]+)"):
    """Nút Chơi lại cùng cược dưới bàn Blackjack đã xong; owner+cược
    trong custom_id nên bấm tiếp được sau restart."""

    def __init__(self, owner, bet, emoji=None):
        super().__init__(discord.ui.Button(
            label=f"Chơi lại {bet:,}",
            style=discord.ButtonStyle.success,
            emoji=_btn_emoji(emoji),
            custom_id=f"inky_bj:again:{owner}:{bet}"))
        self.owner, self.bet = int(owner), int(bet)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), int(match["bet"]),
                   str(item.emoji) if item is not None and item.emoji
                   else None)

    async def callback(self, interaction):
        await _games_cog(interaction).bj_again(
            interaction, self.owner, self.bet)


class BlackjackView(BoardView):
    """Bàn Blackjack container: ảnh bàn bài + nút MỘT HÀNG emoji
    custom (Rút lá Joker trắng yan27_hit tương phản trên xanh /
    Dằn bàn tay / Số dư túi; xong ván
    Chơi lại VS / Số dư). Persistent: ván lưu store theo message_id,
    cog hẹn 60s tự Stand. Instance đăng ký lúc khởi động (owner=0)
    chỉ chứa Hit/Stand để không dispatch đôi nút DynamicItem."""

    def __init__(self, cog, owner, game=None, done=False,
                 hit_emoji="", stand_emoji="", bag_emoji="",
                 vs_emoji=""):
        super().__init__(timeout=None)
        self.cog, self.owner, self.game = cog, owner, game
        self.message = None
        if done and game is not None:
            btns = [BjAgainButton(owner, game["bet"], vs_emoji),
                    CasinoBalButton(emoji=bag_emoji, label="Số dư")]
        else:
            btns = []
            for label, style, action, emoji in (
                    ("Rút", discord.ButtonStyle.success, "hit",
                     hit_emoji),
                    ("Dằn", discord.ButtonStyle.primary, "stand",
                     stand_emoji)):
                button = discord.ui.Button(
                    label=label, style=style, emoji=_btn_emoji(emoji),
                    custom_id=f"inky_bj:{action}")
                button.callback = self._make(action)
                btns.append(button)
            if owner:
                btns.append(CasinoBalButton(emoji=bag_emoji,
                                        label="Số dư"))
        self.set_board(text="## Blackjack Inky", accent=PURPLE,
                       rows=[btns])

    def _make(self, action):
        async def callback(interaction):
            await self.cog.bj_action(interaction, self, action)
        return callback


class FarmButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r"inky_farm:(?P<owner>[0-9]+):(?P<action>[a-z_]+)"):
    """Nút nông trại: owner+action trong custom_id nên bảng cũ bấm
    tiếp được sau restart, người khác bấm bị chặn."""

    def __init__(self, owner, action, label, style, emoji=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            disabled=disabled,
            custom_id=f"inky_farm:{owner}:{action}"))
        self.owner, self.action = int(owner), action

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["action"],
                   item.label or "Farm", item.style,
                   str(item.emoji) if item.emoji else None,
                   item.disabled)

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        if interaction.user.id != self.owner:
            return await cog._ephemeral(
                interaction,
                "Nông trại của người khác, gõ `iy farm` xem của cậu.")
        await cog.farm_button(interaction, self.action)


class FarmLegacyButton(discord.ui.DynamicItem[discord.ui.Button],
                       template=r"inky_farm:(?P<action>[a-z_]+):[0-9]+"):
    """Bảng farm cũ (custom_id inky_farm:<action>:<i>, không owner):
    bấm thì thao tác trên nông trại của chính người bấm rồi bảng
    tự chuyển sang container mới."""

    def __init__(self, action):
        super().__init__(discord.ui.Button(
            label="Farm", custom_id=f"inky_farm:{action}:0"))
        self.action = action

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"])

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        action = {"plant_menu": "plant_menu", "harvest": "harvest",
                  "uproot_menu": "uproot_menu",
                  "land": "land"}.get(self.action, self.action)
        await cog.farm_button(interaction, action)


class FarmSelect(discord.ui.DynamicItem[discord.ui.Select],
                 template=r"inky_farm_sel:(?P<owner>[0-9]+):(?P<action>[a-z]+)"):
    def __init__(self, owner, action, options, placeholder):
        super().__init__(discord.ui.Select(
            placeholder=placeholder, options=options,
            custom_id=f"inky_farm_sel:{owner}:{action}"))
        self.owner, self.action = int(owner), action

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["action"],
                   item.options, item.placeholder or "Chọn...")

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        if interaction.user.id != self.owner:
            return await cog._ephemeral(
                interaction, "Nông trại của người khác.")
        await cog.farm_button(interaction, self.action,
                              interaction.data["values"][0])


class FarmView(BoardView):
    """Bảng nông trại container: 9 nút 3 hàng đều trong khung,
    disabled đúng trạng thái vườn."""

    def __init__(self, cog, owner, user=None, guild=None, board=None):
        super().__init__(timeout=None)
        self.cog, self.owner = cog, owner
        user = user or {}
        farm = gl.farm_of(user)
        now = time.time()
        seeds = sum(int(q) for c, q in farm["seeds"].items()
                    if c in gl.CROPS)
        empty = int(farm["land"]) - len(farm["plots"])
        ripe = any(gl.plot_state(p, now) != "growing"
                   for p in farm["plots"])
        can_water = any(gl.plot_state(p, now) == "growing"
                        and not p.get("watered") for p in farm["plots"])
        can_fert = int(farm.get("fertilizer", 0)) > 0 and any(
            gl.plot_state(p, now) == "growing"
            and not p.get("fertilized") for p in farm["plots"])
        value = gl.sell_value(user)
        em = lambda n: cog.em(n, guild) if cog else ""
        B = discord.ButtonStyle
        rows = [
            [FarmButton(owner, "plant_quick", "Trồng cây", B.success,
                        em("yan20_sow"), not seeds or empty <= 0),
             FarmButton(owner, "plant_menu", "Trồng tùy chọn",
                        B.success, em("yan20_seed"),
                        not seeds or empty <= 0),
             FarmButton(owner, "harvest", "Thu hoạch", B.primary,
                        em("yan20_basket"), not ripe)],
            [FarmButton(owner, "water_menu", "Tưới cây", B.primary,
                        em("yan20_water"), not can_water),
             FarmButton(owner, "fert_menu",
                        f"Bón phân ({int(farm.get('fertilizer', 0))})",
                        B.secondary, em("yan20_fert"), not can_fert),
             FarmButton(owner, "uproot_menu", "Nhổ cây", B.danger,
                        em("yan20_wilt"), not farm["plots"])],
            [FarmButton(owner, "sell",
                        f"Bán hết · {value:,}" if value else "Bán hết",
                        B.success, em("yan12_bag"), not value),
             FarmButton(owner, "shop", "Cửa hàng", B.primary,
                        em("yan20_shop")),
             FarmButton(owner, "land", "Mua đất · 1 ticket",
                        B.secondary, em("yan20_ticket"),
                        int(farm["land"]) >= gl.MAX_LAND)],
        ]
        if board is None and cog is not None:
            board = cog.farm_embed(user, None, guild)
        self.set_board(board, rows=rows)


class FarmSelectView(BoardView):
    """Select trồng/tưới/bón/nhổ trong container ephemeral."""

    def __init__(self, cog, owner, action, options, guild=None,
                 prompt="Chọn..."):
        super().__init__(timeout=None)
        self.cog, self.owner = cog, owner
        select = FarmSelect(owner, action, [
            discord.SelectOption(label=label[:100], value=value,
                                 emoji=_btn_emoji(emoji))
            for label, value, emoji in options], prompt)
        self.set_board(text=f"## {prompt}", accent=GREEN,
                       rows=[[select]])


class FarmConfirmView(BoardView):
    """Xác nhận bán hết: hiện rõ số Gold nhận trước khi bán."""

    def __init__(self, cog, owner, guild, text):
        super().__init__(timeout=None)
        self.cog, self.owner = cog, owner
        rows = [[
            FarmButton(owner, "sell_yes", "Bán luôn",
                       discord.ButtonStyle.success,
                       cog.em("yan12_bag", guild)),
            FarmButton(owner, "sell_no", "Hủy",
                       discord.ButtonStyle.secondary,
                       cog.em("yan10_cross", guild)),
        ]]
        self.set_board(text=text, accent=GREEN, rows=rows)


# Tương thích tên cũ (test/code khác có thể còn import).
FarmPlantView = FarmSelectView
FarmUprootView = FarmSelectView


class FarmBuyModal(discord.ui.Modal):
    def __init__(self, cog, owner, slot, item=None):
        # slot: 1-4 mua hạt, "fert" mua phân bón.
        if slot == "fert":
            title = "Mua phân bón"
            label = f"Số bao (mỗi bao {gl.FERTILIZER_PRICE:,} Gold)"
            default = "1"
        else:
            title = f"Mua {gl.CROPS[item['key']]['label']}"
            label = f"Số lượng (Tối đa: {item['stock']})"
            default = str(item["stock"])
        super().__init__(title=title)
        self.cog, self.owner, self.slot = cog, owner, slot
        self.qty = discord.ui.TextInput(
            label=label, default=default, max_length=3, required=True)
        self.add_item(self.qty)

    async def on_submit(self, interaction):
        if interaction.user.id != self.owner:
            return await self.cog._ephemeral(
                interaction,
                "Shop của người khác, gõ `iy farm shop` xem của cậu.")
        text = self.qty.value.strip()
        if not text.isdigit():
            return await self.cog._ephemeral(
                interaction, "Nhập số lượng nguyên nhé.")
        await self.cog.farm_shop_action(
            interaction, "fert" if self.slot == "fert" else "buy",
            self.slot, int(text))


class FarmShopButton(discord.ui.DynamicItem[discord.ui.Button],
                     template=r"inky_farmshop:(?P<owner>[0-9]+):(?P<action>[a-z0-9]+)"):
    def __init__(self, owner, action, label, style, emoji=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            disabled=disabled,
            custom_id=f"inky_farmshop:{owner}:{action}"))
        self.owner, self.action = int(owner), action

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["action"],
                   item.label or "Shop", item.style,
                   str(item.emoji) if item.emoji else None,
                   item.disabled)

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        if interaction.user.id != self.owner:
            return await cog._ephemeral(
                interaction,
                "Shop của người khác, gõ `iy farm shop` xem của cậu.")
        if self.action.startswith("buy"):
            slot = int(self.action[3:])
            user = cog._user(interaction.user.id)
            items = gl.farm_shop(user, time.time())
            item = items[slot - 1]
            if int(item["stock"]) <= 0:
                return await cog._ephemeral(
                    interaction,
                    f"{gl.CROPS[item['key']]['label']} hết hàng rồi.")
            return await interaction.response.send_modal(
                FarmBuyModal(cog, interaction.user.id, slot, item))
        if self.action == "fert":
            return await interaction.response.send_modal(
                FarmBuyModal(cog, interaction.user.id, "fert"))
        await cog.farm_shop_action(interaction, self.action)


class FarmShopLegacyButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_farmshop:(?:buy:(?P<slot>[0-9]+)|(?P<act>refresh))"):
    """Nút shop cũ không owner: thao tác shop của người bấm."""

    def __init__(self, slot=None):
        super().__init__(discord.ui.Button(
            label="Shop",
            custom_id=(f"inky_farmshop:buy:{slot}" if slot
                       else "inky_farmshop:refresh")))
        self.slot = slot

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["slot"]) if match["slot"] else None)

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        if self.slot:
            user = cog._user(interaction.user.id)
            item = gl.farm_shop(user, time.time())[self.slot - 1]
            if int(item["stock"]) <= 0:
                return await cog._ephemeral(
                    interaction,
                    f"{gl.CROPS[item['key']]['label']} hết hàng rồi.")
            return await interaction.response.send_modal(
                FarmBuyModal(cog, interaction.user.id, self.slot, item))
        await cog.farm_shop_action(interaction, "refresh")


class FarmShopView(BoardView):
    """Shop hạt container: Mua [1]-[4] + mua phân/refresh/về vườn,
    tất cả nút trong khung."""

    def __init__(self, cog, owner, user=None, guild=None, board=None):
        super().__init__(timeout=None)
        self.cog, self.owner = cog, owner
        user = user or {}
        items = gl.farm_shop(user, time.time()) \
            if user.get("_id") is not None or user else []
        em = lambda n: cog.em(n, guild) if cog else ""
        B = discord.ButtonStyle
        buy_row = []
        for slot in range(1, gl.FARM_SHOP_SIZE + 1):
            item = items[slot - 1] if slot <= len(items) else None
            buy_row.append(FarmShopButton(
                owner, f"buy{slot}", f"Mua [{slot}]", B.primary,
                em(FARM_CROP_EMOJI[item["key"]]) if item else None,
                bool(item) and int(item["stock"]) <= 0))
        rows = [buy_row, [
            FarmShopButton(owner, "fert",
                           f"Mua phân · {gl.FERTILIZER_PRICE:,}",
                           B.success, em("yan20_fert")),
            FarmShopButton(owner, "refresh",
                           f"Refresh ({gl.FARM_REFRESH_COST:,} gold)",
                           B.secondary, em("yan20_shop")),
            FarmShopButton(owner, "back", "Về nông trại", B.secondary,
                           em("yan20_sprout")),
        ]]
        if board is None and cog is not None:
            board = cog.farm_shop_embed(user, guild)
        self.set_board(board, rows=rows)



# Ô mines ngắn gọn, rộng đều mọi trạng thái: ký hiệu nằm giữa
# nhãn, đệm đúng 1 braille blank U+2800 mỗi bên (không bị Discord
# cắt/trim như fullwidth U+3000; đệm dài từng làm mỗi ô rớt một
# hàng, emoji param ❓ đỏ lệch trái). Dấu ? trắng thường nằm giữa
# ô, 3 ô/hàng chắc chắn vừa container mobile, không co giãn khi
# mở/khóa/lộ lưới.
MINE_CELL_PAD = "\u2800"


def mine_cell_label(symbol="?"):
    return f"{MINE_CELL_PAD}{symbol}{MINE_CELL_PAD}"


class MinesView(BoardView):
    """Bảng dò mìn trong container: lưới nút 3x3 + nút Rút tiền
    xanh lá dưới, tất cả trong khung. Nút là DynamicItem thật
    (MineCellButton/MineCashButton) như FarmHelp: nút thường trong
    view đã gửi + mẫu DynamicItem cùng custom_id từng dispatch cả
    hai callback -> defer trùng HTTP 40060. DynamicItem một đường
    dispatch duy nhất, bảng cũ vẫn sống qua restart."""

    def __init__(self, cog, game_id=None, game=None, guild=None):
        super().__init__(timeout=None)
        self.cog, self.game_id = cog, game_id
        game = game or {"bet": 0, "mines": [], "opened": [],
                        "done": True, "owner": 0}
        done = bool(game["done"])
        rows = []
        for r in range(gl.MINE_SIZE):
            row = []
            for cell in range(r * gl.MINE_SIZE, (r + 1) * gl.MINE_SIZE):
                opened = cell in game["opened"]
                is_mine = cell in game["mines"]
                if done and is_mine:
                    symbol = "💣"
                    style = (discord.ButtonStyle.danger
                             if game.get("boom_cell") == cell
                             else discord.ButtonStyle.secondary)
                elif opened or done:
                    symbol = "💎"
                    style = discord.ButtonStyle.secondary
                else:
                    symbol = "?"
                    style = discord.ButtonStyle.secondary
                row.append(MineCellButton(
                    cell, game_id, symbol=symbol, style=style,
                    disabled=opened or done))
            rows.append(row)
        rows.append([MineCashButton(game_id, disabled=done)])
        if game.get("result") == "boom":
            accent = RED
        elif done or game["opened"]:
            accent = GREEN
        else:
            accent = TX_BLUE
        self.set_board(text=cog.mines_board_text(game, guild),
                       accent=accent, rows=rows)


class LixiView(BoardView):
    """Bao lì xì: nút blurple chỉ emoji nohu gốc trong container,
    custom_id cố định, trạng thái tra store theo message_id."""

    def __init__(self, cog, board=None):
        super().__init__(timeout=None)
        self.cog = cog
        raw = cog.em("yan16_nohu") if cog else ""
        button = discord.ui.Button(
            style=discord.ButtonStyle.primary,
            emoji=(discord.PartialEmoji.from_str(raw)
                   if raw.startswith("<") else "🧧"),
            custom_id="inky_lixi:claim")
        button.callback = self._claim
        self.set_board(board, rows=[[button]])

    async def _claim(self, interaction):
        await self.cog.lixi_claim(interaction)


class AnxinView(BoardView):
    """Lời xin Gold/ticket: Đồng ý/Từ chối trong container, chỉ
    người bị xin bấm được, trạng thái tra store theo message_id."""

    def __init__(self, cog, board=None):
        super().__init__(timeout=None)
        self.cog = cog
        yes = discord.ui.Button(
            label="Đồng ý", style=discord.ButtonStyle.success,
            custom_id="inky_anxin:yes")
        no = discord.ui.Button(
            label="Từ chối", style=discord.ButtonStyle.danger,
            custom_id="inky_anxin:no")
        yes.callback = self._make(True)
        no.callback = self._make(False)
        self.set_board(board, rows=[[yes, no]])

    def _make(self, accepted):
        async def callback(interaction):
            await self.cog.anxin_answer(interaction, accepted)
        return callback


FARM_HELP_PAGES = [
    ("🌾 Nông Trại", ORANGE,
     "`iyfarm` xem vườn, mọi nút nằm trong bảng: trồng nhanh/trồng "
     "tùy chọn, tưới cây, bón phân, thu hoạch, nhổ cây, bán hết, "
     "cửa hàng, mua đất 1 ticket/ô (3 → tối đa 10 ô). "
     "`iy farm shop` shop hạt đổi mỗi giờ • `iy farm buy <1-4> <số>` "
     "mua hạt, `iy farm buy fert <số>` mua phân • "
     "`iycraft <cần>` chế cần câu • `iy farm help` bảng này."),
    ("🌱 Trồng, Tưới & Thu Hoạch", ORANGE,
     "Cây chín thì bấm **Thu hoạch** (thu hết cây chín một lần), "
     "rồi **Bán hết** có xác nhận số Gold nhận. Để chín quá 24h "
     "cây **héo**, sản lượng giảm nửa. **Tưới cây** miễn phí mỗi "
     "cây 1 lần: -10% thời gian còn lại. **Bón phân** 500 Gold/bao "
     "mua ở cửa hàng, mỗi cây 1 bao: -20% còn lại, tối đa -2 giờ. "
     "Nhổ cây không hoàn hạt."),
    ("🌰 Bảng Hạt Giống", ORANGE,
     "Lúa 50g/5p bán 90x2 • Cà rốt 150g/15p bán 260x2 • "
     "Ngô 400g/30p bán 750x2 • Bí ngô 1,000g/1h bán 2,000x2 • "
     "Gỗ thường 500g/30p bán 900 • Gỗ sồi 3,000g/4h bán 5,600 • "
     "Cà rốt vàng 2,000g/6h bán 4,200 • Gỗ thần 50,000g/48h bán "
     "120,000. Shop hiện 4 món ngẫu nhiên mỗi giờ, refresh "
     "10,000 Gold, phân bón bán quanh năm 500 Gold/bao."),
    ("🟫 Đất & Phân Bón", ORANGE,
     "Mua đất bằng 1 ticket/ô, tối đa 10 ô. Phân bón 500 Gold/bao "
     "ở cửa hàng hạt giống (`iy farm buy fert <số>`), bón mỗi cây "
     "1 bao giảm 20% thời gian còn lại, tối đa -2 giờ. Tưới cây "
     "miễn phí mỗi cây 1 lần, giảm 10% còn lại. Cây đã tưới/bón "
     "có dấu riêng trên bảng vườn."),
    ("🎣 Câu Cá", BLUE,
     "`iycraft <1-4>` chế cần: thường 5 / tốt 15 / cao cấp 40 / "
     "huyền thoại 100 lượt. `iyfish` câu cá (cần cần + mồi) • "
     "`iy fish inv` kho cá • `iy fish lock <cá/all>` khóa cá • "
     "`iy fish unlock <cá/all>` mở khóa • `iy fish sell` bán né cá "
     "khóa • `iy fish autosell on/off` tự bán khi câu (mặc định bật)."),
    ("🐟 Bảng Cá", BLUE,
     "Giày rách 10g • Cá thường 300g • Cá nhiệt đới 1,500g • "
     "Cá nóc vàng 8,000g • Cá voi xanh 50,000g • "
     "Rương kho báu 100,000g (5% với giun siêu hiếm). "
     "Cá mạnh cho vào đội đánh boss/PvP, nhớ tắt autosell và khóa "
     "cá muốn giữ."),
    ("⚔️ Đội Quân Cá", BLUE,
     "`iyarmy` xem đội đang kích hoạt (3 đội hình, 5 slot) • "
     "đổi đội phí 20,000 Gold • `iy army add <cá>` thêm cá từ kho • "
     "`iy army remove <cá>` rút cá về kho • cho cá ăn buff HP/ATK, "
     "chữa lành cá trọng thương trước khi đánh boss."),
    ("🐉 World Boss", ORANGE,
     "Quỹ Gold Server 1M–5M sinh mỗi kỳ, thắng trừ quỹ, quỹ cạn "
     "thưởng 1,000. `iyboss` xem boss/quỹ/điểm yếu • "
     "`iy boss fight` đánh boss bằng đội cá, chia thưởng theo "
     "sát thương."),
    ("🥊 PvP Arena", PURPLE,
     "`iypvp @user` thách đấu đội cá nhận EXP & Elo Rating • "
     "`iypvptop` top Elo • `iypvpinfo` hồ sơ PvP. "
     "Đội cá càng mạnh, Elo càng cao thì cửa thắng càng lớn."),
]


def farm_help_embed(page: int) -> discord.Embed:
    page = max(0, min(page, len(FARM_HELP_PAGES) - 1))
    title, color, body = FARM_HELP_PAGES[page]
    e = discord.Embed(
        title=title,
        description=body + f"\n\nTrang {page + 1}/"
                           f"{len(FARM_HELP_PAGES)}",
        color=color)
    return e


class FarmHelpView(BoardView):
    """Farm help 9 trang, nút ◀ ▶ trong container; trang đầu bỏ ◀,
    trang cuối bỏ ▶ như mẫu. Nút là DynamicItem thật: dispatch chỉ
    qua mẫu custom_id một đường duy nhất (nút thường + DynamicItem
    cùng custom_id từng chạy cả hai callback -> defer trùng 40060).
    Không đăng ký add_view(FarmHelpView) nữa, DynamicItem đủ bền
    qua restart."""

    def __init__(self, cog, page=0):
        super().__init__(timeout=None)
        self.cog, self.page = cog, page
        buttons = []
        if page > 0:
            buttons.append(FarmHelpButton(page - 1, "◀"))
        if page < len(FARM_HELP_PAGES) - 1:
            buttons.append(FarmHelpButton(page + 1, "▶"))
        self.set_board(farm_help_embed(page), rows=[buttons])


class FarmHelpButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_farmhelp:(?P<page>[0-9]+)"):
    def __init__(self, page, label="▶"):
        super().__init__(discord.ui.Button(
            label=label, style=discord.ButtonStyle.secondary,
            custom_id=f"inky_farmhelp:{page}"))
        self.page = page

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["page"]), item.label or "▶")

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        await ack_interaction(interaction)
        view = FarmHelpView(cog, self.page)
        await interaction.edit_original_response(**board_kwargs(view))



# -- DynamicItem: nút/select cũ sau restart khớp custom_id mẫu --------------
# Bảng tạo trước bản persistent (custom_id chứa uid/kênh/game_id) cũng
# bấm tiếp được nhờ các mẫu này; trạng thái luôn đọc từ store.
def _games_cog(interaction):
    return interaction.client.get_cog("Games")


class SpyVoteButton(discord.ui.DynamicItem[discord.ui.Button],
                    template=r"yan5_spy:vote:(?P<uid>[0-9]+)"):
    def __init__(self, uid):
        super().__init__(discord.ui.Button(
            label="Tố cáo", style=discord.ButtonStyle.danger,
            custom_id=f"yan5_spy:vote:{uid}"))
        self.uid = uid

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]))

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        if cog:
            await cog.spy_vote(interaction, interaction.channel.id,
                               self.uid)


class WwTargetSelect(
        discord.ui.DynamicItem[discord.ui.Select],
        template=r"inky_ww:(?P<action>wolf|seer|guard|day)"
                 r"(?::(?P<channel>[0-9]+))?"):
    def __init__(self, action, channel_id=None, options=None):
        custom_id = f"inky_ww:{action}" + (
            f":{channel_id}" if channel_id else "")
        super().__init__(discord.ui.Select(
            placeholder="Chọn mục tiêu...",
            options=options or [discord.SelectOption(label="-",
                                                     value="0")],
            custom_id=custom_id))
        self.action, self.channel_id = action, channel_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        channel = match["channel"]
        return cls(match["action"],
                   int(channel) if channel else None,
                   options=list(item.options))

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        if cog:
            await cog.ww_target_pick(
                interaction, self.channel_id, self.action,
                int(interaction.data["values"][0]))


class WwRolePickButton(discord.ui.DynamicItem[discord.ui.Button],
                       template=r"inky_wwpick:(?P<role>[a-z_]+)"):
    def __init__(self, role):
        super().__init__(discord.ui.Button(
            label=gl.WW_LABELS.get(role, role),
            style=discord.ButtonStyle.primary,
            custom_id=f"inky_wwpick:{role}"))
        self.role = role

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["role"])

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        if cog:
            await cog.ww_role_pick(interaction, None, self.role)


class EkPlaySelect(discord.ui.DynamicItem[discord.ui.Select],
                   template=r"inky_ek_play"):
    def __init__(self, options=None):
        super().__init__(discord.ui.Select(
            placeholder="Chọn lá muốn đánh...",
            options=options or [discord.SelectOption(label="-",
                                                     value="-")],
            custom_id="inky_ek_play"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(options=list(item.options))

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        if cog:
            await cog.ek_play_pick(interaction,
                                   interaction.data["values"][0])


class EkTargetSelect(discord.ui.DynamicItem[discord.ui.Select],
                     template=r"inky_ek_target:(?P<card>[a-z_]+)"):
    def __init__(self, card, options=None):
        super().__init__(discord.ui.Select(
            placeholder="Chọn mục tiêu...",
            options=options or [discord.SelectOption(label="-",
                                                     value="0")],
            custom_id=f"inky_ek_target:{card}"))
        self.card = card

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["card"], options=list(item.options))

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        if cog:
            await cog.ek_play_card(
                interaction, self.card,
                target=int(interaction.data["values"][0]))


async def _mine_callback_error(interaction, exc):
    """Lỗi bấm ô/rút tiền mines: log + ephemeral rõ, không im lặng
    để người chơi tưởng bot không phản hồi (ván cược đang kẹt)."""
    print(f"[inky] Lỗi mines: {type(exc).__name__}: {exc}")
    text = "Dò mìn lỗi rồi, bấm lại ô đó nhé."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text,
                                                    ephemeral=True)
    except Exception:
        pass  # interaction hết hạn: đã log ở trên


class MineCellButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_mine:(?:(?P<gid>[0-9a-f]{6,}):)?(?P<cell>[0-9]+)"):
    def __init__(self, cell, game_id=None, symbol="?",
                 style=discord.ButtonStyle.secondary, disabled=False):
        custom_id = (f"inky_mine:{game_id}:{cell}" if game_id
                     else f"inky_mine:{cell}")
        super().__init__(discord.ui.Button(
            label=mine_cell_label(symbol), style=style,
            custom_id=custom_id, disabled=disabled))
        self.cell, self.game_id = cell, game_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["cell"]), match["gid"])

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        try:
            if cog is None:
                raise RuntimeError("Games cog chưa sẵn sàng")
            await cog.mine_open_cell(interaction, self.cell,
                                     self.game_id)
        except Exception as exc:
            await _mine_callback_error(interaction, exc)


class MineCashButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_mine_cash(?::(?P<gid>[0-9a-f]{6,}))?"):
    def __init__(self, game_id=None, disabled=False):
        custom_id = (f"inky_mine_cash:{game_id}" if game_id
                     else "inky_mine_cash")
        super().__init__(discord.ui.Button(
            label="Rút tiền", style=discord.ButtonStyle.success,
            custom_id=custom_id, disabled=disabled))
        self.game_id = game_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["gid"])

    async def callback(self, interaction):
        cog = _games_cog(interaction)
        try:
            if cog is None:
                raise RuntimeError("Games cog chưa sẵn sàng")
            await cog.mine_cashout(interaction, self.game_id)
        except Exception as exc:
            await _mine_callback_error(interaction, exc)


DYNAMIC_ITEMS = (BjAgainButton, SpyVoteButton, WwTargetSelect,
                 WwRolePickButton,
                 EkPlaySelect, EkTargetSelect, MineCellButton,
                 MineCashButton, FarmHelpButton, FarmButton,
                 FarmLegacyButton, FarmSelect, FarmShopButton,
                 FarmShopLegacyButton)
