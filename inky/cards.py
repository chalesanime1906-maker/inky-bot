"""Card welcome tông Yan tối (đỏ thẫm/tím đen), vẽ bằng Pillow."""
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_FONTS = Path(__file__).parent / "assets" / "fonts"
BG_TOP, BG_BOTTOM = (26, 10, 18), (58, 12, 32)
ACCENT, TEXT, MUTED = (244, 114, 182), (245, 240, 244), (190, 170, 185)


def _font(size: int, bold: bool = False):
    name = "BeVietnamPro-Bold.ttf" if bold else "BeVietnamPro-Regular.ttf"
    try:
        return ImageFont.truetype(str(_FONTS / name), size)
    except OSError:
        return ImageFont.load_default()


def _canvas(w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), BG_TOP)
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        draw.line([(0, y), (w, y)], fill=tuple(
            int(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)))
    draw.rectangle([0, 0, 10, h], fill=ACCENT)
    return img


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _text_w(d, text: str, font) -> float:
    box = d.textbbox((0, 0), text, font=font)
    return box[2] - box[0]


def _fit_line(d, text: str, max_w: int, start: int, minimum: int,
              bold: bool = False):
    """Co cỡ chữ cho vừa một dòng; vẫn dài thì cắt đuôi bằng …"""
    size = start
    while size > minimum and _text_w(d, text, _font(size, bold)) > max_w:
        size -= 2
    font = _font(size, bold)
    if _text_w(d, text, font) > max_w:
        text = text.rstrip()
        while text and _text_w(d, text + "…", font) > max_w:
            text = text[:-1].rstrip()
        text += "…"
    return text, font


def _wrap_lines(d, text: str, font, max_w: int, max_lines: int = 2):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and _text_w(d, trial, font) > max_w:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and _text_w(d, last + "…", font) > max_w:
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        lines[-1] = last + "…"
    return lines


def render_welcome_card(name: str, member_count: int,
                        guild_name: str = "server") -> bytes:
    img = _canvas(900, 320)
    d = ImageDraw.Draw(img)
    max_w = 900 - 50 - 40
    title, title_font = _fit_line(
        d, f"Chào mừng đến {guild_name}", max_w, 40, 22, bold=True)
    d.text((50, 52), title, font=title_font, fill=TEXT)
    shown_name, name_font = _fit_line(d, name, max_w, 52, 28, bold=True)
    d.text((50, 122), shown_name, font=name_font, fill=ACCENT)
    body = (f"Cậu là thành viên thứ {member_count}. Đọc luật, "
            f"chọn vai trò rồi ở lại với {guild_name} nhé")
    body_font = _font(27)
    lines = _wrap_lines(d, body, body_font, max_w)
    if len(lines) > 1:  # tên server dài: chữ nhỏ lại cho thoáng
        body_font = _font(24)
        lines = _wrap_lines(d, body, body_font, max_w)
    for i, line in enumerate(lines):
        d.text((50, 205 + i * 38), line, font=body_font, fill=MUTED)
    return _png(img)


def render_vua_card(letters: str, round_no: int, total: int = 5) -> bytes:
    """Ảnh Vua Tiếng Việt: nền hồng, ô chữ cái tile trắng viền hồng đậm."""
    tiles = list(letters.upper())
    tile, gap, pad = 86, 14, 50
    w = max(900, pad * 2 + len(tiles) * (tile + gap) - gap)
    img = Image.new("RGB", (w, 340), (255, 182, 213))
    d = ImageDraw.Draw(img)
    for y in range(340):
        t = y / 339
        d.line([(0, y), (w, y)], fill=(255, int(182 - 60 * t), int(213 - 40 * t)))
    d.text((pad, 36), f"VUA TIẾNG VIỆT — Hiệp {round_no}/{total}",
           font=_font(38, True), fill=(120, 10, 60))
    d.text((pad, 92), "Sắp xếp các chữ cái thành từ có nghĩa, gõ đáp án vào kênh!",
           font=_font(25), fill=(160, 30, 90))
    x = pad
    for ch in tiles:
        d.rounded_rectangle([x, 150, x + tile, 150 + tile], radius=16,
                            fill=(255, 245, 250), outline=(219, 39, 119), width=4)
        box = d.textbbox((0, 0), ch, font=_font(46, True))
        d.text((x + (tile - (box[2] - box[0])) / 2 - box[0],
                150 + (tile - (box[3] - box[1])) / 2 - box[1]),
               ch, font=_font(46, True), fill=(190, 24, 93))
        x += tile + gap
    return _png(img)


# -- Thẻ Bingo -----------------------------------------------------------
import functools
import math

from PIL import ImageFilter

BINGO_COL_COLORS = [
    (239, 68, 68),    # B đỏ
    (249, 115, 22),   # I cam
    (234, 179, 8),    # N vàng
    (34, 197, 94),    # G xanh lá
    (139, 92, 246),   # O tím
]
_BINGO_BG_TOP, _BINGO_BG_BOT = (30, 18, 52), (52, 20, 66)
_BINGO_PANEL = (43, 30, 72)
_BINGO_CELL = (250, 248, 255)
_BINGO_INK = (34, 28, 54)
_BINGO_GOLD = (252, 211, 77)


