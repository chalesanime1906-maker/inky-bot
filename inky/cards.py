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
