"""6 cách kiếm Gold: work, crime, rob, hunt, dig, wheel.

Bảng Components V2 container nút trong khung, animation sửa bảng
từng nhịp, emoji animated `yan19_*` ready-made emoji.gg. Cooldown
lưu timestamp trong user record (``earn_cd_<lệnh>``) nên bền qua
restart; kết quả + tiền + cooldown chốt TRƯỚC animation để restart
giữa chừng không mất tiền/không nhận đôi, animation chỉ lộ kết quả.
Cân bằng quanh nối từ +300/từ: thưởng vừa, cooldown dài dần theo
mức thưởng, wheel EV ~670 Gold/12 giờ.
"""
import asyncio
import random
import re
import time

import discord
from discord.ext import commands

from . import neko_logic as nk
from .common import BoardView, ack_interaction, board_kwargs

GREEN = discord.Color.from_rgb(46, 204, 113)
RED = discord.Color.from_rgb(231, 76, 60)
YELLOW = discord.Color.from_rgb(241, 196, 15)
PURPLE = discord.Color.from_rgb(155, 89, 182)
ORANGE = discord.Color.from_rgb(230, 126, 34)
PINK = discord.Color.from_rgb(236, 72, 153)
BLUE = discord.Color.from_rgb(0, 168, 255)
GREY = discord.Color.from_rgb(127, 140, 141)

COOLDOWNS = {"work": 3600, "crime": 7200, "rob": 14400,
             "hunt": 1800, "dig": 2700, "wheel": 43200}
LABELS = {"work": "đi làm", "crime": "làm phi vụ", "rob": "cướp",
          "hunt": "săn thú", "dig": "đào đất", "wheel": "quay vòng quay"}

JOBS = [
    ("🍵", "Pha trà sữa", "pha từng ly trà sữa, trân châu dai vừa tới"),
    ("🛵", "Giao hàng", "phi xe giao đơn khắp phố, không trễ phút nào"),
    ("🔧", "Sửa xe", "vặn từng con ốc, máy nổ êm ru"),
    ("🎙️", "Streamer", "live chém gió, khán giả donate lia lịa"),
    ("👨‍🍳", "Đầu bếp", "đứng bếp xào nấu, khách khen nức nở"),
    ("🎨", "Vẽ commission", "cày tranh đặt hàng, nét nào ra nét đó"),
    ("🧋", "Bán nước vỉa hè", "pha chế mỏi tay, khách xếp hàng dài"),
    ("💻", "Code thuê", "fix bug xuyên đêm, khách trả tiền tươi"),
]
CRIMES = [
    "lẻn vào kho lấy trộm thùng hàng",
    "hack máy bán nước tự động nhả xu",
    "tráo vé số trúng thưởng ở tiệm tạp hóa",
    "đột nhập két sắt tiệm vàng lúc nửa đêm",
    "buôn lậu trà sữa qua biên giới Động Yan",
    "giả danh shipper cuỗm gói hàng giá trị",
]
# (độ hiếm, trọng số, min, max, [(emoji_key|unicode, tên)])
HUNT_TIERS = [
    ("Thường", 60, 300, 1200,
     [("yan19_rabbit", "Thỏ rừng"), ("🐔", "Gà rừng"),
      ("🦆", "Vịt trời"), ("🐿️", "Sóc nâu")]),
    ("Hiếm", 30, 1200, 3500,
     [("yan19_deer", "Nai vàng"), ("🦊", "Cáo lửa"),
      ("🦉", "Cú tuyết"), ("🐗", "Heo rừng")]),
    ("Huyền thoại", 10, 3500, 8000,
     [("🦄", "Kỳ lân hồng"), ("🐉", "Rồng con"),
      ("🦚", "Công ngũ sắc"), ("🐺", "Sói bạc")]),
]
DIG_TIERS = [
    ("xu cổ", 55, 200, 1000, "🪙"),
    ("đá quý", 35, 1000, 3000, "💎"),
    ("rương kho báu", 10, 3000, 6000, "yan19_chest"),
]
WHEEL_PRIZES = [(0, 25), (200, 30), (500, 22), (1000, 13),
                (2000, 6), (5000, 3), (10000, 1)]