def _center_text(d, cx, cy, text, font, fill):
    box = d.textbbox((0, 0), text, font=font)
    d.text((cx - (box[2] - box[0]) / 2 - box[0],
            cy - (box[3] - box[1]) / 2 - box[1]),
           text, font=font, fill=fill)


def _star(d, cx, cy, r, fill):
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rad = r if i % 2 == 0 else r * 0.45
        pts.append((cx + rad * math.cos(ang),
                    cy + rad * math.sin(ang)))
    d.polygon(pts, fill=fill)


def _bingo_cell(d, x, y, size, number, col, marked):
    color = BINGO_COL_COLORS[col]
    cx, cy = x + size / 2, y + size / 2
    if number == 0:  # FREE giữa thẻ, đúng một lần
        d.rounded_rectangle([x, y, x + size, y + size], radius=24,
                            fill=(124, 58, 237))
        d.rounded_rectangle([x + 5, y + 5, x + size - 5,
                             y + size - 5], radius=20,
                            outline=(196, 181, 253), width=3)
        _star(d, cx, cy - 24, 30, _BINGO_GOLD)
        _center_text(d, cx, cy + 34, "FREE", _font(34, True),
                     (255, 255, 255))
        return
    if marked:
        # Ô đã quay: nền màu cột + bóng trắng giữa như dấu chấm Bingo.
        d.rounded_rectangle([x, y, x + size, y + size], radius=24,
                            fill=color)
        r = 46
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  fill=(255, 255, 255))
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  outline=tuple(max(0, v - 60) for v in color),
                  width=4)
        _center_text(d, cx, cy + 2, str(number), _font(50, True),
                     tuple(max(0, v - 70) for v in color))
    else:
        d.rounded_rectangle([x, y, x + size, y + size], radius=24,
                            fill=_BINGO_CELL)
        _center_text(d, cx, cy + 2, str(number), _font(56, True),
                     _BINGO_INK)


@functools.lru_cache(maxsize=128)
def _render_bingo_cached(card_key, drawn_key, win_key, player_name,
                         ticket, pot) -> bytes:
    card = [list(row) for row in card_key]
    drawn = set(drawn_key)
    win = [tuple(p) for p in win_key]
    cell, gap, pad = 128, 12, 36
    grid = cell * 5 + gap * 4
    w = pad * 2 + grid
    title_h, head_h, foot_h = 184, 118, 58
    h = title_h + head_h + grid + foot_h + pad
    img = Image.new("RGB", (w, h), _BINGO_BG_TOP)
    d = ImageDraw.Draw(img)
    for yy in range(h):
        t = yy / max(1, h - 1)
        d.line([(0, yy), (w, yy)], fill=tuple(
            int(a + (b - a) * t)
            for a, b in zip(_BINGO_BG_TOP, _BINGO_BG_BOT)))
    d.rounded_rectangle([14, 14, w - 14, h - 14], radius=36,
                        fill=_BINGO_PANEL,
                        outline=(244, 114, 182), width=4)
    # Tiêu đề BINGO mỗi chữ một màu cột.
    letters = "BINGO"
    font = _font(64, True)
    widths = [_text_w(d, ch, font) + 10 for ch in letters]
    x = (w - sum(widths)) / 2
    for ch, wd, color in zip(letters, widths, BINGO_COL_COLORS):
        d.text((x, 34), ch, font=font, fill=color)
        x += wd
    suffix = []
    if ticket:
        suffix.append(f"Vé {ticket:,} Gold")
    if pot:
        suffix.append(f"Quỹ {pot:,} Gold")
    if player_name:
        name, name_font = _fit_line(d, player_name, w - pad * 2 - 16,
                                    32, 22, bold=True)
        _center_text(d, w / 2, 122, name, name_font, (245, 240, 255))
    if suffix:
        _center_text(d, w / 2, 160, "  •  ".join(suffix),
                     _font(27, True), (196, 181, 225))
    # Header cột: bóng tròn màu + chữ.
    gy = title_h + head_h
    for c, ch in enumerate(letters):
        cx = pad + c * (cell + gap) + cell / 2
        cy = title_h + head_h / 2
        r = 47
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  fill=BINGO_COL_COLORS[c])
        d.ellipse([cx - r, cy - r, cx + r, cy + r],
                  outline=(255, 255, 255), width=4)
        ink = (60, 42, 0) if c == 2 else (255, 255, 255)
        _center_text(d, cx, cy + 2, ch, _font(54, True), ink)
    # Lưới 5x5.
    centers = {}
    for r in range(5):
        for c in range(5):
            x = pad + c * (cell + gap)
            y = gy + r * (cell + gap)
            centers[(r, c)] = (x + cell / 2, y + cell / 2)
            n = card[r][c]
            _bingo_cell(d, x, y, cell, n, c, n in drawn)
    if win:
        # Viền vàng phát sáng + gạch nối 5 ô thắng.
        glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        for r, c in win:
            x = pad + c * (cell + gap)
            y = gy + r * (cell + gap)
            gd.rounded_rectangle([x - 3, y - 3, x + cell + 3,
                                  y + cell + 3], radius=27,
                                 outline=_BINGO_GOLD + (255,), width=10)
        img = Image.alpha_composite(
            img.convert("RGBA"),
            glow.filter(ImageFilter.GaussianBlur(7))).convert("RGB")
        d = ImageDraw.Draw(img)
        pts = [centers[p] for p in win]
        d.line(pts, fill=_BINGO_GOLD, width=13, joint="curve")
        for px, py in (pts[0], pts[-1]):
            d.ellipse([px - 7, py - 7, px + 7, py + 7],
                      fill=_BINGO_GOLD)
        for r, c in win:  # vẽ lại ô thắng đè lên gạch cho rõ số
            x = pad + c * (cell + gap)
            y = gy + r * (cell + gap)
            _bingo_cell(d, x, y, cell, card[r][c], c, True)
            d.rounded_rectangle([x - 2, y - 2, x + cell + 2,
                                 y + cell + 2], radius=26,
                                outline=_BINGO_GOLD, width=7)
    foot = (f"Đã quay {len(drawn)}/75 số  •  "
            f"Đủ 5 ô thẳng hàng thì hô BINGO!")
    _center_text(d, w / 2, h - foot_h / 2 - 6, foot, _font(25),
                 (196, 181, 225))
    return _png(img)


