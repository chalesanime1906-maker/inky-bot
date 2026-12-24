"""Slash còn thiếu copy từ mẫu thật: /confess media/kênh, /report,
/them-tu, /check-var, /rmbg. Lệnh prefix `iy` đi kèm where hợp lệ."""
import asyncio
import io
import ipaddress
import socket
import time
from urllib.parse import urlparse

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image

from . import neko_logic as nk, noi_tu
from .common import ack_interaction, embed, find_channel

CONFESS_FEE = 100_000
RMBG_FEE = 200
CHECK_VAR_FEES = {20: 50_000, 60: 20_000}


def add_learned_word(store, word: str) -> str | None:
    """Từ 2 âm tiết hợp lệ -> lưu store + nạp ngay vào kho nối từ.

    Trả từ đã chuẩn hoá nếu thêm được (kể cả đã có), None nếu sai dạng.
    """
    word = noi_tu.normalize(word)
    parts = word.split()
    if len(parts) != 2 or not all(p.replace("-", "").isalpha()
                                  for p in parts):
        return None
    store.put("learned_words", word,
              {"word": word, "added_at": time.time()})
    dictionary = noi_tu.load_dict()
    bucket = dictionary.setdefault(parts[0], [])
    if word not in bucket:
        bucket.append(word)
    return word


def remove_background(data: bytes) -> bytes:
    """Xóa nền đơn giản: màu nền lấy từ 4 góc, pixel gần màu nền
    thành trong suốt (mềm ở biên). Trả PNG bytes."""
    image = Image.open(io.BytesIO(data)).convert("RGBA")
    image.thumbnail((1024, 1024))
    w, h = image.size
    corners = []
    for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
        corners.append(image.getpixel((x, y))[:3])
    bg = tuple(sorted(c[i] for c in corners)[1] for i in range(3))
    pixels = []
    for r, g, b, a in image.getdata():
        dist = ((r - bg[0]) ** 2 + (g - bg[1]) ** 2
                + (b - bg[2]) ** 2) ** 0.5
        if dist < 30:
            alpha = 0
        elif dist < 90:
            alpha = int(a * (dist - 30) / 60)
        else:
            alpha = a
        pixels.append((r, g, b, alpha))
    image.putdata(pixels)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


async def _fetch_image(url: str) -> bytes:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Link ảnh không hợp lệ.")
    infos = await asyncio.get_running_loop().getaddrinfo(
        parsed.hostname, None)
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local:
            raise ValueError("Link ảnh không hợp lệ.")
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url) as resp:
            if resp.status != 200:
                raise ValueError(f"Tải ảnh lỗi HTTP {resp.status}.")
            data = await resp.content.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise ValueError("Ảnh lớn hơn 8MB.")
    return data


