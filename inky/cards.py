"""Card rank/welcome tông Yan tối (đỏ thẫm/tím đen), vẽ bằng Pillow."""
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_FONTS = Path(__file__).parent / "assets" / "fonts"
BG_TOP, BG_BOTTOM = (26, 10, 18), (58, 12, 32)
ACCENT, TEXT, MUTED = (225, 29, 72), (245, 240, 244), (190, 170, 185)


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


def render_rank_card(name: str, level: int, xp: int, in_level: int,
                     span: int, ratio: float, rank: int,
                     chat_count: int, voice_minutes: int) -> bytes:
    img = _canvas(900, 300)
    d = ImageDraw.Draw(img)
    d.text((50, 36), name[:28], font=_font(46, True), fill=TEXT)
    d.text((50, 100), f"Cấp {level}  •  Hạng #{rank}  •  {xp:,} XP",
           font=_font(30), fill=MUTED)
    d.text((50, 148), f"Chat {chat_count:,} tin  •  Voice {voice_minutes:,} phút",
           font=_font(28), fill=MUTED)
    x0, y0, x1, y1 = 50, 215, 850, 250
    d.rounded_rectangle([x0, y0, x1, y1], 17, fill=(70, 40, 58))
    if ratio > 0:
        d.rounded_rectangle([x0, y0, x0 + int((x1 - x0) * ratio), y1], 17,
                            fill=ACCENT)
    d.text((50, 258), f"{in_level:,}/{span:,} XP tới cấp {level + 1}",
           font=_font(24), fill=MUTED)
    return _png(img)


def render_welcome_card(name: str, member_count: int) -> bytes:
    img = _canvas(900, 320)
    d = ImageDraw.Draw(img)
    d.text((50, 52), "Chào mừng đến Động Yan của Inky", font=_font(40, True),
           fill=TEXT)
    d.text((50, 122), name[:30], font=_font(52, True), fill=ACCENT)
    d.text((50, 205), f"Cậu là thành viên thứ {member_count}. Đọc luật, "
           "chọn vai trò rồi ở lại với Inky nhé 🖤", font=_font(27), fill=MUTED)
    return _png(img)
