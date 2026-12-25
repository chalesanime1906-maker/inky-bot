"""Ảnh trường đua thú: 6 làn, thú chạy thật trên đường đua.

Board chữ cũ dùng thanh ``▓░`` trong code block nên trên mobile
nhìn như bảng số liệu. Ảnh này vẽ sân vận động tím/hồng đúng tông
Động Yan: mỗi làn một màu, thú (emoji gốc của bot) di chuyển theo
vị trí, vé cược hiện thành pill vàng ở đầu làn, vạch đích caro ở
cuối. Render JPEG nhẹ để sửa tin mỗi nhịp đua không nặng mạng.
"""
from __future__ import annotations

import io
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from .games_logic import RACE_NAMES, RACE_TRACK

_ASSETS = Path(__file__).parent / "assets"
_EMOJI = _ASSETS / "emoji"
_FONTS = _ASSETS / "fonts"

# Emoji gốc từng con (cùng bộ đang hiện trên Discord), không vẽ lại.
_ANIMAL_FILES = (
    "yan18_horse.gif",    # Ngựa phi
    "yan19_rabbit.gif",   # Thỏ trắng
    "yan25_rua.png",      # Rùa
    "yan25_cao.gif",      # Cáo
    "yan25_gautruc.gif",  # Gấu trúc
    "yan25_ech.gif",      # Ếch
)
# Frame nhận diện rõ nhất của từng GIF (frame giữa gấu trúc quay lưng,
# cáo nhắm mắt — đã kiểm tra bằng contact sheet).
_ANIMAL_FRAMES = (6, 0, 0, 0, 0, 0)
_LANE_COLORS = (
    (239, 83, 80),    # đỏ
    (255, 167, 38),   # cam
    (102, 187, 106),  # xanh lá
    (66, 165, 245),   # xanh dương
    (171, 71, 188),   # tím
    (236, 64, 122),   # hồng
)

_W, _H = 960, 664
_cache: dict[str, Image.Image] = {}


def _font(size: int, bold: bool = True):
    name = "BeVietnamPro-Bold.ttf" if bold else "BeVietnamPro-Regular.ttf"
    try:
        return ImageFont.truetype(str(_FONTS / name), size)
    except Exception:
        return ImageFont.load_default()