class Extra(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        # Nạp lại từ đã học thêm ở các lần chạy trước vào kho nối từ.
        try:
            dictionary = noi_tu.load_dict()
            for doc in self.store.list_all("learned_words"):
                word = noi_tu.normalize(doc.get("word", ""))
                parts = word.split()
                if len(parts) == 2:
                    bucket = dictionary.setdefault(parts[0], [])
                    if word not in bucket:
                        bucket.append(word)
        except Exception as exc:
            print(f"[inky] Nạp từ học thêm lỗi: {exc}")

    def _user(self, uid):
        return self.store.user(uid)

    def _save(self, user):
        self.store.save_user(user)

    def _gold(self, guild=None):
        neko = self.bot.get_cog("Neko")
        return neko.emoji.get("yan8_gold", guild) if neko else "Gold"

    def _charge(self, uid, fee):
        user = self._user(uid)
        if nk.gold_of(user) < fee:
            return None
        nk.add_gold(user, -fee)
        self._save(user)
        return user

    def _refund(self, uid, fee):
        user = self._user(uid)
        nk.add_gold(user, fee)
        self._save(user)

    # -- /confess ---------------------------------------------------------------
    @app_commands.command(
        name="confess",
        description="Gửi tin nhắn ẩn danh (miễn phí chat thường; "
                    "+100k Gold nếu thêm media/ID kênh)")
    @app_commands.describe(
        noidung="Nội dung tin nhắn cần gửi",
        media="Gửi kèm ảnh/video (+100k Gold)",
        kenh_id="ID kênh muốn gửi confess (+100k Gold)")
    async def confess_slash(self, interaction: discord.Interaction,
                            noidung: str,
                            media: discord.Attachment | None = None,
                            kenh_id: str | None = None):
        await ack_interaction(interaction, ephemeral=True)
        guild = interaction.guild
        default = find_channel(guild, "confession") if guild else None
        target = default
        if kenh_id:
            try:
                target = guild.get_channel(int(kenh_id)) if guild else None
            except ValueError:
                target = None
            if not isinstance(target, discord.TextChannel):
                return await interaction.followup.send(
                    "ID kênh không hợp lệ hoặc không phải kênh chữ.",
                    ephemeral=True)
        if target is None:
            return await interaction.followup.send(
                "Chưa tìm thấy kênh confession.", ephemeral=True)
        fee = CONFESS_FEE if media is not None or (
            kenh_id and default is not None and target.id != default.id
        ) or (kenh_id and default is None) else 0
        if fee and self._charge(interaction.user.id, fee) is None:
            return await interaction.followup.send(
                f"Cần {fee:,} Gold cho confess kèm media/kênh khác, "
                f"cậu có {nk.gold_of(self._user(interaction.user.id)):,} "
                "Gold.", ephemeral=True)
        counter = self.store.get("config", "confession_counter") \
            or {"n": 0}
        counter["n"] += 1
        self.store.put("config", "confession_counter", counter)
        try:
            file = await media.to_file() if media is not None else None
            await target.send(
                embed=embed(f"Confession #{counter['n']}", noidung,
                            footer="Ẩn danh • Động Yan của Inky"),
                file=file)
        except discord.HTTPException:
            if fee:
                self._refund(interaction.user.id, fee)
            return await interaction.followup.send(
                "Gửi confess lỗi, đã hoàn phí nếu có.", ephemeral=True)
        log = find_channel(guild, "log") if guild else None
        if log:
            await log.send(embed=embed(
                "Confession (log riêng)",
                f"#{counter['n']} bởi {interaction.user.mention}: "
                f"{noidung[:500]}"))
        await interaction.followup.send(
            f"Đã đăng confession #{counter['n']} ẩn danh"
            + (f" (phí {fee:,} Gold)." if fee else "."),
            ephemeral=True)

    # -- /report + /them-tu -------------------------------------------------------
    @commands.hybrid_command(
        name="report", description="Báo cáo từ mới để thêm vào từ điển")
    @app_commands.describe(
        word="Từ cần báo cáo", type="Tiếng Việt hay tiếng Anh",
        meaning="Nghĩa của từ (nếu biết)")
    @app_commands.choices(type=[
        app_commands.Choice(name="🇻🇳 Tiếng Việt", value="vi"),
        app_commands.Choice(name="🇬🇧 Tiếng Anh", value="en")])
    async def report(self, ctx, word: str, type: str = "vi",
                     meaning: str = ""):
        key = f"{type}:{noi_tu.normalize(word)}"
        self.store.put("word_suggestions", key, {
            "word": word, "type": type, "meaning": meaning,
            "by": ctx.author.id, "at": time.time(), "source": "report"})
        added = add_learned_word(self.store, word) if type == "vi" \
            else None
        text = (f"Đã ghi nhận báo cáo từ **{word}**"
                + (f" — nghĩa: {meaning}" if meaning else "") + "."
                + (" Từ hợp lệ 2 âm tiết, đã thêm vào kho nối từ dùng "
                   "ngay." if added else ""))
        await ctx.send(text, ephemeral=True)

    @commands.hybrid_command(
        name="them-tu", aliases=["themtu"],
        description="Thêm một từ nếu hợp lệ vào từ điển nối từ")
    @app_commands.describe(tu="Từ cần kiểm tra và gửi")
    async def them_tu(self, ctx, *, tu: str):
        self.store.put("word_suggestions", f"vi:{noi_tu.normalize(tu)}", {
            "word": tu, "type": "vi", "meaning": "",
            "by": ctx.author.id, "at": time.time(), "source": "them-tu"})
        added = add_learned_word(self.store, tu)
        if added:
            text = (f"{self._gold(ctx.guild)} Đã thêm **{added}** vào "
                    "kho nối từ, dùng được ngay.")
        else:
            text = ("Từ chưa hợp lệ: cần đúng 2 âm tiết tiếng Việt, "
                    "vd `iythem-tu mèo nổ`. Đã lưu đề xuất để xem lại.")
        await ctx.send(text, ephemeral=True)

    # -- /check-var -----------------------------------------------------------------
    @commands.hybrid_command(
        name="check-var", aliases=["checkvar"],
        description="Check avatar thành viên (có phí, tự xóa)")
    @app_commands.describe(
        thanhvien="Chọn thành viên để xem avatar",
        thoigian="20 giây (50,000 Gold) hoặc 1 phút (20,000 Gold)")
    @app_commands.choices(thoigian=[
        app_commands.Choice(name="20 giây (50,000 Gold)", value="20"),
        app_commands.Choice(name="1 phút (20,000 Gold)", value="60")])
    async def check_var(self, ctx, thanhvien: discord.Member,
                        thoigian: str = "60"):
        raw = str(thoigian).strip().lower().replace("s", "")
        seconds = 20 if raw in ("20", "20s") else 60
        fee = CHECK_VAR_FEES[seconds]
        if self._charge(ctx.author.id, fee) is None:
            return await ctx.send(
                f"Check avatar {seconds} giây cần {fee:,} Gold, cậu có "
                f"{nk.gold_of(self._user(ctx.author.id)):,} Gold.",
                ephemeral=True)
        e = discord.Embed(
            title=f"Avatar của {thanhvien.display_name}",
            description=f"Tự xóa sau {seconds} giây • phí {fee:,} "
                        f"{self._gold(ctx.guild)}",
            color=discord.Color.from_rgb(125, 211, 252))
        e.set_image(url=thanhvien.display_avatar.url)
        await ctx.send(embed=e, delete_after=seconds,
                       ephemeral=False)

    # -- /rmbg -----------------------------------------------------------------------
    @commands.hybrid_command(
        name="rmbg", description="Xóa nền ảnh với 200 Gold")
    @app_commands.describe(
        url="Link ảnh cần xóa nền (PNG/JPG/WEBP)",
        file="File ảnh cần xóa nền (PNG/JPG/WEBP)")
    async def rmbg(self, ctx, url: str = "",
                   file: discord.Attachment | None = None):
        attachment = file
        if attachment is None and ctx.message.attachments:
            attachment = ctx.message.attachments[0]
        if not url and attachment is None:
            return await ctx.send(
                "Gửi kèm file ảnh hoặc link: `/rmbg url:<link>` "
                f"(phí {RMBG_FEE} Gold).", ephemeral=True)
        if self._charge(ctx.author.id, RMBG_FEE) is None:
            return await ctx.send(
                f"Xóa nền cần {RMBG_FEE} Gold, cậu có "
                f"{nk.gold_of(self._user(ctx.author.id)):,} Gold.",
                ephemeral=True)
        if ctx.interaction:
            await ctx.defer()
        try:
            data = await attachment.read() if attachment is not None \
                else await _fetch_image(url)
            if len(data) > 8 * 1024 * 1024:
                raise ValueError("Ảnh lớn hơn 8MB.")
            png = await asyncio.to_thread(remove_background, data)
        except Exception as exc:
            self._refund(ctx.author.id, RMBG_FEE)
            return await ctx.send(
                f"Xóa nền lỗi ({exc}), đã hoàn {RMBG_FEE} Gold.",
                ephemeral=True)
        await ctx.send(
            f"Đã xóa nền (-{RMBG_FEE} Gold) {self._gold(ctx.guild)}",
            file=discord.File(io.BytesIO(png), "rmbg.png"))
