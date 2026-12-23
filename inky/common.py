"""Tiện ích Discord dùng chung cho các cog."""
import discord
from discord.ext import commands

from . import config

YAN = discord.Color.from_rgb(225, 29, 72)


def embed(title: str, description: str = "") -> discord.Embed:
    return discord.Embed(title=title, description=description, color=YAN)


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