def render_bingo_card(card, drawn=(), win_line=None, player_name="",
                      ticket=None, pot=None) -> bytes:
    """Ảnh PNG thẻ Bingo 5x5: header B/I/N/G/O màu từng cột, ô đã
    quay tô màu cột + bóng trắng, FREE giữa một lần, hàng thắng
    viền vàng + gạch nối. Cache theo thẻ/số đã quay (render lại
    cùng trạng thái trả bytes cũ, không ghi file tạm)."""
    return _render_bingo_cached(
        tuple(tuple(int(n) for n in row) for row in card),
        tuple(sorted(int(n) for n in drawn)),
        tuple(tuple(p) for p in (win_line or [])),
        str(player_name or ""), int(ticket or 0), int(pot or 0))


# -- Bàn Blackjack ---------------------------------------------------------
# Phong cách riêng Inky: nỉ tím đậm viền hồng, lá bài thật nguyên bộ
# English pattern CC0 (assets/cards/, xem NOTICE.md) cùng style 52 lá
# + mặt sau tím cùng bộ,
# badge tổng [x+?] khi dealer úp, banner kết quả. Cảm hứng OwO ở độ
# rõ lá/tổng/sửa tại chỗ, không copy embed/reaction/footer của OwO.
_BJ_W, _BJ_H = 760, 632
_BJ_CARD_W, _BJ_CARD_H = 115, 172  # tỉ lệ 2:3 đúng lá bài thật
_BJ_RED = (214, 40, 80)
_BJ_BLACK = (43, 32, 64)
_BJ_GOLD = (252, 211, 77)
_BJ_PINK = (244, 114, 182)
_BJ_PIPS = {
    "2": [(0, 0), (0, 4)],
    "3": [(0, 0), (0, 2), (0, 4)],
    "4": [(-1, 0), (1, 0), (-1, 4), (1, 4)],
    "5": [(-1, 0), (1, 0), (0, 2), (-1, 4), (1, 4)],
    "6": [(-1, 0), (1, 0), (-1, 2), (1, 2), (-1, 4), (1, 4)],
    "7": [(-1, 0), (1, 0), (0, 1), (-1, 2), (1, 2), (-1, 4), (1, 4)],
    "8": [(-1, 0), (1, 0), (0, 1), (-1, 2), (1, 2), (0, 3),
          (-1, 4), (1, 4)],
    "9": [(-1, 0), (1, 0), (-1, 1), (1, 1), (0, 2), (-1, 3),
          (1, 3), (-1, 4), (1, 4)],
    "10": [(-1, 0), (1, 0), (0, 0.5), (-1, 1), (1, 1), (-1, 3),
           (1, 3), (0, 3.5), (-1, 4), (1, 4)],
}


def _bj_value(hand):
    total, aces = 0, 0
    for card in hand:
        rank = card[:-1]
        if rank == "A":
            aces += 1
            total += 11
        elif rank in ("J", "Q", "K"):
            total += 10
        else:
            total += int(rank)
    soft = aces > 0
    while total > 21 and aces:
        total -= 10
        aces -= 1
        soft = aces > 0
    return total, soft and total < 21


def _bj_badge(hand):
    total, soft = _bj_value(hand)
    return f"{total - 10}/{total}" if soft else str(total)


