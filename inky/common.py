"""Tiện ích Discord dùng chung: embed thẻ gọn tông Yan tối kiểu bot nhà riêng.

Mọi embed của bot đi qua ``embed()`` để đồng bộ: viền sakura pastel, tiêu đề
rõ kèm icon, footer Động Yan + giờ. Không rank/XP.
"""
from datetime import datetime, timezone

import discord
from discord.ext import commands

from . import config

YAN = discord.Color.from_rgb(244, 114, 182)     # sakura pastel
SAKURA = YAN
ROSE = discord.Color.from_rgb(251, 113, 133)
LAVENDER = discord.Color.from_rgb(196, 181, 253)
SKY = discord.Color.from_rgb(125, 211, 252)
MINT = discord.Color.from_rgb(110, 231, 183)
HONEY = discord.Color.from_rgb(252, 211, 77)
YAN_DARK = discord.Color.from_rgb(167, 139, 250)  # lavender cho log
FOOTER = "✿ Động Yan của Inky ♡"


def embed(title: str, description: str = "", *, fields=None,
          footer: str | None = None, thumbnail: str | None = None,
          image: str | None = None, dark: bool = False) -> discord.Embed:
    """Thẻ embed gọn: tiêu đề + mô tả + field ngăn cách + footer/giờ."""
    e = discord.Embed(title=title, description=description or None,
                      color=YAN_DARK if dark else YAN,
                      timestamp=datetime.now(timezone.utc))
    for name, value, inline in (fields or []):
        e.add_field(name=name, value=value, inline=inline)
    e.set_footer(text=footer or FOOTER)
    if thumbnail:
        e.set_thumbnail(url=thumbnail)
    if image:
        e.set_image(url=image)
    return e


def find_channel(guild: discord.Guild, kind: str):
    """Kênh theo ID env trước, không có thì tìm theo tên chứa từ khóa."""
    channel_id = config.env_id(config.CHANNEL_ENV[kind])
    if channel_id and (ch := guild.get_channel(channel_id)):
        return ch
    hints = config.CHANNEL_NAME_HINTS[kind]
    for ch in guild.text_channels:
        if any(h in ch.name.lower() for h in hints):
            return ch
    return None


def find_role(guild: discord.Guild, name_or_id):
    if isinstance(name_or_id, int):
        return guild.get_role(name_or_id)
    return discord.utils.get(guild.roles, name=name_or_id)


def is_staff(member: discord.Member) -> bool:
    perms = member.guild_permissions
    return bool(perms.administrator or perms.manage_messages
                or perms.moderate_members
                or any(r.name in config.SUPPORT_ROLE_NAMES for r in member.roles))


def staff_only():
    async def predicate(ctx: commands.Context) -> bool:
        if isinstance(ctx.author, discord.Member) and is_staff(ctx.author):
            return True
        raise commands.CheckFailure("Lệnh này chỉ Ban kỷ luật/Admin dùng thôi.")
    return commands.check(predicate)
