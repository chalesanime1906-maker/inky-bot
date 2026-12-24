"""Game Neko còn lại copy sang Inky: bầu cua, slot/cf/txx, farm, fish/army,
boss tuần, pvp, ma sói, spyfall, mine. Lệnh slash + prefix `iy`.
Phòng/lobby/ván lưu store bền trên Pika, nút persistent qua restart."""
import asyncio
import random
import time
import uuid
from datetime import datetime

import discord
from discord.ext import commands

from . import games_logic as gl, neko_logic as nk, util
from .common import embed, send_room_summary

BLUE = discord.Color.from_rgb(125, 211, 252)
GREEN = discord.Color.from_rgb(46, 204, 113)
RED = discord.Color.from_rgb(231, 76, 60)
PURPLE = discord.Color.from_rgb(155, 89, 182)
ORANGE = discord.Color.from_rgb(230, 126, 34)
YELLOW = discord.Color.from_rgb(241, 196, 15)
CF_SPIN_SECONDS = 10  # xu quay kiểu OwO 10 giây trước khi sửa tin ra kết quả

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


class Games(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._tasks: dict[str, asyncio.Task] = {}
        self._ww: dict[int, dict] = {}      # ma sói đang chạy theo kênh
        self._spy: dict[int, dict] = {}
        self._ek: dict[int, dict] = {}      # mèo nổ đang chạy theo kênh

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def gold(self, guild=None):
        return self.em("yan8_gold", guild)

    def _baucua_shake(self, guild=None, offset=0):
        """3 GIF chạy qua 6 con bầu cua gốc Neko lúc đếm ngược."""
        roll = self.em("yan14_baucua_roll", guild)
        return f"{roll} {roll} {roll}"

    def _user(self, uid):
        return self.store.user(uid)

    def _save(self, user):
        self.store.save_user(user)

    def _schedule(self, key, coro):
        old = self._tasks.get(key)
        if old and not old.done():
            old.cancel()
        self._tasks[key] = asyncio.create_task(coro)

    @commands.Cog.listener()
    async def on_ready(self):
        for room in self.store.list_all("baucua_rooms"):
            if room.get("status") == "open":
                self._schedule(f"bc:{room['_id']}",
                               self._baucua_countdown(room["_id"]))
        # Lobby còn treo qua restart: hẹn tự đóng theo thời gian còn lại.
        for lobby in self.store.list_all("lobbies"):
            kind = str(lobby.get("_id", "")).split(":")[0]
            if kind in LOBBY_RULES and lobby.get("channel_id"):
                left = LOBBY_RULES[kind]["timeout"] - (
                    time.time() - float(lobby.get("created_at", 0)))
                self._schedule(f"lobby:{kind}:{lobby['channel_id']}",
                               self._lobby_timeout(kind,
                                                   lobby["channel_id"],
                                                   max(0, left)))

    # -- Bầu cua: phòng 30s, 6 nút, modal Gold --------------------------------
    @commands.hybrid_command(name="baucua", description="Mở phòng bầu cua")
    async def baucua(self, ctx):
        for room in self.store.list_all("baucua_rooms"):
            if room.get("status") == "open" \
                    and room.get("channel_id") == ctx.channel.id \
                    and time.time() < room["deadline"]:
                left = max(0, int(room["deadline"] - time.time()))
                return await ctx.send(
                    f"{self.em('yan12_cua', ctx.guild)} Phòng bầu cua đang mở rồi, còn **{left} giây** "
                    "để cược ở tin phía trên nhé.", ephemeral=True)
        if ctx.interaction:
            await ctx.defer()
        room_id = uuid.uuid4().hex[:10]
        room = {"channel_id": ctx.channel.id, "status": "open",
                "deadline": time.time() + gl.BAUCUA_SECONDS, "bets": []}
        self.store.put("baucua_rooms", room_id, room)
        msg = await ctx.send(embed=self.baucua_embed(room, ctx.guild),
                             view=BauCuaView(self, ctx.guild))
        countdown = await ctx.send(f"Đếm ngược: {gl.BAUCUA_SECONDS} giây")
        dice_msg = await ctx.send(self._baucua_shake(ctx.guild))
        room.update(message_id=msg.id, countdown_id=countdown.id,
                    dice_id=dice_msg.id)
        self.store.put("baucua_rooms", room_id, room)
        self._schedule(f"bc:{room_id}", self._baucua_countdown(room_id))

    def baucua_embed(self, room, guild=None, locked=False):
        if locked:
            return discord.Embed(
                title=f"{self.em('yan12_cua', guild)} Bầu Cua Inky · Đã khóa cược",
                description="Đã hết thời gian đặt cược. Đang lắc bầu cua...",
                color=discord.Color.from_rgb(196, 181, 253))
        return discord.Embed(
            title=f"{self.em('yan12_cua', guild)} Bầu Cua Inky ✿ Nhà cái Việt Nam",
            description=(
                "Chọn **Nai, Bầu, Gà, Cá, Cua, Tôm** để đặt cược.\n"
                "Sau khi chọn, nhập số gold bạn muốn cược (tối đa "
                f"{gl.BAUCUA_MAX_BET:,} {self.gold(guild)}).\n"
                "• Nếu bot đứng, hãy sử dụng lại lệnh (không cược) để "
                "tiếp tục ván chơi\n"
                "**Lưu ý:** Không spam bấm nút để tránh lập form làm "
                "độn tiền cược!\n"
                "Trò chơi sẽ bắt đầu ngay lập tức và đếm ngược "
                "**30 giây**."),
            color=BLUE)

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

    async def _baucua_countdown(self, room_id):
        room = self.store.get("baucua_rooms", room_id)
        if not room or room.get("status") != "open":
            return
        countdown_msg = None

        async def tick(mark):
            # Chỉ sửa tin đếm ngược; tin 3 GIF bầu cua chạy giữ nguyên.
            nonlocal countdown_msg
            current = self.store.get("baucua_rooms", room_id)
            if not current or current.get("status") != "open":
                return False
            channel = self.bot.get_channel(current["channel_id"])
            if not channel or not current.get("countdown_id"):
                return True
            try:
                if countdown_msg is None:
                    countdown_msg = await channel.fetch_message(
                        current["countdown_id"])
                await countdown_msg.edit(
                    content=f"Đếm ngược: {mark} giây")
            except discord.HTTPException:
                countdown_msg = None  # bỏ nhịp này, mốc sau thử lại
            return True

        # 5 giây/mốc tới 15, rồi 10, 9, ..., 1 từng giây.
        await util.countdown_ticks(room["deadline"], gl.BAUCUA_SECONDS,
                                   tick)
        room = self.store.get("baucua_rooms", room_id)
        if not room or room.get("status") != "open":
            return
        wait = room["deadline"] - time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        await self._baucua_roll(room_id)

    async def _baucua_roll(self, room_id):
        room = self.store.get("baucua_rooms", room_id)
        if not room or room.get("status") != "open":
            return
        room["status"] = "locked"
        self.store.put("baucua_rooms", room_id, room)
        channel = self.bot.get_channel(room["channel_id"])
        if channel is None:
            return
        if room.get("message_id"):
            try:
                msg = await channel.fetch_message(room["message_id"])
                await msg.edit(
                    embed=self.baucua_embed(room, channel.guild, locked=True),
                    view=BauCuaView(self, channel.guild, disabled=True))
            except discord.HTTPException:
                pass
        if room.get("countdown_id"):
            try:
                cd = await channel.fetch_message(room["countdown_id"])
                await cd.delete()
            except discord.HTTPException:
                pass
        loading = None
        if room.get("dice_id"):
            try:
                loading = await channel.fetch_message(room["dice_id"])
            except discord.HTTPException:
                loading = None
        if loading is None:
            loading = await channel.send(
                self._baucua_shake(channel.guild))
        await asyncio.sleep(1)
        dice = [random.choice(gl.BAUCUA) for _ in range(3)]
        faces = [self.em("yan12_" + d, channel.guild) for d in dice]
        result = self.baucua_result(room, dice, channel.guild)
        roll = self.em("yan14_baucua_roll", channel.guild)
        frames = util.reveal_frames(faces, roll)
        if await util.reveal_steps(loading, frames):
            # Tổng kết reply vào tin embed phòng bầu cua ở trên.
            await send_room_summary(
                channel, room.get("message_id"),
                "\n".join(result.split("\n")[1:]))
        else:
            try:
                await loading.delete()
            except discord.HTTPException:
                pass
            await send_room_summary(channel, room.get("message_id"),
                                    result)
        self.store.delete("baucua_rooms", room_id)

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
            user = self._user(bet["user_id"])
            payout = gl.baucua_payout(bet["choice"], bet["amount"], dice)
            if payout:
                nk.add_gold(user, payout)
                self._save(user)
            row = per_user.setdefault(bet["user_id"], {"net": 0, "d": []})
            row["net"] += payout - bet["amount"]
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
        reels, mult = gl.slot_spin()
        payout = amount * mult
        if payout:
            nk.add_gold(user, payout)
        self._save(user)
        icons = " | ".join(self.em(f"yan5_{s}", ctx.guild)
                            if s != "seven" else "7️⃣" for s in reels)
        result = (f"{self.em('yan5_trophy', ctx.guild)} Thắng "
                  f"**+{payout - amount:,}** {self.gold(ctx.guild)} "
                  f"(x{mult})" if mult else
                  f"{self.em('yan10_cross', ctx.guild)} Toạch **{amount:,}** "
                  f"{self.gold(ctx.guild)}")
        await ctx.send(embed=embed(
            f"{self.em('yan5_star', ctx.guild)} Slot Inky",
            f"{self.em('yan5_star', ctx.guild)} {icons}\n{ctx.author.mention} cược **{amount:,}** "
            f"{self.gold(ctx.guild)}\n{result}\nSố dư: "
            f"**{nk.gold_of(user):,}** Gold"))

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

    @commands.hybrid_command(name="txx", description="Đoán tổng 3 xúc xắc")
    async def txx(self, ctx, so: int, cuoc: int):
        if not 3 <= so <= 18:
            return await ctx.send("Đoán số từ 3 đến 18: `iy txx 11 1000`")
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        dice, won = gl.txx_roll(so)
        if won:
            nk.add_gold(user, amount * 11)
        self._save(user)
        faces = " ".join(self.em(f"yan12_dice{d}", ctx.guild) for d in dice)
        await ctx.send(
            f"{self.em('yan5_dice', ctx.guild)} {faces} = **{sum(dice)}** "
            f"(cậu đoán {so})\n{ctx.author.mention} "
            + (f"trúng! Thắng **+{amount * 10:,}** {self.gold(ctx.guild)}"
               if won else
               f"toạch **{amount:,}** {self.gold(ctx.guild)}")
            + f" • Số dư **{nk.gold_of(user):,}** Gold")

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
                title="🤖 Xù Xì Cược 1vs1 Với Bot Inky",
                description=(
                    f"{ctx.author.mention} đang thách đấu Xù Xì với Bot "
                    f"Inky!\n💰 Mức cược: **{cuoc:,}** "
                    f"{self.gold(ctx.guild)}\n🔒 Chế độ 1vs1: Chỉ người "
                    "gọi lệnh mới được tham gia!\n👉 Hãy chọn Búa, Kéo "
                    "hoặc Bao trong vòng 30 giây:"),
                color=YELLOW)
            view = XuxiView(self, ctx.author.id, cuoc)
        else:
            e = discord.Embed(
                title="🤖 Xù Xì Đấu Người",
                description=(
                    f"{ctx.author.mention} thách đấu kéo búa bao!\n"
                    "Người thách chọn trước, người khác bấm chọn sau "
                    "để phân thắng thua (không cược)."),
                color=YELLOW)
            view = XuxiView(self, ctx.author.id, 0)
        view.message = await ctx.send(embed=e, view=view)

    async def xuxi_pick(self, interaction, view, choice):
        uid = interaction.user.id
        if view.bet:
            if uid != view.owner:
                return await interaction.response.send_message(
                    "Ván cược này chỉ người gọi lệnh được chọn.",
                    ephemeral=True)
            if view.done:
                return await interaction.response.send_message(
                    "Ván kết thúc rồi.", ephemeral=True)
            view.done = True
            bot_choice = random.choice(gl.XUXI)
            outcome = gl.xuxi_outcome(choice, bot_choice)
            payout = gl.xuxi_payout(view.bet, outcome)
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
                          f"**{view.bet:,}** {self.gold(interaction.guild)} "
                          "đã cược.")
                color = RED
            e = discord.Embed(
                title="KẾT QUẢ XÙ XÌ 1vs1 VỚI BOT",
                description=(
                    f"<@{uid}> chọn: {gl.XUXI_EMOJI[choice]} "
                    f"**{gl.XUXI_LABELS[choice]}**\n"
                    f"Inky chọn: {gl.XUXI_EMOJI[bot_choice]} "
                    f"**{gl.XUXI_LABELS[bot_choice]}**\n"
                    f"Mức cược: **{view.bet:,}**\n{result}"),
                color=color)
            e.set_footer(text="Xù Xì 1vs1 với Bot")
            for child in view.children:
                child.disabled = True
            view.stop()
            return await interaction.response.edit_message(embed=e,
                                                           view=view)
        # Đấu người không cược: chủ phòng chọn trước, người khác chọn sau.
        if view.first is None:
            if uid != view.owner:
                return await interaction.response.send_message(
                    "Người thách đấu chọn trước đã.", ephemeral=True)
            view.first = choice
            return await interaction.response.send_message(
                f"Đã chọn {gl.XUXI_LABELS[choice]} (giấu). "
                "Chờ đối thủ bấm chọn!", ephemeral=True)
        if uid == view.owner:
            return await interaction.response.send_message(
                "Cậu chọn rồi, chờ đối thủ.", ephemeral=True)
        if view.done:
            return await interaction.response.send_message(
                "Ván kết thúc rồi.", ephemeral=True)
        view.done = True
        outcome = gl.xuxi_outcome(view.first, choice)
        if outcome == "draw":
            text = "🤝 Hòa nhau!"
        elif outcome == "win":
            text = f"🏆 <@{view.owner}> thắng!"
        else:
            text = f"🏆 <@{uid}> thắng!"
        e = discord.Embed(
            title="KẾT QUẢ XÙ XÌ ĐẤU NGƯỜI",
            description=(
                f"<@{view.owner}> chọn: {gl.XUXI_EMOJI[view.first]} "
                f"**{gl.XUXI_LABELS[view.first]}**\n"
                f"<@{uid}> chọn: {gl.XUXI_EMOJI[choice]} "
                f"**{gl.XUXI_LABELS[choice]}**\n{text}"),
            color=GREEN if outcome != "draw" else YELLOW)
        for child in view.children:
            child.disabled = True
        view.stop()
        await interaction.response.edit_message(embed=e, view=view)

    # -- Blackjack -------------------------------------------------------------------
    @commands.hybrid_command(
        name="bj", aliases=["blackjack"],
        description="Blackjack cược Gold: Hit/Stand đấu dealer")
    @discord.app_commands.describe(cuoc="Số Gold cược (tối đa 250,000)")
    async def bj(self, ctx, cuoc: int):
        if cuoc > gl.BJ_MAX_BET:
            return await ctx.send(
                f"Cược Blackjack tối đa {gl.BJ_MAX_BET:,} Gold thôi.")
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        self._save(user)  # giữ cược ngay, tránh cược chồng số dư
        game = gl.bj_new(amount)
        view = BlackjackView(self, ctx.author.id, game)
        # Blackjack tự nhiên (hoặc dealer blackjack) chốt luôn không chờ nút.
        if gl.bj_is_blackjack(game["player"]) \
                or gl.bj_is_blackjack(game["dealer"]):
            view.message = await ctx.send(
                embed=self.bj_embed(ctx.author.id, game, ctx.guild,
                                    reveal=True),
                view=None)
            return await self.bj_finish(view, message=view.message,
                                        already_shown=True)
        view.message = await ctx.send(
            embed=self.bj_embed(ctx.author.id, game, ctx.guild), view=view)

    def bj_embed(self, uid, game, guild=None, reveal=False, result=None):
        dealer, player = game["dealer"], game["player"]
        if reveal:
            dealer_text = (f"{' '.join(dealer)} — tổng "
                           f"**{gl.bj_value(dealer)}**")
        else:
            dealer_text = f"🂠 {dealer[1]} — tổng **?** (1 lá úp)"
        desc = (f"🎩 **Dealer:** {dealer_text}\n"
                f"🃏 **<@{uid}>:** {' '.join(player)} — tổng "
                f"**{gl.bj_value(player)}**\n"
                f"💰 Cược giữ: **{game['bet']:,}** {self.gold(guild)}")
        if result:
            desc += f"\n\n{result}"
        elif not reveal:
            desc += "\nRút thêm (Hit) hay dằn bài (Stand)? 60 giây."
        e = discord.Embed(title="🂡 Blackjack Inky", description=desc,
                          color=GREEN if result and "Thắng" in result
                          else RED if result and "Thua" in result else BLUE)
        e.set_footer(text="Thắng nhận x2 • Blackjack x2.5 • Hòa hoàn vốn "
                          "• Dealer rút tới >= 17")
        return e

    async def bj_action(self, interaction, view, action):
        if interaction.user.id != view.owner:
            return await interaction.response.send_message(
                "Ván Blackjack này của người khác.", ephemeral=True)
        game = view.game
        if game["done"]:
            return await interaction.response.send_message(
                "Ván kết thúc rồi.", ephemeral=True)
        if action == "hit":
            state = gl.bj_hit(game)
            if state == "ok":
                return await interaction.response.edit_message(
                    embed=self.bj_embed(view.owner, game,
                                        interaction.guild),
                    view=view)
            # Bust hoặc đúng 21: chốt ván luôn.
            view.message = interaction.message
            await interaction.response.defer()
            return await self.bj_finish(view, message=interaction.message)
        view.message = interaction.message
        await interaction.response.defer()
        await self.bj_finish(view, message=interaction.message)

    async def bj_finish(self, view, message=None, already_shown=False):
        game = view.game
        if game["done"]:
            return
        game["done"] = True
        view.stop()
        if gl.bj_value(game["player"]) <= 21 \
                and not gl.bj_is_blackjack(game["player"]):
            gl.bj_dealer_play(game)
        outcome = gl.bj_outcome(game)
        game["outcome"] = outcome
        payout = gl.bj_payout(game["bet"], outcome)
        user = self._user(view.owner)
        if payout:
            nk.add_gold(user, payout)
        self._save(user)
        gold = self.gold(message.guild if message else None)
        if outcome == "blackjack":
            result = (f"🂡 **Blackjack!** Thắng nhận **{payout:,}** {gold} "
                      f"(lời +{payout - game['bet']:,}).")
        elif outcome == "win":
            result = (f"🏆 **Thắng!** Nhận **{payout:,}** {gold} "
                      f"(lời +{payout - game['bet']:,}).")
        elif outcome == "push":
            result = f"🤝 **Hòa!** Hoàn lại cược **{payout:,}** {gold}."
        else:
            bust = " Quắc quá 21!" if gl.bj_value(game["player"]) > 21 \
                else ""
            result = (f"💀 **Thua!**{bust} Mất **{game['bet']:,}** {gold}.")
        result += f" Số dư: **{nk.gold_of(user):,}** Gold."
        if message is not None:
            try:
                await message.edit(
                    embed=self.bj_embed(view.owner, game, message.guild,
                                        reveal=True, result=result),
                    view=None)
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

    def ek_lobby_embed(self, lobby, guild=None):
        players = "\n".join(
            f"{i + 1}. <@{uid}>" + (" [Chủ phòng]" if uid == lobby["host"]
                                    else "")
            for i, uid in enumerate(lobby["players"]))
        e = discord.Embed(
            title="💣 PHÒNG CHỜ MÈO NỔ (EXPLODING KITTENS)",
            description=(
                "Chào mừng đến với phòng chờ Mèo Nổ! Người chơi hiện tại "
                f"({len(lobby['players'])}/{gl.EK_MAX}):\n{players}\n"
                f"(Yêu cầu tối thiểu {gl.EK_MIN} người, hỗ trợ tối đa "
                f"{gl.EK_MAX} người chơi)\n"
                "Phòng sẽ tự đóng sau 2 phút nếu không bắt đầu."),
            color=ORANGE)
        e.set_footer(text="Phòng tự đóng sau 2 phút • Mèo Nổ")
        return e

    def _ek_name(self, guild, uid):
        member = guild.get_member(uid) if guild else None
        return member.display_name if member else str(uid)

    def ek_embed(self, channel_id, guild=None, stopped=False):
        """Bàn Mèo Nổ: 1 embed sửa tại chỗ mỗi lượt/hành động."""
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
        discard = state["discard"]
        top = gl.EK_CARDS[discard[-1]] if discard else "trống"
        lines = [
            f"🃏 Bộ bài còn **{len(state['deck'])}** lá • "
            f"Hướng vòng ↻ theo thứ tự dưới • "
            f"Chồng bỏ **{len(discard)}** lá (trên cùng: {top})",
        ]
        if winner is None and not stopped:
            lines.append(
                f"🎯 <@{current}> còn phải rút **{state['turns_left']}** "
                f"lượt (60 giây/lượt, hết giờ tự rút).")
        pending = state.get("pending")
        if pending and winner is None and not stopped:
            lines.append(
                f"⏳ Chờ Nope ({gl.EK_NOPE_SECONDS}s): <@{pending['actor']}> "
                f"đánh **{gl.EK_CARDS[pending['card']]}**"
                + (" x2 combo" if pending["combo"] else "")
                + (f" → <@{pending['target']}>" if pending["target"]
                   else "")
                + (f" • đã Nope x{pending['nopes']}" if pending["nopes"]
                   else "")
                + " — ai có lá Chặn bấm **Nope**!")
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
        lines.append("\n".join(roster))
        if state.get("log"):
            lines.append("📜 **Gần đây:**\n"
                         + "\n".join(f"• {entry}"
                                     for entry in state["log"][-5:]))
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
            lines.append(
                f"🎉 <@{winner}> là người sống sót cuối cùng và "
                f"CHIẾN THẮNG! (không thưởng Gold)\n"
                f"⏱️ Thời gian ván: {duration // 60}p{duration % 60:02d}s\n"
                "📊 **Thống kê:**\n" + "\n".join(stats))
            if len(state["players"]) == 2 and (
                    state.get("surrendered") or state.get("afk")):
                lines.append("🛡️ Ván 1v1 đầu hàng/AFK: không thưởng, "
                             "chỉ ghi thống kê (anti-abuse).")
        e = discord.Embed(title=title, description="\n\n".join(lines),
                          color=ORANGE)
        e.set_footer(text="Xem bài/Đánh bài là riêng tư • Bỏ cuộc phạt "
                          "2,000 Gold + cấm 5 phút • nmn stop dừng khẩn")
        return e

    async def _ek_begin(self, channel, players, host=None):
        state = gl.ek_new(players)
        state["host"] = host if host is not None else players[0]
        state["channel_id"] = channel.id
        self._ek[channel.id] = state
        msg = await channel.send(
            embed=self.ek_embed(channel.id, channel.guild),
            view=EkView(self, channel.id, state))
        state["message_id"] = msg.id
        self._ek_schedule_turn(channel.id)

    async def _ek_edit_board(self, channel, state, stopped=False):
        """Sửa embed bàn tại chỗ; tin bị xóa thì gửi bàn mới."""
        view = None if (stopped or state.get("winner") is not None) \
            else EkView(self, channel.id, state)
        embed = self.ek_embed(channel.id, channel.guild, stopped=stopped) \
            if channel.id in self._ek else None
        if embed is None:  # dừng khẩn: state đã gỡ khỏi _ek
            self._ek[channel.id] = state
            embed = self.ek_embed(channel.id, channel.guild, stopped=True)
            self._ek.pop(channel.id, None)
        try:
            msg = await channel.fetch_message(state["message_id"])
            await msg.edit(content=None, embed=embed, view=view)
        except (discord.HTTPException, KeyError):
            msg = await channel.send(embed=embed, view=view)
            state["message_id"] = msg.id

    def _ek_schedule_turn(self, channel_id):
        state = self._ek.get(channel_id)
        if not state or state.get("winner") is not None:
            return
        state["turn_token"] = state.get("turn_token", 0) + 1
        self._schedule(f"ekturn:{channel_id}",
                       self._ek_turn_timeout(channel_id,
                                             state["turn_token"]))

    async def _ek_turn_timeout(self, channel_id, token):
        await asyncio.sleep(gl.EK_TURN_SECONDS)
        state = self._ek.get(channel_id)
        if not state or state.get("turn_token") != token \
                or state.get("winner") is not None or state.get("pending"):
            return
        channel = self.bot.get_channel(channel_id)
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

    def _ek_schedule_nope(self, channel_id, delay=None):
        state = self._ek.get(channel_id)
        if not state or not state.get("pending"):
            return
        state["nope_token"] = state.get("nope_token", 0) + 1
        self._schedule(
            f"eknope:{channel_id}",
            self._ek_nope_timeout(channel_id, state["nope_token"],
                                  delay or gl.EK_NOPE_SECONDS))

    async def _ek_nope_timeout(self, channel_id, token, delay):
        await asyncio.sleep(delay)
        state = self._ek.get(channel_id)
        if not state or state.get("nope_token") != token \
                or not state.get("pending"):
            return
        channel = self.bot.get_channel(channel_id)
        if channel is None:
            return
        event = gl.ek_resolve_pending(state)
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
        view = None if state.get("winner") is not None \
            else EkView(self, interaction.channel.id, state)
        await interaction.response.edit_message(
            content=None,
            embed=self.ek_embed(interaction.channel.id, interaction.guild),
            view=view)
        if state.get("winner") is not None:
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
        state = self._ek.get(channel_id)
        if not state:
            return await interaction.response.send_message(
                "Ván Mèo Nổ kết thúc rồi.", ephemeral=True)
        uid = interaction.user.id
        if action == "hand":
            if uid not in state["players"]:
                return await interaction.response.send_message(
                    "Cậu không ở trong ván này.", ephemeral=True)
            return await interaction.response.send_message(
                f"🎴 Bài của cậu: {self._ek_hand_text(state, uid)}\n"
                "Bấm **Đánh bài** để chọn lá (combo 2 mèo giống nhau "
                "cướp lá, Favor xin lá).", ephemeral=True)
        if action == "play":
            if gl.ek_current(state) != uid:
                return await interaction.response.send_message(
                    "Chưa tới lượt cậu.", ephemeral=True)
            if state.get("pending"):
                return await interaction.response.send_message(
                    "Đang chờ Nope cho lá trước.", ephemeral=True)
            view = EkPlayView(self, channel_id, uid, state)
            if not view.children:
                return await interaction.response.send_message(
                    "Cậu không có lá nào đánh được, rút bài thôi.",
                    ephemeral=True)
            return await interaction.response.send_message(
                f"🎴 Bài của cậu: {self._ek_hand_text(state, uid)}\n"
                "Chọn lá muốn đánh:", view=view, ephemeral=True)
        if action == "nope":
            error = gl.ek_nope(state, uid)
            if error:
                return await interaction.response.send_message(
                    error, ephemeral=True)
            # Chồng Nope thì mở thêm cửa sổ ngắn cho người khác chặn tiếp.
            self._ek_schedule_nope(channel_id, delay=5)
            return await self._ek_refresh(interaction)
        if action == "surrender":
            if uid not in state["alive"]:
                return await interaction.response.send_message(
                    "Cậu không còn trong ván.", ephemeral=True)
            return await interaction.response.send_message(
                f"🏳️ Bỏ cuộc bị phạt **{gl.EK_SURRENDER_PENALTY:,}** "
                f"{self.gold(interaction.guild)} và cấm chơi Mèo Nổ "
                "5 phút. Chắc chưa?",
                view=EkSurrenderView(self, channel_id, uid),
                ephemeral=True)
        if action == "draw":
            error, event = gl.ek_draw(state, uid)
            if error:
                return await interaction.response.send_message(
                    error, ephemeral=True)
            return await self._ek_refresh(interaction)
        return await interaction.response.send_message(
            "Nút này cũ rồi, bấm **Đánh bài** chọn lá nhé.", ephemeral=True)

    async def ek_play_card(self, interaction, card, target=None):
        """Đánh lá từ menu ephemeral -> tuyên bố + mở cửa sổ Nope."""
        channel_id = interaction.channel.id
        state = self._ek.get(channel_id)
        if not state:
            return await interaction.response.send_message(
                "Ván Mèo Nổ kết thúc rồi.", ephemeral=True)
        error = gl.ek_declare(state, interaction.user.id, card,
                              target=target)
        if error:
            return await interaction.response.send_message(
                error, ephemeral=True)
        await interaction.response.send_message(
            f"Đã đánh **{gl.EK_CARDS[card]}**"
            + (" x2 combo" if card in gl.EK_CATS else "")
            + f", chờ Nope {gl.EK_NOPE_SECONDS} giây...",
            ephemeral=True)
        channel = interaction.channel
        await self._ek_edit_board(channel, state)
        self._ek_schedule_nope(channel_id)

    async def ek_surrender_confirm(self, interaction):
        channel_id = interaction.channel.id
        state = self._ek.get(channel_id)
        uid = interaction.user.id
        if not state or uid not in state["alive"]:
            return await interaction.response.send_message(
                "Ván không còn hoặc cậu đã bị loại.", ephemeral=True)
        error = gl.ek_surrender(state, uid)
        if error:
            return await interaction.response.send_message(
                error, ephemeral=True)
        user = self._user(uid)
        before = nk.gold_of(user)
        nk.add_gold(user, -gl.EK_SURRENDER_PENALTY)
        user["ek_ban_until"] = time.time() + gl.EK_BAN_SECONDS
        self._save(user)
        paid = before - nk.gold_of(user)
        await interaction.response.send_message(
            f"🏳️ Đã bỏ cuộc: phạt **{paid:,}** "
            f"{self.gold(interaction.guild)}, cấm Mèo Nổ 5 phút.",
            ephemeral=True)
        await self._ek_after_action(interaction.channel, state)

    # -- Farm -------------------------------------------------------------------
    def _grow_text(self, seconds):
        if seconds >= 3600:
            return f"{seconds // 3600}h" + (f"{seconds % 3600 // 60}p" if seconds % 3600 else "")
        return f"{max(1, seconds // 60)} phút"

    def farm_embed(self, user, author, guild=None):
        farm = gl.farm_of(user)
        now = time.time()
        tickets = int(user.get("ticket_neko", user.get("tickets", 0)) or 0)
        lines = ["Sử dụng các nút bên dưới để tương tác với nông trại của bạn!",
                 f"{self.gold(guild)} **{nk.gold_of(user):,}** • "
                 f"{self.em('yan12_ticket', guild)} **{tickets}** ticket",
                 f"Số ô đất hiện tại: **{len(farm['plots'])}/{farm['land']}**",
                 "**Khu vườn:**"]
        for i in range(int(farm["land"])):
            if i < len(farm["plots"]):
                plot = farm["plots"][i]
                crop = gl.CROPS[plot["crop"]]
                left = int(plot["ready"] - now)
                state = ("chín rồi, bấm Thu hoạch" if left <= 0 else
                         f"Đang lớn ({self._grow_text(left)} nữa)")
                lines.append(f"Ô [{i + 1}]: 🌱 {state} - {crop['label']}")
            else:
                lines.append(f"Ô [{i + 1}]: 🟫 Đất trống")
        seeds = ", ".join(f"{gl.CROPS[c]['label']} x{q}"
                          for c, q in farm["seeds"].items() if q and c in gl.CROPS)
        crops = ", ".join(f"{gl.CROPS[c]['label']} x{q}"
                          for c, q in farm["crops"].items() if q and c in gl.CROPS)
        lines.append(f"**Kho hạt giống:** {seeds or '(trống)'}")
        lines.append(f"**Kho nông sản:** {crops or '(trống)'} "
                     "(`iy farm sell` bán hết)")
        e = discord.Embed(
            title=f"🌾 Nông trại của {author.display_name}",
            description="\n".join(lines), color=GREEN)
        e.set_footer(text="Thu hoạch trước khi cây héo • Shop đổi mới mỗi giờ")
        return e

    @commands.hybrid_group(name="farm", description="Trồng trọt kiếm Gold",
                           invoke_without_command=True)
    async def farm(self, ctx):
        user = self._user(ctx.author.id)
        gl.farm_shop(user, time.time())  # sinh shop giờ này nếu chưa có
        self._save(user)
        await ctx.send(embed=self.farm_embed(user, ctx.author, ctx.guild),
                       view=FarmView(self, ctx.author.id, user))

    def farm_shop_embed(self, user, guild=None):
        items = gl.farm_shop(user, time.time())
        lines = ["Gõ `iy farm buy <1-4> <số_lượng>` để mua. Shop sẽ đổi "
                 f"mới mỗi giờ, hoặc bấm Refresh ({gl.FARM_REFRESH_COST:,} gold)."]
        for i, item in enumerate(items, 1):
            crop = gl.CROPS[item["key"]]
            lines.append(
                f"**[{i}] {crop['label']}** còn **{item['stock']}** hạt • "
                f"Giá **{item['price']:,}** {self.gold(guild)} • "
                f"Lớn {self._grow_text(crop['grow'])} • "
                f"Bán {crop['sell']:,}/cái x{crop['yield']}")
        e = discord.Embed(title="🏪 Cửa hàng Nông Nghiệp",
                          description="\n".join(lines), color=GREEN)
        return e

    @farm.command(name="shop", description="Shop hạt đổi mới mỗi giờ")
    async def farm_shop(self, ctx):
        user = self._user(ctx.author.id)
        gl.farm_shop(user, time.time())
        self._save(user)
        await ctx.send(embed=self.farm_shop_embed(user, ctx.guild),
                       view=FarmShopView(self, ctx.author.id))

    async def farm_shop_action(self, interaction, action, slot=None, qty=1):
        """Nút/modal shop: mua theo ô, refresh 10k. Chỉ chủ shop bấm."""
        uid = interaction.user.id
        user = self._user(uid)
        if action == "refresh":
            if nk.gold_of(user) < gl.FARM_REFRESH_COST:
                return await interaction.response.send_message(
                    f"Refresh shop cần {gl.FARM_REFRESH_COST:,} Gold, cậu "
                    f"có {nk.gold_of(user):,}.", ephemeral=True)
            nk.add_gold(user, -gl.FARM_REFRESH_COST)
            farm = gl.farm_of(user)
            farm["shop_refreshes"] = int(farm.get("shop_refreshes", 0)) + 1
            gl.farm_shop(user, time.time(), rng=random, refresh=True)
            self._save(user)
            return await interaction.response.edit_message(
                embed=self.farm_shop_embed(user, interaction.guild),
                view=FarmShopView(self, uid))
        error = gl.farm_shop_buy(user, slot, qty, time.time())
        if error:
            return await interaction.response.send_message(
                error, ephemeral=True)
        self._save(user)
        items = gl.farm_shop(user, time.time())
        item = items[int(slot) - 1] if str(slot).isdigit() else \
            next(i for i in items if i["key"] == slot)
        await interaction.response.edit_message(
            embed=self.farm_shop_embed(user, interaction.guild),
            view=FarmShopView(self, uid))
        await interaction.followup.send(
            f"{self.em('yan10_tick', interaction.guild)} Đã mua "
            f"**{qty} hạt {gl.CROPS[item['key']]['label']}**. "
            f"Trồng: `iy farm plant {item['key']}`", ephemeral=True)

    @farm.command(name="buy", description="Mua hạt ở shop giờ này (1-4)")
    async def farm_buy(self, ctx, hat: str, soluong: int = 1):
        user = self._user(ctx.author.id)
        error = gl.farm_shop_buy(user, hat, soluong, time.time())
        if error:
            return await ctx.send(error)
        self._save(user)
        items = gl.farm_shop(user, time.time())
        item = items[int(hat) - 1] if hat.isdigit() else \
            next(i for i in items if i["key"] == hat)
        await ctx.send(f"{self.em('yan5_seedling', ctx.guild)} Đã mua "
                       f"**{soluong} hạt {gl.CROPS[item['key']]['label']}** "
                       f"(-{item['price'] * soluong:,} Gold). "
                       f"Trồng: `iy farm plant {item['key']}`")

    @farm.command(name="plant", description="Trồng hạt xuống ô đất")
    async def farm_plant(self, ctx, hat: str):
        user = self._user(ctx.author.id)
        error = gl.plant(user, hat, time.time())
        if error:
            return await ctx.send(error)
        self._save(user)
        await ctx.send(f"{self.em('yan10_tick', ctx.guild)} Đã trồng "
                       f"**{gl.CROPS[hat]['label']}**! Chín sau "
                       f"{self._grow_text(gl.CROPS[hat]['grow'])}.")

    async def farm_button(self, interaction, action, value=None):
        """Nút trên embed nông trại: trồng select/thu hoạch/nhổ/mua đất."""
        uid = interaction.user.id
        user = self._user(uid)
        farm = gl.farm_of(user)
        if action == "plant_menu":
            seeds = [(c, q) for c, q in farm["seeds"].items()
                     if q and c in gl.CROPS]
            if not seeds:
                return await interaction.response.send_message(
                    f"{self.em('yan10_cross', interaction.guild)} Bạn "
                    "không có hạt giống nào! Dùng `iy farm shop` để mua.",
                    ephemeral=True)
            if len(farm["plots"]) >= int(farm["land"]):
                return await interaction.response.send_message(
                    "Hết ô đất trống rồi.", ephemeral=True)
            return await interaction.response.send_message(
                "Chọn hạt giống để trồng...",
                view=FarmPlantView(self, uid, seeds), ephemeral=True)
        if action == "plant":
            error = gl.plant(user, value, time.time())
            if error:
                return await interaction.response.send_message(
                    error, ephemeral=True)
            self._save(user)
            await interaction.response.edit_message(
                content=f"{self.em('yan10_tick', interaction.guild)} "
                        f"Đã trồng {gl.CROPS[value]['label']}!",
                view=None)
            return await interaction.followup.send(
                embed=self.farm_embed(user, interaction.user,
                                      interaction.guild),
                view=FarmView(self, uid, user), ephemeral=True)
        if action == "harvest":
            got = gl.harvest(user, time.time())
            if not got:
                return await interaction.response.send_message(
                    "Chưa có cây nào chín.", ephemeral=True)
            self._save(user)
            text = ", ".join(f"{gl.CROPS[c]['label']} x{q}"
                             for c, q in got.items())
            await interaction.response.edit_message(
                embed=self.farm_embed(user, interaction.user,
                                      interaction.guild),
                view=FarmView(self, uid, user))
            return await interaction.followup.send(
                f"🌾 Thu hoạch: **{text}**. Bán: `iy farm sell`",
                ephemeral=True)
        if action == "uproot_menu":
            if not farm["plots"]:
                return await interaction.response.send_message(
                    "Chưa trồng cây nào để nhổ.", ephemeral=True)
            return await interaction.response.send_message(
                "Chọn ô cây muốn nhổ (không hoàn hạt):",
                view=FarmUprootView(self, uid, farm["plots"]),
                ephemeral=True)
        if action == "uproot":
            crop = gl.uproot(user, int(value))
            if crop is None:
                return await interaction.response.send_message(
                    "Ô này không có cây.", ephemeral=True)
            self._save(user)
            await interaction.response.edit_message(
                content=f"Đã nhổ **{gl.CROPS[crop]['label']}**.",
                view=None)
            return await interaction.followup.send(
                embed=self.farm_embed(user, interaction.user,
                                      interaction.guild),
                view=FarmView(self, uid, user), ephemeral=True)
        if action == "land":
            error = gl.buy_land_ticket(user)
            if error:
                return await interaction.response.send_message(
                    error, ephemeral=True)
            self._save(user)
            await interaction.response.edit_message(
                embed=self.farm_embed(user, interaction.user,
                                      interaction.guild),
                view=FarmView(self, uid, user))
            return await interaction.followup.send(
                f"{self.em('yan10_tick', interaction.guild)} Đã mua đất "
                f"bằng 1 ticket, giờ có **{farm['land']} ô**.",
                ephemeral=True)

    @farm.command(name="harvest", description="Thu hoạch cây đã chín")
    async def farm_harvest(self, ctx):
        user = self._user(ctx.author.id)
        got = gl.harvest(user, time.time())
        if not got:
            return await ctx.send("Chưa có cây nào chín.")
        self._save(user)
        text = ", ".join(f"{gl.CROPS[c]['label']} x{q}"
                         for c, q in got.items())
        await ctx.send(f"🌾 Thu hoạch: **{text}**. Bán: `iy farm sell`")

    @farm.command(name="uproot", description="Nhổ cây ở ô số mấy")
    async def farm_uproot(self, ctx, o: int = 1):
        user = self._user(ctx.author.id)
        crop = gl.uproot(user, o - 1)
        if crop is None:
            return await ctx.send("Ô này không có cây. Xem `iy farm`.")
        self._save(user)
        await ctx.send(f"Đã nhổ **{gl.CROPS[crop]['label']}** ở ô {o}.")

    @farm.command(name="sell", description="Bán hết nông sản")
    async def farm_sell(self, ctx):
        user = self._user(ctx.author.id)
        total = gl.sell_crops(user)
        if not total:
            return await ctx.send("Không có nông sản để bán.")
        self._save(user)
        await ctx.send(f"{self.em('yan12_bag', ctx.guild)} Bán nông sản "
                       f"được **+{total:,}** {self.gold(ctx.guild)}. "
                       f"Số dư **{nk.gold_of(user):,}** Gold.")

    @farm.command(name="land", description="Mua thêm ô đất bằng 1 ticket")
    async def farm_land(self, ctx):
        user = self._user(ctx.author.id)
        error = gl.buy_land_ticket(user)
        if error:
            return await ctx.send(error)
        self._save(user)
        farm = gl.farm_of(user)
        await ctx.send(f"{self.em('yan10_tick', ctx.guild)} Đã mua đất "
                       f"bằng 1 ticket, giờ có **{farm['land']} ô**.")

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

    @fish.command(name="bag", description="Xem túi cá")
    async def fish_bag(self, ctx):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
        lines = [f"{self.em('yan5_fish', ctx.guild)} {gl.FISH[k]['label']} "
                 f"x{q} — bán {gl.FISH[k]['sell']:,}/con, sức mạnh "
                 f"{gl.FISH[k]['power']}"
                 for k, q in data["bag"].items() if q]
        lines.append(f"Cần: **{gl.RODS[data['rod']]['label']}** • "
                     f"Autosell: **{'bật' if data.get('autosell') else 'tắt'}**"
                     " (`iy fish autosell`)")
        lines.append("`iy fish sell` bán hết • `iy army add ca_chep` "
                     "cho vào đội")
        await ctx.send(embed=embed(
            f"{self.em('yan12_bag', ctx.guild)} Túi cá của "
            f"{ctx.author.display_name}",
            "\n".join(lines) if len(lines) > 2 else
            "Túi trống.\n" + "\n".join(lines)))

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
    async def fish_autosell(self, ctx):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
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
        lines = [f"{self.em('yan5_fish', ctx.guild)} {gl.FISH[k]['label']} "
                 f"(sức mạnh {gl.FISH[k]['power']})"
                 for k in data["army"]]
        await ctx.send(embed=embed(
            f"{self.em('yan5_shield', ctx.guild)} Đội cá của "
            f"{member.display_name}",
            ("\n".join(lines) or "Chưa có cá trong đội.") +
            f"\nTổng sức mạnh: **{gl.army_power(user)}**\n"
            "`iy army add <cá>` • `iy army remove <cá>` (tối đa 5 con)"))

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
        top = sorted(boss["damage"].items(), key=lambda kv: -int(kv[1]))[:5]
        lines = [f"HP: **{boss['hp']:,}/{boss['max_hp']:,}**",
                 f"Quỹ thưởng: **{boss['reward_pool']:,}** "
                 f"{self.gold(ctx.guild)} chia theo sát thương"]
        if boss.get("killed_by"):
            lines.append(f"{self.em('yan5_trophy', channel.guild)} Đã bị hạ bởi <@{boss['killed_by']}>.")
        lines += [f"**{i}.** <@{uid}> — {int(dmg):,} sát thương"
                  for i, (uid, dmg) in enumerate(top, 1)]
        lines.append("`iy boss fight` đánh boss (sức mạnh đội cá quyết định)")
        await ctx.send(embed=embed(
            f"{self.em('yan5_shark', ctx.guild)} Boss tuần: {boss['name']}",
            "\n".join(lines)))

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
        msg = await ctx.send(embed=self.lobby_embed(kind, lobby, ctx.guild),
                             view=LobbyView(self, kind, lobby))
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
        channel = self.bot.get_channel(channel_id)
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
            await msg.edit(content=text, embed=None, view=None)
        except (discord.HTTPException, KeyError):
            await channel.send(text)

    def ww_lobby_embed(self, lobby, guild=None):
        players = "\n".join(f"• <@{uid}>" for uid in lobby["players"])
        e = discord.Embed(
            title=f"{self.em('yan5_wolf', guild)} Game Ma Sói - Lobby",
            description=(
                f"Host: <@{lobby['host']}>\n"
                f"Người chơi ({len(lobby['players'])}/35):\n{players}\n"
                "Cần tối thiểu **8 người**, tối đa **35**. Lobby tự hủy "
                "sau 5 phút nếu không bắt đầu.\n"
                f"Tự chọn role: **{'BẬT' if lobby.get('self_pick') else 'TẮT'}**"
                f" • Hiện các role: "
                f"**{'BẬT' if lobby.get('show_roles') else 'TẮT'}**"),
            color=PURPLE)
        return e

    async def _lobby_refresh(self, interaction, kind, lobby):
        await interaction.response.edit_message(
            embed=self.lobby_embed(kind, lobby, interaction.guild),
            view=LobbyView(self, kind, lobby))

    async def lobby_join(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby:
            return await interaction.response.send_message(
                "Lobby đóng rồi.", ephemeral=True)
        uid = interaction.user.id
        if kind == "ek":
            left = gl.ek_ban_left(self._user(uid), time.time())
            if left:
                return await interaction.response.send_message(
                    f"🏳️ Cậu đang bị cấm Mèo Nổ vì bỏ cuộc, còn "
                    f"{left // 60}p{left % 60:02d}s nữa mới chơi được.",
                    ephemeral=True)
        if uid in lobby["players"]:
            return await interaction.response.send_message(
                "Cậu đã ở trong phòng rồi.", ephemeral=True)
        if len(lobby["players"]) >= LOBBY_RULES[kind]["max"]:
            return await interaction.response.send_message(
                f"Phòng đủ {LOBBY_RULES[kind]['max']} người rồi.",
                ephemeral=True)
        lobby["players"].append(uid)
        self.store.put("lobbies", f"{kind}:{interaction.channel.id}", lobby)
        await self._lobby_refresh(interaction, kind, lobby)

    async def lobby_leave(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby:
            return await interaction.response.send_message(
                "Lobby đóng rồi.", ephemeral=True)
        uid = interaction.user.id
        if uid not in lobby["players"]:
            return await interaction.response.send_message(
                "Cậu chưa ở trong phòng.", ephemeral=True)
        if uid == lobby["host"]:
            return await interaction.response.send_message(
                "Chủ phòng muốn giải tán thì bấm Hủy Phòng.",
                ephemeral=True)
        lobby["players"].remove(uid)
        self.store.put("lobbies", f"{kind}:{interaction.channel.id}", lobby)
        await self._lobby_refresh(interaction, kind, lobby)

    async def lobby_cancel(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby or interaction.user.id != lobby["host"]:
            return await interaction.response.send_message(
                "Chỉ chủ phòng hủy được.", ephemeral=True)
        self.store.delete("lobbies", f"{kind}:{interaction.channel.id}")
        text = {"ww": "Lobby Ma Sói đã bị hủy!",
                "spy": "🛑 Phòng chờ Spyfall đã bị hủy!",
                "ek": "Phòng Mèo Nổ đã bị hủy!"}[kind]
        await interaction.response.edit_message(
            content=text, embed=None, view=None)

    async def lobby_option(self, interaction, kind, action):
        """Nút phụ: chế độ Spyfall (chủ phòng), toggle/hiện role/shop ma sói."""
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby:
            return await interaction.response.send_message(
                "Lobby đóng rồi.", ephemeral=True)
        if action.startswith("mode_"):
            if interaction.user.id != lobby["host"]:
                return await interaction.response.send_message(
                    "Chỉ chủ phòng đổi chế độ được.", ephemeral=True)
            lobby["mode"] = action.removeprefix("mode_")
            self.store.put("lobbies",
                           f"{kind}:{interaction.channel.id}", lobby)
            return await self._lobby_refresh(interaction, kind, lobby)
        if action in ("self_pick", "show_roles"):
            if interaction.user.id != lobby["host"]:
                return await interaction.response.send_message(
                    "Chỉ chủ phòng bật/tắt được.", ephemeral=True)
            lobby[action] = not lobby.get(action)
            self.store.put("lobbies",
                           f"{kind}:{interaction.channel.id}", lobby)
            await self._lobby_refresh(interaction, kind, lobby)
            if action == "self_pick" and lobby[action]:
                await interaction.followup.send(
                    "Vote tự chọn role **BẬT**: khi bắt đầu, mỗi người "
                    "nhận DM 3 lựa chọn role trong 60 giây, hệ thống cân "
                    "bằng đảm bảo ít nhất 1 Dân thường và 1 Sói thường.",
                    ephemeral=True)
            return
        if action == "roles_info":
            wolves = max(1, len(lobby["players"]) // 4)
            return await interaction.response.send_message(
                f"Role trong trận ({len(lobby['players'])} người): "
                f"**Ma Sói x{wolves}**, **Tiên Tri x1**, "
                f"**Bảo Vệ x{1 if len(lobby['players']) >= 6 else 0}**, "
                "còn lại **Dân Làng**.", ephemeral=True)
        if action == "shop":
            return await interaction.response.send_message(
                "🛒 Cửa Hàng Ma Sói: dùng Gold ở `/bal`, `/daily`, "
                "`/give` — vật phẩm trong ván chưa mở bán.",
                ephemeral=True)

    async def lobby_start(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby or interaction.user.id != lobby["host"]:
            return await interaction.response.send_message(
                "Chỉ chủ phòng bắt đầu được.", ephemeral=True)
        minimum = LOBBY_RULES[kind]["min"]
        if kind == "spy":
            cfg = gl.SPY_MODES[lobby.get("mode", "classic")]
            minimum = cfg["min"]
            if len(lobby["players"]) > cfg["max"]:
                return await interaction.response.send_message(
                    f"Chế độ {cfg['label']} tối đa {cfg['max']} người, "
                    f"phòng đang có {len(lobby['players'])}.",
                    ephemeral=True)
        if kind == "ek":
            banned = [uid for uid in lobby["players"]
                      if gl.ek_ban_left(self._user(uid), time.time())]
            if banned:
                return await interaction.response.send_message(
                    "Có người đang bị cấm Mèo Nổ vì bỏ cuộc: "
                    + ", ".join(f"<@{uid}>" for uid in banned),
                    ephemeral=True)
        if len(lobby["players"]) < minimum:
            return await interaction.response.send_message(
                f"Cần ít nhất {minimum} người.", ephemeral=True)
        self.store.delete("lobbies", f"{kind}:{interaction.channel.id}")
        await interaction.response.edit_message(
            content="Game bắt đầu!", embed=None, view=None)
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
            await user.send(text, view=view)
            return True
        except discord.HTTPException:
            return False

    async def _ww_begin(self, channel, players, self_pick=False):
        if self_pick:
            prefs = {}
            game = {"roles": {}, "alive": set(players), "night": 0,
                    "channel_id": channel.id, "prefs": prefs}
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

    async def _ww_finish_pick(self, channel, players):
        await asyncio.sleep(60)
        game = self._ww.get(channel.id)
        if not game or game.get("roles"):
            return
        roles = gl.ww_assign_prefs(players, game.get("prefs", {}))
        await self._ww_start_roles(channel, players, roles)

    async def _ww_start_roles(self, channel, players, roles):
        game = {"roles": roles, "alive": set(players), "night": 0,
                "channel_id": channel.id}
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

    async def _ww_night(self, channel):
        game = self._ww.get(channel.id)
        if not game:
            return
        game["night"] += 1
        game["wolf_votes"], game["protected"] = {}, None
        game["seer_done"] = False
        alive = sorted(game["alive"])
        for uid in alive:
            role = game["roles"][uid]
            if role == "soi":
                await self._dm(uid, f"{self.em('yan5_moon')} Đêm "
                                    f"{game['night']}: chọn người để cắn.",
                               view=TargetView(self, channel.id, "wolf",
                                               [u for u in alive if u != uid],
                                               guild=channel.guild))
            elif role == "tien_tri":
                await self._dm(uid, "Đêm nay soi ai?",
                               view=TargetView(self, channel.id, "seer",
                                               [u for u in alive if u != uid],
                                               guild=channel.guild))
            elif role == "bao_ve":
                await self._dm(uid, f"{self.em('yan5_shield')} Đêm nay bảo "
                                    "vệ ai?",
                               view=TargetView(self, channel.id, "guard", alive,
                                               guild=channel.guild))
        await channel.send(f"{self.em('yan5_moon', channel.guild)} "
                           f"**Đêm {game['night']}** — sói/tiên tri/bảo vệ "
                           "hành động trong DM (60 giây).")
        await asyncio.sleep(60)
        await self._ww_dawn(channel)

    async def ww_action(self, interaction, channel_id, action, target):
        game = self._ww.get(channel_id)
        if not game or interaction.user.id not in game["alive"]:
            return await interaction.response.send_message(
                "Ván không còn hoặc cậu đã chết.", ephemeral=True)
        if action == "wolf":
            game["wolf_votes"][interaction.user.id] = target
            text = f"Đã chọn cắn <@{target}>."
        elif action == "guard":
            game["protected"] = target
            text = f"Đã bảo vệ <@{target}> đêm nay."
        else:  # seer
            if game.get("seer_done"):
                return await interaction.response.send_message(
                    "Đêm nay soi rồi.", ephemeral=True)
            game["seer_done"] = True
            is_wolf = game["roles"].get(target) == "soi"
            text = (f"{self.em('yan5_spy', channel.guild)} <@{target}> là **{'MA SÓI' if is_wolf else 'người tốt'}**.")
        await interaction.response.send_message(text, ephemeral=True)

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
        await channel.send(
            f"{self.em('yan5_sun', channel.guild)} **Ban ngày**: thảo luận rồi bấm nút vote treo cổ "
            "(60 giây, hòa phiếu thì không ai chết).",
            view=TargetView(self, channel.id, "day", sorted(game["alive"]),
                            public=True, guild=channel.guild))
        await asyncio.sleep(60)
        await self._ww_dusk(channel)

    async def _ww_dusk(self, channel):
        game = self._ww.get(channel.id)
        if not game:
            return
        victim = gl.ww_day_vote(game.get("day_votes", {}))
        if victim and victim in game["alive"]:
            game["alive"].discard(victim)
            await channel.send(
                f"{self.em('yan5_shield', channel.guild)} Dân làng treo cổ **<@{victim}>** — vai thật: "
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
            text = "**Dân làng thắng!** Sói bị diệt sạch."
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
        players = "\n".join(f"• <@{uid}>" for uid in lobby["players"])
        if mode == "classic":
            desc = ("Tối đa **12 người**, 1 gián điệp **không biết địa "
                    "điểm**, dân thường biết. Hỏi đáp **5 phút** rồi "
                    "vote **1 phút**; gián điệp đoán đúng địa điểm là "
                    "thắng ngay.")
        elif mode == "csbd1":
            desc = ("Mọi người nhận **từ khóa gần giống nhau**, 1 gián "
                    "điệp cầm từ lệch. Thảo luận **5 phút** rồi vote "
                    "**1 vòng duy nhất** tìm người cầm từ khác.")
        else:
            desc = ("Tối đa **10 người**, gián điệp theo số người "
                    "(4-5: **1**, 6-7: **2**, 8-10: **3**) không biết "
                    "địa điểm. **7-8 vòng**, mỗi vòng **1 phút** thảo "
                    "luận + **1 phút** vote loại 1 người. Dân thắng khi "
                    "loại hết gián điệp, gián điệp thắng khi số gián "
                    "điệp bằng số dân.")
        e = discord.Embed(
            title=f"🕵️ Spyfall - {cfg['label']} - Phòng Chờ",
            description=(
                f"Chủ phòng <@{lobby['host']}> • Người chơi "
                f"({len(lobby['players'])}/{cfg['max']}), tối thiểu "
                f"{cfg['min']}.\n{desc}\n"
                "Phòng tự đóng sau 2 phút nếu không bắt đầu.\n"
                f"{players}"),
            color=PURPLE if mode != "classic" else YELLOW)
        return e

    async def _spy_begin(self, channel, players, mode="classic"):
        assigned = gl.spy_assign_mode(players, mode)
        game = {**assigned, "players": list(players),
                "alive": list(players), "votes": {}, "done": False,
                "phase": "discuss", "round": 1,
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
        await channel.send(
            f"{self.em('yan5_spy', channel.guild)} **Spyfall "
            f"{cfg['label']} bắt đầu!** {intro}",
            view=SpyView(self, channel.id, players, guild=channel.guild,
                         show_guess=(mode != "csbd1")))
        self._schedule(f"spy:{channel.id}",
                       self._spy_run(channel, game["token"]))

    async def _spy_run(self, channel, token):
        """Vòng pha: thảo luận -> vote -> chốt loại/thắng thua."""
        while True:
            game = self._spy.get(channel.id)
            if not game or game["done"] or game["token"] != token:
                return
            game["phase"] = "discuss"
            game["votes"] = {}
            await asyncio.sleep(game["discuss"])
            game = self._spy.get(channel.id)
            if not game or game["done"] or game["token"] != token:
                return
            game["phase"] = "vote"
            game["votes"] = {}
            await channel.send(
                f"🗳️ **Vòng {game['round']}/{game['rounds']} — vote "
                f"{game['vote_seconds']} giây!** Bấm nút tố cáo người "
                "cậu nghi là gián điệp (đổi phiếu được tới hết giờ).",
                view=SpyView(self, channel.id, game["alive"],
                             guild=channel.guild,
                             show_guess=(game["mode"] != "csbd1")))
            await asyncio.sleep(game["vote_seconds"])
            game = self._spy.get(channel.id)
            if not game or game["done"] or game["token"] != token:
                return
            decided = gl.spy_tally(game["votes"], game["alive"])
            if await self._spy_resolve_round(channel, game, decided):
                return
            game["round"] += 1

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
            return await interaction.response.send_message(
                "Ván không còn hoặc cậu đã bị loại.", ephemeral=True)
        if game.get("phase") != "vote":
            return await interaction.response.send_message(
                "Đang thảo luận, chưa tới pha vote đâu.", ephemeral=True)
        if target not in game["alive"]:
            return await interaction.response.send_message(
                "Người này đã bị loại rồi.", ephemeral=True)
        game["votes"][interaction.user.id] = target
        await interaction.response.send_message(
            f"Đã tố cáo <@{target}> là gián điệp "
            f"({len(game['votes'])}/{len(game['alive'])} phiếu).",
            ephemeral=True)

    async def spy_guess(self, interaction, channel_id, guess):
        game = self._spy.get(channel_id)
        if not game or game["done"] \
                or interaction.user.id not in self._spy_evil(game) \
                or game["mode"] == "csbd1":
            return await interaction.response.send_message(
                "Chỉ gián điệp đoán địa điểm được.", ephemeral=True)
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

    # -- Mine dò mìn ---------------------------------------------------------------------
    @commands.hybrid_command(name="mine", description="Dò mìn cược Gold")
    async def mine(self, ctx, cuoc: int, so_min: int = 3):
        if not 1 <= so_min <= gl.MINE_MAX:
            return await ctx.send(f"Số mìn 1-{gl.MINE_MAX}: `iy mine 1000 3`")
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        self._save(user)
        game = gl.mine_new(amount, so_min)
        game["owner"] = ctx.author.id
        game_id = uuid.uuid4().hex[:10]
        msg = await ctx.send(
            f"{self.em('yan5_bomb', ctx.guild)} **Mine** — "
            f"{ctx.author.mention} cược **{amount:,}** "
            f"{self.gold(ctx.guild)}, **{so_min} mìn** trong lưới "
            f"{gl.MINE_SIZE}x{gl.MINE_SIZE}. Bấm ô để mở, rút tiền bằng "
            "nút bên dưới.",
            view=MineView(self, game_id, game))
        game["message_id"] = msg.id
        self.store.put("mine_games", game_id, game)
        await ctx.send(view=MineCashoutView(self, game_id))

    def mine_view_text(self, game, guild=None):
        mult = gl.mine_multiplier(len(game["mines"]), len(game["opened"]))
        return (f"{self.em('yan5_bomb', guild)} Đã mở "
                f"**{len(game['opened'])}** ô an toàn • hệ số **x{mult}** • "
                f"rút được **{gl.mine_cashout(game):,}** Gold")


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


class BauCuaView(discord.ui.View):
    """6 nút Nai Bầu Gà Cá Cua Tôm, persistent qua restart."""

    def __init__(self, cog, guild=None, disabled=False):
        super().__init__(timeout=None)
        self.cog = cog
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
            self.add_item(button)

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


class LobbyView(discord.ui.View):
    """Lobby party: Tham Gia/Rời/Bắt Đầu/Hủy + hàng phụ theo game.

    Persistent qua restart (custom_id cố định); ``lobby`` chỉ để vẽ
    trạng thái nút khi tạo mới, callback luôn đọc lobby từ store.
    """

    def __init__(self, cog, kind, lobby=None):
        super().__init__(timeout=None)
        self.cog, self.kind = cog, kind
        players = lobby["players"] if lobby else []
        enough = len(players) >= LOBBY_RULES[kind]["min"]
        tick = cog.em("yan10_tick")
        cross = cog.em("yan10_cross")
        def btn(label, style, action, row=0, disabled=False, emoji=None):
            b = discord.ui.Button(
                label=label, style=style, row=row, disabled=disabled,
                emoji=(discord.PartialEmoji.from_str(emoji)
                       if emoji and emoji.startswith("<") else None),
                custom_id=f"inky_lobby_{kind}:{action}")
            b.callback = self._make(action)
            self.add_item(b)
        if kind == "ww":
            btn(f"Tham gia ({len(players)}/35)",
                discord.ButtonStyle.success, "join", emoji=tick)
            btn("Rời khỏi", discord.ButtonStyle.danger, "leave", emoji=cross)
            btn(f"Bắt đầu ({len(players)}/8)",
                discord.ButtonStyle.primary, "start", disabled=not enough)
            btn("Hủy Phòng", discord.ButtonStyle.danger, "cancel")
            pick = bool(lobby and lobby.get("self_pick"))
            show = bool(lobby and lobby.get("show_roles"))
            btn(f"🎲 Tự chọn role: {'BẬT' if pick else 'TẮT'}",
                discord.ButtonStyle.primary if pick
                else discord.ButtonStyle.secondary, "self_pick", row=1)
            btn(f"📜 Hiện các role có trong trận: {'BẬT' if show else 'TẮT'}",
                discord.ButtonStyle.primary if show
                else discord.ButtonStyle.secondary, "show_roles", row=1)
            btn("🛒 Cửa Hàng", discord.ButtonStyle.secondary, "shop", row=1)
        elif kind == "spy":
            btn("Tham Gia", discord.ButtonStyle.success, "join")
            btn("Rời Phòng", discord.ButtonStyle.secondary, "leave")
            btn("Bắt Đầu", discord.ButtonStyle.primary, "start",
                disabled=not enough)
            btn("Hủy Phòng", discord.ButtonStyle.danger, "cancel")
            mode = lobby.get("mode", "classic") if lobby else "classic"
            for key, label in (("classic", "Cổ Điển"),
                               ("csbd1", "CSBĐ 1 (1 Vòng)"),
                               ("csbd2", "CSBĐ 2 (Nhiều Vòng)")):
                btn(("✓ " if mode == key else "") + label,
                    discord.ButtonStyle.primary if mode == key
                    else discord.ButtonStyle.secondary,
                    f"mode_{key}", row=1)
        else:  # ek mèo nổ
            btn("Tham Gia", discord.ButtonStyle.primary, "join")
            btn("Rời Phòng", discord.ButtonStyle.secondary, "leave")
            btn("Bắt Đầu", discord.ButtonStyle.success, "start",
                disabled=not enough)
            btn("Hủy Phòng", discord.ButtonStyle.danger, "cancel")

    def _make(self, action):
        async def callback(interaction):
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
        super().__init__(timeout=120)
        self.cog, self.channel_id, self.action = cog, channel_id, action
        options = []
        for uid in targets[:25]:
            member = guild.get_member(uid) if guild else None
            label = member.display_name if member else f"Người {uid}"
            options.append(discord.SelectOption(label=label[:100],
                                                value=str(uid)))
        select = discord.ui.Select(
            placeholder="Chọn mục tiêu...", options=options,
            custom_id=f"inky_ww:{action}")
        select.callback = self._pick
        self.add_item(select)

    async def _pick(self, interaction):
        target = int(interaction.data["values"][0])
        if self.action == "day":
            game = self.cog._ww.get(self.channel_id)
            if not game or interaction.user.id not in game["alive"]:
                return await interaction.response.send_message(
                    "Cậu không còn trong ván.", ephemeral=True)
            game.setdefault("day_votes", {})[interaction.user.id] = target
            await interaction.response.send_message(
                f"Đã vote treo cổ <@{target}>.", ephemeral=True)
        else:
            await self.cog.ww_action(interaction, self.channel_id,
                                     self.action, target)


class RolePickView(discord.ui.View):
    """DM tự chọn role ma sói: 3 lựa chọn trong 60 giây."""

    def __init__(self, cog, channel_id, options):
        super().__init__(timeout=60)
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
            game = self.cog._ww.get(self.channel_id)
            if not game or game.get("roles"):
                return await interaction.response.send_message(
                    "Hết giờ tự chọn role rồi.", ephemeral=True)
            game.setdefault("prefs", {})[interaction.user.id] = role
            for child in self.children:
                child.disabled = True
            await interaction.response.edit_message(
                content=f"Đã chọn muốn làm **{gl.WW_LABELS[role]}** "
                        "(hệ thống cân bằng, chưa chắc được đúng vai).",
                view=self)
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


class SpyView(discord.ui.View):
    """Nút tố cáo từng người còn sống + đoán địa điểm (gián điệp)."""

    def __init__(self, cog, channel_id, players, guild=None,
                 show_guess=True):
        super().__init__(timeout=None)
        self.cog, self.channel_id = cog, channel_id
        for i, uid in enumerate(players[:20]):
            member = guild.get_member(uid) if guild else None
            name = member.display_name if member else str(uid)
            button = discord.ui.Button(
                label=f"Tố cáo {name}"[:80],
                style=discord.ButtonStyle.danger,
                custom_id=f"yan5_spy:vote:{uid}", row=i // 4)
            button.callback = self._make_vote(uid)
            self.add_item(button)
        if show_guess:
            guess = discord.ui.Button(
                label="Đoán địa điểm (gián điệp)",
                style=discord.ButtonStyle.primary,
                custom_id="yan5_spy:guess", row=4)
            guess.callback = self._guess
            self.add_item(guess)

    def _make_vote(self, target):
        async def callback(interaction):
            await self.cog.spy_vote(interaction, self.channel_id, target)
        return callback

    async def _guess(self, interaction):
        await interaction.response.send_modal(
            SpyGuessModal(self.cog, self.channel_id))


class XuxiView(discord.ui.View):
    """3 nút Búa/Kéo/Bao một hàng; cược thì 30s, hết giờ hoàn tiền."""

    def __init__(self, cog, owner, bet):
        super().__init__(timeout=gl.XUXI_SECONDS if bet else 120)
        self.cog, self.owner, self.bet = cog, owner, bet
        self.done = False
        self.first = None
        self.message = None
        for choice in gl.XUXI:
            button = discord.ui.Button(
                label=f"{gl.XUXI_EMOJI[choice]} {gl.XUXI_LABELS[choice].title()}",
                style=discord.ButtonStyle.primary, row=0,
                custom_id=f"inky_xuxi:{choice}")
            button.callback = self._make(choice)
            self.add_item(button)

    def _make(self, choice):
        async def callback(interaction):
            await self.cog.xuxi_pick(interaction, self, choice)
        return callback

    async def on_timeout(self):
        if self.done:
            return
        self.done = True
        for child in self.children:
            child.disabled = True
        if self.bet:
            user = self.cog._user(self.owner)
            nk.add_gold(user, self.bet)
            self.cog._save(user)
            text = (f"Hết 30 giây không chọn, hoàn lại **{self.bet:,}** "
                    f"Gold cho <@{self.owner}>.")
        else:
            text = "Hết giờ, ván xù xì đấu người đã hủy."
        if self.message is not None:
            try:
                await self.message.edit(content=text, embed=None, view=self)
            except discord.HTTPException:
                pass


class EkView(discord.ui.View):
    """Nút bàn Mèo Nổ: Xem bài/Đánh bài (ephemeral), Rút bài, Nope,
    Bỏ cuộc. Nhãn Rút bài hiện số lượt rút còn nợ."""

    def __init__(self, cog, channel_id, state=None):
        super().__init__(timeout=None)
        self.cog, self.channel_id = cog, channel_id
        left = state["turns_left"] if state else 1
        pending = bool(state and state.get("pending"))
        buttons = (
            ("🎴 Xem bài", discord.ButtonStyle.secondary, "hand", 0, False),
            ("🃏 Đánh bài", discord.ButtonStyle.primary, "play", 0, pending),
            (f"⬇️ Rút bài (còn {left} lượt)", discord.ButtonStyle.success,
             "draw", 0, pending),
            ("🚫 Nope", discord.ButtonStyle.danger, "nope", 1, not pending),
            ("🏳️ Bỏ cuộc", discord.ButtonStyle.secondary, "surrender",
             1, False),
        )
        for label, style, action, row, disabled in buttons:
            button = discord.ui.Button(
                label=label, style=style, row=row, disabled=disabled,
                custom_id=f"inky_ek:{action}")
            button.callback = self._make(action)
            self.add_item(button)

    def _make(self, action):
        async def callback(interaction):
            await self.cog.ek_action(interaction, action)
        return callback


class EkPlayView(discord.ui.View):
    """Menu ephemeral chọn lá đánh: bài hành động + combo 2 mèo giống."""

    def __init__(self, cog, channel_id, uid, state):
        super().__init__(timeout=60)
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
                placeholder="Chọn lá muốn đánh...", options=options[:25])
            select.callback = self._pick
            self.add_item(select)

    async def _pick(self, interaction):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message(
                "Menu này của người khác.", ephemeral=True)
        card = interaction.data["values"][0]
        state = self.cog._ek.get(self.channel_id)
        if not state:
            return await interaction.response.send_message(
                "Ván Mèo Nổ kết thúc rồi.", ephemeral=True)
        if card in gl.EK_CATS or card in gl.EK_TARGETED:
            targets = [u for u in state["alive"]
                       if u != self.uid and state["hands"].get(str(u))]
            return await interaction.response.edit_message(
                content=f"**{gl.EK_CARDS[card]}**"
                        + (" x2 combo" if card in gl.EK_CATS else "")
                        + " — chọn người bị nhắm:",
                view=EkTargetView(self.cog, self.channel_id, self.uid,
                                  card, targets, interaction.guild))
        await self.cog.ek_play_card(interaction, card)


class EkTargetView(discord.ui.View):
    """Menu ephemeral chọn mục tiêu cho Favor/combo mèo."""

    def __init__(self, cog, channel_id, uid, card, targets, guild=None):
        super().__init__(timeout=60)
        self.cog, self.channel_id, self.uid, self.card = \
            cog, channel_id, uid, card
        options = []
        for target in targets[:25]:
            member = guild.get_member(target) if guild else None
            options.append(discord.SelectOption(
                label=(member.display_name if member else str(target))[:100],
                value=str(target)))
        select = discord.ui.Select(placeholder="Chọn mục tiêu...",
                                   options=options)
        select.callback = self._pick
        self.add_item(select)

    async def _pick(self, interaction):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message(
                "Menu này của người khác.", ephemeral=True)
        await self.cog.ek_play_card(
            interaction, self.card,
            target=int(interaction.data["values"][0]))


class EkSurrenderView(discord.ui.View):
    """Xác nhận bỏ cuộc Mèo Nổ (phạt Gold + cấm 5 phút)."""

    def __init__(self, cog, channel_id, uid):
        super().__init__(timeout=60)
        self.cog, self.channel_id, self.uid = cog, channel_id, uid
        button = discord.ui.Button(
            label="🏳️ Chắc chắn bỏ cuộc",
            style=discord.ButtonStyle.danger)
        button.callback = self._confirm
        self.add_item(button)

    async def _confirm(self, interaction):
        if interaction.user.id != self.uid:
            return await interaction.response.send_message(
                "Nút này của người khác.", ephemeral=True)
        await self.cog.ek_surrender_confirm(interaction)


class BlackjackView(discord.ui.View):
    """Nút Hit/Stand Blackjack, chỉ chủ ván bấm, 60s không bấm tự Stand."""

    def __init__(self, cog, owner, game):
        super().__init__(timeout=60)
        self.cog, self.owner, self.game = cog, owner, game
        self.message = None
        for label, style, action in (
                ("🃏 Rút thêm (Hit)", discord.ButtonStyle.success, "hit"),
                ("✋ Dằn bài (Stand)", discord.ButtonStyle.primary,
                 "stand")):
            button = discord.ui.Button(
                label=label, style=style, custom_id=f"inky_bj:{action}")
            button.callback = self._make(action)
            self.add_item(button)

    def _make(self, action):
        async def callback(interaction):
            await self.cog.bj_action(interaction, self, action)
        return callback

    async def on_timeout(self):
        if not self.game["done"]:
            await self.cog.bj_finish(self, message=self.message)


class FarmView(discord.ui.View):
    """Nút nông trại kiểu Neko: trồng/thu hoạch/nhổ/mua đất 1 ticket."""

    def __init__(self, cog, owner, user):
        super().__init__(timeout=300)
        self.cog, self.owner = cog, owner
        farm = gl.farm_of(user)
        now = time.time()
        ripe = any(p["ready"] <= now for p in farm["plots"])
        buttons = (
            ("Trồng cây / Dọn dẹp", discord.ButtonStyle.success,
             "plant_menu", 0, False),
            ("Trồng tùy chọn", discord.ButtonStyle.success,
             "plant_menu", 0, False),
            ("Thu hoạch", discord.ButtonStyle.primary,
             "harvest", 0, not ripe),
            ("Nhổ cây", discord.ButtonStyle.danger,
             "uproot_menu", 1, not farm["plots"]),
            ("Mua đất (Giá: 1 Ticket(s))", discord.ButtonStyle.secondary,
             "land", 1, int(farm["land"]) >= gl.MAX_LAND),
        )
        for i, (label, style, action, row, disabled) in enumerate(buttons):
            button = discord.ui.Button(
                label=label, style=style, row=row, disabled=disabled,
                custom_id=f"inky_farm:{action}:{i}")
            button.callback = self._make(action)
            self.add_item(button)

    def _make(self, action):
        async def callback(interaction):
            if interaction.user.id != self.owner:
                return await interaction.response.send_message(
                    "Nông trại của người khác, gõ `iy farm` xem của cậu.",
                    ephemeral=True)
            await self.cog.farm_button(interaction, action)
        return callback


class FarmPlantView(discord.ui.View):
    def __init__(self, cog, owner, seeds):
        super().__init__(timeout=120)
        self.cog, self.owner = cog, owner
        select = discord.ui.Select(
            placeholder="Chọn hạt giống để trồng...",
            options=[discord.SelectOption(
                label=f"{gl.CROPS[c]['label']} (Còn {q})", value=c)
                for c, q in seeds[:25]],
            custom_id="inky_farm:plant_select")
        select.callback = self._pick
        self.add_item(select)

    async def _pick(self, interaction):
        if interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Nông trại của người khác.", ephemeral=True)
        await self.cog.farm_button(
            interaction, "plant", interaction.data["values"][0])


class FarmUprootView(discord.ui.View):
    def __init__(self, cog, owner, plots):
        super().__init__(timeout=120)
        self.cog, self.owner = cog, owner
        select = discord.ui.Select(
            placeholder="Chọn ô cây muốn nhổ...",
            options=[discord.SelectOption(
                label=f"Ô [{i + 1}]: {gl.CROPS[p['crop']]['label']}",
                value=str(i)) for i, p in enumerate(plots[:25])],
            custom_id="inky_farm:uproot_select")
        select.callback = self._pick
        self.add_item(select)

    async def _pick(self, interaction):
        if interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Nông trại của người khác.", ephemeral=True)
        await self.cog.farm_button(
            interaction, "uproot", interaction.data["values"][0])


class FarmBuyModal(discord.ui.Modal):
    def __init__(self, cog, owner, slot, item):
        super().__init__(title=f"Mua {gl.CROPS[item['key']]['label']}")
        self.cog, self.owner, self.slot = cog, owner, slot
        self.qty = discord.ui.TextInput(
            label=f"Số lượng (Tối đa: {item['stock']})",
            default=str(item["stock"]), max_length=3, required=True)
        self.add_item(self.qty)

    async def on_submit(self, interaction):
        if interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Shop của người khác, gõ `iy farm shop` xem của cậu.",
                ephemeral=True)
        text = self.qty.value.strip()
        if not text.isdigit():
            return await interaction.response.send_message(
                "Nhập số lượng nguyên nhé.", ephemeral=True)
        await self.cog.farm_shop_action(interaction, "buy", self.slot,
                                        int(text))


class FarmShopView(discord.ui.View):
    """Nút Mua [1]-[4] mở modal số lượng + Refresh 10,000 gold."""

    def __init__(self, cog, owner):
        super().__init__(timeout=300)
        self.cog, self.owner = cog, owner
        for slot in range(1, gl.FARM_SHOP_SIZE + 1):
            button = discord.ui.Button(
                label=f"Mua [{slot}]", style=discord.ButtonStyle.primary,
                row=0, custom_id=f"inky_farmshop:buy:{slot}")
            button.callback = self._make_buy(slot)
            self.add_item(button)
        refresh = discord.ui.Button(
            label=f"Refresh ({gl.FARM_REFRESH_COST:,} gold)",
            style=discord.ButtonStyle.secondary, row=1,
            custom_id="inky_farmshop:refresh")
        refresh.callback = self._refresh
        self.add_item(refresh)

    def _make_buy(self, slot):
        async def callback(interaction):
            if interaction.user.id != self.owner:
                return await interaction.response.send_message(
                    "Shop của người khác, gõ `iy farm shop` xem của cậu.",
                    ephemeral=True)
            user = self.cog._user(self.owner)
            items = gl.farm_shop(user, time.time())
            item = items[slot - 1]
            if int(item["stock"]) <= 0:
                return await interaction.response.send_message(
                    f"{gl.CROPS[item['key']]['label']} hết hàng rồi.",
                    ephemeral=True)
            await interaction.response.send_modal(
                FarmBuyModal(self.cog, self.owner, slot, item))
        return callback

    async def _refresh(self, interaction):
        if interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Shop của người khác, gõ `iy farm shop` xem của cậu.",
                ephemeral=True)
        await self.cog.farm_shop_action(interaction, "refresh")


class MineView(discord.ui.View):
    """Lưới 5x5 dò mìn."""

    def __init__(self, cog, game_id, game):
        super().__init__(timeout=None)
        self.cog, self.game_id = cog, game_id
        for cell in range(gl.MINE_SIZE * gl.MINE_SIZE):
            opened = cell in game["opened"]
            boom = game["done"] and cell in game["mines"]
            button = discord.ui.Button(
                label="✕" if boom else "✓" if opened else "·",
                emoji=(discord.PartialEmoji.from_str(cog.em("yan5_bomb")) if boom and cog.em("yan5_bomb").startswith("<") else discord.PartialEmoji.from_str(cog.em("yan10_tick")) if opened and cog.em("yan10_tick").startswith("<") else None),
                style=(discord.ButtonStyle.danger if boom else
                       discord.ButtonStyle.success if opened else
                       discord.ButtonStyle.secondary),
                custom_id=f"inky_mine:{game_id}:{cell}",
                row=cell // gl.MINE_SIZE,
                disabled=opened or game["done"])
            button.callback = self._make(cell)
            self.add_item(button)

    def _make(self, cell):
        async def callback(interaction):
            game = self.cog.store.get("mine_games", self.game_id)
            if not game or game["done"]:
                return await interaction.response.send_message(
                    "Ván mine kết thúc rồi.", ephemeral=True)
            if interaction.user.id != game["owner"]:
                return await interaction.response.send_message(
                    "Ván của người khác.", ephemeral=True)
            result = gl.mine_open(game, cell)
            self.cog.store.put("mine_games", self.game_id, game)
            if result == "boom":
                await interaction.response.edit_message(
                    content=f"{self.cog.em('yan5_bomb', interaction.guild)} "
                            f"**BÙM!** <@{game['owner']}> đạp mìn, mất "
                            f"**{game['bet']:,}** Gold.",
                    view=MineView(self.cog, self.game_id, game))
                self.cog.store.delete("mine_games", self.game_id)
            elif game["done"]:
                payout = gl.mine_cashout(game)
                user = self.cog._user(game["owner"])
                nk.add_gold(user, payout)
                self.cog._save(user)
                await interaction.response.edit_message(
                    content=f"{self.cog.em('yan5_trophy', interaction.guild)} "
                            f"Mở sạch lưới! <@{game['owner']}> nhận "
                            f"**{payout:,}** Gold.",
                    view=MineView(self.cog, self.game_id, game))
                self.cog.store.delete("mine_games", self.game_id)
            else:
                await interaction.response.edit_message(
                    content=self.cog.mine_view_text(game, interaction.guild),
                    view=MineView(self.cog, self.game_id, game))
        return callback


class MineCashoutView(discord.ui.View):
    def __init__(self, cog, game_id):
        super().__init__(timeout=None)
        self.cog, self.game_id = cog, game_id
        button = discord.ui.Button(
            label="Rút tiền", style=discord.ButtonStyle.success,
            custom_id=f"inky_mine_cash:{game_id}")
        button.callback = self._cashout
        self.add_item(button)

    async def _cashout(self, interaction):
        game = self.cog.store.get("mine_games", self.game_id)
        if not game or game["done"]:
            return await interaction.response.send_message(
                "Ván mine kết thúc rồi.", ephemeral=True)
        if interaction.user.id != game["owner"]:
            return await interaction.response.send_message(
                "Ván của người khác.", ephemeral=True)
        payout = gl.mine_cashout(game)
        game["done"] = True
        user = self.cog._user(game["owner"])
        nk.add_gold(user, payout)
        self.cog._save(user)
        self.cog.store.delete("mine_games", self.game_id)
        await interaction.response.edit_message(
            content=f"{self.cog.em('yan12_bag', interaction.guild)} "
                    f"<@{game['owner']}> rút **{payout:,}** Gold "
                    f"(cược {game['bet']:,}).", view=None)
