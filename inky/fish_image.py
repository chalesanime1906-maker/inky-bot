"""Thẻ ảnh câu cá: phong cảnh khu + sprite emoji thật của bot.

Board chữ thuần cũ nhìn như bảng số liệu. Module này vẽ thẻ
960x540 kiểu bot câu cá nổi tiếng: nền là ẢNH PHONG CẢNH THẬT
tải từ Pexels theo từng khu (assets/fish_bg/, nguồn ở NOTICE.md
cùng thư mục), cá/cần/mồi là
sprite emoji gốc đang hiện trên Discord (không vẽ lại cá), thông
tin chính thành chip/pill to rõ đọc được trên mobile. Nền cache
theo khu, sprite cache theo tên+cỡ; render JPEG nhẹ. Mọi hàm trả
bytes hoặc None khi lỗi để board rơi về chữ thuần như cũ.
"""
from __future__ import annotations

import io
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

_ASSETS = Path(__file__).parent / "assets"
_EMOJI = _ASSETS / "emoji"
_FONTS = _ASSETS / "fonts"
_FISH_BG = _ASSETS / "fish_bg"

W, H = 960, 540
_cache: dict = {}

# Bảng màu từng khu: (trời trên, trời dưới, nước trên, nước dưới,
# đồi/đảo, điểm nhấn)
_ZONE_PALETTE = {
    "ao_lang": ((125, 211, 252), (224, 242, 254), (45, 212, 191),
                (13, 148, 136), (34, 197, 94), (250, 204, 21)),
    "song_que": ((96, 165, 250), (191, 219, 254), (56, 189, 248),
                 (2, 132, 199), (22, 163, 74), (253, 224, 71)),
    "bo_bien": ((56, 189, 248), (186, 230, 253), (34, 211, 238),
                (8, 145, 178), (254, 243, 199), (251, 146, 60)),
    "bien_sau": ((30, 27, 75), (76, 29, 149), (30, 58, 138),
                 (12, 20, 60), (15, 23, 42), (45, 212, 191)),
    "dao_than": ((88, 28, 135), (219, 39, 119), (124, 58, 237),
                 (49, 10, 101), (76, 29, 149), (250, 204, 21)),
}
_RARITY_RGB = {
    "thuong": (45, 212, 191), "hiem": (56, 189, 248),
    "sieu_hiem": (167, 139, 250), "huyen_thoai": (250, 204, 21),
    "than_thoai": (244, 114, 182),
}
_WHITE = (255, 255, 255)
_INK = (15, 23, 42)


def _font(size: int, bold: bool = True):
    name = "BeVietnamPro-Bold.ttf" if bold else \
        "BeVietnamPro-Regular.ttf"
    try:
        return ImageFont.truetype(str(_FONTS / name), size)
    except Exception:
        return ImageFont.load_default()


