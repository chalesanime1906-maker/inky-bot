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