def _suit_shape(d, cx, cy, r, suit, color, s=2):
    """Vẽ chất bài bằng hình học (font không có glyph ♠♥♦♣)."""
    cx, cy, r = cx * s, cy * s, r * s
    if suit == "♦":
        d.polygon([(cx, cy - r), (cx + r * 0.72, cy), (cx, cy + r),
                   (cx - r * 0.72, cy)], fill=color)
    elif suit == "♣":
        for dx, dy in ((0, -0.48), (-0.52, 0.28), (0.52, 0.28)):
            rr = r * 0.58
            d.ellipse([cx + dx * r - rr, cy + dy * r - rr,
                       cx + dx * r + rr, cy + dy * r + rr], fill=color)
        d.polygon([(cx - r * 0.16, cy + r * 0.35),
                   (cx + r * 0.16, cy + r * 0.35),
                   (cx + r * 0.34, cy + r),
                   (cx - r * 0.34, cy + r)], fill=color)
    else:  # ♥ tim, ♠ tim ngược + cuống
        flip = 1 if suit == "♥" else -1
        pts = []
        for i in range(41):
            t = 2 * math.pi * i / 40
            x = 16 * math.sin(t) ** 3
            y = (13 * math.cos(t) - 5 * math.cos(2 * t)
                 - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + x / 17 * r, cy - flip * y / 17 * r))
        d.polygon(pts, fill=color)
        if suit == "♠":
            d.polygon([(cx - r * 0.14, cy + r * 0.45),
                       (cx + r * 0.14, cy + r * 0.45),
                       (cx + r * 0.36, cy + r),
                       (cx - r * 0.36, cy + r)], fill=color)


def _bj_card_drawn(img, x, y, card, highlight=False, s=2):
    """Một lá bài mặt ngửa: góc hạng+chất, pip/tranh JQK/A giữa."""
    d = ImageDraw.Draw(img, "RGBA")
    w, h = _BJ_CARD_W, _BJ_CARD_H
    if highlight:
        y -= 8
        for grow, alpha in ((10, 60), (6, 90)):
            d.rounded_rectangle(
                [(x - grow) * s, (y - grow) * s,
                 (x + w + grow) * s, (y + h + grow) * s],
                radius=16 * s, outline=_BJ_GOLD + (alpha,), width=5 * s)
    d.rounded_rectangle([(x + 3) * s, (y + 6) * s, (x + w + 3) * s,
                         (y + h + 6) * s], radius=14 * s,
                        fill=(10, 4, 20, 130))
    d.rounded_rectangle([x * s, y * s, (x + w) * s, (y + h) * s],
                        radius=14 * s, fill=(252, 250, 255),
                        outline=_BJ_GOLD if highlight else (203, 190, 220),
                        width=(4 if highlight else 2) * s)
    rank, suit = card[:-1], card[-1]
    color = _BJ_RED if suit in "♥♦" else _BJ_BLACK
    # Chỉ số góc trên-trái + dưới-phải xoay ngược 180. Vùng góc chỉ
    # 32x43 ở sát mép: số Be Vietnam Pro Bold, chất nhỏ nằm dưới số
    # với khoảng hở rõ, không chạm pip/khung giữa (bản cũ chất góc
    # đè chân số thành vệt sét, pip tràn lên góc).
    corner = Image.new("RGBA", (32 * s, 43 * s), (0, 0, 0, 0))
    cd = ImageDraw.Draw(corner)
    _center_text(cd, 16 * s, 13 * s, rank,
                 _font((22 if len(rank) > 1 else 25) * s, True), color)
    _suit_shape(cd, 16, 34, 6.8, suit, color, s)
    img.alpha_composite(corner, (int((x + 2) * s), int((y + 3) * s)))
    img.alpha_composite(corner.rotate(180),
                        (int((x + w - 34) * s), int((y + h - 46) * s)))
    d = ImageDraw.Draw(img, "RGBA")
    cx, cy = x + w / 2, y + h / 2
    if rank == "A":
        d.ellipse([(cx - 40) * s, (cy - 40) * s, (cx + 40) * s,
                   (cy + 40) * s], outline=color + (70,), width=3 * s)
        _suit_shape(d, cx, cy, 34, suit, color, s)
    elif rank in ("J", "Q", "K"):
        # Khung tranh lùi vào trong, không đè chỉ số hai góc.
        d.rounded_rectangle([(x + 36) * s, (y + 28) * s,
                             (x + w - 36) * s, (y + h - 28) * s],
                            radius=10 * s, fill=(250, 240, 248),
                            outline=_BJ_GOLD, width=3 * s)
        d.rounded_rectangle([(x + 41) * s, (y + 33) * s,
                             (x + w - 41) * s, (y + h - 33) * s],
                            radius=8 * s, outline=_BJ_PINK, width=2 * s)
        if rank in ("Q", "K"):  # vương miện nhỏ trên chữ
            top = y + 42
            d.polygon([((cx - 18) * s, (top + 12) * s),
                       ((cx - 18) * s, top * s),
                       ((cx - 9) * s, (top + 8) * s),
                       (cx * s, (top - 4) * s),
                       ((cx + 9) * s, (top + 8) * s),
                       ((cx + 18) * s, top * s),
                       ((cx + 18) * s, (top + 12) * s)],
                      fill=_BJ_GOLD, outline=(180, 130, 20))
        else:
            _star(d, cx * s, (y + 48) * s, 10 * s, _BJ_GOLD)
        _center_text(d, cx * s, (cy - 2) * s, rank, _font(56 * s, True),
                     color)
        _suit_shape(d, cx, cy + 42, 15, suit, color, s)
    else:
        # Pip nằm trong khung trong inset an toàn: cột cách tâm 27,
        # hàng 53..115 — cách vùng góc trên (kết thúc ~46) và góc
        # dưới (bắt đầu ~126) đều có khoảng hở, pip không chạm số
        # và không dính nhau ở lá 8/10 nhiều pip.
        for col, row in _BJ_PIPS[rank]:
            px = cx + col * 27
            py = y + 53 + row * 15.5
            _suit_shape(d, px, py, 7.6, suit, color, s)


