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
# Claim ack đang bay theo id(interaction): Interaction thật dùng
# __slots__ (không __dict__) nên gán thuộc tính claim lên nó ném
# AttributeError trước cả defer -> bấm nút không phản hồi. Set id
# chỉ giữ trong lúc await defer (object còn được caller giữ nên id
# không bị tái dùng); defer xong is_done() đã bật, bỏ claim.
_ACK_CLAIMS = set()


async def ack_interaction(interaction, ephemeral=False):
    """Defer ack đúng một lần, chống HTTP 40060 ack trùng.

    ``response.is_done()`` chỉ bật sau khi HTTP defer trả về, nên hai
    callback dispatch song song (nút thường trong view đã gửi + mẫu
    DynamicItem cùng custom_id) cùng qua được check rồi defer trùng.
    Claim đồng bộ theo id(interaction) TRƯỚC khi await để callback
    thứ hai thấy ngay (không gán thuộc tính: Interaction __slots__
    không có __dict__); 40060/InteractionResponded lọt qua cũng nuốt.
    Trả True nếu chính lần gọi này đã defer.
    """
    key = id(interaction)
    if interaction.response.is_done() or key in _ACK_CLAIMS:
        return False
    _ACK_CLAIMS.add(key)
    try:
        await interaction.response.defer(ephemeral=ephemeral)
    except discord.InteractionResponded:
        return False
    except discord.HTTPException as exc:
        if exc.code == 40060:  # Interaction has already been acknowledged
            return False
        raise
    finally:
        _ACK_CLAIMS.discard(key)
    return True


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
    if footer:
        e.set_footer(text=footer)
    if thumbnail:
        e.set_thumbnail(url=thumbnail)
    if image:
        e.set_image(url=image)
    return e


def _embed_blocks(e: discord.Embed) -> list[str]:
    """Embed -> các khối markdown trong Container: tiêu đề lớn,
    mô tả, từng field một khối, footer chữ nhỏ ở cuối."""
    blocks = []
    head = []
    if e.title:
        head.append(e.title if e.title.startswith("#")
                    else f"## {e.title}")
    if e.description:
        head.append(e.description)
    if head:
        blocks.append("\n".join(head))
    for field in e.fields:
        name = (field.name or "").strip("​ ")
        blocks.append(f"**{name}**\n{field.value}" if name
                      else str(field.value))
    # Không render footer: Kou chê dòng mờ cuối bảng, chỉ giữ nội
    # dung chính + nút trong khung. Thông tin cần thiết nằm trong
    # description/field chữ thường.
    return blocks


class BoardView(discord.ui.LayoutView):
    """Bảng Components V2: Container (accent_color) chứa TextDisplay
    + Separator + ActionRow nút nằm TRONG khung, kiểu Kitsune.

    Nội dung bảng vẫn dựng bằng ``discord.Embed`` như cũ (title/
    description/field/footer) rồi ``set_board`` chuyển thành khối
    markdown trong container; nút/select giữ nguyên custom_id nên
    persistent qua restart như trước. Tin cũ dạng embed thường bấm
    nút vẫn chạy (dispatch theo custom_id), lần sửa đầu tiên gửi
    kèm ``content=None, embed=None`` để chuyển hẳn sang container.
    """

    def __init__(self, timeout: float | None = None):
        super().__init__(timeout=timeout)
        self._rows: list[list] = []

    @property
    def items(self) -> list:
        """Nút/select thật trong container (children là Container).

        DynamicItem không phải subclass Button/Select nên unwrap
        ``.item`` để label/custom_id/disabled đọc-ghi đúng nút thật.
        """
        out = []
        for c in self.walk_children():
            if isinstance(c, discord.ui.DynamicItem):
                out.append(c.item)
            elif isinstance(c, (discord.ui.Button, discord.ui.Select)):
                out.append(c)
        return out

    def disable_all(self):
        for item in self.items:
            item.disabled = True
        return self

    def set_board(self, board: discord.Embed | None = None, *,
                  text: str | None = None, accent=None, rows=None):
        """Dựng lại container: khối chữ + separator + hàng nút."""
        if rows is not None:
            self._rows = [list(r) for r in rows if r]
        if text is not None:
            blocks = [text]
        elif board is not None:
            blocks = _embed_blocks(board)
            if accent is None:
                accent = board.color
        else:
            blocks = []
        children = [discord.ui.TextDisplay(b) for b in blocks if b]
        if children and self._rows:
            children.append(discord.ui.Separator())
        children += [discord.ui.ActionRow(*row) for row in self._rows]
        if not children:
            children = [discord.ui.TextDisplay("​")]
        self.clear_items()
        self.add_item(discord.ui.Container(
            *children, accent_color=accent))
        return self


def text_board(text: str, accent=None) -> BoardView:
    """Bảng container chỉ có chữ (hủy/hết giờ/kết thúc ván).

    Tin đã là Components V2 không sửa về content/embed thường được
    nữa, nên mọi trạng thái cuối cũng phải là container.
    """
    return BoardView().set_board(text=text, accent=accent)


def board_kwargs(view: BoardView) -> dict:
    """Kwargs sửa tin thành bảng container, gỡ content/embed cũ."""
    return {"content": None, "embed": None, "view": view}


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
