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


def render_welcome_card(name: str, member_count: int) -> bytes:
    img = _canvas(900, 320)
    d = ImageDraw.Draw(img)
    d.text((50, 52), "Chào mừng đến Động Yan của Inky", font=_font(40, True),
           fill=TEXT)
    d.text((50, 122), name[:30], font=_font(52, True), fill=ACCENT)
    d.text((50, 205), f"Cậu là thành viên thứ {member_count}. Đọc luật, "
           "chọn vai trò rồi ở lại với Inky nhé 🖤", font=_font(27), fill=MUTED)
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
