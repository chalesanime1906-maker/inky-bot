"""Hồ sơ iyme gọn: thẻ ảnh PIL (avatar khung, pet, nhẫn, chip
chỉ số) + container tối đa 2 dòng chữ + nút đều. Chi tiết đầy
đủ nằm trong nút Chi tiết ephemeral. Xem người khác thì nút
hành động của mình ẩn, chỉ còn Pet/Bộ sưu tập/Chi tiết của họ.
"""
import io
import time
from pathlib import Path
from datetime import datetime, timedelta

import discord
from discord.ext import commands

from . import copy_logic as cl, fishing_data as fd, gacha_data, games_logic as gl, neko_logic as nk, util
from .cogs_gacha import (ANIMAL, RARITY_COLORS, RARITY_ORDER,
                         collection_progress, gacha_state)
from .common import BoardView, _btn_emoji, ack_interaction

PINK = discord.Color.from_rgb(244, 114, 182)


def profile_title(user: dict, guild_id=None) -> str:
    """Danh hiệu tự động, xét từ cao xuống thấp:
    có SSS -> Chúa tể SSS; sưu tập >=80 -> Nhà sưu tầm huyền
    thoại; $ >=1tr -> Đại gia; sưu tập >=50 -> Nhà sưu tầm;
    $ >=250k -> Phú hộ; thắng nối từ server này >=50 -> Cao
    thủ nối từ; sưu tập >=25 -> Người nuôi thú; streak daily
    >=30 -> Siêng năng; có thú/$ >=10k -> Người chơi; còn
    lại Tân thủ."""
    state = gacha_state(user)
    collection = state.get("collection", {})
    owned, _total = collection_progress(user)
    has_sss = any(ANIMAL[slug][1] == "SSS"
                  and int(collection.get(slug, 0)) > 0
                  for slug in ANIMAL)
    gold = nk.gold_of(user)
    stats = {}
    if guild_id is not None:
        stats = (user.get("rank_stats") or {}).get(str(guild_id)) \
            or {}
    vn_wins = int(stats.get("vn_wins",
                            user.get("noitu_wins", 0)) or 0)
    if has_sss:
        return "Chúa tể SSS"
    if owned >= 80:
        return "Nhà sưu tầm huyền thoại"
    if gold >= 1_000_000:
        return "Đại gia"
    if owned >= 50:
        return "Nhà sưu tầm"
    if gold >= 250_000:
        return "Phú hộ"
    if vn_wins >= 50:
        return "Cao thủ nối từ"
    if owned >= 25:
        return "Người nuôi thú"
    if int(user.get("daily_streak", 0)) >= 30:
        return "Siêng năng"
    if owned >= 1 or gold >= 10_000:
        return "Người chơi"
    return "Tân thủ"


def profile_accent(user: dict):
    frame = user.get("equipped_frame")
    if frame in cl.FRAMES:
        return discord.Color.from_rgb(*cl.FRAMES[frame][3])
    featured = gacha_state(user).get("featured")
    if featured in ANIMAL:
        return RARITY_COLORS[ANIMAL[featured][1]]
    return PINK



_EMOJI_DIR = Path(__file__).parent / "assets" / "emoji"
_FONT_DIR = Path(__file__).parent / "assets" / "fonts"


def clean_profile_name(name) -> str:
    """Tên vẽ lên thẻ: sanitize như podium (NFKC, bỏ trang trí
    font không có glyph) tránh ô tofu. Rỗng -> Người chơi."""
    import unicodedata
    text = unicodedata.normalize("NFKC", str(name or ""))
    probe = None
    try:
        from PIL import ImageFont
        probe = ImageFont.truetype(
            str(_FONT_DIR / "BeVietnamPro-Bold.ttf"), 25)
    except Exception:
        probe = None
    kept = []
    for ch in text:
        cat = unicodedata.category(ch)
        if cat[0] in "LMN" or ch in "._-'":
            if probe is not None and probe.getmask(ch).size[1] == 0:
                continue
            kept.append(ch)
        elif cat == "Zs":
            kept.append(" ")
    cleaned = " ".join("".join(kept).split()).strip(" ._-'\u200b")
    return cleaned or "Người chơi"