def _bj_card_back_drawn(img, x, y, highlight=False, s=2):
    """Lá úp mặt sau hoa văn hồng/tím Inky, tim giữa."""
    w, h = _BJ_CARD_W, _BJ_CARD_H
    if highlight:
        y -= 8
    layer = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    for yy in range(h * s):
        t = yy / (h * s - 1)
        ld.line([(0, yy), (w * s, yy)], fill=(
            int(124 + 90 * t), int(58 - 20 * t), int(237 - 90 * t), 255))
    # Lưới thoi mờ + khung trong + huy hiệu tim vẽ trên layer,
    # paste theo mask bo góc để lưới không tràn ra ngoài lá.
    for i in range(-h, w, 18):
        ld.line([i * s, 0, (i + h) * s, h * s],
                fill=(255, 255, 255, 36), width=2 * s)
        ld.line([(i + h) * s, 0, i * s, h * s],
                fill=(255, 255, 255, 36), width=2 * s)
    ld.rounded_rectangle([9 * s, 9 * s, (w - 9) * s, (h - 9) * s],
                         radius=10 * s, outline=(255, 255, 255, 210),
                         width=3 * s)
    ld.ellipse([(w / 2 - 34) * s, (h / 2 - 34) * s,
                (w / 2 + 34) * s, (h / 2 + 34) * s],
               fill=(38, 16, 58, 235), outline=_BJ_GOLD, width=3 * s)
    _suit_shape(ld, w / 2, h / 2 + 2, 22, "♥", _BJ_PINK, s)
    mask = Image.new("L", (w * s, h * s), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, w * s - 1, h * s - 1], radius=14 * s, fill=255)
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([(x + 3) * s, (y + 6) * s, (x + w + 3) * s,
                         (y + h + 6) * s], radius=14 * s,
                        fill=(10, 4, 20, 130))
    img.paste(layer, (int(x * s), int(y * s)), mask)
    d = ImageDraw.Draw(img, "RGBA")
    if highlight:
        d.rounded_rectangle([(x - 5) * s, (y - 5) * s,
                             (x + w + 5) * s, (y + h + 5) * s],
                            radius=16 * s, outline=_BJ_GOLD + (200,),
                            width=4 * s)


_BJ_CARDS_DIR = Path(__file__).parent / "assets" / "cards"
_BJ_SUIT_FILE = {"♠": "S", "♥": "H", "♦": "D", "♣": "C"}


@functools.lru_cache(maxsize=64)
def _bj_card_asset(name, s=2):
    """Ảnh lá bài thật nguyên bộ English pattern CC0 (52 lá + mặt
    sau tím cùng bộ, assets/cards/<rank><suit>.png, back.png).
    Thiếu/hỏng file -> None để rơi về lá vẽ PIL cũ."""
    try:
        im = Image.open(_BJ_CARDS_DIR / f"{name}.png").convert("RGBA")
    except Exception:
        return None
    return im.resize((_BJ_CARD_W * s, _BJ_CARD_H * s), Image.LANCZOS)


def _bj_paste_asset(img, x, y, asset, highlight=False, s=2):
    """Dán ảnh lá thật: bóng đổ, mask bo góc (bỏ góc xanh của sheet
    gốc), viền vàng phát sáng khi lá mới rút/lật."""
    w, h = _BJ_CARD_W, _BJ_CARD_H
    if highlight:
        y -= 8
    d = ImageDraw.Draw(img, "RGBA")
    if highlight:
        for grow, alpha in ((10, 60), (6, 90)):
            d.rounded_rectangle(
                [(x - grow) * s, (y - grow) * s,
                 (x + w + grow) * s, (y + h + grow) * s],
                radius=14 * s, outline=_BJ_GOLD + (alpha,), width=5 * s)
    d.rounded_rectangle([(x + 3) * s, (y + 6) * s, (x + w + 3) * s,
                         (y + h + 6) * s], radius=12 * s,
                        fill=(10, 4, 20, 130))
    mask = Image.new("L", asset.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, asset.width - 1, asset.height - 1], radius=7 * s,
        fill=255)
    img.paste(asset, (int(x * s), int(y * s)), mask)
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([x * s, y * s, (x + w) * s, (y + h) * s],
                        radius=7 * s,
                        outline=_BJ_GOLD if highlight else (203, 190, 220),
                        width=(4 if highlight else 2) * s)


