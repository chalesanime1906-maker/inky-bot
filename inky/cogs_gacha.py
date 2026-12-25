"""Gacha động vật 200 con 6 rarity N/R/SR/SSR/UR/SSS, emoji riêng
yan25_* từng con. Quay x1 500 / x10 4.500 Gold, pity SSR+ 30 lượt,
SSS 90 lượt, thẻ trùng đổi mảnh, 300 mảnh = 1 lượt miễn phí.
Tiền trừ + kết quả chốt/lưu TRƯỚC animation: restart giữa animation
không mất thẻ, không trừ đôi. Bộ sưu tập iyzoo phân trang/lọc/
trưng bày thú cưng hiện trong iyme + board gacha.
"""
import asyncio
import io
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import discord
from discord.ext import commands

from . import gacha_data, neko_logic as nk
from .common import (BoardView, CasinoBalButton, _btn_emoji,
                     ack_interaction, board_kwargs)

PRICE_1, PRICE_10 = 500, 4_500
SHARD_EXCHANGE = 300
RATES = [("N", 55.0), ("R", 28.0), ("SR", 11.0), ("SSR", 4.5),
         ("UR", 1.2), ("SSS", 0.3)]
RARITY_ORDER = {r: i for i, (r, _w) in enumerate(RATES)}
SHARDS = {"N": 5, "R": 15, "SR": 40, "SSR": 120, "UR": 350,
          "SSS": 1000}
RARITY_COLORS = {
    "N": discord.Color.from_rgb(156, 163, 175),
    "R": discord.Color.from_rgb(96, 165, 250),
    "SR": discord.Color.from_rgb(167, 139, 250),
    "SSR": discord.Color.from_rgb(252, 211, 77),
    "UR": discord.Color.from_rgb(192, 132, 252),
    "SSS": discord.Color.from_rgb(255, 215, 0),
}
BY_RARITY = {}
ANIMAL = {}
for slug, name, rarity, ext in gacha_data.ALL_ANIMALS:
    BY_RARITY.setdefault(rarity, []).append(slug)
    ANIMAL[slug] = (name, rarity, ext)
TOTAL = len(gacha_data.ALL_ANIMALS)


def roll_rarity(rng, pity_ssr: int, pity_sss: int) -> str:
    """Một lượt quay: pity SSS 90 -> chắc SSS, pity SSR 30 -> chắc
    SSR+ (chia theo tỉ lệ SSR/UR/SSS), còn lại theo RATES."""
    if pity_sss >= 90:
        return "SSS"
    if pity_ssr >= 30:
        pool = [(r, w) for r, w in RATES
                if RARITY_ORDER[r] >= RARITY_ORDER["SSR"]]
    else:
        pool = RATES
    total = sum(w for _r, w in pool)
    x = rng.random() * total
    for rarity, weight in pool:
        x -= weight
        if x < 0:
            return rarity
    return pool[-1][0]


def gacha_state(user: dict) -> dict:
    return user.setdefault("gacha", {
        "collection": {}, "shards": 0, "pity_ssr": 0,
        "pity_sss": 0, "featured": None, "pulls": 0})


def apply_pulls(user: dict, count: int, rng=random) -> list[dict]:
    """Quay ``count`` lượt vào record user (chưa lưu): thẻ mới vào
    bộ sưu tập, trùng đổi mảnh, pity cập nhật từng lượt."""
    state = gacha_state(user)
    collection = state.setdefault("collection", {})
    results = []
    for _ in range(count):
        rarity = roll_rarity(rng, int(state.get("pity_ssr", 0)),
                             int(state.get("pity_sss", 0)))
        slug = rng.choice(BY_RARITY[rarity])
        if rarity == "SSS":
            state["pity_sss"] = 0
            state["pity_ssr"] = 0
        elif RARITY_ORDER[rarity] >= RARITY_ORDER["SSR"]:
            state["pity_ssr"] = 0
            state["pity_sss"] = int(state.get("pity_sss", 0)) + 1
        else:
            state["pity_ssr"] = int(state.get("pity_ssr", 0)) + 1
            state["pity_sss"] = int(state.get("pity_sss", 0)) + 1
        owned = int(collection.get(slug, 0))
        dup = owned > 0
        shards = SHARDS[rarity] if dup else 0
        if dup:
            state["shards"] = int(state.get("shards", 0)) + shards
        collection[slug] = owned + 1
        state["pulls"] = int(state.get("pulls", 0)) + 1
        results.append({"slug": slug, "name": ANIMAL[slug][0],
                        "rarity": rarity, "dup": dup,
                        "shards": shards})
    return results