def _asset_image(name, size):
    """Emoji asset local -> RGBA size x size, None nếu thiếu/hỏng."""
    from PIL import Image
    for ext in (".png", ".gif"):
        path = _EMOJI_DIR / f"{name}{ext}"
        if path.exists():
            try:
                img = Image.open(path)
                img.seek(0)
                return img.convert("RGBA").resize(
                    (size, size), Image.LANCZOS)
            except Exception:
                return None
    return None


def profile_stats(user: dict, guild_id=None) -> dict:
    """Chỉ số chip thẻ hồ sơ, tính một chỗ cho ảnh + test."""
    owned, total = collection_progress(user)
    stats = {}
    if guild_id is not None:
        stats = (user.get("rank_stats") or {}).get(
            str(guild_id)) or {}
    return {
        "gold": nk.gold_of(user),
        "collection": (owned, total),
        "fish": len((user.get("fish") or {}).get("collection")
                    or {}),
        "hunt": len((user.get("hunt") or {}).get("collection")
                    or {}),
        "vn_wins": int(stats.get("vn_wins",
                                 user.get("noitu_wins", 0)) or 0),
        "streak": int(user.get("daily_streak", 0) or 0),
    }


def profile_card_image(member_name, user: dict, guild_id=None,
                       avatar_bytes=None, partner_name=None) -> bytes:
    """Thẻ hồ sơ PIL 1000x560: avatar tròn khung trang bị, tên +
    danh hiệu, pet to góc phải, nhẫn/cặp đôi, nền gradient theo
    khung/bậc pet, 6 chip chỉ số. Chữ >=26px rõ trên mobile."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    W, H = 1000, 560
    frame = user.get("equipped_frame")
    accent = profile_accent(user)
    ar, ag, ab = accent.r, accent.g, accent.b
    # Nền gradient chéo tối -> tint accent.
    img = Image.new("RGB", (W, H), (18, 16, 34))
    px = img.load()
    for y in range(H):
        for x in range(0, W, 4):
            t = (x / W * 0.55 + y / H * 0.45)
            color = (int(18 + (ar * 0.42 - 18) * t),
                     int(16 + (ag * 0.42 - 16) * t),
                     int(34 + (ab * 0.48 - 34) * t))
            for dx in range(4):
                if x + dx < W:
                    px[x + dx, y] = color
    d = ImageDraw.Draw(img, "RGBA")
    # Vòng trang trí mờ + sao.
    for cx, cy, r in ((905, 60, 150), (60, 520, 120), (520, 30, 70)):
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  outline=(255, 255, 255, 28), width=3)
    import random as _random
    rng = _random.Random(42)
    for _ in range(46):
        x, y = rng.randrange(W), rng.randrange(H)
        r = rng.choice((2, 2, 3))
        d.ellipse([x - r, y - r, x + r, y + r],
                  fill=(255, 255, 255, rng.randrange(60, 150)))

    def font(size, bold=True):
        name = "BeVietnamPro-Bold.ttf" if bold \
            else "BeVietnamPro-Regular.ttf"
        try:
            return ImageFont.truetype(str(_FONT_DIR / name), size)
        except Exception:
            return ImageFont.load_default()

    def fit_text(text, max_w, size, bold=True):
        while size > 22 and d.textlength(
                text, font=font(size, bold)) > max_w:
            size -= 2
        if d.textlength(text, font=font(size, bold)) <= max_w:
            return text, size
        while len(text) > 1 and d.textlength(
                text + "…", font=font(size, bold)) > max_w:
            text = text[:-1].rstrip()
        return text + "…", size

    name = clean_profile_name(member_name)
    equipped = user.get("equipped_title")
    title = cl.TITLES[equipped][0] if equipped in cl.TITLES \
        else profile_title(user, guild_id)

    # Avatar tròn + khung trang bị.
    ax, ay, asz = 52, 52, 208
    drew = False
    if avatar_bytes:
        try:
            av = Image.open(io.BytesIO(avatar_bytes)).convert("RGBA")
            av = ImageOps.fit(av, (asz, asz))
            mask = Image.new("L", (asz, asz), 0)
            ImageDraw.Draw(mask).ellipse([0, 0, asz, asz], fill=255)
            img.paste(av, (ax, ay), mask)
            drew = True
        except Exception:
            drew = False
    if not drew:
        d.ellipse([ax, ay, ax + asz, ay + asz],
                  fill=(52, 46, 84, 255))
        initial = next((c for c in name if c.isalnum()), "?")
        d.text((ax + asz / 2, ay + asz / 2), initial.upper(),
               font=font(96), anchor="mm", fill=(255, 255, 255))
    if frame == "cau_vong":
        rainbow = [(244, 114, 182), (251, 191, 36), (74, 222, 128),
                   (96, 165, 250), (167, 139, 250)]
        for i, color in enumerate(rainbow):
            d.arc([ax - 7, ay - 7, ax + asz + 7, ay + asz + 7],
                  start=i * 72 - 90, end=(i + 1) * 72 - 90,
                  fill=color + (255,), width=13)
    else:
        d.ellipse([ax - 7, ay - 7, ax + asz + 7, ay + asz + 7],
                  outline=(ar, ag, ab, 255), width=13)
        d.ellipse([ax - 17, ay - 17, ax + asz + 17, ay + asz + 17],
                  outline=(255, 255, 255, 90), width=3)
    if frame == "galaxy":
        star = _asset_image("yan31_star", 54)
        if star:
            img.paste(star, (ax + asz - 34, ay - 18), star)

    # Tên + danh hiệu pill.
    tx = ax + asz + 42
    label, size = fit_text(name, 430, 56)
    d.text((tx, 66), label, font=font(size), fill=(255, 255, 255))
    pill_w = min(430, int(d.textlength(title, font=font(30))) + 44)
    d.rounded_rectangle([tx, 142, tx + pill_w, 196], 27,
                        fill=(ar, ag, ab, 235))
    tlabel, tsize = fit_text(title, pill_w - 36, 30)
    d.text((tx + pill_w / 2, 169), tlabel, font=font(tsize),
           anchor="mm", fill=(24, 18, 34))

    # Cặp đôi / độc thân dưới danh hiệu.
    marry = cl.marry_state(user)
    if marry:
        ring_icon = cl.ITEMS.get(
            marry.get("ring"), ("", 0, "yan32_ring_silver"))[2]
        ring = _asset_image(ring_icon, 52)
        if ring:
            img.paste(ring, (tx, 212), ring)
        partner = clean_profile_name(partner_name or "bạn đời")
        line = f"Đã cưới {partner} • {cl.marry_days(marry)} ngày"
        line, lsize = fit_text(line, 372, 29, bold=False)
        d.text((tx + 62, 238), line, font=font(lsize, bold=False),
               anchor="lm", fill=(255, 230, 240))
    else:
        d.text((tx, 238), "Độc thân", font=font(29, bold=False),
               anchor="lm", fill=(220, 214, 235))

    # Pet trưng bày to góc phải trong hào quang.
    pet = cl.pet_state(user)
    featured = gacha_state(user).get("featured")
    slug = pet["slug"] if pet and pet.get("slug") in ANIMAL \
        else featured if featured in ANIMAL else None
    pcx, pcy, pr = 862, 158, 118
    for rr, alpha in ((pr + 26, 36), (pr + 12, 52)):
        d.ellipse([pcx - rr, pcy - rr, pcx + rr, pcy + rr],
                  fill=(ar, ag, ab, alpha))
    d.ellipse([pcx - pr, pcy - pr, pcx + pr, pcy + pr],
              fill=(255, 255, 255, 72),
              outline=(255, 255, 255, 110), width=3)
    if slug:
        pet_img = _asset_image(gacha_data.emoji_name(slug), 196)
        if pet_img:
            img.paste(pet_img, (pcx - 98, pcy - 104), pet_img)
        pet_name = (pet.get("name") if pet else None) \
            or ANIMAL[slug][0]
        pet_name = clean_profile_name(pet_name)
        suffix = (f"Lv{cl.pet_level(pet.get('xp', 0))}" if pet
                  else ANIMAL[slug][1])
        plabel, psize = fit_text(f"{pet_name} • {suffix}", 248, 28)
        d.text((pcx, pcy + pr + 26), plabel, font=font(psize),
               anchor="mm", fill=(255, 255, 255))
    else:
        cage = _asset_image("yan24_cage", 120)
        if cage:
            img.paste(cage, (pcx - 60, pcy - 66), cage)
        d.text((pcx, pcy + pr + 26), "Chưa có pet",
               font=font(28), anchor="mm", fill=(220, 214, 235))

    # 6 chip chỉ số 3x2.
    st = profile_stats(user, guild_id)
    _rod_key = (user.get("fish") or {}).get("rod", "tre")
    rod_icon = fd.RODS[_rod_key if _rod_key in fd.RODS
                       else "tre"]["emoji"]
    # Cá trưng bày (chọn trong Album câu cá) hiện thật trên thẻ:
    # chip Album cá đổi thành icon + tên cá trưng bày kèm số loài.
    _featured_fish = (user.get("fish") or {}).get("featured")
    if _featured_fish in fd.SPECIES:
        _fsp = fd.SPECIES[_featured_fish]
        fish_chip = (_fsp["emoji"], "Cá trưng bày",
                     f"{_fsp['label']} • {st['fish']}/320")
    else:
        fish_chip = (rod_icon, "Album cá", f"{st['fish']}/320")
    chips = [
        ("yan8_gold", "Số dư", f"{st['gold']:,} $"),
        ("yan24_cage", "Bộ sưu tập",
         f"{st['collection'][0]}/{st['collection'][1]}"),
        fish_chip,
        ("yan29_ui_forest", "Thú săn", f"{st['hunt']}/180"),
        ("yan21_trophy", "Nối từ thắng", f"{st['vn_wins']:,}"),
        ("yan5_calendar", "Daily streak", f"{st['streak']} ngày"),
    ]
    chip_w, chip_h, gap = 296, 92, 22
    x0, y0 = 52, 356
    for i, (icon, label, value) in enumerate(chips):
        cx = x0 + (i % 3) * (chip_w + gap)
        cy = y0 + (i // 3) * (chip_h + 18)
        d.rounded_rectangle([cx, cy, cx + chip_w, cy + chip_h], 22,
                            fill=(255, 255, 255, 30),
                            outline=(255, 255, 255, 70), width=2)
        icon_img = _asset_image(icon, 56)
        if icon_img:
            img.paste(icon_img, (cx + 18, cy + 18), icon_img)
        d.text((cx + 88, cy + 14), label, font=font(24, bold=False),
               fill=(224, 218, 240))
        vlabel, vsize = fit_text(value, chip_w - 104, 36)
        d.text((cx + 88, cy + 44), vlabel, font=font(vsize),
               fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


class ProfileButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_profile:(?P<action>bal|pet|zoo|shop|daily|"
                 r"detail|gacha|farm)(?::(?P<target>\d+))?"):
    def __init__(self, action, label, style, emoji=None, target=None):
        custom_id = f"inky_profile:{action}"
        if target:
            custom_id += f":{int(target)}"
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            custom_id=custom_id))
        self.action = action
        self.target = int(target) if target else None

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], item.label, item.style,
                   target=match["target"])

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Profile")
        if cog is None:
            return await interaction.response.send_message(
                "Bot chưa sẵn sàng, bấm lại sau nhé.", ephemeral=True)
        await cog.button(interaction, self.action, self.target)


PROFILE_DYNAMIC_ITEMS = (ProfileButton,)


class Profile(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def profile_text(self, member, guild=None) -> str:
        user = self.store.user(member.id)
        state = gacha_state(user)
        gold = self.em("yan8_gold", guild)
        tickets = int(user.get("ticket_neko",
                               user.get("tickets", 0)) or 0)
        guild_id = guild.id if guild else None
        stats = {}
        if guild_id is not None:
            stats = (user.get("rank_stats") or {}).get(
                str(guild_id)) or {}
        vn_wins = int(stats.get("vn_wins",
                                user.get("noitu_wins", 0)) or 0)
        vn_moves = int(stats.get("vn_moves",
                                 user.get("noitu_moves", 0)) or 0)
        vua_wins = int(stats.get("vua_wins",
                                 user.get("vua_wins", 0)) or 0)
        now = datetime.now(util.TZ)
        if user.get("daily_last") == now.date().isoformat():
            tomorrow = (now + timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0)
            daily_next = f"mai <t:{int(tomorrow.timestamp())}:R>"
        else:
            daily_next = "**nhận được ngay**"
        farm = user.get("farm") or {}
        plots = farm.get("plots") or []
        ready = sum(1 for p in plots
                    if gl.plot_state(p, time.time())
                    in ("ripe", "wilted"))
        owned, total = collection_progress(user)
        featured = state.get("featured")
        if featured in ANIMAL:
            name, rarity, _e = ANIMAL[featured]
            pet = (f"{self.em(f'yan25_{featured}', guild)} "
                   f"**{name}** [{rarity}]")
        else:
            pet = "chưa có — gõ `iygacha` quay thú rồi vào `iyzoo` " \
                  "chọn trưng bày nhé"
        fish = user.get("fish") or {}
        featured_fish = fish.get("featured")
        if featured_fish in fd.SPECIES:
            fsp = fd.SPECIES[featured_fish]
            fish_line = (f"\n**{self.em(fd.RODS[fish.get('rod') if fish.get('rod') in fd.RODS else 'tre']['emoji'], guild)} "
                         f"Câu cá**\nAlbum "
                         f"**{len(fish.get('collection') or {})}/320** "
                         f"loài • Cá trưng bày: "
                         f"{self.em(fsp['emoji'], guild)} "
                         f"**{fsp['label']}** "
                         f"[{fd.RARITY_LABEL[fsp['rarity']]}]")
        elif fish.get("collection"):
            fish_line = (f"\n**{self.em(fd.RODS[fish.get('rod') if fish.get('rod') in fd.RODS else 'tre']['emoji'], guild)} "
                         f"Câu cá**\nAlbum "
                         f"**{len(fish.get('collection') or {})}/320** "
                         f"loài • chọn cá trưng bày trong `iyfish` "
                         f"Album nhé")
        else:
            fish_line = ""
        hunt = user.get("hunt") or {}
        if hunt.get("collection"):
            try:
                from . import hunt_data as hd
                feat_hunt = hunt.get("featured")
                hunt_line = (f"\n**{self.em('yan29_ui_forest', guild)} "
                             f"Săn thú**\nAlbum "
                             f"**{len(hunt.get('collection') or {})}"
                             f"/{len(hd.SPECIES)}** loài")
                if feat_hunt in hd.SPECIES:
                    hsp = hd.SPECIES[feat_hunt]
                    hunt_line += (f" • Thú trưng bày: "
                                  f"{self.em(hsp['emoji'], guild)} "
                                  f"**{hsp['label']}** "
                                  f"[{hd.RARITY_LABEL[hsp['rarity']]}]")
            except Exception:
                hunt_line = ""
        else:
            hunt_line = ""
        name = getattr(member, "display_name", str(member.id))
        equipped = user.get("equipped_title")
        shown_title = cl.TITLES[equipped][0] \
            if equipped in cl.TITLES else profile_title(user, guild_id)
        pet_state = cl.pet_state(user)
        marry = cl.marry_state(user)
        life_line = ""
        if pet_state:
            life_line += (
                f"\n**{self.em('yan24_cage', guild)} Pet** "
                f"**{pet_state.get('name') or ANIMAL[pet_state['slug']][0]}** "
                f"Lv{cl.pet_level(pet_state.get('xp', 0))}")
        if marry:
            ring_icon = cl.ITEMS.get(
                marry.get("ring"), ("", 0, "yan32_ring_silver"))[2]
            life_line += (
                f" • {self.em(ring_icon, guild)} Đã cưới "
                f"<@{marry['partner']}> {cl.marry_days(marry)} ngày")
        return (
            f"# {self.em('yan21_crown', guild)} {name}\n"
            f"{self.em('yan21_trophy', guild)} Danh hiệu: "
            f"**{shown_title}** • <@{member.id}>{life_line}\n"
            f"**{self.em('yan12_bag', guild)} Tài sản**\n"
            f"{gold} **{nk.gold_of(user):,} $** • "
            f"{self.em('yan12_ticket', guild)} Ticket "
            f"**{tickets:,}** • Mảnh gacha "
            f"**{int(state.get('shards', 0)):,}**\n"
            f"**{self.em('yan10_tick', guild)} Nối từ / Vua**"
            f"{' (server này)' if guild_id else ''}\n"
            f"Thắng nối từ **{vn_wins}**/{vn_moves} từ • Vua thắng "
            f"**{vua_wins}** hiệp • Tổng $ kiếm từ nối từ "
            f"**{int(user.get('noitu_gold_earned', 0)):,} $** {gold}\n"
            f"**{self.em('yan5_calendar', guild)} Điểm danh**\n"
            f"Chuỗi **{int(user.get('daily_streak', 0))} ngày** • "
            f"Lần tiếp theo: {daily_next}\n"
            f"**{self.em('yan20_sprout', guild)} Nông trại**\n"
            f"Đang trồng **{len(plots)}/{int(farm.get('land', 3))}** "
            f"ô • Sẵn sàng thu **{ready}** cây"
            + (f" {self.em('yan35_ripe', guild)}"
               if ready and self.em('yan35_ripe', guild)
               .startswith("<") else "")
            + f"\n**{self.em('yan24_cage', guild)} Bộ sưu tập "
              f"động vật**\n"
              f"**{owned}/{total}** ({owned * 100 // total}%) • "
              f"Pity SSR+ còn "
              f"**{31 - int(state.get('pity_ssr', 0))}** lượt • "
              f"SSS còn **{91 - int(state.get('pity_sss', 0))}** "
              f"lượt\n"
              f"Thú trưng bày: {pet}{fish_line}{hunt_line}")

    def profile_short_text(self, member, guild=None) -> str:
        """Chữ container iyme tối đa 2 dòng; chi tiết ở nút
        Chi tiết (profile_text cũ)."""
        user = self.store.user(member.id)
        equipped = user.get("equipped_title")
        title = cl.TITLES[equipped][0] if equipped in cl.TITLES \
            else profile_title(
                user, guild.id if guild else None)
        name = getattr(member, "display_name", str(member.id))
        line1 = (f"# {self.em('yan21_crown', guild)} {name} • "
                 f"{title} • **{nk.gold_of(user):,} $** "
                 f"{self.em('yan8_gold', guild)}")
        pet = cl.pet_state(user)
        featured = gacha_state(user).get("featured")
        if pet and pet.get("slug") in ANIMAL:
            pet_txt = (
                f"{self.em(gacha_data.emoji_name(pet['slug']), guild)}"
                f" Pet **{pet.get('name') or ANIMAL[pet['slug']][0]}**"
                f" Lv{cl.pet_level(pet.get('xp', 0))}")
        elif featured in ANIMAL:
            pet_txt = (
                f"{self.em(gacha_data.emoji_name(featured), guild)} "
                f"**{ANIMAL[featured][0]}** [{ANIMAL[featured][1]}]")
        else:
            pet_txt = (f"{self.em('yan24_cage', guild)} "
                       "Chưa có pet")
        marry = cl.marry_state(user)
        if marry:
            ring_icon = cl.ITEMS.get(
                marry.get("ring"), ("", 0, "yan32_ring_silver"))[2]
            marry_txt = (f"{self.em(ring_icon, guild)} Đã cưới "
                         f"<@{marry['partner']}>")
        else:
            marry_txt = "Độc thân"
        featured_fish = (user.get("fish") or {}).get("featured")
        fish_txt = ""
        if featured_fish in fd.SPECIES:
            fsp = fd.SPECIES[featured_fish]
            fish_txt = (f" • {self.em(fsp['emoji'], guild)} "
                        f"Cá trưng bày **{fsp['label']}**")
        return f"{line1}\n{pet_txt} • {marry_txt}{fish_txt}"

    def profile_view(self, member, guild=None, viewer_id=None,
                     avatar_bytes=None, partner_name=None):
        """(view, file thẻ ảnh). viewer khác chủ hồ sơ -> ẩn nút
        hành động của mình (Số dư/Shop/Daily), chỉ Pet/Bộ sưu
        tập/Chi tiết của người được xem."""
        user = self.store.user(member.id)
        own = viewer_id is None or int(viewer_id) == int(member.id)
        target = None if own else int(member.id)
        if own:
            rows = [[
                ProfileButton("bal", "Số dư",
                              discord.ButtonStyle.secondary,
                              emoji=self.em("yan12_bag", guild)),
                ProfileButton("pet", "Pet",
                              discord.ButtonStyle.primary,
                              emoji=self.em("yan24_cage", guild)),
                ProfileButton("zoo", "Bộ sưu tập",
                              discord.ButtonStyle.primary,
                              emoji=self.em("yan24_ticket", guild)),
            ], [
                ProfileButton("shop", "Shop",
                              discord.ButtonStyle.success,
                              emoji=self.em("yan20_shop", guild)),
                ProfileButton("daily", "Daily",
                              discord.ButtonStyle.secondary,
                              emoji=self.em("yan5_calendar", guild)),
                ProfileButton("detail", "Chi tiết",
                              discord.ButtonStyle.secondary,
                              emoji=self.em("yan31_star", guild)),
            ]]
        else:
            rows = [[
                ProfileButton("pet", "Pet",
                              discord.ButtonStyle.primary,
                              emoji=self.em("yan24_cage", guild),
                              target=target),
                ProfileButton("zoo", "Bộ sưu tập",
                              discord.ButtonStyle.primary,
                              emoji=self.em("yan24_ticket", guild),
                              target=target),
                ProfileButton("detail", "Chi tiết",
                              discord.ButtonStyle.secondary,
                              emoji=self.em("yan31_star", guild),
                              target=target),
            ]]
        card = profile_card_image(
            getattr(member, "display_name", str(member.id)), user,
            guild_id=guild.id if guild else None,
            avatar_bytes=avatar_bytes, partner_name=partner_name)
        view = BoardView(timeout=None).set_board(
            text=self.profile_short_text(member, guild),
            accent=profile_accent(user), rows=rows,
            image="profile.png")
        return view, discord.File(io.BytesIO(card),
                                  filename="profile.png")

    async def profile_payload(self, member, guild=None,
                              viewer_id=None):
        """profile_view + tải avatar thật (lỗi -> chữ cái) +
        tên bạn đời từ guild."""
        avatar_bytes = None
        avatar = getattr(member, "display_avatar", None)
        if avatar is not None:
            try:
                avatar_bytes = await avatar.replace(
                    size=256, static_format="png").read()
            except Exception:
                avatar_bytes = None
        partner_name = None
        marry = cl.marry_state(self.store.user(member.id))
        if marry and guild is not None:
            partner = guild.get_member(int(marry["partner"]))
            if partner is not None:
                partner_name = partner.display_name
        return self.profile_view(
            member, guild, viewer_id=viewer_id,
            avatar_bytes=avatar_bytes, partner_name=partner_name)

    @commands.hybrid_command(
        name="me", description="Hồ sơ đẹp: tài sản, thú cưng, danh hiệu",
        aliases=["profile"])
    @discord.app_commands.describe(
        nguoidung="Xem hồ sơ người khác (bỏ trống xem của mình)")
    async def me(self, ctx, nguoidung: discord.Member = None):
        member = nguoidung or ctx.author
        view, file = await self.profile_payload(
            member, ctx.guild, viewer_id=ctx.author.id)
        await ctx.send(view=view, file=file)

    async def button(self, interaction, action, target=None):
        """Nút hồ sơ: own mở board người bấm; target (xem người
        khác) chỉ Pet/Bộ sưu tập/Chi tiết của họ, ephemeral."""
        guild = interaction.guild
        user = self.store.user(interaction.user.id)
        if action == "bal":
            tickets = int(user.get("ticket_neko",
                                   user.get("tickets", 0)) or 0)
            return await interaction.response.send_message(
                f"{self.em('yan12_bag', guild)} "
                f"{interaction.user.mention}, bạn hiện có "
                f"**{nk.gold_of(user):,} $** "
                f"{self.em('yan8_gold', guild)} và **{tickets:,}** "
                f"{self.em('yan12_ticket', guild)} trong tài khoản "
                f"của mình.", ephemeral=True)
        await ack_interaction(interaction)
        if action == "detail":
            member = interaction.user
            if target and guild is not None:
                member = guild.get_member(int(target)) or member
            elif target:
                from types import SimpleNamespace
                member = SimpleNamespace(
                    id=int(target), display_name=f"#{int(target) % 10000}")
            return await interaction.followup.send(
                self.profile_text(member, guild), ephemeral=True)
        if action == "pet":
            pet_cog = self.bot.get_cog("PetLife")
            if pet_cog is None:
                return await interaction.followup.send(
                    "Gõ `iypet` xem pet nhé.", ephemeral=True)
            member = interaction.user
            if target and guild is not None:
                member = guild.get_member(int(target)) or member
            # pet_view trả (view, file thẻ pet) — phải tách ra,
            # truyền nguyên tuple vào view= là TypeError (lỗi thật
            # trên console Pika 2026-12-25 21:49).
            view, file = pet_cog.pet_view(member, guild)
            return await interaction.followup.send(
                view=view, file=file, ephemeral=True)
        if action == "shop":
            pet_cog = self.bot.get_cog("PetLife")
            if pet_cog is None:
                return await interaction.followup.send(
                    "Gõ `iyshop` mở shop nhé.", ephemeral=True)
            return await interaction.followup.send(
                view=pet_cog.shop_view(interaction.user, guild),
                ephemeral=True)
        if action == "zoo":
            gacha = self.bot.get_cog("Gacha")
            member = interaction.user
            if target and guild is not None:
                member = guild.get_member(int(target)) or member
            elif target:
                from types import SimpleNamespace
                member = SimpleNamespace(id=int(target))
            return await interaction.followup.send(
                view=gacha.zoo_view(member, "all", 0, guild),
                ephemeral=bool(target))
        if action == "gacha":
            gacha = self.bot.get_cog("Gacha")
            return await interaction.followup.send(
                view=gacha.board_view(interaction.user, guild))
        if action == "daily":
            now = datetime.now(util.TZ)
            result = nk.claim_daily(user, now.date())
            if result is None:
                return await interaction.followup.send(
                    f"{self.em('yan5_calendar', guild)} Hôm nay cậu "
                    f"điểm danh rồi (chuỗi "
                    f"**{int(user.get('daily_streak', 0))} ngày**), "
                    f"mai nhận tiếp nhé.", ephemeral=True)
            reward, streak = result
            self.store.save_user(user)
            return await interaction.followup.send(
                f"{self.em('yan12_bag', guild)} "
                f"{interaction.user.mention} nhận **{reward:,}** "
                f"{self.em('yan8_gold', guild)} • Điểm danh "
                f"**{streak} ngày**.", ephemeral=True)
        if action == "farm":
            games = self.bot.get_cog("Games")
            gl.farm_shop(user, time.time())
            self.store.save_user(user)
            return await interaction.followup.send(
                view=games.farm_view(user, interaction.user, guild))
