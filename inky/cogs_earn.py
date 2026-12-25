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
import io
import math
import random
import re
import time
from datetime import datetime, timedelta, timezone

from PIL import Image, ImageDraw, ImageFont

import discord
from discord.ext import commands

from . import earn_data as ed, neko_logic as nk
from .common import BoardView, _btn_emoji, ack_interaction, board_kwargs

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

JOBS = [(f"yan31_{icon}", label, desc)
        for _k, label, icon, _lo, _hi, desc in ed.JOBS]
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


def roll_work(rng, job_key=None):
    job = ed.JOB[job_key] if job_key in ed.JOB else rng.choice(ed.JOBS)
    return {"job": (f"yan31_{job[2]}", job[1], job[5]),
            "job_key": job[0],
            "amount": rng.randint(job[3], job[4])}


def work_final_amount(base, level, streak, choice, rng):
    """Lương cuối: cấp nghề + chuỗi ngày (có trần) rồi sự kiện.
    Nghỉ ngơi +15% chắc chắn; tăng ca 60% +50%, 40% +10% (mệt
    nhưng không bao giờ bị trừ tiền)."""
    amount = base * (1 + ed.level_bonus(level))
    amount += min(ed.STREAK_BONUS_CAP,
                  ed.STREAK_BONUS_PER_DAY * max(0, streak - 1))
    if choice == "overtime":
        ok = rng.random() < 0.60
        return int(round(amount * (1.50 if ok else 1.10))), ok
    return int(round(amount * 1.15)), True


_WHEEL_COLORS = [(148, 163, 184), (56, 189, 248), (45, 212, 191),
                 (167, 139, 250), (244, 114, 182), (251, 146, 60),
                 (250, 204, 21)]


def _font(size, bold=True):
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
                 if bold else
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass
    return ImageFont.load_default()


def wheel_image(angle_deg: float, highlight: int | None = None) -> bytes:
    """Ảnh vòng quay PIL 640px: 7 ô màu theo giải, kim chỉ trên cùng.
    angle_deg là góc quay của bánh; ô i chiếm [i*360/7,(i+1)*360/7)
    tính từ kim theo chiều kim đồng hồ khi angle=0."""
    size, center, radius = 640, 320, 272
    img = Image.new("RGB", (size, size), (24, 28, 42))
    d = ImageDraw.Draw(img)
    n = len(WHEEL_PRIZES)
    seg = 360 / n
    for i, (prize, _w) in enumerate(WHEEL_PRIZES):
        start = -90 + angle_deg + i * seg
        color = _WHEEL_COLORS[i]
        if highlight is not None and i != highlight:
            color = tuple(int(c * 0.55) for c in color)
        d.pieslice([center - radius, center - radius,
                    center + radius, center + radius],
                   start, start + seg, fill=color,
                   outline=(24, 28, 42), width=5)
        mid = math.radians(start + seg / 2)
        label = f"{prize:,}" if prize else "0"
        for dist, fsize in ((radius * 0.72, 34),):
            x = center + dist * math.cos(mid)
            y = center + dist * math.sin(mid)
            d.text((x, y), label, font=_font(fsize), anchor="mm",
                   fill=(15, 23, 42),
                   stroke_width=2, stroke_fill=(255, 255, 255))
    d.ellipse([center - 78, center - 78, center + 78, center + 78],
              fill=(35, 40, 58), outline=(250, 204, 21), width=6)
    d.text((center, center - 16), "INKY", font=_font(34),
           anchor="mm", fill=(250, 204, 21))
    d.text((center, center + 26), "MAY MẮN", font=_font(22),
           anchor="mm", fill=(255, 255, 255))
    # Kim chỉ + viền ngoài + bóng đèn quanh bánh
    d.polygon([(center - 26, 8), (center + 26, 8), (center, 74)],
              fill=(239, 68, 68), outline=(255, 255, 255))
    d.ellipse([center - radius - 14, center - radius - 14,
               center + radius + 14, center + radius + 14],
              outline=(250, 204, 21), width=8)
    for i in range(28):
        a = math.radians(i * 360 / 28)
        x = center + (radius + 14) * math.cos(a)
        y = center + (radius + 14) * math.sin(a)
        d.ellipse([x - 7, y - 7, x + 7, y + 7],
                  fill=(255, 240, 170) if i % 2 else (244, 114, 182))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def wheel_final_angle(prize_index: int, turns: int = 3) -> float:
    """Góc cuối để tâm ô trúng nằm đúng dưới kim (trên cùng)."""
    seg = 360 / len(WHEEL_PRIZES)
    return turns * 360 - (prize_index * seg + seg / 2)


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

    def __init__(self, uid: int, emoji=None):
        super().__init__(discord.ui.Button(
            label="Số dư của tôi", emoji=_btn_emoji(emoji),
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
        bag = cog.em("yan31_bag", interaction.guild)
        await interaction.followup.send(
            f"{bag} {interaction.user.mention} đang có "
            f"**{nk.gold_of(user):,}** {gold}.", ephemeral=True)


class EarnActionButton(discord.ui.DynamicItem[discord.ui.Button],
                       template=r"inky_earn:(?P<uid>[0-9]+):"
                                r"(?P<action>[a-z]+):(?P<arg>[a-z0-9_-]*)"):
    """Nút work (chọn việc/sự kiện) + wheel (quay lại), persistent.
    Chỉ chủ board bấm được; trạng thái pending nằm trong user record
    nên restart giữa chừng vẫn chốt đúng một lần."""

    def __init__(self, uid, action, label, arg="", emoji=None,
                 style=None, disabled=False):
        super().__init__(discord.ui.Button(
            label=label, emoji=_btn_emoji(emoji),
            style=style or discord.ButtonStyle.secondary,
            custom_id=f"inky_earn:{uid}:{action}:{arg}",
            disabled=disabled))
        self.uid, self.action, self.arg = int(uid), action, arg

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]), match["action"], item.label,
                   match["arg"], style=item.style)

    async def callback(self, interaction):
        cog = _earn_cog(interaction)
        if cog:
            await cog.earn_action(interaction, self.uid, self.action,
                                  self.arg)