def collection_progress(user: dict) -> tuple[int, int]:
    collection = gacha_state(user).get("collection", {})
    owned = sum(1 for slug in ANIMAL
                if int(collection.get(slug, 0)) > 0)
    return owned, TOTAL


_ASSETS = Path(__file__).parent / "assets"
_RARITY_RGB = {"N": (156, 163, 175), "R": (96, 165, 250),
               "SR": (167, 139, 250), "SSR": (252, 211, 77),
               "UR": (244, 114, 182), "SSS": (255, 215, 0)}


def _gfont(size):
    try:
        return ImageFont.truetype(
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)
    except Exception:
        return ImageFont.load_default()


def _asset_image(name, size):
    im = Image.open(_ASSETS / "gacha" / name).convert("RGBA")
    bbox = im.getchannel("A").getbbox()
    if bbox:
        im = im.crop(bbox)
    im.thumbnail((size, size), Image.LANCZOS)
    return im


def _animal_image(slug, size):
    name = gacha_data.emoji_name(slug)
    for ext in ("png", "gif"):
        path = _ASSETS / "emoji" / f"{name}.{ext}"
        if path.exists():
            im = Image.open(path)
            if getattr(im, "n_frames", 1) > 1:
                im.seek(im.n_frames // 2)
            im = im.convert("RGBA")
            bbox = im.getchannel("A").getbbox()
            if bbox:
                im = im.crop(bbox)
            im.thumbnail((size, size), Image.LANCZOS)
            return im
    return _asset_image("egg.png", size)


def gacha_frame(results, revealed=0, phase="egg", shake=0):
    """Ảnh animation PIL ghép asset ready-made trứng/hộp/sao:
    phase egg = trứng rung, glow = trứng nứt phát sáng màu bậc,
    reveal = thú hiện ra (revealed con đầu), banner SSS sao rơi."""
    best = max(results, key=lambda r: RARITY_ORDER[r["rarity"]])
    color = _RARITY_RGB[best["rarity"]]
    if len(results) == 1:
        img = Image.new("RGB", (640, 520), (24, 28, 42))
        d = ImageDraw.Draw(img)
        # tia sáng + sao rơi cho bậc cao
        if RARITY_ORDER[best["rarity"]] >= 2:
            for i in range(24):
                x = (i * 173) % 640
                y = (i * 97) % 300
                d.line([x, y, x - 14, y + 42], fill=color, width=3)
        if phase in ("egg", "glow"):
            egg = _asset_image("egg.png", 300)
            if phase == "glow":
                d.ellipse([170, 60, 470, 360], outline=color, width=10)
                d.ellipse([195, 85, 445, 335], outline=(255, 255, 255),
                          width=4)
                for i in range(12):
                    import math
                    a = i * math.pi / 6
                    x1, y1 = 320 + 150 * math.cos(a), 210 + 150 * math.sin(a)
                    x2, y2 = 320 + 205 * math.cos(a), 210 + 205 * math.sin(a)
                    d.line([x1, y1, x2, y2], fill=color, width=6)
            img.paste(egg, (320 - egg.width // 2 + shake,
                            210 - egg.height // 2), egg)
            label = "Trứng đang rung..." if phase == "egg" else \
                f"Ánh sáng {best['rarity']}!"
            d.text((320, 430), label, font=_gfont(40), anchor="mm",
                   fill=color)
        else:
            if best["rarity"] == "SSS":
                d.rounded_rectangle([70, 24, 570, 116], 46,
                                    fill=(250, 204, 21))
                d.text((320, 70), "SSS THẦN THÚ", font=_gfont(48),
                       anchor="mm", fill=(69, 26, 3))
            animal = _animal_image(results[0]["slug"], 300)
            img.paste(animal, (320 - animal.width // 2,
                               270 - animal.height // 2), animal)
            d.rounded_rectangle([55, 428, 585, 492], 32, fill=color)
            d.text((320, 460),
                   f"{best['rarity']} • {results[0]['name']}",
                   font=_gfont(30), anchor="mm", fill=(15, 23, 42))
    else:
        img = Image.new("RGB", (760, 560), (24, 28, 42))
        d = ImageDraw.Draw(img)
        d.text((380, 42),
               "QUAY x10" if phase != "reveal" else
               f"QUAY x10 — cao nhất {best['rarity']}",
               font=_gfont(42), anchor="mm", fill=color)
        for i, r in enumerate(results):
            cx = 96 + (i % 5) * 142
            cy = 170 + (i // 5) * 210
            rc = _RARITY_RGB[r["rarity"]]
            d.rounded_rectangle([cx - 62, cy - 78, cx + 62, cy + 78],
                                18, fill=(35, 40, 58),
                                outline=rc if i < revealed else
                                (71, 85, 105), width=4)
            if i < revealed:
                animal = _animal_image(r["slug"], 96)
                img.paste(animal, (cx - animal.width // 2,
                                   cy - 58), animal)
                d.text((cx, cy + 56), r["rarity"], font=_gfont(26),
                       anchor="mm", fill=rc)
            else:
                egg = _asset_image("egg.png", 92)
                img.paste(egg, (cx - egg.width // 2 + shake,
                                cy - egg.height // 2), egg)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


class GachaButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_gacha:(?P<owner>[0-9]+):"
                 r"(?P<action>roll1|roll10|zoo|shard|skip)"):
    def __init__(self, owner, action, label, style, emoji=None):
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            custom_id=f"inky_gacha:{owner}:{action}"))
        self.owner, self.action = int(owner), action

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["action"], item.label,
                   item.style)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Gacha")
        if cog is None:
            return await interaction.response.send_message(
                "Bot chưa sẵn sàng, bấm lại sau nhé.", ephemeral=True)
        await cog.button(interaction, self.owner, self.action)


class ZooButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_zoo:(?P<owner>[0-9]+):"
                 r"(?P<filter>all|N|R|SR|SSR|UR|SSS):(?P<page>[0-9]+)"):
    def __init__(self, owner, filt, page, label, disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=discord.ButtonStyle.primary,
            disabled=disabled,
            custom_id=f"inky_zoo:{owner}:{filt}:{page}"))
        self.owner, self.filter, self.page = \
            int(owner), filt, int(page)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["filter"],
                   int(match["page"]), item.label, item.disabled)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Gacha")
        if cog is None or interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Bộ sưu tập này của người khác, gõ `iyzoo` xem của "
                "cậu nhé.", ephemeral=True)
        await ack_interaction(interaction)
        await interaction.edit_original_response(**board_kwargs(
            cog.zoo_view(interaction.user, self.filter, self.page,
                         interaction.guild)))