def _sprite(name: str, size: int):
    """Emoji gốc -> ảnh vuông trong suốt, cache theo tên+cỡ."""
    if not name:
        return None
    key = f"s:{name}:{size}"
    if key in _cache:
        return _cache[key]
    sprite = None
    for ext in (".png", ".gif"):
        path = _EMOJI / f"{name}{ext}"
        if not path.exists():
            continue
        try:
            with Image.open(path) as im:
                sprite = im.convert("RGBA")
            sprite = ImageOps.contain(sprite, (size, size),
                                      Image.LANCZOS)
            canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            canvas.alpha_composite(
                sprite, ((size - sprite.width) // 2,
                         (size - sprite.height) // 2))
            sprite = canvas
        except Exception:
            sprite = None
        break
    _cache[key] = sprite
    return sprite


def _paste(base, name, size, x, y, flip=False, dim=False):
    sprite = _sprite(name, size)
    if sprite is None:
        return False
    if flip:
        sprite = ImageOps.mirror(sprite)
    if dim:
        grey = ImageOps.grayscale(sprite).convert("RGBA")
        grey.putalpha(sprite.getchannel("A").point(
            lambda a: int(a * 0.35)))
        sprite = grey
    base.alpha_composite(sprite, (int(x), int(y)))
    return True


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _gradient(size, top, bottom):
    img = Image.new("RGB", size)
    px = img.load()
    for y in range(size[1]):
        color = _lerp(top, bottom, y / max(1, size[1] - 1))
        for x in range(size[0]):
            px[x, y] = color
    return img


def _bg_photo(name: str):
    """Ảnh nền thật 960x540 trong assets/fish_bg, phủ tối nhẹ +
    gradient đáy cho thẻ kem/footer nổi rõ. None nếu thiếu/lỗi."""
    key = f"photo:{name}"
    if key in _cache:
        cached = _cache[key]
        return cached.copy() if cached is not None else None
    img = None
    path = _FISH_BG / f"{name}.jpg"
    if path.exists():
        try:
            with Image.open(path) as raw:
                img = ImageOps.fit(raw.convert("RGB"), (W, H),
                                   Image.LANCZOS).convert("RGBA")
            overlay = Image.new("RGBA", (W, H), (8, 20, 40, 26))
            img.alpha_composite(overlay)
            grad = Image.new("RGBA", (1, H))
            for y in range(H):
                alpha = int(90 * max(0.0, (y - H * 0.62))
                            / (H * 0.38)) if y > H * 0.62 else 0
                grad.putpixel((0, y), (5, 15, 35, alpha))
            img.alpha_composite(grad.resize((W, H)))
            d = ImageDraw.Draw(img, "RGBA")
            d.rounded_rectangle([6, 6, W - 7, H - 7], radius=28,
                                outline=(255, 255, 255, 110), width=3)
        except Exception:
            img = None
    _cache[key] = img
    return img.copy() if img is not None else None


def _bg(zone: str):
    """Nền khu: ảnh thật trước, thiếu ảnh rơi về nền vẽ cũ."""
    photo = _bg_photo(zone)
    return photo if photo is not None else _bg_drawn(zone)


def _bg_drawn(zone: str):
    """Phong cảnh khu vẽ dự phòng: trời, mặt trời/trăng, đồi đảo, nước, sóng,
    bong bóng, tia sáng. Cache theo khu."""
    key = f"bg:{zone}"
    if key in _cache:
        return _cache[key].copy()
    sky_t, sky_b, wat_t, wat_b, hill, accent = _ZONE_PALETTE.get(
        zone, _ZONE_PALETTE["ao_lang"])
    horizon = 300
    img = Image.new("RGBA", (W, H))
    img.paste(_gradient((W, horizon), sky_t, sky_b), (0, 0))
    img.paste(_gradient((W, H - horizon), wat_t, wat_b),
              (0, horizon))
    d = ImageDraw.Draw(img, "RGBA")
    rng = random.Random(hash(zone) & 0xFFFF)
    # Mặt trời / trăng + quầng sáng
    sun_x, sun_y = 790, 105
    for r, alpha in ((95, 36), (70, 60), (48, 255)):
        d.ellipse([sun_x - r, sun_y - r, sun_x + r, sun_y + r],
                  fill=accent + (alpha,))
    # Mây / sương
    for _ in range(7):
        cx, cy = rng.uniform(40, W - 40), rng.uniform(35, 190)
        cw = rng.uniform(90, 220)
        for dx, dy, rr in ((0, 0, 0.32), (-0.3, 8, 0.24),
                           (0.3, 10, 0.26)):
            r = cw * rr
            d.ellipse([cx + dx * cw - r, cy + dy - r * 0.55,
                       cx + dx * cw + r, cy + dy + r * 0.55],
                      fill=(255, 255, 255, 52))
    # Đồi / đảo hai lớp ở chân trời
    for layer, (base_y, amp, alpha) in enumerate(
            ((horizon + 6, 74, 150), (horizon + 16, 46, 220))):
        pts = [(0, base_y)]
        for x in range(0, W + 60, 60):
            pts.append((x, base_y - abs(math.sin(
                x / 190 + layer * 1.7 + rng.uniform(0, 0.4))) * amp))
        pts += [(W, horizon + 30), (0, horizon + 30)]
        d.polygon(pts, fill=hill + (alpha,))
    # Gợn sóng mặt nước
    for i in range(26):
        y = horizon + 14 + i * 9 + rng.uniform(-3, 3)
        x = rng.uniform(-40, W - 120)
        length = rng.uniform(60, 190)
        d.arc([x, y, x + length, y + 16], 15, 165,
              fill=(255, 255, 255, rng.randint(40, 110)), width=3)
    # Bong bóng + tia lấp lánh dưới nước
    for _ in range(34):
        x, y = rng.uniform(10, W - 10), rng.uniform(horizon + 25,
                                                    H - 15)
        r = rng.uniform(2, 7)
        d.ellipse([x - r, y - r, x + r, y + r],
                  outline=(255, 255, 255, 90), width=2)
    for _ in range(22):
        x, y = rng.uniform(10, W - 10), rng.uniform(20, H - 20)
        r = rng.uniform(3, 8)
        d.line([x - r, y, x + r, y], fill=(255, 255, 255, 130),
               width=2)
        d.line([x, y - r, x, y + r], fill=(255, 255, 255, 130),
               width=2)
    # Viền bo góc + khung trong
    d.rounded_rectangle([6, 6, W - 7, H - 7], radius=28,
                        outline=(255, 255, 255, 90), width=3)
    _cache[key] = img
    return img.copy()


def _panel(img, box, fill=(255, 251, 235, 238), radius=24):
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle(box, radius=radius, fill=fill,
                        outline=(255, 255, 255, 160), width=2)
    return d


def _text(d, xy, text, size, fill=_WHITE, bold=True, anchor="la",
          stroke=0):
    d.text(xy, str(text), font=_font(size, bold), fill=fill,
           anchor=anchor, stroke_width=stroke,
           stroke_fill=(10, 25, 47, 220))


def _fit_size(d, text, max_w, start, bold=True):
    size = start
    while size > 18 and d.textlength(str(text),
                                     font=_font(size, bold)) > max_w:
        size -= 2
    return size


def _chip(d, x, y, text, fill, text_fill=_INK, size=25):
    font = _font(size)
    w = int(d.textlength(str(text), font=font)) + 34
    d.rounded_rectangle([x, y, x + w, y + size + 20],
                        radius=(size + 20) // 2, fill=fill + (235,))
    d.text((x + w / 2, y + (size + 20) / 2), str(text), font=font,
           fill=text_fill, anchor="mm")
    return x + w + 12


def _finish(img):
    d = ImageDraw.Draw(img, "RGBA")
    _text(d, (W - 24, H - 26), "Inky • Câu cá", 15,
          (255, 255, 255, 200), bold=False, anchor="ra")
    rgb = img.convert("RGB")
    for quality in (86, 80, 74):
        buf = io.BytesIO()
        rgb.save(buf, "JPEG", quality=quality, optimize=True)
        if buf.tell() <= 180_000 or quality == 74:
            return buf.getvalue()


def _glow(img, cx, cy, r, color):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.ellipse([cx - r, cy - r, cx + r, cy + r],
              fill=color + (120,))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(38)))


def home_card(zone, zone_label, zone_desc, level, album, bag,
              bag_max, rod_label, rod_emoji, bait_label, bait_qty,
              balance, pity, combo, title, fish_emoji):
    """Thẻ board chính: phong cảnh khu, cá bơi, cần đang dùng,
    chip cấp/album/túi/số dư."""
    img = _bg(zone)
    # Cá đại diện khu bơi dưới nước
    for i, name in enumerate(fish_emoji[:3]):
        _paste(img, name, 118 - i * 18, 520 + i * 138,
               310 + (i % 2) * 34, flip=i == 1)
    d = ImageDraw.Draw(img, "RGBA")
    _panel(img, [30, 28, 640, 196])
    d = ImageDraw.Draw(img, "RGBA")
    _text(d, (56, 46), "CÂU CÁ", 30, (124, 58, 237))
    size = _fit_size(d, zone_label, 540, 58)
    _text(d, (54, 80), zone_label, size, _INK)
    _text(d, (56, 152), zone_desc,
          _fit_size(d, zone_desc, 556, 23, bold=False),
          (71, 85, 105), bold=False)
    # Cần + mồi đang dùng, góc phải trên
    _panel(img, [668, 28, 930, 196])
    _paste(img, rod_emoji, 104, 684, 40)
    d = ImageDraw.Draw(img, "RGBA")
    size = _fit_size(d, rod_label, 128, 27)
    _text(d, (796, 58), rod_label, size, _INK)
    _text(d, (796, 96), bait_label,
          _fit_size(d, bait_label, 128, 22, bold=False),
          (71, 85, 105), bold=False)
    _text(d, (796, 126), f"x{bait_qty}", 26, (217, 119, 6))
    # Hàng chip thông tin dưới cùng
    _panel(img, [30, 438, 930, 512])
    d = ImageDraw.Draw(img, "RGBA")
    x = 52
    x = _chip(d, x, 458, f"Cấp {level}", (56, 189, 248), size=22)
    x = _chip(d, x, 458, f"Album {album}/320", (167, 139, 250),
              size=22)
    x = _chip(d, x, 458, f"Túi {bag}/{bag_max}", (45, 212, 191),
              size=22)
    x = _chip(d, x, 458, f"{balance:,} $", (250, 204, 21), size=22)
    _chip(d, x, 458, f"Pity {pity} • Chuỗi x{combo}",
          (226, 232, 240), size=20)
    if title:
        _chip(d, 52, 382, title, (244, 114, 182), size=23)
    return _finish(img)


def result_card(zone, fish_emoji, name, rarity_key, rarity_label,
                cm, value, sold, balance, xp, combo, shiny=False,
                mutation_label="", extras=()):
    """Thẻ kết quả: cá to giữa khung phát sáng màu bậc. Bậc
    Huyền thoại/Thần thoại dùng nền đêm sao cho sang."""
    img = None
    if rarity_key in ("huyen_thoai", "than_thoai"):
        img = _bg_photo("night")
    if img is None:
        img = _bg(zone)
    color = _RARITY_RGB.get(rarity_key, (56, 189, 248))
    _glow(img, 300, 258, 185, color)
    d = ImageDraw.Draw(img, "RGBA")
    d.ellipse([118, 76, 482, 440], outline=color + (235,), width=7)
    d.ellipse([136, 94, 464, 422], outline=(255, 255, 255, 110),
              width=3)
    _paste(img, fish_emoji, 330, 135, 93)
    _panel(img, [516, 52, 930, 488])
    d = ImageDraw.Draw(img, "RGBA")
    x = _chip(d, 546, 76, rarity_label.upper(), color, size=24)
    if shiny:
        _chip(d, x, 76, "SHINY x5", (250, 204, 21), size=24)
    elif mutation_label:
        _chip(d, x, 76, mutation_label, (244, 114, 182), size=24)
    size = _fit_size(d, name, 356, 50)
    _text(d, (546, 136), name, size, _INK)
    _text(d, (546, 204), f"{cm:.1f} cm", 34, (2, 132, 199))
    _text(d, (546, 252),
          f"{'Bán luôn' if sold else 'Vào Túi cá'} "
          f"+{value:,} $", 36, (217, 119, 6))
    y = 318
    for line in list(extras)[:3]:
        size = _fit_size(d, line, 356, 23, bold=False)
        _text(d, (546, y), line, size, (71, 85, 105), bold=False)
        y += 34
    d.line([546, 428, 900, 428], fill=(148, 163, 184, 120), width=2)
    foot = f"Số dư {balance:,} $ • +{xp} XP • Chuỗi x{combo}"
    _text(d, (546, 442), foot,
          _fit_size(d, foot, 356, 23, bold=False),
          (71, 85, 105), bold=False)
    return _finish(img)


def wait_card(zone, state, continuous=False):
    """Màn chờ cắn: phao trên mặt nước; cắn câu thì vòng sóng +
    chữ to; cá thoát thì phao lặng xám."""
    img = _bg_photo("wait") or _bg(zone)
    d = ImageDraw.Draw(img, "RGBA")
    bob_x, bob_y = 480, 322
    # Dây câu từ trên xuống phao
    d.line([bob_x + 150, 0, bob_x, bob_y - 26],
           fill=(255, 255, 255, 190), width=4)
    if state == "bite":
        for r, alpha in ((150, 70), (112, 120), (76, 190)):
            d.ellipse([bob_x - r, bob_y - r * 0.34,
                       bob_x + r, bob_y + r * 0.34],
                      outline=(250, 204, 21, alpha), width=6)
        _paste(img, "yan28_ui_sparkles", 120, bob_x - 190,
               bob_y - 150)
        _paste(img, "yan28_ui_sparkles", 96, bob_x + 84,
               bob_y - 132)
    else:
        for r, alpha in ((104, 60), (70, 100)):
            d.ellipse([bob_x - r, bob_y - r * 0.32,
                       bob_x + r, bob_y + r * 0.32],
                      outline=(255, 255, 255, alpha), width=4)
    # Phao đỏ trắng
    grey = state == "escaped"
    top = (148, 163, 184) if grey else (239, 68, 68)
    d.pieslice([bob_x - 34, bob_y - 34, bob_x + 34, bob_y + 34],
               180, 360, fill=top + (255,))
    d.pieslice([bob_x - 34, bob_y - 34, bob_x + 34, bob_y + 34],
               0, 180, fill=(255, 255, 255, 255))
    d.ellipse([bob_x - 34, bob_y - 34, bob_x + 34, bob_y + 34],
              outline=(15, 23, 42, 160), width=3)
    d.line([bob_x, bob_y - 34, bob_x, bob_y - 58],
           fill=top + (255,), width=7)
    _panel(img, [190, 52, 770, 196])
    d = ImageDraw.Draw(img, "RGBA")
    if state == "bite":
        _text(d, (480, 76), "CÁ CẮN CÂU!", 62, (217, 119, 6),
              anchor="ma", stroke=2)
        _text(d, (480, 150), "Bấm Giật cần! trong 4 giây", 27,
              _INK, anchor="ma")
    elif state == "escaped":
        _text(d, (480, 84), "Cá thoát mất rồi", 48,
              (100, 116, 139), anchor="ma")
        _text(d, (480, 150), "Không mất mồi, thả câu lại nhé", 25,
              (71, 85, 105), bold=False, anchor="ma")
    else:
        _text(d, (480, 84), "Đang chờ cá cắn…", 48, _INK,
              anchor="ma")
        _text(d, (480, 150),
              "Canh phao nhé, cá cắn board sẽ báo", 25,
              (71, 85, 105), bold=False, anchor="ma")
    # Thanh chờ cắn: đầy vàng khi cá cắn, một phần khi đang chờ
    bar_x, bar_y, bar_w = 330, 420, 300
    d.rounded_rectangle([bar_x, bar_y, bar_x + bar_w, bar_y + 18],
                        radius=9, fill=(255, 251, 235, 210))
    fill_w = bar_w if state == "bite" else \
        0 if state == "escaped" else int(bar_w * 0.45)
    if fill_w:
        d.rounded_rectangle(
            [bar_x, bar_y, bar_x + fill_w, bar_y + 18], radius=9,
            fill=(250, 204, 21, 255) if state == "bite"
            else (45, 212, 191, 255))
    if continuous:
        _chip(d, 386, 462, "Câu liên tục đang bật",
              (45, 212, 191), size=23)
    return _finish(img)


def _grid_card(zone, title, subtitle, cells, cols=4):
    """Thẻ lưới dùng chung túi/album/shop: mỗi ô sprite + tên +
    dòng phụ, ô chưa có làm mờ."""
    img = _bg(zone)
    _panel(img, [30, 26, 930, 118])
    d = ImageDraw.Draw(img, "RGBA")
    size = _fit_size(d, title, 620, 44)
    _text(d, (56, 44), title, size, _INK)
    _text(d, (904, 58), subtitle, 25, (217, 119, 6), anchor="ra")
    cells = list(cells)[:cols * 3]
    rows = max(1, (len(cells) + cols - 1) // cols)
    cell_w = 212
    cell_h = (512 - 134 - (rows - 1) * 12) // rows
    sprite = min(92, max(44, cell_h - 78))
    for i, cell in enumerate(cells):
        x = 38 + (i % cols) * (cell_w + 12)
        y = 134 + (i // cols) * (cell_h + 12)
        _panel(img, [x, y, x + cell_w, y + cell_h],
               fill=(255, 251, 235, 232), radius=20)
        _paste(img, cell.get("emoji", ""), sprite,
               x + (cell_w - sprite) // 2, y + 8,
               dim=cell.get("dim", False))
        d = ImageDraw.Draw(img, "RGBA")
        name = cell.get("name", "")
        size = _fit_size(d, name, cell_w - 20, 24)
        _text(d, (x + cell_w / 2, y + sprite + 12), name, size,
              (148, 163, 184) if cell.get("dim") else _INK,
              anchor="ma")
        sub = cell.get("sub", "")
        size = _fit_size(d, sub, cell_w - 16, 21, bold=False)
        _text(d, (x + cell_w / 2, y + sprite + 44), sub, size,
              cell.get("sub_color", (2, 132, 199)), bold=False,
              anchor="ma")
        if cell.get("badge"):
            _chip(d, x + 10, y + 10, cell["badge"],
                  cell.get("badge_color", (250, 204, 21)), size=17)
    if not cells:
        _panel(img, [280, 230, 680, 330])
        d = ImageDraw.Draw(img, "RGBA")
        _text(d, (480, 262), "Chưa có gì ở đây", 30, _INK,
              anchor="ma")
    return _finish(img)


def bag_card(zone, items, total_value, scales, bag_max):
    """items: list dict emoji/name/sub/badge đã dựng sẵn ở cog."""
    return _grid_card(
        zone, f"Túi Cá {len(items)}/{bag_max}",
        f"Bán được {total_value:,} $ • {scales:,} vảy", items)


def album_card(zone, owned, cells, page, pages):
    return _grid_card(zone, f"Album Cá {owned}/320 loài",
                      f"Trang {page}/{pages}", cells)


def shop_card(zone, balance, cells):
    return _grid_card(zone, "Shop Cần & Mồi",
                      f"Số dư {balance:,} $", cells)