def _bj_card(img, x, y, card, highlight=False, s=2):
    asset = _bj_card_asset(f"{card[:-1]}{_BJ_SUIT_FILE.get(card[-1], '')}", s)
    if asset is None:
        return _bj_card_drawn(img, x, y, card, highlight, s)
    _bj_paste_asset(img, x, y, asset, highlight, s)


def _bj_card_back(img, x, y, highlight=False, s=2):
    asset = _bj_card_asset("back", s)
    if asset is None:
        return _bj_card_back_drawn(img, x, y, highlight, s)
    _bj_paste_asset(img, x, y, asset, highlight, s)


def _bj_row(img, hand, y, hide_first=False, highlight_last=False, s=2):
    n = len(hand)
    span = _BJ_W - 120
    step = _BJ_CARD_W + 14 if n <= 4 else max(
        52, (span - _BJ_CARD_W) / max(1, n - 1))
    total_w = _BJ_CARD_W + step * (n - 1)
    x = (_BJ_W - total_w) / 2
    for i, card in enumerate(hand):
        hl = highlight_last and i == n - 1
        if hide_first and i == 0:
            _bj_card_back(img, x + i * step, y, hl, s)
        else:
            _bj_card(img, x + i * step, y, card, hl, s)


def _bj_pill(d, x, cy, text, fill, ink=(255, 255, 255), s=2):
    font = _font(27 * s, True)
    w = _text_w(d, text, font) / s + 30
    d.rounded_rectangle([x * s, (cy - 21) * s, (x + w) * s,
                         (cy + 21) * s], radius=21 * s, fill=fill)
    _center_text(d, (x + w / 2) * s, cy * s, text, font, ink)
    return x + w


# Icon banner kết quả: asset emoji sẵn có, lấy frame đẹp nhất của GIF
# (pháo giấy frame đầu còn là quả trứng, phải lấy frame giữa mới bung).
_BJ_BANNER_ICONS = {
    "yan21_trophy": 0.0, "yan21_confetti": 0.5, "yan21_crown": 0.0,
    "yan10_cross": 0.0, "yan18_boom": 0.35,
}


