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


class InkyContext(commands.Context):
    """Context lệnh: prefix `iy` thì tin trả lời đầu tiên reply thẳng
    vào tin lệnh của người dùng cho dễ theo dõi; slash giữ interaction
    như cũ. Các tin phụ sau đó (đếm ngược, xúc xắc...) gửi thường."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._replied_to_command = False

    def reply_reference(self):
        """Reference tới tin lệnh prefix, None nếu là slash."""
        if self.interaction is not None:
            return None
        return self.message.to_reference(fail_if_not_exists=False)

    async def send(self, content=None, **kwargs):
        if self.interaction is None and not self._replied_to_command:
            kwargs.setdefault("reference", self.reply_reference())
            kwargs.setdefault("mention_author", False)
            self._replied_to_command = True
        return await super().send(content, **kwargs)


async def send_room_summary(channel, room_message_id, content: str):
    """Gửi tổng kết ván reply thẳng vào tin embed phòng cho dễ theo dõi.

    ``fail_if_not_exists=True``: tin phòng bị xóa thì Discord báo lỗi,
    lúc đó gửi thường để tổng kết không bị mất. Không ping tác giả tin
    phòng (chính bot).
    """
    if room_message_id:
        guild = getattr(channel, "guild", None)
        reference = discord.MessageReference(
            message_id=int(room_message_id),
            channel_id=channel.id,
            guild_id=getattr(guild, "id", None),
            fail_if_not_exists=True)
        try:
            return await channel.send(content, reference=reference,
                                      mention_author=False)
        except discord.HTTPException:
            pass
    return await channel.send(content)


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