class ZooSelect(
        discord.ui.DynamicItem[discord.ui.Select],
        template=r"inky_zoo_sel:(?P<owner>[0-9]+):"
                 r"(?P<kind>filter|featured)"):
    def __init__(self, owner, kind, options, placeholder):
        super().__init__(discord.ui.Select(
            custom_id=f"inky_zoo_sel:{owner}:{kind}",
            placeholder=placeholder, options=options))
        self.owner, self.kind = int(owner), kind

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["kind"],
                   item.options, item.placeholder)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Gacha")
        if cog is None or interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Bộ sưu tập này của người khác, gõ `iyzoo` xem của "
                "cậu nhé.", ephemeral=True)
        value = interaction.data["values"][0]
        await ack_interaction(interaction)
        if self.kind == "featured":
            user = cog.store.user(self.owner)
            state = gacha_state(user)
            if int(state.get("collection", {}).get(value, 0)) <= 0:
                return await interaction.followup.send(
                    "Cậu chưa sở hữu con này.", ephemeral=True)
            state["featured"] = value
            cog.store.save_user(user)
            await interaction.followup.send(
                f"Đã trưng bày {cog.animal_emoji(value, interaction.guild)} "
                f"**{ANIMAL[value][0]}** [{ANIMAL[value][1]}] "
                f"trong hồ sơ của cậu.", ephemeral=True)
            filt, page = "all", 0
        else:
            filt, page = value, 0
        await interaction.edit_original_response(**board_kwargs(
            cog.zoo_view(interaction.user, filt, page,
                         interaction.guild)))