ROB_MIN_VICTIM = 1000
ROB_MAX_STEAL = 10000


def fmt_left(seconds: float) -> str:
    """Giây còn lại -> '2 giờ 5 phút' / '29 phút 10 giây' / '45 giây'."""
    s = max(0, int(seconds + 0.999))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h} giờ {m} phút" if m else f"{h} giờ"
    if m:
        return f"{m} phút {sec} giây" if sec else f"{m} phút"
    return f"{sec} giây"


def cooldown_left(user: dict, kind: str, now: float | None = None) -> float:
    """Giây cooldown còn lại của lệnh, 0 nếu dùng được ngay."""
    last = float(user.get(f"earn_cd_{kind}", 0) or 0)
    return max(0.0, last + COOLDOWNS[kind] - (now or time.time()))


def _pick_weighted(rng, rows):
    total = sum(r[1] for r in rows)
    roll = rng.uniform(0, total)
    for row in rows:
        roll -= row[1]
        if roll <= 0:
            return row
    return rows[-1]


def roll_work(rng):
    job = rng.choice(JOBS)
    return {"job": job, "amount": rng.randint(600, 2000)}


def roll_crime(rng, balance: int):
    deed = rng.choice(CRIMES)
    if rng.random() < 0.65:
        return {"deed": deed, "ok": True,
                "amount": rng.randint(1500, 5000)}
    fine = min(balance, rng.randint(800, 2500))
    return {"deed": deed, "ok": False, "amount": -fine}


def roll_rob(rng, victim_balance: int, robber_balance: int):
    if rng.random() < 0.55:
        pct = rng.randint(5, 15)
        amount = min(ROB_MAX_STEAL, victim_balance * pct // 100)
        return {"ok": True, "pct": pct, "amount": amount}
    return {"ok": False, "pct": 0,
            "amount": -min(robber_balance, 1000)}


def roll_hunt(rng):
    if rng.random() < 0.20:
        return {"ok": False, "amount": 0}
    rarity, _w, lo, hi, animals = _pick_weighted(rng, HUNT_TIERS)
    return {"ok": True, "rarity": rarity,
            "animal": rng.choice(animals),
            "amount": rng.randint(lo, hi)}


def roll_dig(rng):
    if rng.random() < 0.25:
        return {"ok": False, "amount": 0}
    name, _w, lo, hi, icon = _pick_weighted(rng, DIG_TIERS)
    return {"ok": True, "find": name, "icon": icon,
            "amount": rng.randint(lo, hi)}


def roll_wheel(rng):
    return _pick_weighted(rng, [(p, w) for p, w in WHEEL_PRIZES])[0]


def _earn_cog(interaction):
    return interaction.client.get_cog("Earn")


class EarnBalButton(discord.ui.DynamicItem[discord.ui.Button],
                    template=r"inky_earn_bal:(?P<uid>[0-9]+)"):
    """Nút xem số dư trong bảng kiếm tiền, sống qua restart."""

    def __init__(self, uid: int):
        super().__init__(discord.ui.Button(
            label="Số dư của tôi", emoji="💰",
            style=discord.ButtonStyle.secondary,
            custom_id=f"inky_earn_bal:{uid}"))
        self.uid = uid

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]))

    async def callback(self, interaction: discord.Interaction):
        cog = _earn_cog(interaction)
        if cog is None:
            return
        await ack_interaction(interaction, ephemeral=True)
        user = cog._user(interaction.user.id)
        gold = cog.gold(interaction.guild)
        await interaction.followup.send(
            f"💰 {interaction.user.mention} đang có "
            f"**{nk.gold_of(user):,}** {gold}.", ephemeral=True)