@functools.lru_cache(maxsize=16)
def _bj_icon(name, size):
    for ext in ("gif", "png"):
        path = Path(__file__).parent / "assets" / "emoji" / f"{name}.{ext}"
        if path.exists():
            break
    else:
        return None
    try:
        im = Image.open(path)
        frames = getattr(im, "n_frames", 1)
        if frames > 1:
            im.seek(min(frames - 1,
                        int(frames * _BJ_BANNER_ICONS.get(name, 0))))
        im = im.convert("RGBA")
    except Exception:
        return None
    im.thumbnail((size, size), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(im, ((size - im.width) // 2,
                                (size - im.height) // 2))
    return canvas


def _bj_scale_icon(d, cx, cy, r, ink, s):
    """Cân thăng bằng vẽ tay cho banner hòa: trụ, đòn ngang, hai đĩa."""
    w = max(2, int(3 * s))
    d.line([(cx * s, (cy - r) * s), (cx * s, (cy + r * 0.72) * s)],
           fill=ink, width=w)
    d.line([((cx - r) * s, (cy - r * 0.72) * s),
            ((cx + r) * s, (cy - r * 0.72) * s)], fill=ink, width=w)
    d.ellipse([(cx - 4) * s, (cy - r - 4) * s, (cx + 4) * s,
               (cy - r + 4) * s], fill=ink)
    for side in (-1, 1):
        px = cx + side * r
        d.line([(px * s, (cy - r * 0.72) * s),
                ((px - r * 0.42) * s, (cy + r * 0.28) * s)],
               fill=ink, width=max(2, int(2 * s)))
        d.line([(px * s, (cy - r * 0.72) * s),
                ((px + r * 0.42) * s, (cy + r * 0.28) * s)],
               fill=ink, width=max(2, int(2 * s)))
        d.pieslice([(px - r * 0.52) * s, (cy - r * 0.28) * s,
                    (px + r * 0.52) * s, (cy + r * 0.82) * s],
                   start=15, end=165, fill=ink)
    d.line([((cx - r * 0.55) * s, (cy + r * 0.9) * s),
            ((cx + r * 0.55) * s, (cy + r * 0.9) * s)],
           fill=ink, width=w)


def _bj_banner(img, cy, text, top, bottom, ink, icons, s=2):
    """Pill kết quả vừa nội dung căn giữa: icon tròn hai bên + chữ lớn.

    Chiều cao pill tính từ bbox chữ thật (gồm dấu tiếng Việt) cộng
    padding đều hai phía nên dấu Ắ/ẮC không sát hay bị cắt mép.
    """
    font = _font(40 * s, True)
    probe = ImageDraw.Draw(img)
    box = probe.textbbox((0, 0), text, font=font)
    text_w, text_h = (box[2] - box[0]) / s, (box[3] - box[1]) / s
    icon_d, gap, pad_x = 48, 14, 20
    pill_w = pad_x * 2 + icon_d * 2 + gap * 2 + text_w
    pill_h = max(66, text_h + 20)
    x0, y0 = (_BJ_W - pill_w) / 2, cy - pill_h / 2
    x1, y1 = x0 + pill_w, y0 + pill_h
    # Glow màu + bóng đổ dưới pill.
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.rounded_rectangle([(x0 - 3) * s, (y0 - 1) * s, (x1 + 3) * s,
                          (y1 + 5) * s], radius=(pill_h / 2 + 3) * s,
                         fill=bottom + (150,))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(7 * s)))
    # Thân pill gradient dọc, bo tròn hết cỡ, viền sáng + vệt bóng trên.
    body = Image.new("RGBA", (int(pill_w * s), int(pill_h * s)),
                     (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    for yy in range(body.height):
        t = yy / max(1, body.height - 1)
        bd.line([(0, yy), (body.width, yy)], fill=tuple(
            int(a + (b - a) * t) for a, b in zip(top, bottom)) + (255,))
    mask = Image.new("L", body.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        [0, 0, body.width - 1, body.height - 1],
        radius=body.height / 2, fill=255)
    body.putalpha(mask)
    img.alpha_composite(body, (int(x0 * s), int(y0 * s)))
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle([x0 * s, y0 * s, x1 * s, y1 * s],
                        radius=pill_h / 2 * s,
                        outline=(255, 255, 255, 215), width=2 * s)
    # Icon hai bên trong vòng tròn sáng để nổi trên mọi màu pill.
    for i, name in enumerate(icons):
        cx = x0 + pad_x + icon_d / 2 + i * (icon_d + gap * 2 + text_w)
        d.ellipse([(cx - icon_d / 2) * s, (cy - icon_d / 2) * s,
                   (cx + icon_d / 2) * s, (cy + icon_d / 2) * s],
                  fill=(255, 248, 252, 242),
                  outline=(255, 255, 255, 255), width=2 * s)
        if name == "scale":
            _bj_scale_icon(d, cx, cy, 15, (90, 70, 130, 255), s)
        else:
            icon = _bj_icon(name, int(40 * s))
            if icon is not None:
                img.alpha_composite(
                    icon, (int((cx - 20) * s), int((cy - 20) * s)))
    d = ImageDraw.Draw(img, "RGBA")
    # Chữ căn theo bbox thật, bóng nhẹ cho nổi.
    tx = _BJ_W / 2 * s - (box[2] - box[0]) / 2 - box[0]
    ty = cy * s - (box[3] - box[1]) / 2 - box[1]
    d.text((tx, ty + 2 * s), text, font=font, fill=(0, 0, 0, 70))
    d.text((tx, ty), text, font=font, fill=ink)


@functools.lru_cache(maxsize=96)
def _render_bj_cached(dealer_key, player_key, name, reveal, outcome,
                      highlight, avatar) -> bytes:
    s = 2
    dealer, player = list(dealer_key), list(player_key)
    img = Image.new("RGBA", (_BJ_W * s, _BJ_H * s), (24, 12, 38, 255))
    d = ImageDraw.Draw(img, "RGBA")
    for yy in range(_BJ_H * s):
        t = yy / (_BJ_H * s - 1)
        d.line([(0, yy), (_BJ_W * s, yy)], fill=(
            int(24 + 30 * t), int(12 + 8 * t), int(38 + 26 * t), 255))
    # Nỉ bàn tím + viền hồng + vệt sáng giữa + sao bụi xác định.
    d.rounded_rectangle([16 * s, 14 * s, (_BJ_W - 16) * s,
                         (_BJ_H - 14) * s], radius=34 * s,
                        fill=(58, 30, 82, 255), outline=_BJ_PINK,
                        width=3 * s)
    d.ellipse([90 * s, 60 * s, (_BJ_W - 90) * s, (_BJ_H - 90) * s],
              fill=(84, 42, 112, 70))
    seed = 7
    for _ in range(70):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        px, py = 40 + seed % (_BJ_W - 80), 30 + (seed >> 8) % (_BJ_H - 60)
        r = 1.6 if seed % 3 else 2.6
        d.ellipse([(px - r) * s, (py - r) * s, (px + r) * s,
                   (py + r) * s], fill=(255, 220, 240, 90))
    # Hàng Dealer: nhãn + badge tổng ([x+?] khi còn lá úp).
    d.text((38 * s, 30 * s), "DEALER", font=_font(29 * s, True),
           fill=(255, 240, 248))
    if reveal:
        d_total, _ = _bj_value(dealer)
        badge, fill = _bj_badge(dealer), (
            (190, 30, 55) if d_total > 21 else
            (180, 130, 20) if d_total == 21 else (96, 48, 140))
    else:
        visible = dealer[1][:-1] if len(dealer) > 1 else "?"
        badge, fill = f"{visible}+?", (96, 48, 140)
    _bj_pill(d, 168, 48, badge, fill, s=s)
    _bj_row(img, dealer, 82, hide_first=not reveal,
            highlight_last=highlight == "dealer", s=s)
    # Đường chia + chồng chip giữa bàn.
    d = ImageDraw.Draw(img, "RGBA")
    d.line([52 * s, 272 * s, (_BJ_W - 52) * s, 272 * s],
           fill=(244, 114, 182, 120), width=2 * s)
    for i, color in enumerate(((124, 58, 237), _BJ_PINK, _BJ_GOLD)):
        cy = 284 - i * 9
        d.ellipse([(_BJ_W / 2 - 30) * s, (cy - 11) * s,
                   (_BJ_W / 2 + 30) * s, (cy + 11) * s], fill=color,
                  outline=(255, 255, 255), width=2 * s)
        for dx in (-18, 0, 18):
            d.line([(_BJ_W / 2 + dx) * s, (cy - 10) * s,
                    (_BJ_W / 2 + dx) * s, (cy + 10) * s],
                   fill=(255, 255, 255, 200), width=3 * s)
    # Hàng người chơi: avatar tròn + tên co chữ + badge tổng.
    ax, ay, ar = 38, 300, 23
    face = None
    if avatar:
        try:
            face = Image.open(io.BytesIO(avatar)).convert("RGBA")
        except Exception:
            face = None
    if face is not None:
        face = face.resize((ar * 2 * s, ar * 2 * s))
        mask = Image.new("L", face.size, 0)
        ImageDraw.Draw(mask).ellipse([0, 0, face.width, face.height],
                                     fill=255)
        img.paste(face, (ax * s, ay * s), mask)
    else:
        d.ellipse([ax * s, ay * s, (ax + ar * 2) * s,
                   (ay + ar * 2) * s], fill=(190, 24, 93))
        _center_text(d, (ax + ar) * s, (ay + ar) * s,
                     (name[:1] or "?").upper(), _font(30 * s, True),
                     (255, 255, 255))
    d.ellipse([ax * s, ay * s, (ax + ar * 2) * s, (ay + ar * 2) * s],
              outline=_BJ_PINK, width=3 * s)
    shown, name_font = _fit_line(d, name or "Người chơi", 400 * s,
                                 30 * s, 20 * s, bold=True)
    d.text(((ax + ar * 2 + 14) * s, (ay + 6) * s), shown,
           font=name_font, fill=(255, 240, 248))
    p_total, _ = _bj_value(player)
    badge_x = ax + ar * 2 + 14 + _text_w(d, shown, name_font) / s + 16
    _bj_pill(d, min(badge_x, _BJ_W - 130), ay + ar, _bj_badge(player),
             (190, 30, 55) if p_total > 21 else
             (180, 130, 20) if p_total == 21 else (96, 48, 140), s=s)
    _bj_row(img, player, 360, highlight_last=highlight == "player", s=s)
    # Banner dưới: đang chơi = luật trả gọn; xong = kết quả to rõ.
    d = ImageDraw.Draw(img, "RGBA")
    # (chữ, gradient trên, gradient dưới, màu chữ, icon trái/phải)
    banners = {
        "blackjack": ("BLACKJACK!", (253, 224, 71), (217, 164, 20),
                      (70, 45, 0), ("yan21_crown", "yan21_trophy")),
        "win": ("THẮNG!", (52, 211, 130), (16, 140, 78),
                (255, 255, 255), ("yan21_trophy", "yan21_confetti")),
        "push": ("HÒA", (148, 163, 196), (92, 108, 140),
                 (255, 255, 255), ("scale", "scale")),
        "lose": ("QUẮC! THUA" if p_total > 21 else "THUA",
                 (244, 84, 110), (178, 24, 52), (255, 255, 255),
                 ("yan18_boom", "yan10_cross") if p_total > 21
                 else ("yan10_cross", "yan10_cross")),
    }
    if outcome in banners:
        text, top, bottom, ink, icons = banners[outcome]
        _bj_banner(img, 571, text, top, bottom, ink, icons, s=s)
        d = ImageDraw.Draw(img, "RGBA")
    else:
        _center_text(d, _BJ_W / 2 * s, 572 * s,
                     "Thắng x2  •  Blackjack x2.5  •  Hòa hoàn cược",
                     _font(26 * s, True), (216, 190, 230))
    # Chốt nền tím đậm đặc: các lớp alpha (ellipse nỉ, bóng, sao)
    # composite lên nền thay vì để PNG trong suốt bạc màu trên nền sáng.
    flat = Image.new("RGBA", img.size, (24, 12, 38, 255))
    flat.alpha_composite(img)
    return _png(flat.convert("RGB").resize((_BJ_W, _BJ_H), Image.LANCZOS))


def render_blackjack_table(dealer, player, player_name="", *,
                           reveal=False, outcome=None, highlight=None,
                           avatar=None) -> bytes:
    """Ảnh PNG bàn Blackjack 760x632: dealer trên (lá úp hoa văn hồng
    + badge [x+?] khi chưa mở), người chơi dưới avatar/tên/badge
    tổng, banner kết quả. Cache theo bài/tên/avatar."""
    return _render_bj_cached(
        tuple(dealer), tuple(player), str(player_name or ""),
        bool(reveal), outcome or "", highlight or "",
        bytes(avatar or b""))