GACHA_DYNAMIC_ITEMS = (GachaButton, ZooButton, ZooSelect)


class Gacha(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._skip_events = {}
        self._roll_locks = {}

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def animal_emoji(self, slug, guild=None):
        got = self.em(gacha_data.emoji_name(slug), guild)
        if got.startswith("<"):
            return got
        # yan30_ chưa gắn xong: loài sửa dùng tạm emoji cũ yan25_
        return self.em(f"yan25_{slug}", guild) or got

    # -- board gacha ------------------------------------------------------
    def board_view(self, author, guild=None):
        user = self.store.user(author.id)
        state = gacha_state(user)
        owned, total = collection_progress(user)
        banner = " ".join(
            self.animal_emoji(slug, guild)
            for slug in BY_RARITY["SSS"])
        featured = state.get("featured")
        featured_text = ""
        if featured in ANIMAL:
            featured_text = (
                f"\nThú trưng bày: "
                f"{self.animal_emoji(featured, guild)} "
                f"**{ANIMAL[featured][0]}** [{ANIMAL[featured][1]}]")
        text = (
            f"# {self.em('yan24_cage', guild)} GACHA ĐỘNG VẬT\n"
            f"{banner}\n"
            f"{author.mention} • Bộ sưu tập **{owned}/{total}** "
            f"({owned * 100 // total}%) • Mảnh "
            f"**{int(state.get('shards', 0)):,}** • Số dư "
            f"**{nk.gold_of(user):,}** {self.em('yan8_gold', guild)}"
            f"{featured_text}\n"
            f"Quay **x1 {PRICE_1:,}** / **x10 {PRICE_10:,}** Gold • "
            f"{SHARD_EXCHANGE} mảnh = 1 lượt miễn phí\n"
            f"Tỉ lệ: N 55% • R 28% • SR 11% • SSR 4,5% • UR 1,2% "
            f"• SSS 0,3%\n"
            f"Pity: SSR+ còn **{31 - int(state.get('pity_ssr', 0))}** "
            f"lượt chắc chắn • SSS còn "
            f"**{91 - int(state.get('pity_sss', 0))}** lượt chắc chắn\n"
            f"Thẻ trùng tự đổi mảnh: N5 R15 SR40 SSR120 UR350 "
            f"SSS1000.")
        rows = [[
            GachaButton(author.id, "roll1", f"Quay x1 ({PRICE_1:,})",
                        discord.ButtonStyle.success,
                        emoji=self.em("yan24_cage", guild)),
            GachaButton(author.id, "roll10",
                        f"Quay x10 ({PRICE_10:,})",
                        discord.ButtonStyle.primary,
                        emoji=self.em("yan20_ripe", guild)),
            GachaButton(author.id, "shard",
                        f"Đổi {SHARD_EXCHANGE} mảnh",
                        discord.ButtonStyle.secondary,
                        emoji=self.em("yan21_confetti", guild)),
        ], [
            GachaButton(author.id, "zoo", "Bộ sưu tập",
                        discord.ButtonStyle.secondary,
                        emoji=self.em("yan24_ticket", guild)),
            CasinoBalButton(emoji=self.em("yan12_bag", guild)),
        ]]
        return BoardView(timeout=None).set_board(
            text=text, accent=RARITY_COLORS["SSS"], rows=rows)

    @commands.hybrid_command(
        name="gacha", description="Gacha động vật 200 con 6 rarity")
    @discord.app_commands.describe(
        soluong="1, 10, doi (đổi mảnh) hoặc zoo (bộ sưu tập)")
    async def gacha(self, ctx, soluong: str = None):
        arg = str(soluong or "").strip().lower()
        if arg in ("zoo", "bosuutap", "collection"):
            return await ctx.send(
                view=self.zoo_view(ctx.author, "all", 0, ctx.guild))
        if not arg:
            return await ctx.send(
                view=self.board_view(ctx.author, ctx.guild))
        if arg not in ("1", "10", "doi", "đổi"):
            return await ctx.send(
                "Quay **1** hoặc **10** lượt, `iygacha doi` đổi "
                "mảnh, `iygacha zoo` xem bộ sưu tập nhé.",
                ephemeral=bool(ctx.interaction))
        if ctx.interaction:
            await ctx.defer()
        msg = await ctx.send(view=self.board_view(ctx.author,
                                                  ctx.guild))
        await self._roll(msg, ctx.author,
                         10 if arg == "10" else 1, ctx.guild,
                         free=arg in ("doi", "đổi"))

    async def button(self, interaction, owner, action):
        if action == "skip":
            if interaction.user.id != owner:
                return await interaction.response.send_message(
                    "Chỉ người đang quay mới bỏ qua được nhé.",
                    ephemeral=True)
            event = self._skip_events.get(owner)
            if event:
                event.set()
            return await ack_interaction(interaction)
        if action == "zoo":
            await ack_interaction(interaction)
            return await interaction.followup.send(
                view=self.zoo_view(interaction.user, "all", 0,
                                   interaction.guild))
        count = 10 if action == "roll10" else 1
        free = action == "shard"
        await ack_interaction(interaction)
        if interaction.user.id == owner and interaction.message:
            msg = interaction.message
        else:
            msg = await interaction.followup.send(
                view=self.board_view(interaction.user,
                                     interaction.guild))
        await self._roll(msg, interaction.user, count,
                         interaction.guild, free=free)

    async def _roll(self, msg, author, count, guild=None,
                    free=False):
        user = self.store.user(author.id)
        state = gacha_state(user)
        price = 0 if free else (PRICE_1 if count == 1 else PRICE_10)
        if free and int(state.get("shards", 0)) < SHARD_EXCHANGE:
            return await self._edit(msg, BoardView(
                timeout=None).set_board(
                    text=(f"# {self.em('yan24_cage', guild)} "
                          f"GACHA ĐỘNG VẬT\n{author.mention} có "
                          f"**{int(state.get('shards', 0)):,}** mảnh, "
                          f"cần **{SHARD_EXCHANGE}** mảnh cho 1 lượt "
                          f"miễn phí. Quay thêm kiếm thẻ trùng đổi "
                          f"mảnh nhé!"),
                    accent=RARITY_COLORS["N"],
                    rows=self._result_rows(author, guild)))
        if not free and nk.gold_of(user) < price:
            return await self._edit(msg, BoardView(
                timeout=None).set_board(
                    text=(f"# {self.em('yan24_cage', guild)} "
                          f"GACHA ĐỘNG VẬT\n{author.mention} không đủ "
                          f"Gold: quay x{count} cần **{price:,}**, "
                          f"cậu có **{nk.gold_of(user):,}** "
                          f"{self.em('yan8_gold', guild)}."),
                    accent=RARITY_COLORS["N"],
                    rows=self._result_rows(author, guild)))
        # Trừ tiền/mảnh + chốt kết quả + lưu TRƯỚC animation:
        # skip/restart/bấm đôi không reroll, không trừ đôi.
        lock = self._roll_locks.setdefault(author.id, asyncio.Lock())
        if lock.locked():
            return
        async with lock:
            user = self.store.user(author.id)
            state = gacha_state(user)
            if free:
                if int(state.get("shards", 0)) < SHARD_EXCHANGE:
                    return
                state["shards"] = int(state.get("shards", 0)) \
                    - SHARD_EXCHANGE
            else:
                if nk.gold_of(user) < price:
                    return
                nk.add_gold(user, -price)
            results = apply_pulls(user, count)
            self.store.save_user(user)
            best = max(results,
                       key=lambda r: RARITY_ORDER[r["rarity"]])
            skip = asyncio.Event()
            self._skip_events[author.id] = skip
            skip_rows = [[GachaButton(
                author.id, "skip", "Bỏ qua animation",
                discord.ButtonStyle.secondary,
                emoji=self.em("yan31_refresh", guild))]]

            async def frame(text, image, accent, delay):
                if skip.is_set():
                    return
                view = BoardView(timeout=None).set_board(
                    text=text, accent=accent, rows=skip_rows,
                    image="gacha.png")
                await self._edit(msg, view, image)
                try:
                    await asyncio.wait_for(skip.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass

            try:
                if count == 1:
                    await frame(
                        f"# {self.em('yan24_cage', guild)} ĐANG QUAY...\n"
                        f"{author.mention} trứng đang rung lắc...",
                        gacha_frame(results, 0, "egg", shake=-10),
                        RARITY_COLORS["N"], 0.7)
                    await frame(
                        f"# {self.em('yan24_cage', guild)} ĐANG QUAY...\n"
                        f"{author.mention} trứng nứt, ánh sáng "
                        f"**{best['rarity']}** lóe lên!",
                        gacha_frame(results, 0, "glow", shake=10),
                        RARITY_COLORS[best["rarity"]],
                        0.9 if RARITY_ORDER[best["rarity"]] >= 3
                        else 0.6)
                else:
                    await frame(
                        f"# {self.em('yan24_cage', guild)} QUAY x10\n"
                        f"{author.mention} 10 trứng đang rung...",
                        gacha_frame(results, 0, "egg", shake=-6),
                        RARITY_COLORS["N"], 0.8)
                    await frame(
                        f"# {self.em('yan24_cage', guild)} QUAY x10\n"
                        f"{author.mention} mở 5 trứng đầu...",
                        gacha_frame(results, 5, "reveal"),
                        RARITY_COLORS[best["rarity"]], 0.9)
                    if RARITY_ORDER[best["rarity"]] >= 3:
                        await frame(
                            f"# {self.em('yan21_confetti', guild)} "
                            f"ÁNH SÁNG {best['rarity']}!\n"
                            f"{author.mention} có thú bậc cao trong "
                            f"lượt này...",
                            gacha_frame(results, 9, "reveal"),
                            RARITY_COLORS[best["rarity"]], 1.0)
            finally:
                self._skip_events.pop(author.id, None)
            view = self.result_view(author, results, guild, free=free)
            await self._edit(msg, view,
                             gacha_frame(results, len(results),
                                         "reveal"))
            if best["rarity"] == "SSS":
                try:
                    await msg.channel.send(
                        f"{self.em('yan21_confetti', guild)} "
                        f"{author.mention} nổ **SSS** "
                        f"{self.animal_emoji(best['slug'], guild)} "
                        f"**{best['name']}**!!! "
                        f"{self.em('yan21_crown', guild)}")
                except discord.HTTPException:
                    pass

    async def _edit(self, msg, view, image=None):
        try:
            files = None
            if image is not None:
                files = [discord.File(io.BytesIO(image),
                                      filename="gacha.png")]
            await msg.edit(**board_kwargs(view, files=files))
        except discord.HTTPException:
            pass

    def _result_rows(self, author, guild=None):
        return [[
            GachaButton(author.id, "roll1", f"Quay x1 ({PRICE_1:,})",
                        discord.ButtonStyle.success,
                        emoji=self.em("yan24_cage", guild)),
            GachaButton(author.id, "roll10",
                        f"Quay x10 ({PRICE_10:,})",
                        discord.ButtonStyle.primary,
                        emoji=self.em("yan20_ripe", guild)),
            GachaButton(author.id, "zoo", "Bộ sưu tập",
                        discord.ButtonStyle.secondary,
                        emoji=self.em("yan24_ticket", guild)),
            CasinoBalButton(emoji=self.em("yan12_bag", guild)),
        ]]

    def result_view(self, author, results, guild=None, free=False):
        best = max(results, key=lambda r: RARITY_ORDER[r["rarity"]])
        user = self.store.user(author.id)
        state = gacha_state(user)
        owned, total = collection_progress(user)
        confetti = self.em("yan21_confetti", guild)
        crown = self.em("yan21_crown", guild)
        if len(results) == 1:
            r = results[0]
            head = (f"# {confetti} {r['rarity']} — "
                    f"{self.animal_emoji(r['slug'], guild)} "
                    f"{r['name']} {crown if r['rarity'] in ('UR', 'SSS') else ''}")
            body = (f"{author.mention} quay được "
                    f"{self.animal_emoji(r['slug'], guild)} "
                    f"**{r['name']}** [{r['rarity']}]"
                    + (f" — trùng, đổi **+{r['shards']}** mảnh"
                       if r["dup"] else " — **thẻ mới!**"))
        else:
            grid = "\n".join(
                " ".join(self.animal_emoji(r["slug"], guild)
                         for r in results[i:i + 5])
                for i in (0, 5))
            lines = []
            for r in results:
                mark = " ⭐" if r is best and \
                    RARITY_ORDER[best["rarity"]] >= \
                    RARITY_ORDER["SSR"] else ""
                lines.append(
                    f"{self.animal_emoji(r['slug'], guild)} "
                    f"**{r['name']}** [{r['rarity']}]{mark}"
                    + (f" trùng +{r['shards']} mảnh"
                       if r["dup"] else " mới!"))
            head = (f"# {confetti} QUAY x10 — cao nhất "
                    f"{best['rarity']} "
                    f"{self.animal_emoji(best['slug'], guild)} "
                    f"{best['name']}")
            body = f"{grid}\n" + "\n".join(lines)
        text = (
            f"{head}\n{body}\n"
            f"{'Lượt miễn phí đổi mảnh' if free else 'Đã trừ tiền quay'}"
            f" • Số dư **{nk.gold_of(user):,}** "
            f"{self.em('yan8_gold', guild)} • Mảnh "
            f"**{int(state.get('shards', 0)):,}** • Bộ sưu tập "
            f"**{owned}/{total}**\n"
            f"Pity: SSR+ còn "
            f"**{31 - int(state.get('pity_ssr', 0))}** lượt • SSS "
            f"còn **{91 - int(state.get('pity_sss', 0))}** lượt")
        if best["rarity"] in ("SSR", "UR", "SSS"):
            text = f"{confetti} {confetti}\n" + text
        return BoardView(timeout=None).set_board(
            text=text, accent=RARITY_COLORS[best["rarity"]],
            rows=self._result_rows(author, guild), image="gacha.png")

    # -- bộ sưu tập ---------------------------------------------------------
    @commands.hybrid_command(
        name="zoo", description="Bộ sưu tập 200 động vật gacha")
    @discord.app_commands.describe(tim="Tên thú muốn tìm")
    async def zoo(self, ctx, *, tim: str = ""):
        await ctx.send(view=self.zoo_view(ctx.author, "all", 0,
                                          ctx.guild, query=tim))

    def zoo_view(self, author, filt="all", page=0, guild=None,
                 query=""):
        user = self.store.user(author.id)
        state = gacha_state(user)
        collection = state.get("collection", {})
        owned, total = collection_progress(user)
        animals = [(slug, name, rarity) for slug, name, rarity, _e
                   in gacha_data.ALL_ANIMALS
                   if filt == "all" or rarity == filt]
        # Cao rarity trước trong từng trang cho thèm.
        if query:
            import unicodedata
            def _n(t):
                t = unicodedata.normalize("NFD", str(t).lower())
                return "".join(c for c in t
                               if unicodedata.category(c) != "Mn") \
                    .replace("đ", "d")
            q = _n(query)
            animals = [a for a in animals
                       if q in _n(a[1]) or q in a[0]]
        animals.sort(key=lambda a: -RARITY_ORDER[a[2]])
        per_page = 12
        pages = max(1, (len(animals) + per_page - 1) // per_page)
        page = max(0, min(page, pages - 1))
        chunk = animals[page * per_page:(page + 1) * per_page]
        bar_len = 20
        filled = max(1 if owned else 0,
                     round(owned * bar_len / total))
        bar = "▓" * filled + "░" * (bar_len - filled)
        lines = [
            f"# {self.em('yan24_ticket', guild)} BỘ SƯU TẬP — "
            f"{author.mention}",
            f"Tiến độ **{owned}/{total}** "
            f"({owned * 100 // total}%) `{bar}` • Mảnh "
            f"**{int(state.get('shards', 0)):,}** • Lọc: "
            f"**{filt}** • Trang **{page + 1}/{pages}**",
        ]
        featured = state.get("featured")
        if featured in ANIMAL:
            lines.append(
                f"Thú trưng bày: "
                f"{self.animal_emoji(featured, guild)} "
                f"**{ANIMAL[featured][0]}** [{ANIMAL[featured][1]}]")
        for slug, name, rarity in chunk:
            count = int(collection.get(slug, 0))
            if count > 0:
                lines.append(
                    f"{self.animal_emoji(slug, guild)} **{name}** "
                    f"[{rarity}] x{count}")
            elif rarity == "SSS":
                lines.append(
                    f"{self.em('yan20_ripe', guild)} **???** "
                    f"[SSS] — thần thú chưa lộ diện ✨")
            else:
                lines.append(f"❓ **???** [{rarity}]")
        rows = [[
            ZooButton(author.id, filt, max(0, page - 1), "◀ Trước",
                      disabled=page <= 0),
            ZooButton(author.id, filt, min(pages - 1, page + 1), "Sau ▶",
                      disabled=page >= pages - 1),
            GachaButton(author.id, "roll1", "Quay gacha",
                        discord.ButtonStyle.success,
                        emoji=self.em("yan24_cage", guild)),
        ]]
        filter_options = [
            discord.SelectOption(label="Tất cả rarity", value="all")]
        for rarity, _w in RATES:
            filter_options.append(discord.SelectOption(
                label=f"Chỉ {rarity} "
                      f"({len(BY_RARITY[rarity])} con)",
                value=rarity))
        rows.append([ZooSelect(author.id, "filter", filter_options,
                               "Lọc theo rarity")])
        owned_animals = sorted(
            (slug for slug in ANIMAL
             if int(collection.get(slug, 0)) > 0),
            key=lambda s: -RARITY_ORDER[ANIMAL[s][1]])[:25]
        if owned_animals:
            options = []
            for slug in owned_animals:
                name, rarity, _e = ANIMAL[slug]
                emoji = self.animal_emoji(slug, guild)
                options.append(discord.SelectOption(
                    label=f"{name} [{rarity}]"[:100], value=slug,
                    emoji=discord.PartialEmoji.from_str(emoji)
                    if emoji.startswith("<") else None))
            rows.append([ZooSelect(
                author.id, "featured", options,
                "Trưng bày thú cưng (25 con hiếm nhất đã có)")])
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=RARITY_COLORS["UR"],
            rows=rows)