EARN_DYNAMIC_ITEMS = (EarnBalButton,)


class Earn(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self.rng = random.Random()

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        if name.startswith("yan"):
            got = self.emoji.get(name, guild) if self.emoji else ""
            return got or {"yan19_work": "👨‍🍳", "yan19_thief": "🥷",
                           "yan19_police": "🚨", "yan19_ninja": "🥷",
                           "yan19_deer": "🦌", "yan19_rabbit": "🐇",
                           "yan19_pickaxe": "⛏️", "yan19_chest": "🧰",
                           "yan19_wheel": "🎡"}.get(name, "")
        return name

    def gold(self, guild=None):
        return self.em("yan8_gold", guild) or "💸"

    def _user(self, uid):
        return self.store.user(uid)

    def _save(self, user):
        self.store.save_user(user)

    def _board(self, uid, text, accent):
        return BoardView().set_board(
            text=text, accent=accent, rows=[[EarnBalButton(uid)]])

    def _chips(self, guild, *, delta=None, balance=None, kind=None):
        gold = self.gold(guild)
        parts = []
        if delta is not None:
            label = "Nhận" if delta > 0 else "Phạt" if delta < 0 \
                else "Nhận"
            parts.append(f"{label}: `{abs(delta):,}` {gold}")
        if balance is not None:
            parts.append(f"Số dư mới: `{balance:,}` {gold}")
        if kind:
            parts.append(
                f"Hồi chiêu: `{fmt_left(COOLDOWNS[kind])}`")
        return "  ".join(parts)

    async def _cooldown_board(self, ctx, kind, left, user):
        icon = {"work": "yan19_work", "crime": "yan19_thief",
                "rob": "yan19_ninja", "hunt": "yan19_deer",
                "dig": "yan19_pickaxe", "wheel": "yan19_wheel"}[kind]
        text = (f"**{self.em(icon, ctx.guild)} {ctx.author.mention} "
                f"chưa {LABELS[kind]} tiếp được!**\n"
                f"Còn lại: `{fmt_left(left)}`  "
                f"Số dư: `{nk.gold_of(user):,}` {self.gold(ctx.guild)}\n"
                f"⏳ Nghỉ ngơi chút rồi quay lại nhé.")
        await ctx.send(view=self._board(ctx.author.id, text, GREY))

    async def _animate(self, ctx, uid, frames, final_text, accent,
                       frame_accent=None, delay=0.55):
        """Gửi bảng khung đầu, sửa từng nhịp animation, chốt bảng cuối.

        Tiền/cooldown đã chốt trước khi gọi nên animation lỗi/restart
        giữa chừng cũng không mất hay nhân đôi tiền.
        """
        msg = await ctx.send(view=self._board(
            uid, frames[0], frame_accent or accent))
        for frame in frames[1:]:
            await asyncio.sleep(delay)
            try:
                await msg.edit(**board_kwargs(self._board(
                    uid, frame, frame_accent or accent)))
            except discord.HTTPException:
                return msg
        await asyncio.sleep(delay)
        try:
            await msg.edit(**board_kwargs(
                self._board(uid, final_text, accent)))
        except discord.HTTPException:
            pass
        return msg

    @staticmethod
    def _bar(step, total=6):
        filled = round(step / total * 10)
        return "`" + "▓" * filled + "░" * (10 - filled) + "`"

    def _claim(self, ctx, kind):
        """(user, left): left>0 còn cooldown; ngược lại đã ghi mốc
        cooldown vào user (chưa lưu, caller lưu cùng tiền)."""
        user = self._user(ctx.author.id)
        left = cooldown_left(user, kind)
        if left > 0:
            return user, left
        user[f"earn_cd_{kind}"] = time.time()
        return user, 0.0

    # -- work ---------------------------------------------------------------
    @commands.hybrid_command(
        name="work", description="Đi làm kiếm 600-2.000 Gold (hồi 1 giờ)")
    async def work(self, ctx):
        user, left = self._claim(ctx, "work")
        if left:
            return await self._cooldown_board(ctx, "work", left, user)
        result = roll_work(self.rng)
        icon, job, doing = result["job"]
        amount = result["amount"]
        balance = nk.add_gold(user, amount)
        self._save(user)
        head = (f"**{self.em('yan19_work', ctx.guild)} "
                f"{ctx.author.mention} đi làm: {icon} {job}**")
        frames = [f"{head}\n{doing}...\n{self._bar(i)} "
                  f"`{i * 100 // 6}%`" for i in range(1, 7)]
        final = (f"{head}\n✅ Xong ca! {doing}, sếp trả lương liền tay.\n"
                 + self._chips(ctx.guild, delta=amount,
                               balance=balance, kind="work"))
        await self._animate(ctx, ctx.author.id, frames, final, GREEN,
                            frame_accent=BLUE)

    # -- crime --------------------------------------------------------------
    @commands.hybrid_command(
        name="crime",
        description="Làm phi vụ: 65% ăn 1.500-5.000, bị bắt phạt (hồi 2 giờ)")
    async def crime(self, ctx):
        user, left = self._claim(ctx, "crime")
        if left:
            return await self._cooldown_board(ctx, "crime", left, user)
        result = roll_crime(self.rng, nk.gold_of(user))
        amount = result["amount"]
        balance = nk.add_gold(user, amount)
        self._save(user)
        thief = self.em("yan19_thief", ctx.guild)
        head = f"**{thief} {ctx.author.mention} {result['deed']}...**"
        sneaks = ["🤫 Lén lút từng bước, không ai thấy...",
                  "👀 Ngó trước ngó sau, camera quay đi chỗ khác...",
                  "🧤 Đeo găng tay, không để lại dấu vết...",
                  "🏃 Chuồn êm qua ngõ sau..."]
        frames = [f"{head}\n{s}\n{self._bar(i + 2)}"
                  for i, s in enumerate(sneaks)]
        if result["ok"]:
            final = (f"{head}\n{thief} Trót lọt! Phi vụ thành công, "
                     f"ôm trọn chiến lợi phẩm.\n"
                     + self._chips(ctx.guild, delta=amount,
                                   balance=balance, kind="crime"))
            accent = PURPLE
        else:
            police = self.em("yan19_police", ctx.guild)
            final = (f"{head}\n{police} Bị bắt quả tang! "
                     f"Nộp phạt rồi mới được thả.\n"
                     + self._chips(ctx.guild, delta=amount,
                                   balance=balance, kind="crime"))
            accent = RED
        await self._animate(ctx, ctx.author.id, frames, final, accent,
                            frame_accent=PURPLE)

    # -- rob ----------------------------------------------------------------
    @commands.hybrid_command(
        name="rob",
        description="Cướp 5-15% Gold của người khác (hồi 4 giờ)")
    @discord.app_commands.describe(
        nguoi="Người bị cướp (số dư từ 1.000 Gold)")
    async def rob(self, ctx, nguoi: discord.Member):
        if nguoi.id == ctx.author.id:
            return await ctx.send(
                "🥷 Tự cướp chính mình thì tiền vẫn của bạn thôi.")
        if nguoi.bot:
            return await ctx.send("🥷 Bot không có túi tiền đâu bạn.")
        user, left = self._claim(ctx, "rob")
        if left:
            return await self._cooldown_board(ctx, "rob", left, user)
        victim = self._user(nguoi.id)
        if nk.gold_of(victim) < ROB_MIN_VICTIM:
            # Chưa cướp được thì không tính cooldown.
            user.pop("earn_cd_rob", None)
            return await ctx.send(
                f"🥷 {nguoi.mention} nghèo quá "
                f"(dưới {ROB_MIN_VICTIM:,} Gold), tha cho người ta đi.")
        result = roll_rob(self.rng, nk.gold_of(victim),
                          nk.gold_of(user))
        amount = result["amount"]
        if result["ok"]:
            nk.add_gold(victim, -amount)
            balance = nk.add_gold(user, amount)
        else:
            balance = nk.add_gold(user, amount)  # amount âm
            nk.add_gold(victim, -amount)
        self._save(victim)
        self._save(user)
        ninja = self.em("yan19_ninja", ctx.guild)
        head = (f"**{ninja} {ctx.author.mention} rình cướp "
                f"{nguoi.mention}...**")
        frames = [f"{head}\n🌑 Núp trong bóng tối chờ thời cơ...",
                  f"{head}\n👣 Rón rén áp sát từ phía sau...",
                  f"{head}\n💨 Ra tay chớp nhoáng!"]
        if result["ok"]:
            final = (f"{head}\n{ninja} Cướp thành công "
                     f"**{result['pct']}%** túi tiền của "
                     f"{nguoi.mention} rồi biến mất trong khói!\n"
                     + self._chips(ctx.guild, delta=amount,
                                   balance=balance, kind="rob")
                     + f"\n{nguoi.mention} còn "
                     f"`{nk.gold_of(victim):,}` {self.gold(ctx.guild)}")
            accent = ORANGE
        else:
            police = self.em("yan19_police", ctx.guild)
            final = (f"{head}\n{police} Bị {nguoi.mention} tóm cổ! "
                     f"Phải đền bù **{abs(amount):,}** "
                     f"{self.gold(ctx.guild)} cho nạn nhân.\n"
                     + self._chips(ctx.guild, delta=amount,
                                   balance=balance, kind="rob"))
            accent = RED
        await self._animate(ctx, ctx.author.id, frames, final, accent,
                            frame_accent=ORANGE)

    # -- hunt ---------------------------------------------------------------
    @commands.hybrid_command(
        name="hunt",
        description="Săn thú bán lấy Gold, thú huyền thoại tới 8.000 (hồi 30 phút)")
    async def hunt(self, ctx):
        user, left = self._claim(ctx, "hunt")
        if left:
            return await self._cooldown_board(ctx, "hunt", left, user)
        result = roll_hunt(self.rng)
        amount = result["amount"]
        balance = nk.add_gold(user, amount)
        self._save(user)
        deer = self.em("yan19_deer", ctx.guild)
        head = f"**{deer} {ctx.author.mention} vào rừng săn thú...**"
        frames = [f"{head}\n🌲🌳🌲 Lần theo dấu chân trong rừng sâu...",
                  f"{head}\n🍃🌿🍃 Bụi cây rung động, có gì đó đang tới...",
                  f"{head}\n🏹 Giương cung, nín thở chờ đợi..."]
        if result["ok"]:
            icon, animal = result["animal"]
            final = (f"{head}\n{self.em(icon, ctx.guild)} Bắt được "
                     f"**{animal}** ({result['rarity']})! "
                     f"Bán cho thương lái được giá hời.\n"
                     + self._chips(ctx.guild, delta=amount,
                                   balance=balance, kind="hunt"))
            accent = GREEN if result["rarity"] != "Huyền thoại" \
                else YELLOW
        else:
            final = (f"{head}\n🍂 Rừng vắng tanh, tay trắng trở về. "
                     f"Lần sau may mắn hơn nhé!\n"
                     + self._chips(ctx.guild, delta=0,
                                   balance=balance, kind="hunt"))
            accent = GREY
        await self._animate(ctx, ctx.author.id, frames, final, accent,
                            frame_accent=GREEN)

    # -- dig ----------------------------------------------------------------
    @commands.hybrid_command(
        name="dig",
        description="Đào đất tìm xu/đá quý/rương kho báu (hồi 45 phút)")
    async def dig(self, ctx):
        user, left = self._claim(ctx, "dig")
        if left:
            return await self._cooldown_board(ctx, "dig", left, user)
        result = roll_dig(self.rng)
        amount = result["amount"]
        balance = nk.add_gold(user, amount)
        self._save(user)
        pick = self.em("yan19_pickaxe", ctx.guild)
        head = f"**{pick} {ctx.author.mention} đào đất tìm kho báu...**"
        frames = []
        for i in range(1, 6):
            depth = "🟫" * i + "⬜" * (5 - i)
            frames.append(f"{head}\n{pick} Nhát cuốc thứ {i}... "
                          f"keng keng!\n{depth} sâu `{i * 20}cm`")
        if result["ok"]:
            final = (f"{head}\n{self.em(result['icon'], ctx.guild)} "
                     f"Đào trúng **{result['find']}**! "
                     f"Đổi ra Gold liền tay.\n"
                     + self._chips(ctx.guild, delta=amount,
                                   balance=balance, kind="dig"))
            accent = YELLOW if result["find"] == "rương kho báu" \
                else ORANGE
        else:
            final = (f"{head}\n🪨 Đào trúng cục đá to đùng, "
                     f"không có gì hết. Tay trắng!\n"
                     + self._chips(ctx.guild, delta=0,
                                   balance=balance, kind="dig"))
            accent = GREY
        await self._animate(ctx, ctx.author.id, frames, final, accent,
                            frame_accent=ORANGE, delay=0.5)

    # -- wheel --------------------------------------------------------------
    @commands.hybrid_command(
        name="wheel",
        description="Vòng quay may mắn miễn phí, trúng tới 10.000 Gold (hồi 12 giờ)")
    async def wheel(self, ctx):
        user, left = self._claim(ctx, "wheel")
        if left:
            return await self._cooldown_board(ctx, "wheel", left, user)
        prize = roll_wheel(self.rng)
        balance = nk.add_gold(user, prize)
        self._save(user)
        wheel = self.em("yan19_wheel", ctx.guild)
        head = (f"**{wheel} {ctx.author.mention} quay "
                f"vòng quay may mắn!**")
        slots = [p for p, _w in WHEEL_PRIZES]
        # Ô chạy chậm dần rồi dừng đúng ô trúng: dãy chỉ số kết thúc
        # tại vị trí giải, bước nhảy thu hẹp dần.
        target = slots.index(prize)
        seq = []
        idx = self.rng.randrange(len(slots))
        for step in (5, 4, 3, 2, 1, 1):
            idx = (idx + step) % len(slots)
            seq.append(idx)
        # Dịch cả dãy để ô cuối là giải trúng, giữ nhịp chậm dần.
        shift = (target - seq[-1]) % len(slots)
        seq = [(i + shift) % len(slots) for i in seq]
        frames = []
        for n, i in enumerate(seq):
            cells = []
            for j, p in enumerate(slots):
                label = f"{p:,}" if p else "0"
                cells.append(f"**【{label}】**" if j == i else label)
            frames.append(
                f"{head}\n{' │ '.join(cells)}\n"
                f"{wheel} {'Quay quay quay...' if n < 3 else 'Chậm dần...'}")
        if prize:
            final = (f"{head}\n{frames[-1].splitlines()[1]}\n"
                     f"🎉 Trúng **{prize:,}** {self.gold(ctx.guild)}!\n"
                     + self._chips(ctx.guild, delta=prize,
                                   balance=balance, kind="wheel"))
            accent = YELLOW if prize >= 5000 else GREEN
        else:
            final = (f"{head}\n{frames[-1].splitlines()[1]}\n"
                     f"🍂 Ô 0 rồi, chúc may mắn lần quay sau!\n"
                     + self._chips(ctx.guild, delta=0,
                                   balance=balance, kind="wheel"))
            accent = GREY
        await self._animate(ctx, ctx.author.id, frames, final, accent,
                            frame_accent=PINK, delay=0.6)
