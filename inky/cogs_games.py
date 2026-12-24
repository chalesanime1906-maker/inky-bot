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
from .common import embed

BLUE = discord.Color.from_rgb(125, 211, 252)
GREEN = discord.Color.from_rgb(46, 204, 113)
RED = discord.Color.from_rgb(231, 76, 60)
PURPLE = discord.Color.from_rgb(155, 89, 182)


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

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def gold(self, guild=None):
        return self.em("yan8_gold", guild)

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

    # -- Bầu cua: phòng 30s, 6 nút, modal Gold --------------------------------
    @commands.hybrid_command(name="baucua", description="Mở phòng bầu cua")
    async def baucua(self, ctx):
        for room in self.store.list_all("baucua_rooms"):
            if room.get("status") == "open" \
                    and room.get("channel_id") == ctx.channel.id \
                    and time.time() < room["deadline"]:
                left = max(0, int(room["deadline"] - time.time()))
                return await ctx.send(
                    f"{self.em('yan5_cua', ctx.guild)} Phòng bầu cua đang mở rồi, còn **{left} giây** "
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
        shake = self.em("yan5_shake", ctx.guild)
        dice_msg = await ctx.send(f"{shake} {shake} {shake}")
        room.update(message_id=msg.id, countdown_id=countdown.id,
                    dice_id=dice_msg.id)
        self.store.put("baucua_rooms", room_id, room)
        self._schedule(f"bc:{room_id}", self._baucua_countdown(room_id))

    def baucua_embed(self, room, guild=None, locked=False):
        if locked:
            return discord.Embed(
                title=f"{self.em('yan5_cua', guild)} Bầu Cua Inky · Đã khóa cược",
                description="Đã hết thời gian đặt cược. Đang lắc bầu cua...",
                color=discord.Color.from_rgb(196, 181, 253))
        return discord.Embed(
            title=f"{self.em('yan5_cua', guild)} Bầu Cua Inky ✿ Nhà cái Việt Nam",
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
            f"{self.em('yan5_' + choice, interaction.guild)} "
            f"**{gl.BAUCUA_LABELS[choice]}**.", ephemeral=True)

    async def _baucua_countdown(self, room_id):
        while True:
            room = self.store.get("baucua_rooms", room_id)
            if not room or room.get("status") != "open":
                return
            left = room["deadline"] - time.time()
            if left <= 0:
                return await self._baucua_roll(room_id)
            await asyncio.sleep(min(5, left))
            room = self.store.get("baucua_rooms", room_id)
            if room and room.get("status") == "open" \
                    and time.time() < room["deadline"]:
                channel = self.bot.get_channel(room["channel_id"])
                if channel and room.get("countdown_id"):
                    try:
                        left = max(0, int(room["deadline"] - time.time()))
                        msg = await channel.fetch_message(room["countdown_id"])
                        await msg.edit(content=f"Đếm ngược: {left} giây")
                    except discord.HTTPException:
                        pass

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
        shake = self.em("yan5_shake", channel.guild)
        loading = None
        if room.get("dice_id"):
            try:
                loading = await channel.fetch_message(room["dice_id"])
            except discord.HTTPException:
                loading = None
        if loading is None:
            loading = await channel.send(f"{shake} {shake} {shake}")
        await asyncio.sleep(2)
        dice = [random.choice(gl.BAUCUA) for _ in range(3)]
        faces = " ".join(self.em("yan5_" + d, channel.guild) for d in dice)
        result = self.baucua_result(room, dice, channel.guild)
        try:
            await loading.edit(content=faces)
            await channel.send("\n".join(result.split("\n")[1:]))
        except discord.HTTPException:
            try:
                await loading.delete()
            except discord.HTTPException:
                pass
            await channel.send(result)
        self.store.delete("baucua_rooms", room_id)

    def baucua_result(self, room, dice, guild=None):
        faces = " ".join(f"{self.em('yan5_' + d, guild)} "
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

    @commands.hybrid_command(name="cf", description="Tung xu sấp/ngửa")
    async def cf(self, ctx, chon: str, cuoc: int):
        choice = {"up": "up", "sap": "up", "sấp": "up", "ngua": "ngua",
                  "ngửa": "ngua", "u": "up", "n": "ngua"}.get(chon.lower())
        if not choice:
            return await ctx.send("Chọn `up` (sấp) hoặc `ngua` (ngửa): "
                                  "`iy cf up 1000`")
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        result, won = gl.coinflip(choice)
        if won:
            nk.add_gold(user, amount * 2)
        self._save(user)
        label = {"up": "Sấp", "ngua": "Ngửa"}
        await ctx.send(
            f"{self.em('yan8_gold', ctx.guild)} Xu ra **{label[result]}**! "
            f"{ctx.author.mention} "
            + (f"thắng **+{amount:,}** {self.gold(ctx.guild)}"
               if won else
               f"toạch **{amount:,}** {self.gold(ctx.guild)}")
            + f" • Số dư **{nk.gold_of(user):,}** Gold")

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
        faces = " ".join(self.em(f"yan6_dice{d}", ctx.guild) for d in dice)
        await ctx.send(
            f"{self.em('yan5_dice', ctx.guild)} {faces} = **{sum(dice)}** "
            f"(cậu đoán {so})\n{ctx.author.mention} "
            + (f"trúng! Thắng **+{amount * 10:,}** {self.gold(ctx.guild)}"
               if won else
               f"toạch **{amount:,}** {self.gold(ctx.guild)}")
            + f" • Số dư **{nk.gold_of(user):,}** Gold")

    # -- Farm -------------------------------------------------------------------
    @commands.hybrid_group(name="farm", description="Trồng trọt kiếm Gold",
                           invoke_without_command=True)
    async def farm(self, ctx):
        user = self._user(ctx.author.id)
        farm = gl.farm_of(user)
        now = time.time()
        lines = [f"Đất: **{len(farm['plots'])}/{farm['land']}** ô"]
        for plot in farm["plots"]:
            crop = gl.CROPS[plot["crop"]]
            left = int(plot["ready"] - now)
            state = (f"{self.em('yan10_tick', ctx.guild)} chín, `iy farm harvest`" if left <= 0
                     else f"còn {left // 60} phút {left % 60} giây")
            lines.append(f"{self.em('yan5_seedling', ctx.guild)} "
                         f"{crop['label']}: {state}")
        seeds = ", ".join(f"{gl.CROPS[c]['label']} x{q}"
                          for c, q in farm["seeds"].items() if q)
        crops = ", ".join(f"{gl.CROPS[c]['label']} x{q}"
                          for c, q in farm["crops"].items() if q)
        lines.append(f"Hạt: {seeds or 'không có'}")
        lines.append(f"Nông sản: {crops or 'không có'} "
                     "(`iy farm sell` bán hết)")
        lines.append("`iy farm shop` • `iy farm buy lua 3` • "
                     "`iy farm plant lua` • `iy farm land` mua đất")
        await ctx.send(embed=embed(
            f"{self.em('yan5_wheat', ctx.guild)} Nông trại của "
            f"{ctx.author.display_name}", "\n".join(lines)))

    @farm.command(name="shop", description="Xem shop hạt giống/đất")
    async def farm_shop(self, ctx):
        lines = []
        for key, crop in gl.CROPS.items():
            lines.append(f"`{key}` {crop['label']}: hạt **{crop['seed']:,}** "
                         f"{self.gold(ctx.guild)} • chín "
                         f"{crop['grow'] // 60} phút • bán "
                         f"{crop['sell']:,}/cái x{crop['yield']}")
        user = self._user(ctx.author.id)
        farm = gl.farm_of(user)
        lines.append(f"Ô đất tiếp theo ({farm['land'] + 1}/{gl.MAX_LAND}): "
                     f"**{gl.land_price(farm['land'] + 1):,}** Gold "
                     "(`iy farm land`)")
        await ctx.send(embed=embed(
            f"{self.em('yan5_seedling', ctx.guild)} Shop nông trại",
            "\n".join(lines)))

    @farm.command(name="buy", description="Mua hạt giống")
    async def farm_buy(self, ctx, hat: str, soluong: int = 1):
        if hat not in gl.CROPS or soluong <= 0:
            return await ctx.send("Hạt: `lua` `carot` `ngo` `bi`. "
                                  "Vd `iy farm buy lua 3`")
        user = self._user(ctx.author.id)
        cost = gl.CROPS[hat]["seed"] * soluong
        if nk.gold_of(user) < cost:
            return await ctx.send(f"Không đủ Gold: cần {cost:,}, cậu có "
                                  f"{nk.gold_of(user):,}.")
        nk.add_gold(user, -cost)
        farm = gl.farm_of(user)
        farm["seeds"][hat] = int(farm["seeds"].get(hat, 0)) + soluong
        self._save(user)
        await ctx.send(f"{self.em('yan5_seedling', ctx.guild)} Đã mua "
                       f"**{soluong} hạt {gl.CROPS[hat]['label']}** "
                       f"(-{cost:,} Gold). Trồng: `iy farm plant {hat}`")

    @farm.command(name="plant", description="Trồng hạt xuống ô đất")
    async def farm_plant(self, ctx, hat: str):
        user = self._user(ctx.author.id)
        error = gl.plant(user, hat, time.time())
        if error:
            return await ctx.send(error)
        self._save(user)
        await ctx.send(f"{self.em('yan5_seedling', ctx.guild)} Đã trồng "
                       f"**{gl.CROPS[hat]['label']}**, chín sau "
                       f"{gl.CROPS[hat]['grow'] // 60} phút.")

    @farm.command(name="harvest", description="Thu hoạch cây đã chín")
    async def farm_harvest(self, ctx):
        user = self._user(ctx.author.id)
        got = gl.harvest(user, time.time())
        if not got:
            return await ctx.send("Chưa có cây nào chín.")
        self._save(user)
        text = ", ".join(f"{gl.CROPS[c]['label']} x{q}"
                         for c, q in got.items())
        await ctx.send(f"{self.em('yan5_wheat', ctx.guild)} Thu hoạch: "
                       f"**{text}**. Bán: `iy farm sell`")

    @farm.command(name="sell", description="Bán hết nông sản")
    async def farm_sell(self, ctx):
        user = self._user(ctx.author.id)
        total = gl.sell_crops(user)
        if not total:
            return await ctx.send("Không có nông sản để bán.")
        self._save(user)
        await ctx.send(f"{self.em('yan5_bag', ctx.guild)} Bán nông sản "
                       f"được **+{total:,}** {self.gold(ctx.guild)}. "
                       f"Số dư **{nk.gold_of(user):,}** Gold.")

    @farm.command(name="land", description="Mua thêm ô đất")
    async def farm_land(self, ctx):
        user = self._user(ctx.author.id)
        farm = gl.farm_of(user)
        if farm["land"] >= gl.MAX_LAND:
            return await ctx.send("Đất tối đa rồi.")
        price = gl.land_price(farm["land"] + 1)
        if nk.gold_of(user) < price:
            return await ctx.send(f"Ô đất giá {price:,} Gold, cậu có "
                                  f"{nk.gold_of(user):,}.")
        nk.add_gold(user, -price)
        farm["land"] += 1
        self._save(user)
        await ctx.send(f"{self.em('yan5_seedling', ctx.guild)} Đã mua đất, giờ có **{farm['land']} ô** "
                       f"(-{price:,} Gold).")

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
            f"{self.em('yan5_bag', ctx.guild)} Túi cá của "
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
        await ctx.send(f"{self.em('yan5_bag', ctx.guild)} Bán cá được "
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

    # -- Ma sói ---------------------------------------------------------------------
    @commands.hybrid_command(name="masoi", description="Mở lobby ma sói")
    async def masoi(self, ctx):
        if self.store.get("lobbies", f"ww:{ctx.channel.id}"):
            return await ctx.send("Lobby ma sói đang mở ở kênh này rồi.")
        lobby = {"host": ctx.author.id, "players": [ctx.author.id],
                 "channel_id": ctx.channel.id}
        self.store.put("lobbies", f"ww:{ctx.channel.id}", lobby)
        msg = await ctx.send(embed=self.ww_lobby_embed(lobby, ctx.guild),
                             view=LobbyView(self, "ww"))
        lobby["message_id"] = msg.id
        self.store.put("lobbies", f"ww:{ctx.channel.id}", lobby)

    def ww_lobby_embed(self, lobby, guild=None):
        players = "\n".join(f"• <@{uid}>" for uid in lobby["players"])
        return embed(f"{self.em('yan5_wolf', guild)} Lobby Ma Sói",
                     f"Chủ phòng <@{lobby['host']}> bấm **Bắt đầu** khi đủ "
                     f"**5-12 người**.\n{players}\n"
                     f"Đã tham gia: **{len(lobby['players'])}**")

    async def lobby_join(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby:
            return await interaction.response.send_message(
                "Lobby đóng rồi.", ephemeral=True)
        uid = interaction.user.id
        if uid in lobby["players"]:
            lobby["players"].remove(uid)
            text = "Đã rời lobby."
        else:
            if len(lobby["players"]) >= 12:
                return await interaction.response.send_message(
                    "Lobby đủ 12 người rồi.", ephemeral=True)
            lobby["players"].append(uid)
            text = "Đã tham gia lobby!"
        self.store.put("lobbies", f"{kind}:{interaction.channel.id}", lobby)
        view = LobbyView(self, kind)
        e = (self.ww_lobby_embed(lobby, interaction.guild) if kind == "ww"
             else self.spy_lobby_embed(lobby, interaction.guild))
        await interaction.response.edit_message(embed=e, view=view)
        await interaction.followup.send(text, ephemeral=True)

    async def lobby_cancel(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby or interaction.user.id != lobby["host"]:
            return await interaction.response.send_message(
                "Chỉ chủ phòng hủy được.", ephemeral=True)
        self.store.delete("lobbies", f"{kind}:{interaction.channel.id}")
        await interaction.response.edit_message(
            content="Lobby đã hủy.", embed=None, view=None)

    async def lobby_start(self, interaction, kind):
        lobby = self.store.get("lobbies", f"{kind}:{interaction.channel.id}")
        if not lobby or interaction.user.id != lobby["host"]:
            return await interaction.response.send_message(
                "Chỉ chủ phòng bắt đầu được.", ephemeral=True)
        minimum = 5 if kind == "ww" else 4
        if len(lobby["players"]) < minimum:
            return await interaction.response.send_message(
                f"Cần ít nhất {minimum} người.", ephemeral=True)
        self.store.delete("lobbies", f"{kind}:{interaction.channel.id}")
        await interaction.response.edit_message(
            content="Game bắt đầu!", embed=None, view=None)
        if kind == "ww":
            await self._ww_begin(interaction.channel, lobby["players"])
        else:
            await self._spy_begin(interaction.channel, lobby["players"])

    async def _dm(self, uid, text, view=None):
        try:
            user = self.bot.get_user(uid) or await self.bot.fetch_user(uid)
            await user.send(text, view=view)
            return True
        except discord.HTTPException:
            return False

    async def _ww_begin(self, channel, players):
        roles = gl.ww_assign(players)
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
                                               [u for u in alive if u != uid]))
            elif role == "tien_tri":
                await self._dm(uid, "Đêm nay soi ai?",
                               view=TargetView(self, channel.id, "seer",
                                               [u for u in alive if u != uid]))
            elif role == "bao_ve":
                await self._dm(uid, f"{self.em('yan5_shield')} Đêm nay bảo "
                                    "vệ ai?",
                               view=TargetView(self, channel.id, "guard",
                                               alive))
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
                            public=True))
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
    @commands.hybrid_command(name="spyfall", description="Mở lobby Spyfall")
    async def spyfall(self, ctx):
        if self.store.get("lobbies", f"spy:{ctx.channel.id}"):
            return await ctx.send("Lobby Spyfall đang mở ở kênh này rồi.")
        lobby = {"host": ctx.author.id, "players": [ctx.author.id],
                 "channel_id": ctx.channel.id}
        self.store.put("lobbies", f"spy:{ctx.channel.id}", lobby)
        msg = await ctx.send(embed=self.spy_lobby_embed(lobby, ctx.guild),
                             view=LobbyView(self, "spy"))
        lobby["message_id"] = msg.id
        self.store.put("lobbies", f"spy:{ctx.channel.id}", lobby)

    def spy_lobby_embed(self, lobby, guild=None):
        players = "\n".join(f"• <@{uid}>" for uid in lobby["players"])
        return embed(f"{self.em('yan5_spy', guild)} Lobby Spyfall",
                     f"Chủ phòng <@{lobby['host']}> bấm **Bắt đầu** khi đủ "
                     f"**4-12 người**. Một người là gián điệp không biết "
                     f"địa điểm, hỏi đáp 8 phút để tìm ra!\n{players}\n"
                     f"Đã tham gia: **{len(lobby['players'])}**")

    async def _spy_begin(self, channel, players):
        spy, place = gl.spy_assign(players)
        game = {"spy": spy, "place": place, "players": players,
                "votes": {}, "done": False}
        self._spy[channel.id] = game
        for uid in players:
            if uid == spy:
                await self._dm(uid, f"{self.em('yan5_spy')} Cậu là "
                                    "**GIÁN ĐIỆP**! Không biết địa điểm, "
                                    "nghe hỏi đáp mà đoán, đừng để lộ.")
            else:
                await self._dm(uid, f"Địa điểm: **{place}**. Tìm gián "
                                    "điệp trong nhóm nhé!")
        await channel.send(
            f"{self.em('yan5_spy', channel.guild)} **Spyfall bắt đầu!** "
            f"Địa điểm đã gửi DM (gián điệp không biết). Hỏi đáp "
            f"**8 phút**, tố cáo bằng nút bên dưới. Gián điệp đoán đúng "
            "địa điểm bằng nút **Đoán địa điểm** là thắng.",
            view=SpyView(self, channel.id, players))
        self._schedule(f"spy:{channel.id}", self._spy_timeout(channel))

    async def _spy_timeout(self, channel):
        await asyncio.sleep(gl.SPY_SECONDS)
        game = self._spy.get(channel.id)
        if game and not game["done"]:
            game["done"] = True
            self._spy.pop(channel.id, None)
            await channel.send(
                f"⏰ Hết 8 phút! Gián điệp là <@{game['spy']}>, địa điểm "
                f"**{game['place']}**. Gián điệp thắng vì không bị bắt!")

    async def spy_vote(self, interaction, channel_id, target):
        game = self._spy.get(channel_id)
        if not game or game["done"] \
                or interaction.user.id not in game["players"]:
            return await interaction.response.send_message(
                "Ván không còn.", ephemeral=True)
        game["votes"][interaction.user.id] = target
        await interaction.response.send_message(
            f"Đã tố cáo <@{target}> là gián điệp.", ephemeral=True)
        counts = {}
        for t in game["votes"].values():
            counts[t] = counts.get(t, 0) + 1
        need = len(game["players"]) // 2 + 1
        for uid, count in counts.items():
            if count >= need:
                game["done"] = True
                self._spy.pop(channel_id, None)
                channel = interaction.channel
                if uid == game["spy"]:
                    for pid in game["players"]:
                        if pid != uid:
                            user = self._user(pid)
                            nk.add_gold(user, 500)
                            self._save(user)
                    await channel.send(
                        f"{self.em('yan5_trophy', channel.guild)} Bắt đúng "
                        f"gián điệp <@{uid}>! Địa điểm **{game['place']}**. "
                        "Mọi người còn lại +500 Gold.")
                else:
                    await channel.send(
                        f"{self.em('yan10_cross', channel.guild)} Tố cáo sai! "
                        f"<@{uid}> không phải gián điệp. Gián điệp thật là "
                        f"<@{game['spy']}>, địa điểm **{game['place']}**.")
                break

    async def spy_guess(self, interaction, channel_id, guess):
        game = self._spy.get(channel_id)
        if not game or game["done"] or interaction.user.id != game["spy"]:
            return await interaction.response.send_message(
                "Chỉ gián điệp đoán được.", ephemeral=True)
        game["done"] = True
        self._spy.pop(channel_id, None)
        if guess.strip().lower() == game["place"].lower():
            user = self._user(game["spy"])
            nk.add_gold(user, 1000)
            self._save(user)
            await interaction.response.send_message(
                f"{self.em('yan5_spy', interaction.guild)} Gián điệp "
                f"<@{game['spy']}> đoán đúng địa điểm **{game['place']}** "
                "và thắng +1,000 Gold!")
        else:
            await interaction.response.send_message(
                f"{self.em('yan10_cross', interaction.guild)} Gián điệp "
                f"<@{game['spy']}> đoán sai (**{guess}**), địa điểm thật "
                f"**{game['place']}**. Dân thắng!")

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
            raw = cog.em("yan5_" + choice, guild)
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
    """Tham gia / Bắt đầu / Hủy cho lobby ma sói + spyfall."""

    def __init__(self, cog, kind):
        super().__init__(timeout=None)
        self.cog, self.kind = cog, kind
        for label, style, action in (
                ("Tham gia / Rời", discord.ButtonStyle.success, "join"),
                ("Bắt đầu", discord.ButtonStyle.primary, "start"),
                ("Hủy", discord.ButtonStyle.danger, "cancel")):
            button = discord.ui.Button(
                label=label, style=style,
                custom_id=f"inky_lobby_{kind}:{action}")
            button.callback = self._make(action)
            self.add_item(button)

    def _make(self, action):
        async def callback(interaction):
            if action == "join":
                await self.cog.lobby_join(interaction, self.kind)
            elif action == "start":
                await self.cog.lobby_start(interaction, self.kind)
            else:
                await self.cog.lobby_cancel(interaction, self.kind)
        return callback


class TargetView(discord.ui.View):
    """Nút chọn mục tiêu: sói cắn / tiên tri soi / bảo vệ / vote ngày."""

    def __init__(self, cog, channel_id, action, targets, public=False):
        super().__init__(timeout=120)
        self.cog, self.channel_id, self.action = cog, channel_id, action
        for i, uid in enumerate(targets[:20]):
            button = discord.ui.Button(
                label=f"Người {i + 1}", style=discord.ButtonStyle.secondary,
                custom_id=f"inky_ww:{action}:{uid}", row=i // 5)
            button.callback = self._make(uid)
            self.add_item(button)

    def _make(self, target):
        async def callback(interaction):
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
    def __init__(self, cog, channel_id, players):
        super().__init__(timeout=gl.SPY_SECONDS)
        self.cog, self.channel_id = cog, channel_id
        for i, uid in enumerate(players[:12]):
            button = discord.ui.Button(
                label=f"Tố cáo {i + 1}",
                style=discord.ButtonStyle.danger,
                custom_id=f"yan5_spy:vote:{uid}", row=i // 4)
            button.callback = self._make_vote(uid)
            self.add_item(button)
        guess = discord.ui.Button(
            label="Đoán địa điểm (gián điệp)",
            style=discord.ButtonStyle.primary,
            custom_id="yan5_spy:guess", row=3)
        guess.callback = self._guess
        self.add_item(guess)

    def _make_vote(self, target):
        async def callback(interaction):
            await self.cog.spy_vote(interaction, self.channel_id, target)
        return callback

    async def _guess(self, interaction):
        await interaction.response.send_modal(
            SpyGuessModal(self.cog, self.channel_id))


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
            content=f"{self.cog.em('yan5_bag', interaction.guild)} "
                    f"<@{game['owner']}> rút **{payout:,}** Gold "
                    f"(cược {game['bet']:,}).", view=None)