EARN_DYNAMIC_ITEMS = (EarnBalButton, EarnActionButton)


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
            return self.emoji.get(name, guild) if self.emoji else ""
        return name

    def gold(self, guild=None):
        return self.em("yan8_gold", guild)

    def _user(self, uid):
        return self.store.user(uid)

    def _save(self, user):
        self.store.save_user(user)

    def _board(self, uid, text, accent, guild=None, rows=None,
               image=None):
        if rows is None:
            rows = [[EarnBalButton(
                uid, self.em("yan31_bag", guild))]]
        return BoardView(timeout=None).set_board(
            text=text, accent=accent, rows=rows, image=image)

    def _chips(self, guild, *, delta=None, balance=None, kind=None):
        gold = self.gold(guild)
        parts = []
        if delta is not None:
            label = "Nhận" if delta > 0 else "Phạt" if delta < 0 \
                else "Nhận"
            parts.append(f"{label}: **{abs(delta):,}** {gold}")
        if balance is not None:
            parts.append(f"Số dư mới: **{balance:,}** {gold}")
        if kind:
            parts.append(
                f"Hồi chiêu: **{fmt_left(COOLDOWNS[kind])}**")
        return " • ".join(parts)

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
    def _work_state(self, user):
        return user.setdefault("work", {"xp": {}, "streak": 0,
                                        "last_day": "", "pending": None})

    def work_board(self, member, guild=None, note=""):
        user = self._user(member.id)
        state = self._work_state(user)
        left = cooldown_left(user, "work")
        lines = [
            f"# {self.em('yan31_briefcase', guild)} Đi Làm Kiếm Gold",
            f"{member.mention} chọn 1 việc nhé — lương rõ ràng, "
            f"không bao giờ bị phạt tiền.",
            f"Chuỗi ngày làm: **{state.get('streak', 0)} ngày** "
            f"(thưởng chuỗi tối đa +250) • Số dư "
            f"**{nk.gold_of(user):,}** {self.gold(guild)}",
        ]
        if left > 0:
            reopen = int(time.time() + left)
            lines.append(
                f"{self.em('yan31_clock', guild)} Đang hồi chiêu, "
                f"mở lại <t:{reopen}:R> (<t:{reopen}:t>).")
        for key, label, icon, lo, hi, desc in ed.JOBS:
            level, _x, _n = ed.job_level(
                int((state.get("xp") or {}).get(key, 0)))
            bonus = int(ed.level_bonus(level) * 100)
            lines.append(
                f"{self.em(f'yan31_{icon}', guild)} **{label}** "
                f"cấp nghề {level} (+{bonus}%) — lương "
                f"**{lo:,}-{hi:,}** • {desc}")
        lines.append("Làm xong có sự kiện: **Tăng ca** 60% lương "
                     "x1.5 / 40% x1.1, hoặc **Nghỉ ngơi** x1.15 chắc "
                     "chắn.")
        if note:
            lines.append(note)
        uid = member.id
        rows = []
        for chunk in (ed.JOBS[:4], ed.JOBS[4:]):
            rows.append([
                EarnActionButton(
                    uid, "job", label, key,
                    self.em(f"yan31_{icon}", guild),
                    discord.ButtonStyle.primary, disabled=left > 0)
                for key, label, icon, _lo, _hi, _d in chunk])
        rows.append([EarnBalButton(uid, self.em("yan31_bag", guild))])
        return self._board(uid, "\n".join(lines), BLUE, guild, rows)

    def _work_event_board(self, member, guild, pending):
        job = ed.JOB[pending["job"]]
        text = (
            f"# {self.em(f'yan31_{job[2]}', guild)} {job[1]} — "
            f"sắp xong ca!\n"
            f"{member.mention} lương gốc ca này khoảng "
            f"**{pending['base']:,}** {self.gold(guild)} "
            f"(cấp nghề {pending['level']}, chuỗi "
            f"{pending['streak']} ngày).\n"
            f"Sếp hỏi: tăng ca thêm chút không?\n"
            f"**Tăng ca:** 60% lương x1.5, 40% mệt nên x1.1 "
            f"(không bị trừ tiền).\n"
            f"**Nghỉ ngơi:** lương x1.15 chắc chắn, khỏe người.")
        uid = member.id
        rows = [[
            EarnActionButton(uid, "workevent", "Tăng ca", "overtime",
                             self.em("yan31_fire", guild),
                             discord.ButtonStyle.danger),
            EarnActionButton(uid, "workevent", "Nghỉ ngơi", "rest",
                             self.em("yan31_moon", guild),
                             discord.ButtonStyle.success),
            EarnBalButton(uid, self.em("yan31_bag", guild)),
        ]]
        return self._board(uid, text, ORANGE, guild, rows)

    async def _choose_job(self, interaction, job_key):
        member, guild = interaction.user, interaction.guild
        user = self._user(member.id)
        state = self._work_state(user)
        if state.get("pending"):
            return await interaction.edit_original_response(
                **board_kwargs(self._work_event_board(
                    member, guild, state["pending"])))
        left = cooldown_left(user, "work")
        if left > 0:
            return await interaction.edit_original_response(
                **board_kwargs(self.work_board(member, guild)))
        user["earn_cd_work"] = time.time()
        result = roll_work(self.rng, job_key)
        vn = datetime.now(timezone(timedelta(hours=7))).date()
        last_day = state.get("last_day") or ""
        if last_day == (vn - timedelta(days=1)).isoformat():
            state["streak"] = int(state.get("streak", 0)) + 1
        elif last_day != vn.isoformat():
            state["streak"] = 1
        state["last_day"] = vn.isoformat()
        level = ed.job_level(
            int((state.get("xp") or {}).get(job_key, 0)))[0]
        pending = {"job": job_key, "base": result["amount"],
                   "level": level, "streak": int(state["streak"]),
                   "at": time.time()}
        state["pending"] = pending
        self._save(user)
        job = ed.JOB[job_key]
        head = (f"# {self.em(f'yan31_{job[2]}', guild)} {job[1]}\n"
                f"{member.mention} {job[5]}...")
        for i in (1, 2, 3):
            await interaction.edit_original_response(**board_kwargs(
                self._board(member.id,
                            f"{head}\n{self._bar(i * 2)} "
                            f"**{i * 33}%** ca làm",
                            BLUE, guild, rows=[])))
            await asyncio.sleep(0.6)
        await interaction.edit_original_response(**board_kwargs(
            self._work_event_board(member, guild, pending)))

    async def _resolve_work_event(self, interaction, choice):
        member, guild = interaction.user, interaction.guild
        user = self._user(member.id)
        state = self._work_state(user)
        pending = state.get("pending")
        if not pending:
            return await interaction.edit_original_response(
                **board_kwargs(self.work_board(
                    member, guild,
                    "Ca này chốt lương rồi, không nhận đôi được.")))
        # Chốt + lưu trước animation: bấm đôi/restart không trả đôi.
        state["pending"] = None
        amount, ok = work_final_amount(
            pending["base"], pending["level"], pending["streak"],
            choice, self.rng)
        balance = nk.add_gold(user, amount)
        xp = state.setdefault("xp", {})
        xp[pending["job"]] = int(xp.get(pending["job"], 0)) \
            + ed.XP_PER_SHIFT
        level, xp_in, xp_need = ed.job_level(xp[pending["job"]])
        self._save(user)
        job = ed.JOB[pending["job"]]
        reopen = int(time.time() + COOLDOWNS["work"])
        if choice == "overtime" and ok:
            event_text = "Tăng ca thành công, sếp thưởng đậm!"
        elif choice == "overtime":
            event_text = "Tăng ca hơi mệt nhưng vẫn có thêm lương."
        else:
            event_text = "Nghỉ ngơi khỏe người, lương vẫn tăng nhẹ."
        text = (
            f"# {self.em('yan31_check', guild)} Thẻ Lương — {job[1]}\n"
            f"{member.mention} xong ca! {event_text}\n"
            f"{self.em(f'yan31_{job[2]}', guild)} Cấp nghề "
            f"**{level}** ({xp_in}/{xp_need} XP, lương "
            f"+{int(ed.level_bonus(level) * 100)}%) • Chuỗi "
            f"**{pending['streak']} ngày**\n"
            + self._chips(guild, delta=amount, balance=balance)
            + f"\n{self.em('yan31_clock', guild)} Ca tiếp theo mở "
              f"<t:{reopen}:R> (<t:{reopen}:t>).")
        rows = [[
            EarnActionButton(member.id, "workboard", "Chọn việc khác",
                             "", self.em("yan31_briefcase", guild),
                             discord.ButtonStyle.primary),
            EarnBalButton(member.id, self.em("yan31_bag", guild)),
        ]]
        await interaction.edit_original_response(**board_kwargs(
            self._board(member.id, text, GREEN, guild, rows)))

    async def earn_action(self, interaction, uid, action, arg):
        if interaction.user.id != uid:
            return await interaction.response.send_message(
                "Board này của người khác nhé.", ephemeral=True)
        await ack_interaction(interaction)
        if action == "job" and arg in ed.JOB:
            return await self._choose_job(interaction, arg)
        if action == "workevent" and arg in ("overtime", "rest"):
            return await self._resolve_work_event(interaction, arg)
        if action == "workboard":
            return await interaction.edit_original_response(
                **board_kwargs(self.work_board(interaction.user,
                                               interaction.guild)))
        if action == "wheel":
            return await self._spin_wheel(interaction)
        return await interaction.edit_original_response(
            **board_kwargs(self.work_board(interaction.user,
                                           interaction.guild)))

    @commands.hybrid_command(
        name="work",
        description="Chọn 1 trong 8 việc kiếm Gold (hồi 1 giờ)")
    async def work(self, ctx):
        user = self._user(ctx.author.id)
        state = self._work_state(user)
        if state.get("pending"):
            return await ctx.send(view=self._work_event_board(
                ctx.author, ctx.guild, state["pending"]))
        await ctx.send(view=self.work_board(ctx.author, ctx.guild))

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
    def _wheel_board(self, member, guild, text, accent, image_bytes,
                     spin_disabled=False):
        uid = member.id
        rows = [[
            EarnActionButton(uid, "wheel", "Quay lại", "",
                             self.em("yan31_wheel", guild),
                             discord.ButtonStyle.success,
                             disabled=spin_disabled),
            EarnBalButton(uid, self.em("yan31_bag", guild)),
        ]]
        view = self._board(uid, text, accent, guild, rows,
                           image="wheel.png")
        return view, discord.File(io.BytesIO(image_bytes),
                                  filename="wheel.png")

    async def _spin_wheel(self, interaction):
        member, guild = interaction.user, interaction.guild
        user = self._user(member.id)
        left = cooldown_left(user, "wheel")
        head = (f"# {self.em('yan31_wheel', guild)} "
                f"Vòng Quay May Mắn")
        if left > 0:
            reopen = int(time.time() + left)
            text = (f"{head}\n{member.mention} quay rồi, vòng quay "
                    f"mở lại <t:{reopen}:R> (<t:{reopen}:t>).\n"
                    f"Số dư **{nk.gold_of(user):,}** "
                    f"{self.gold(guild)}")
            view, file = self._wheel_board(
                member, guild, text, GREY, wheel_image(0),
                spin_disabled=True)
            return await interaction.edit_original_response(
                **board_kwargs(view, files=[file]))
        # Chốt giải + tiền + cooldown trước animation.
        user["earn_cd_wheel"] = time.time()
        prize = roll_wheel(self.rng)
        balance = nk.add_gold(user, prize)
        self._save(user)
        index = [p for p, _w in WHEEL_PRIZES].index(prize)
        final_angle = wheel_final_angle(index)
        # Chậm dần: các mốc góc theo easing, tổng ~2,8 giây.
        for frac, delay in ((0.35, 0.45), (0.62, 0.5), (0.82, 0.55),
                            (0.94, 0.6)):
            text = (f"{head}\n{member.mention} đang quay... "
                    f"kim sắp dừng rồi!")
            view, file = self._wheel_board(
                member, guild, text, PINK,
                wheel_image(final_angle * frac), spin_disabled=True)
            await interaction.edit_original_response(
                **board_kwargs(view, files=[file]))
            await asyncio.sleep(delay)
        reopen = int(time.time() + COOLDOWNS["wheel"])
        if prize:
            banner = (f"{self.em('yan31_party', guild)} "
                      f"**TRÚNG {prize:,}** {self.gold(guild)} "
                      f"{self.em('yan31_sparkles', guild)}")
            accent = YELLOW if prize >= 5000 else GREEN
        else:
            banner = ("Ô **0** rồi, chúc may mắn lần quay sau nhé!")
            accent = GREY
        text = (f"{head}\n{member.mention} {banner}\n"
                + self._chips(guild, delta=prize, balance=balance)
                + f" • {self.em('yan31_clock', guild)} Quay tiếp "
                  f"<t:{reopen}:R>")
        view, file = self._wheel_board(
            member, guild, text, accent,
            wheel_image(final_angle, highlight=index),
            spin_disabled=True)
        await interaction.edit_original_response(
            **board_kwargs(view, files=[file]))

    @commands.hybrid_command(
        name="wheel",
        description="Vòng quay may mắn miễn phí, trúng tới 10.000 Gold (hồi 12 giờ)")
    async def wheel(self, ctx):
        user = self._user(ctx.author.id)
        left = cooldown_left(user, "wheel")
        head = (f"# {self.em('yan31_wheel', ctx.guild)} "
                f"Vòng Quay May Mắn")
        if left > 0:
            reopen = int(time.time() + left)
            text = (f"{head}\n{ctx.author.mention} quay rồi, vòng "
                    f"quay mở lại <t:{reopen}:R> (<t:{reopen}:t>).\n"
                    f"Giải: 0 / 200 / 500 / 1,000 / 2,000 / 5,000 / "
                    f"10,000 {self.gold(ctx.guild)} • Số dư "
                    f"**{nk.gold_of(user):,}** {self.gold(ctx.guild)}")
            view, file = self._wheel_board(
                ctx.author, ctx.guild, text, GREY, wheel_image(0),
                spin_disabled=True)
            return await ctx.send(view=view, file=file)
        text = (f"{head}\n{ctx.author.mention} bấm **Quay lại** "
                f"để quay miễn phí nhé!\n"
                f"Giải: 0 / 200 / 500 / 1,000 / 2,000 / 5,000 / "
                f"10,000 {self.gold(ctx.guild)} • Hồi chiêu 12 giờ")
        view, file = self._wheel_board(
            ctx.author, ctx.guild, text, PINK, wheel_image(0))
        await ctx.send(view=view, file=file)