def _sprite(filename: str, size: int,
            frame: int = 0) -> Image.Image | None:
    """Emoji gốc -> ảnh vuông trong suốt, cache theo tên+cỡ+frame."""
    key = f"{filename}:{size}:{frame}"
    if key in _cache:
        return _cache[key]
    try:
        with Image.open(_EMOJI / filename) as im:
            frames = getattr(im, "n_frames", 1)
            if frames > 1:
                im.seek(min(frame, frames - 1))
            sprite = im.convert("RGBA")
        sprite = ImageOps.contain(sprite, (size, size),
                                  Image.LANCZOS)
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        canvas.alpha_composite(
            sprite, ((size - sprite.width) // 2,
                     (size - sprite.height) // 2))
    except Exception:
        return None
    _cache[key] = canvas
    return canvas


def _gradient() -> Image.Image:
    """Nền tím đậm chuyển hồng ở góc, chấm sao mờ cố định."""
    top, bottom = (24, 16, 54), (58, 18, 74)
    strip = Image.new("RGB", (1, _H))
    strip.putdata([
        tuple(int(top[i] + (bottom[i] - top[i]) * y / (_H - 1))
              for i in range(3))
        for y in range(_H)])
    img = strip.resize((_W, _H))
    glow = Image.new("RGB", (_W, _H), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-220, -260, 420, 300), fill=(70, 20, 80))
    gd.ellipse((_W - 360, _H - 280, _W + 240, _H + 220),
               fill=(80, 16, 54))
    img = Image.blend(img, Image.blend(img, glow, 0.55), 0.55)
    img = img.filter(ImageFilter.GaussianBlur(2))
    d = ImageDraw.Draw(img, "RGBA")
    rng = random.Random(20251225)
    for _ in range(90):
        x, y = rng.randrange(_W), rng.randrange(_H)
        r = rng.choice((1, 1, 2))
        d.ellipse((x - r, y - r, x + r, y + r),
                  fill=(255, 255, 255, rng.randrange(35, 110)))
    return img


def _pill(d, xy, text, font, fill, fg=(255, 255, 255)):
    x, y = xy
    box = d.textbbox((0, 0), text, font=font)
    w = box[2] - box[0] + 24
    h = box[3] - box[1] + 14
    d.rounded_rectangle((x, y, x + w, y + h), radius=h // 2,
                        fill=fill)
    d.text((x + 12 - box[0], y + 7 - box[1]), text,
           font=font, fill=fg)
    return w, h


def _money(amount: int) -> str:
    return f"{int(amount):,} $"


def race_image(positions, bets=(), *, winner=None, status="running",
               countdown=None, title="TRƯỜNG ĐUA INKY") -> bytes:
    """Vẽ một khung đua -> JPEG bytes.

    ``bets``: list dict ``{user_id, pick, amount}`` (solo cũng quy
    về dạng này) để hiện tổng vé + số người từng làn. ``status``:
    ``open`` (đang nhận cược, thú ở vạch xuất phát), ``running``,
    ``settled``, ``cancelled``.
    """
    positions = [max(0, min(RACE_TRACK, int(p or 0)))
                 for p in (list(positions) + [0] * 6)[:6]]
    pools = [0] * 6
    bettors = [set() for _ in range(6)]
    total = 0
    for bet in bets or ():
        pick = int(bet.get("pick", -1))
        amount = int(bet.get("amount", 0) or 0)
        if 0 <= pick < 6 and amount > 0:
            pools[pick] += amount
            bettors[pick].add(bet.get("user_id"))
            total += amount
    people = len({b.get("user_id") for b in bets or ()
                  if int(b.get("amount", 0) or 0) > 0})

    img = _gradient().convert("RGBA")
    d = ImageDraw.Draw(img, "RGBA")

    # -- Header ------------------------------------------------------
    flag = _sprite("yan18_horse.gif", 62, frame=6)
    if flag:
        img.alpha_composite(flag, (20, 16))
    d.text((92, 22), title, font=_font(38), fill=(255, 255, 255))
    sub = {
        "open": "Đang nhận cược — cược nhiều con được",
        "running": "Đang đua — con nào chạm đích trước thắng x4.5",
        "settled": "Đã về đích",
        "cancelled": "Trường đã đóng",
    }.get(status, "Đang đua")
    if status == "settled" and winner is not None:
        sub = f"{RACE_NAMES[winner]} về nhất!"
    d.text((94, 66), sub, font=_font(19, bold=False),
           fill=(216, 200, 255))

    if status == "open" and countdown is not None:
        label = f"KHÓA CƯỢC SAU {max(0, int(countdown))}s"
        fill = (214, 48, 88, 235)
    elif status == "running":
        label = "ĐANG ĐUA"
        fill = (230, 126, 34, 235)
    elif status == "settled":
        label = "KẾT QUẢ"
        fill = (39, 174, 96, 235)
    else:
        label = "ĐÃ ĐÓNG"
        fill = (96, 96, 120, 235)
    font_pill = _font(19)
    box = d.textbbox((0, 0), label, font=font_pill)
    _pill(d, (_W - (box[2] - box[0]) - 52, 24), label, font_pill, fill)
    if total:
        info = f"{people} người • Tổng vé {_money(total)}"
        box = d.textbbox((0, 0), info, font=_font(18, bold=False))
        d.text((_W - (box[2] - box[0]) - 30, 66), info,
               font=_font(18, bold=False), fill=(255, 224, 178))

    # -- Làn đua -----------------------------------------------------
    lane_x, lane_w = 24, _W - 48
    lane_y, lane_h, gap = 108, 80, 8
    label_w = 176
    track_x0 = lane_x + label_w + 18
    finish_x = lane_x + lane_w - 58
    track_x1 = finish_x - 34
    leader = max(positions) if status == "running" else -1

    for i in range(6):
        y = lane_y + i * (lane_h + gap)
        color = _LANE_COLORS[i]
        is_winner = winner is not None and i == winner
        base = (52, 38, 92, 225) if i % 2 == 0 else (42, 30, 78, 225)
        if is_winner:
            base = (84, 62, 24, 240)
        d.rounded_rectangle(
            (lane_x, y, lane_x + lane_w, y + lane_h), radius=18,
            fill=base,
            outline=(255, 205, 66, 255) if is_winner else
            (255, 255, 255, 42),
            width=4 if is_winner else 1)
        # Vạch màu + số làn + tên + vé
        d.rounded_rectangle((lane_x, y, lane_x + 12, y + lane_h),
                            radius=6, fill=color + (255,))
        cx, cy = lane_x + 46, y + lane_h // 2
        d.ellipse((cx - 21, cy - 21, cx + 21, cy + 21),
                  fill=color + (255,))
        num = str(i + 1)
        box = d.textbbox((0, 0), num, font=_font(25))
        d.text((cx - (box[2] - box[0]) / 2 - box[0],
                cy - (box[3] - box[1]) / 2 - box[1]),
               num, font=_font(25), fill=(255, 255, 255))
        d.text((lane_x + 78, y + 13), RACE_NAMES[i],
               font=_font(22), fill=(255, 255, 255))
        if pools[i]:
            who = len(bettors[i])
            _pill(d, (lane_x + 76, y + 43),
                  f"{_money(pools[i])}" + (f" • {who} người" if who > 1
                                            else ""),
                  _font(14), (255, 183, 28, 235), fg=(62, 36, 0))
        else:
            d.text((lane_x + 78, y + 47), "chưa có vé",
                   font=_font(15, bold=False),
                   fill=(190, 178, 224, 190))

        # Đường chạy: vạch đứt + mốc từng ô + vạch đích caro
        mid = y + lane_h // 2
        for step in range(RACE_TRACK + 1):
            x = track_x0 + (track_x1 - track_x0) * step / RACE_TRACK
            d.line((x, mid + 24, x, mid + 31),
                   fill=(255, 255, 255, 70), width=2)
        d.line((track_x0, mid + 27, track_x1, mid + 27),
               fill=(255, 255, 255, 55), width=3)
        # Phần đã chạy tô màu làn
        pos = positions[i]
        # Tâm thú ở vạch xuất phát lùi 34px khỏi cột tên/vé để không
        # đè pill tiền; về đích tâm thú chạm sát vạch caro.
        animal_x = track_x0 + 34 + \
            (track_x1 - track_x0 - 34) * pos / RACE_TRACK
        if pos:
            d.line((track_x0, mid + 27, animal_x, mid + 27),
                   fill=color + (235,), width=6)
        cell = 11
        for row in range(6):
            for col in range(3):
                shade = (245, 245, 245, 235) if (row + col) % 2 == 0 \
                    else (28, 24, 44, 235)
                x0 = finish_x + col * cell
                y0 = y + 7 + row * cell
                d.rectangle((x0, y0, x0 + cell, y0 + cell), fill=shade)

        # Thú + bóng + hào quang con dẫn đầu/thắng
        size = 66
        ax, ay = int(animal_x - size / 2), int(mid - size / 2 - 4)
        if is_winner or (status == "running" and pos == leader
                         and pos > 0):
            glow_color = (255, 205, 66, 120) if is_winner \
                else color + (58,)
            d.ellipse((ax - 8, ay - 4, ax + size + 8, ay + size + 8),
                      fill=glow_color)
        d.ellipse((ax + 10, mid + 20, ax + size - 10, mid + 32),
                  fill=(0, 0, 0, 90))
        sprite = _sprite(_ANIMAL_FILES[i], size,
                         frame=_ANIMAL_FRAMES[i])
        if sprite:
            img.alpha_composite(sprite, (ax, ay))
        if is_winner:
            crown = _sprite("yan21_crown.gif", 42)
            if crown:
                img.alpha_composite(crown, (ax + 24, ay - 30))

    # Pháo giấy khi có kết quả
    if status == "settled" and winner is not None:
        rng = random.Random(99 + winner)
        for _ in range(90):
            x, y = rng.randrange(_W), rng.randrange(96, _H - 30)
            color = _LANE_COLORS[rng.randrange(6)] + (210,)
            angle = rng.uniform(0, math.tau)
            length = rng.randrange(6, 14)
            d.line((x, y, x + length * math.cos(angle),
                    y + length * math.sin(angle)),
                   fill=color, width=3)

    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=86, optimize=True)
    return out.getvalue()
