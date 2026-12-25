"""Gacha động vật 200 con 6 rarity N/R/SR/SSR/UR/SSS, emoji riêng
yan25_* từng con. Quay x1 500 / x10 4.500 $, pity SSR+ 30 lượt,
SSS 90 lượt, thẻ trùng đổi mảnh, 300 mảnh = 1 lượt miễn phí.
Tiền trừ + kết quả chốt/lưu TRƯỚC animation: restart giữa animation
không mất thẻ, không trừ đôi. Bộ sưu tập iyzoo phân trang/lọc/
trưng bày thú cưng hiện trong iyme + board gacha.
"""
import asyncio
import io
import random
import re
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
_RARITY_RGB = {"N": (125, 211, 252), "R": (96, 165, 250),
               "SR": (167, 139, 250), "SSR": (252, 211, 77),
               "UR": (244, 114, 182), "SSS": (255, 215, 0)}
_RAINBOW = [(248, 113, 113), (251, 191, 36), (74, 222, 128),
            (56, 189, 248), (167, 139, 250), (244, 114, 182)]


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
    """Emoji động vật phóng lớn mượt vừa khung size x size."""
    from PIL import ImageFilter
    name = gacha_data.emoji_name(slug)
    for cand in (name, f"yan25_{slug}"):
        for ext in ("png", "gif"):
            path = _ASSETS / "emoji" / f"{cand}.{ext}"
            if not path.exists():
                continue
            im = Image.open(path)
            if getattr(im, "n_frames", 1) > 1:
                im.seek(im.n_frames // 2)
            im = im.convert("RGBA")
            bbox = im.getchannel("A").getbbox()
            if bbox:
                im = im.crop(bbox)
            scale = size / max(im.width, im.height)
            im = im.resize((max(1, round(im.width * scale)),
                            max(1, round(im.height * scale))),
                           Image.LANCZOS)
            if scale > 1.5:
                im = im.filter(ImageFilter.UnsharpMask(
                    radius=2, percent=80, threshold=2))
            return im
    return _asset_image("star.png", size)


def _gradient(w, h, top, bottom):
    img = Image.new("RGB", (w, h), top)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(
            round(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    return img


def _starfield(d, w, h, n=90, seed=7):
    import random as _r
    rng = _r.Random(seed)
    for _ in range(n):
        x, y = rng.randrange(w), rng.randrange(int(h * 0.85))
        r = rng.choice((1, 1, 2, 2, 3))
        c = rng.choice(((255, 255, 255), (191, 219, 254),
                        (253, 224, 71)))
        d.ellipse([x - r, y - r, x + r, y + r], fill=c)
        if r == 3:
            d.line([x - 7, y, x + 7, y], fill=c, width=1)
            d.line([x, y - 7, x, y + 7], fill=c, width=1)


def _meteor(img, cx, cy, color, length=420, width=26, rainbow=False):
    """Sao băng lao chéo từ trên-phải xuống tâm (cx, cy): vệt sáng
    thuôn + đầu sao phát sáng. Tự dựng PIL, không rip asset game."""
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    dx, dy = 0.78, -0.63  # hướng đuôi sao
    colors = _RAINBOW if rainbow else [color]
    for ci, col in enumerate(colors):
        off = (ci - (len(colors) - 1) / 2) * (width * 0.55)
        ox, oy = -dy * off, dx * off
        for i in range(28):
            t0, t1 = i / 28, (i + 1) / 28
            wdt = max(1, round(width * (1 - t0) ** 1.4))
            alpha = round(230 * (1 - t0) ** 1.2)
            d.line([(cx + ox + dx * length * t0,
                     cy + oy + dy * length * t0),
                    (cx + ox + dx * length * t1,
                     cy + oy + dy * length * t1)],
                   fill=col + (alpha,), width=wdt)
    img.paste(Image.alpha_composite(
        Image.new("RGBA", img.size, (0, 0, 0, 0)), overlay),
        (0, 0), overlay)
    d = ImageDraw.Draw(img)
    for r, col in ((46, color), (30, (255, 255, 255))):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
    star = _asset_image("sparkles.png", 110)
    img.paste(star, (cx - star.width // 2, cy - star.height // 2),
              star)


def _habitat(slug, name):
    text = f"{slug} {name}".lower()
    water = ("ca_", "cua", "tom", "muc", "bach_tuoc", "hai_cau",
             "chim_canh_cut", "san_ho", "oc_", "trai", "sua",
             "ca_heo", "ca_map", "rua_bien", "hai_au", "ca_voi")
    sky = ("chim", "cu_", "dai_bang", "doi", "ong", "buom",
           "phuong", "rong", "thien_nga", "hac", "yen")
    earth = ("giun", "kien", "chuot", "nam", "oc_sen", "sau")
    if any(k in text for k in water):
        return "water", (8, 47, 73), (14, 116, 144)
    if any(k in text for k in sky):
        return "sky", (30, 27, 75), (96, 165, 250)
    if any(k in text for k in earth):
        return "earth", (41, 37, 36), (133, 77, 14)
    return "grass", (20, 83, 45), (101, 163, 13)


def _ground(d, w, h, kind):
    base = int(h * 0.82)
    if kind == "water":
        for i, col in enumerate(((56, 189, 248), (14, 116, 144),
                                 (8, 47, 73))):
            y = base + i * 34
            d.ellipse([-w * 0.2, y, w * 0.55, y + 120], fill=col)
            d.ellipse([w * 0.45, y + 16, w * 1.2, y + 136], fill=col)
    elif kind == "sky":
        for fx, cy, r in ((0.16, base + 30, 130), (0.43, base + 55, 160),
                          (0.74, base + 25, 140), (0.95, base + 60, 150)):
            cx, r = fx * w, r * w / 760
            d.ellipse([cx - r, cy - r // 2, cx + r, cy + r // 2],
                      fill=(241, 245, 249))
    elif kind == "earth":
        d.ellipse([-w * 0.25, base, w * 0.6, h + 160],
                   fill=(92, 52, 18))
        d.ellipse([w * 0.4, base + 26, w * 1.25, h + 170],
                   fill=(69, 38, 12))
        for fx, y, r in ((0.2, base + 70, 16), (0.39, base + 110, 12),
                         (0.68, base + 80, 18), (0.86, base + 120, 12)):
            x = fx * w
            d.ellipse([x - r, y - r // 2, x + r, y + r // 2],
                      fill=(146, 96, 44))
    else:
        d.ellipse([-w * 0.25, base, w * 0.65, h + 170],
                   fill=(34, 197, 94))
        d.ellipse([w * 0.38, base + 30, w * 1.25, h + 180],
                   fill=(22, 163, 74))
        for x in range(40, w, 64):
            d.line([x, base + 74, x - 6, base + 44],
                   fill=(74, 222, 128), width=4)
            d.line([x + 12, base + 78, x + 20, base + 50],
                   fill=(74, 222, 128), width=4)


def _paste_center(img, animal, cx, cy):
    img.paste(animal, (round(cx - animal.width / 2),
                       round(cy - animal.height / 2)), animal)


def _pill(d, cx, cy, text, fill, fg=(15, 23, 42), size=38,
          max_w=None):
    font = _gfont(size)
    box = d.textbbox((0, 0), text, font=font)
    while max_w and box[2] - box[0] + 60 > max_w and size > 16:
        size -= 2
        font = _gfont(size)
        box = d.textbbox((0, 0), text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    pad_x, pad_y = 30, 14
    d.rounded_rectangle([cx - tw / 2 - pad_x, cy - th / 2 - pad_y,
                         cx + tw / 2 + pad_x, cy + th / 2 + pad_y],
                        (th + pad_y * 2) // 2, fill=fill,
                        outline=(255, 255, 255), width=3)
    d.text((cx, cy), text, font=font, anchor="mm", fill=fg)


def _reveal_card(result, w=760, h=760):
    """Thẻ reveal: vật TO 55-70% thẻ, nền habitat gradient, hào
    quang, sao bậc, pill tên, badge MỚI/trùng mảnh."""
    rarity = result["rarity"]
    color = _RARITY_RGB[rarity]
    kind, top, bottom = _habitat(result["slug"], result["name"])
    img = _gradient(w, h, top, bottom)
    d = ImageDraw.Draw(img, "RGBA")
    _starfield(d, w, h, 60, seed=hash(result["slug"]) % 999)
    # quầng sáng bậc sau vật
    for r, alpha in ((300, 46), (230, 62), (165, 84)):
        d.ellipse([w / 2 - r, h * 0.44 - r, w / 2 + r,
                   h * 0.44 + r], fill=color + (alpha,))
    _ground(d, w, h, kind)
    # vòng sáng dưới chân
    d.ellipse([w / 2 - 190, h * 0.74 - 34, w / 2 + 190,
               h * 0.74 + 34], outline=color + (230,), width=7)
    d.ellipse([w / 2 - 140, h * 0.74 - 24, w / 2 + 140,
               h * 0.74 + 24], outline=(255, 255, 255, 200), width=3)
    animal = _animal_image(result["slug"], round(w * 0.66))
    _paste_center(img, animal, w / 2, h * 0.44)
    d = ImageDraw.Draw(img, "RGBA")
    # sao bậc trên cùng
    scale = w / 760
    stars = RARITY_ORDER[rarity] + 1
    star = _asset_image("star.png", max(20, round(46 * scale)))
    step = round(52 * scale)
    total_w = stars * step
    for i in range(stars):
        x = w / 2 - total_w / 2 + i * step + 3
        img.paste(star, (round(x), round(26 * scale)), star)
    # badge góc trái
    badge = (f"+{result['shards']} mảnh" if result.get("dup")
             else "MỚI!")
    _pill(d, w * 0.17, h * 0.076, badge,
          (148, 163, 184) if result.get("dup") else (250, 204, 21),
          size=max(18, round(30 * scale)), max_w=w * 0.34)
    _pill(d, w / 2, h - round(62 * scale),
          f"{rarity} • {result['name']}", color,
          size=max(20, round(40 * scale)), max_w=w - 24)
    return img


def gacha_frame(results, revealed=0, phase="wish", shake=0):
    """Animation sao băng ước nguyện tự dựng PIL:
    wish = sao băng lao chéo màu bậc, burst = nổ tia + silhouette,
    reveal = thẻ vật to. phase cũ egg/glow vẫn nhận."""
    phase = {"egg": "wish", "glow": "burst"}.get(phase, phase)
    best = max(results, key=lambda r: RARITY_ORDER[r["rarity"]])
    color = _RARITY_RGB[best["rarity"]]
    rainbow = best["rarity"] == "SSS"
    if len(results) == 1:
        if phase == "reveal":
            img = _reveal_card(results[0])
        elif phase == "burst":
            img = _gradient(760, 760, (30, 27, 75), (76, 29, 149))
            d = ImageDraw.Draw(img, "RGBA")
            _starfield(d, 760, 760, 110, seed=11)
            for r, alpha in ((320, 40), (240, 58), (170, 82)):
                d.ellipse([380 - r, 350 - r, 380 + r, 350 + r],
                          fill=color + (alpha,))
            import math
            for i in range(16):
                a = i * math.pi / 8
                d.line([380 + 215 * math.cos(a), 350 + 215 * math.sin(a),
                        380 + 300 * math.cos(a), 350 + 300 * math.sin(a)],
                       fill=color + (220,), width=7)
            animal = _animal_image(results[0]["slug"], 440)
            silhouette = Image.new("RGBA", animal.size, (24, 18, 54, 255))
            silhouette.putalpha(animal.getchannel("A"))
            _paste_center(img, silhouette, 380, 350)
            spark = _asset_image("sparkles.png", 150)
            img.paste(spark, (90, 90), spark)
            img.paste(spark, (760 - 90 - spark.width, 120), spark)
        else:  # wish
            img = _gradient(760, 760, (15, 23, 64), (76, 29, 149))
            d = ImageDraw.Draw(img, "RGBA")
            _starfield(d, 760, 760, 140, seed=5)
            _meteor(img, 300 + shake, 430, color, length=520,
                    width=34, rainbow=rainbow)
            d = ImageDraw.Draw(img, "RGBA")
            _pill(d, 380, 680, "Đang ước...", (30, 27, 75),
                  fg=(255, 255, 255), size=34)
    else:
        img = _gradient(900, 900, (15, 23, 64), (76, 29, 149))
        d = ImageDraw.Draw(img, "RGBA")
        _starfield(d, 900, 900, 130, seed=9)
        if phase == "wish":
            for i, r in enumerate(results):
                cx = 110 + (i % 5) * 170
                cy = 300 + (i // 5) * 320
                _meteor(img, cx, cy, _RARITY_RGB[r["rarity"]],
                        length=190, width=15,
                        rainbow=r["rarity"] == "SSS")
            d = ImageDraw.Draw(img, "RGBA")
            _pill(d, 450, 810, "10 sao băng đang rơi...",
                  (30, 27, 75), fg=(255, 255, 255), size=34)
        else:
            # spotlight con bậc cao nhất khi mở hết
            top_h = 0
            if revealed >= len(results):
                card = _reveal_card(best, 430, 430)
                img.paste(card, (235, 18))
                top_h = 462
                d = ImageDraw.Draw(img, "RGBA")
            for i, r in enumerate(results):
                cx = 100 + (i % 5) * 175
                cy = top_h + 105 + (i // 5) * 205
                rc = _RARITY_RGB[r["rarity"]]
                d.rounded_rectangle([cx - 80, cy - 92, cx + 80,
                                     cy + 92], 20,
                                    fill=(30, 27, 75, 215),
                                    outline=rc if i < revealed
                                    else (100, 116, 139), width=4)
                if i < revealed:
                    animal = _animal_image(r["slug"], 118)
                    _paste_center(img, animal, cx, cy - 16)
                    d.text((cx, cy + 66), r["rarity"],
                           font=_gfont(27), anchor="mm", fill=rc)
                else:
                    _meteor(img, cx - 18, cy + 16, rc, length=105,
                            width=11, rainbow=r["rarity"] == "SSS")
                    d = ImageDraw.Draw(img, "RGBA")
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


class GachaButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_gacha:(?P<owner>[0-9]+):"
                 r"(?P<action>roll1|roll10|zoo|shard|skip|detail)"):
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


def _zoo_query_token(query):
    """Query tìm thú -> token an toàn cho custom_id (không dấu,
    tối đa 32 ký tự); tìm lại bằng token cho cùng kết quả."""
    import unicodedata
    text = unicodedata.normalize("NFD", str(query or "").lower())
    text = "".join(c for c in text
                   if unicodedata.category(c) != "Mn").replace("đ", "d")
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")[:32]


class ZooButton(
        discord.ui.DynamicItem[discord.ui.Button],
        # nav bắt buộc ở board mới: board 1 trang (vd iyzoo kangaroo)
        # Trước/Sau cùng trỏ trang 0, thiếu nav là trùng custom_id
        # -> Discord 50035. Nhóm nav/query optional để board cũ
        # (trước fix) vẫn bấm được sau restart.
        template=r"inky_zoo:(?P<owner>[0-9]+):"
                 r"(?P<filter>all|N|R|SR|SSR|UR|SSS):(?P<page>[0-9]+)"
                 r"(?::(?P<nav>prev|next)(?::(?P<query>[a-z0-9_]*))?)?"):
    def __init__(self, owner, filt, page, label, disabled=False,
                 emoji=None, nav="next", query=""):
        token = _zoo_query_token(query)
        super().__init__(discord.ui.Button(
            label=label, style=discord.ButtonStyle.primary,
            disabled=disabled, emoji=_btn_emoji(emoji),
            custom_id=f"inky_zoo:{owner}:{filt}:{page}:{nav}"
                      + (f":{token}" if token else "")))
        self.owner, self.filter, self.page = \
            int(owner), filt, int(page)
        self.nav, self.query = nav, token

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["owner"]), match["filter"],
                   int(match["page"]), item.label, item.disabled,
                   nav=match["nav"] or "next",
                   query=match["query"] or "")

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Gacha")
        if cog is None or interaction.user.id != self.owner:
            return await interaction.response.send_message(
                "Bộ sưu tập này của người khác, gõ `iyzoo` xem của "
                "cậu nhé.", ephemeral=True)
        await ack_interaction(interaction)
        await interaction.edit_original_response(**board_kwargs(
            cog.zoo_view(interaction.user, self.filter, self.page,
                         interaction.guild, query=self.query)))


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
        if not await ack_interaction(interaction):
            return
        value = interaction.data["values"][0]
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
        # yan30_ chưa gắn xong: loài sửa dùng tạm emoji cũ yan25_,
        # vẫn chưa có thì lồng gacha đã gắn từ trước, không để trống.
        return self.em(f"yan25_{slug}", guild) \
            or self.em("yan24_cage", guild) or got

    # -- board gacha ------------------------------------------------------
    def board_view(self, author, guild=None):
        """Board chính gọn: tiêu đề + 2 dòng + nút 2 hàng có $.
        Tỉ lệ/mảnh/pity giải thích ở nút Chi tiết ephemeral."""
        user = self.store.user(author.id)
        state = gacha_state(user)
        owned, total = collection_progress(user)
        featured = state.get("featured")
        featured_text = ""
        if featured in ANIMAL:
            featured_text = (
                f" • {self.animal_emoji(featured, guild)} "
                f"**{ANIMAL[featured][0]}** [{ANIMAL[featured][1]}]")
        text = (
            f"# {self.em('yan24_cage', guild)} GACHA ĐỘNG VẬT\n"
            f"Bộ sưu tập **{owned}/{total}** • Mảnh "
            f"**{int(state.get('shards', 0)):,}** • Số dư "
            f"**{nk.gold_of(user):,} $** {self.em('yan8_gold', guild)}\n"
            f"Pity SSR+ còn **{31 - int(state.get('pity_ssr', 0))}**"
            f" • SSS còn **{91 - int(state.get('pity_sss', 0))}** lượt"
            f"{featured_text}")
        rows = [[
            GachaButton(author.id, "roll1", f"Quay x1 {PRICE_1:,} $",
                        discord.ButtonStyle.success,
                        emoji=self.em("yan24_cage", guild)),
            GachaButton(author.id, "roll10",
                        f"Quay x10 {PRICE_10:,} $",
                        discord.ButtonStyle.primary,
                        emoji=self.em("yan20_ripe", guild)),
        ], [
            GachaButton(author.id, "zoo", "Bộ sưu tập",
                        discord.ButtonStyle.secondary,
                        emoji=self.em("yan24_ticket", guild)),
            GachaButton(author.id, "shard",
                        f"Đổi {SHARD_EXCHANGE} mảnh",
                        discord.ButtonStyle.secondary,
                        emoji=self.em("yan21_confetti", guild)),
            GachaButton(author.id, "detail", "Chi tiết",
                        discord.ButtonStyle.secondary,
                        emoji=self.em("yan21_crown", guild)),
            CasinoBalButton(emoji=self.em("yan12_bag", guild),
                            label="Số dư"),
        ]]
        return BoardView(timeout=None).set_board(
            text=text, accent=RARITY_COLORS["SSS"], rows=rows)

    def detail_view(self, author, guild=None):
        user = self.store.user(author.id)
        state = gacha_state(user)
        text = (
            f"# {self.em('yan21_crown', guild)} Chi Tiết Gacha\n"
            f"Quay x1 **{PRICE_1:,} $** • x10 **{PRICE_10:,} $** • "
            f"{SHARD_EXCHANGE} mảnh = 1 lượt miễn phí\n"
            "Tỉ lệ: N 55% • R 28% • SR 11% • SSR 4,5% • UR 1,2% "
            "• SSS 0,3%\n"
            f"Pity: 31 lượt chắc SSR+ (còn "
            f"**{31 - int(state.get('pity_ssr', 0))}**), 91 lượt "
            f"chắc SSS (còn **{91 - int(state.get('pity_sss', 0))}**)"
            "\nThẻ trùng đổi mảnh: N 5 • R 15 • SR 40 • SSR 120 • "
            "UR 350 • SSS 1,000\n"
            "Sao băng xanh = N/R, tím = SR, vàng = SSR, hồng = UR, "
            "cầu vồng = SSS. Tìm thú: `iyzoo <tên>`.")
        return BoardView(timeout=None).set_board(
            text=text, accent=RARITY_COLORS["UR"], rows=[])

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
        if action == "detail":
            await ack_interaction(interaction, ephemeral=True)
            return await interaction.followup.send(
                view=self.detail_view(interaction.user,
                                      interaction.guild),
                ephemeral=True)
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
                          f"GACHA ĐỘNG VẬT\nChưa đủ mảnh: có "
                          f"**{int(state.get('shards', 0)):,}**/"
                          f"{SHARD_EXCHANGE} cho 1 lượt miễn phí."),
                    accent=RARITY_COLORS["N"],
                    rows=self._result_rows(author, guild)))
        if not free and nk.gold_of(user) < price:
            return await self._edit(msg, BoardView(
                timeout=None).set_board(
                    text=(f"# {self.em('yan24_cage', guild)} "
                          f"GACHA ĐỘNG VẬT\nKhông đủ $: quay x{count} "
                          f"cần **{price:,} $**, cậu có "
                          f"**{nk.gold_of(user):,} $** "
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
                        f"# {self.em('yan24_cage', guild)} SAO BĂNG "
                        f"ƯỚC NGUYỆN\n{author.mention} đang ước...",
                        gacha_frame(results, 0, "wish"),
                        RARITY_COLORS[best["rarity"]], 0.85)
                    await frame(
                        f"# {self.em('yan21_confetti', guild)} SAO BĂNG "
                        f"NỔ SÁNG {best['rarity']}!\n"
                        f"{author.mention} có gì đó hiện ra...",
                        gacha_frame(results, 0, "burst"),
                        RARITY_COLORS[best["rarity"]],
                        0.9 if RARITY_ORDER[best["rarity"]] >= 3
                        else 0.6)
                else:
                    await frame(
                        f"# {self.em('yan24_cage', guild)} QUAY x10\n"
                        f"{author.mention} 10 sao băng đang rơi...",
                        gacha_frame(results, 0, "wish"),
                        RARITY_COLORS[best["rarity"]], 0.9)
                    await frame(
                        f"# {self.em('yan24_cage', guild)} QUAY x10\n"
                        f"{author.mention} 5 sao đầu đã nổ sáng...",
                        gacha_frame(results, 5, "reveal"),
                        RARITY_COLORS[best["rarity"]], 0.9)
                    if RARITY_ORDER[best["rarity"]] >= 3:
                        await frame(
                            f"# {self.em('yan21_confetti', guild)} "
                            f"ÁNH SÁNG {best['rarity']}!\n"
                            f"{author.mention} sao bậc cao sắp nổ...",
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
            GachaButton(author.id, "roll1", f"Quay x1 {PRICE_1:,} $",
                        discord.ButtonStyle.success,
                        emoji=self.em("yan24_cage", guild)),
            GachaButton(author.id, "roll10",
                        f"Quay x10 {PRICE_10:,} $",
                        discord.ButtonStyle.primary,
                        emoji=self.em("yan20_ripe", guild)),
        ], [
            GachaButton(author.id, "zoo", "Bộ sưu tập",
                        discord.ButtonStyle.secondary,
                        emoji=self.em("yan24_ticket", guild)),
            GachaButton(author.id, "detail", "Chi tiết",
                        discord.ButtonStyle.secondary,
                        emoji=self.em("yan21_crown", guild)),
            CasinoBalButton(emoji=self.em("yan12_bag", guild),
                            label="Số dư"),
        ]]

    def result_view(self, author, results, guild=None, free=False):
        """Chữ board 2 dòng; thẻ ảnh đã có tên/bậc/badge."""
        best = max(results, key=lambda r: RARITY_ORDER[r["rarity"]])
        user = self.store.user(author.id)
        state = gacha_state(user)
        owned, total = collection_progress(user)
        if len(results) == 1:
            r = results[0]
            tail = (f"trùng +{r['shards']} mảnh" if r["dup"]
                    else "thẻ mới")
            line1 = (f"{author.mention} quay được "
                     f"{self.animal_emoji(r['slug'], guild)} "
                     f"**{r['name']}** [{r['rarity']}] • {tail}")
        else:
            new = sum(1 for r in results if not r["dup"])
            shards = sum(r["shards"] for r in results)
            line1 = (f"{author.mention} quay x10 • cao nhất "
                     f"{self.animal_emoji(best['slug'], guild)} "
                     f"**{best['name']}** [{best['rarity']}] • "
                     f"{new} thẻ mới"
                     + (f" • trùng +{shards} mảnh" if shards else ""))
        text = (
            f"{line1}\n"
            f"Số dư **{nk.gold_of(user):,} $** "
            f"{self.em('yan8_gold', guild)} • Bộ sưu tập "
            f"**{owned}/{total}** • Mảnh "
            f"**{int(state.get('shards', 0)):,}** • Pity SSR+ "
            f"{31 - int(state.get('pity_ssr', 0))} • SSS "
            f"{91 - int(state.get('pity_sss', 0))}")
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
        per_page = 8
        pages = max(1, (len(animals) + per_page - 1) // per_page)
        page = max(0, min(page, pages - 1))
        chunk = animals[page * per_page:(page + 1) * per_page]
        featured = state.get("featured")
        featured_text = ""
        if featured in ANIMAL:
            featured_text = (
                f" • {self.animal_emoji(featured, guild)} "
                f"**{ANIMAL[featured][0]}** [{ANIMAL[featured][1]}]")
        lines = [
            f"# {self.em('yan24_ticket', guild)} Bộ Sưu Tập "
            f"**{owned}/{total}** ({owned * 100 // total}%)",
            f"Mảnh **{int(state.get('shards', 0)):,}** • Lọc "
            f"**{filt}** • Trang **{page + 1}/{pages}**"
            f"{featured_text}",
            "Tìm thú chưa có: `iyzoo <tên>` (vd `iyzoo kangaroo`).",
        ]
        for slug, name, rarity in chunk:
            count = int(collection.get(slug, 0))
            if count > 0:
                lines.append(
                    f"{self.animal_emoji(slug, guild)} **{name}** "
                    f"[{rarity}] x{count}")
            elif rarity == "SSS":
                # SSS chưa có giữ bí ẩn ??? (tìm theo tên vẫn ra
                # tên ở dòng dưới), không lộ emoji riêng.
                if query:
                    lines.append(
                        f"{self.em('yan20_ripe', guild)} **???** "
                        f"{name} [SSS] chưa có")
                else:
                    lines.append(
                        f"{self.em('yan20_ripe', guild)} **???** "
                        f"[SSS] chưa có")
            else:
                # Chưa sở hữu vẫn hiện emoji riêng của loài cho
                # dễ nhận diện/săn, không icon sao chung.
                lines.append(
                    f"{self.animal_emoji(slug, guild)} {name} "
                    f"[{rarity}] chưa có")
        rows = [[
            ZooButton(author.id, filt, max(0, page - 1), "Trước",
                      disabled=page <= 0, nav="prev", query=query,
                      emoji=self.em("yan24_ticket", guild)),
            ZooButton(author.id, filt, min(pages - 1, page + 1), "Sau",
                      disabled=page >= pages - 1, nav="next",
                      query=query,
                      emoji=self.em("yan24_cage", guild)),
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
