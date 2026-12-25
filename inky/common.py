"""Tiện ích Discord dùng chung: embed thẻ gọn tông Yan tối kiểu bot nhà riêng.

Mọi embed của bot đi qua ``embed()`` để đồng bộ: viền sakura pastel, tiêu đề
rõ kèm icon, footer Động Yan + giờ. Không rank/XP.
"""
import re
import time
from contextlib import asynccontextmanager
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


# Mốc process này khởi động (import common): phòng mở trước mốc này
# mà còn open lúc on_ready đầu tiên = ván vắt qua restart.
PROCESS_STARTED_AT = time.time()
RESTART_MIN_LEFT = 30  # giây cược tối thiểu còn lại sau online


def extend_restart_deadline(store, coll, room, *, round_seconds,
                            field="deadline", min_left=RESTART_MIN_LEFT,
                            now=None, process_started=None):
    """Gia hạn deadline phòng open vắt qua restart, trả số giây thêm.

    Restart ăn gần hết giờ cược (45s tài xỉu, bot online lại chỉ còn
    vài giây, gửi modal ván đã khóa): cộng thời gian boot ước tính
    (now - mốc process start, trần tổng còn lại = round_seconds) và
    đảm bảo còn tối thiểu ``min_left`` giây sau online. Chỉ phòng mở
    TRƯỚC process này (opened_at, thiếu thì suy từ deadline-round)
    và mỗi process gia hạn đúng một lần (marker restart_extended_at)
    nên reconnect/on_ready bắn lại không cộng dồn; phòng mở trong
    process này không đụng. Caller chỉ gọi cho status open/waiting/
    lobby — locked/settled không bao giờ qua đây. Đặt cờ
    restart_notice để countdown/board báo 'gia hạn cược' một lần.
    """
    now = time.time() if now is None else now
    started = PROCESS_STARTED_AT if process_started is None \
        else process_started
    if room.get("restart_extended_at") == started:
        return 0.0
    old = float(room.get(field, 0) or 0)
    if not old:
        return 0.0
    opened = float(room.get("opened_at", 0) or 0) \
        or old - float(round_seconds)
    if opened >= started:
        return 0.0  # mở trong process này: reconnect không gia hạn
    boot = max(0.0, now - started)
    cap = now + max(float(round_seconds), float(min_left))
    new = min(max(old + boot, now + min_left), cap)
    room["opened_at"] = opened
    room["restart_extended_at"] = started
    added = new - old
    if added <= 0.5:
        store.put(coll, room["_id"], room)
        return 0.0
    room[field] = new
    room["restart_notice"] = True
    room["restart_notice_until"] = now + 12
    store.put(coll, room["_id"], room)
    return added


def restart_notice_text(room):
    """Dòng báo gia hạn gọn cho tin đếm ngược/board, '' nếu không."""
    if not room.get("restart_notice") or \
            time.time() > float(room.get("restart_notice_until", 0)):
        return ""
    left = max(0, int(float(room.get("deadline", 0)) - time.time()))
    return (f"Bot vừa restart, gia hạn cược còn {left} giây "
            f"(khóa <t:{int(float(room['deadline']))}:R>)")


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


@asynccontextmanager
async def claim_response(interaction):
    """Claim response đồng bộ trước mọi await (mở modal/báo khóa).

    Board casino vừa là view đã gửi vừa có mẫu persistent/DynamicItem
    cùng custom_id nên một cú bấm có thể dispatch hai callback song
    song: callback đầu claim + send_modal, callback hai thấy claim/
    is_done và dừng im lặng thay vì send_modal trùng ném
    InteractionResponded ("Tương tác này không thành công").
    Yield True cho callback được phép trả lời, False cho bản trùng.
    """
    key = id(interaction)
    if interaction.response.is_done() or key in _ACK_CLAIMS:
        yield False
        return
    _ACK_CLAIMS.add(key)
    try:
        yield True
    finally:
        _ACK_CLAIMS.discard(key)


async def reply_ephemeral(interaction, text):
    """Trả lời ephemeral đúng đường sau ack defer (followup) hoặc
    chưa ack (response). Modal submit ack trước rồi mới ghi store
    nên mọi kết quả/lỗi đi qua đây, không timeout im lặng."""
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=True)
    else:
        await interaction.response.send_message(text, ephemeral=True)


# Lệnh ẩn chủ bot chỉ nhận prefix iy, không thêm ly.
_LY_EXCLUDED = frozenset({"addmoney"})


def _joined_command_name(token: str, all_commands):
    """Token viết dính -> 'lệnh' hoặc 'nhóm lệnhcon', None nếu
    không khớp đúng tên/alias đã đăng ký."""
    if token in all_commands:
        return token
    for name, cmd in all_commands.items():
        subs = getattr(cmd, "all_commands", None)
        if subs and token.startswith(name):
            sub = token[len(name):]
            if sub in subs:
                return f"{name} {sub}"
    return None


def resolve_prefix_command(content, all_commands, *,
                           prefixes=("iy", "ly"), canonical="iy"):
    """Chuẩn hóa lệnh prefix iy/ly về dạng canonical '<iy> <lệnh>...'.

    Nhận cả dạng cách (``ly fish``) lẫn dính (``lyfish``), không
    phân biệt hoa thường, CHỈ khi phần sau prefix khớp đúng
    tên/alias lệnh đã đăng ký (dính: hoặc nhóm+lệnh con như
    ``lyfarmshop``). Chat thường ``ly hôn``/``lý do``/``lyric``
    không khớp nên trả None, không bị nuốt. Lệnh ẩn chủ bot
    không nhận prefix ly. Trả None nếu không phải lệnh prefix.
    """
    if not content or not all_commands:
        return None
    pattern = (r"(?i)^(" + "|".join(re.escape(p) for p in prefixes)
               + r")(\s+)?([a-z][a-z0-9-]*)(?=\s|$)")
    m = re.match(pattern, content)
    if not m:
        return None
    prefix = m.group(1).lower()
    spaced = bool(m.group(2))
    token = m.group(3).lower()
    if spaced:
        if token not in all_commands:
            return None
        joined = token
    else:
        joined = _joined_command_name(token, all_commands)
        if not joined:
            return None
    root = joined.split()[0]
    cmd = all_commands.get(root)
    if prefix == "ly" and cmd is not None \
            and getattr(cmd, "name", root) in _LY_EXCLUDED:
        return None
    return f"{canonical} {joined}" + content[m.end():]


class InkyContext(commands.Context):
    """Context lệnh: prefix `iy`/`ly` thì tin trả lời đầu tiên reply thẳng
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


async def send_room_summary(channel, room_message_id, content=None,
                            view=None, files=None):
    """Gửi tổng kết ván reply thẳng vào tin phòng cho dễ theo dõi.

    ``view`` là container Components V2 (không gửi kèm content được).
    ``fail_if_not_exists=True``: tin phòng bị xóa thì Discord báo lỗi,
    lúc đó gửi thường để tổng kết không bị mất. Không ping tác giả tin
    phòng (chính bot).
    """
    kwargs = {}
    if files:
        kwargs["files"] = list(files)
    if view is not None:
        kwargs["view"] = view
        content = None
    if room_message_id:
        guild = getattr(channel, "guild", None)
        reference = discord.MessageReference(
            message_id=int(room_message_id),
            channel_id=channel.id,
            guild_id=getattr(guild, "id", None),
            fail_if_not_exists=True)
        try:
            return await channel.send(content, reference=reference,
                                      mention_author=False, **kwargs)
        except discord.HTTPException:
            pass
    return await channel.send(content, **kwargs)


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
                  text: str | None = None, accent=None, rows=None,
                  image=None):
        """Dựng lại container: khối chữ + ảnh đính kèm (tên file
        hoặc list tên file, hiện qua MediaGallery
        attachment://<tên>) + separator + hàng nút."""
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
        if image:
            names = [image] if isinstance(image, str) else list(image)
            # Tên file đính kèm -> attachment://; URL http(s) (avatar/
            # banner Discord CDN) dùng thẳng. Components V2 cấm gửi
            # kèm embed nên ảnh ngoài phải đi qua MediaGallery này.
            children.append(discord.ui.MediaGallery(*[
                discord.MediaGalleryItem(
                    name if str(name).startswith(("http://", "https://"))
                    else f"attachment://{name}")
                for name in names]))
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


def _btn_emoji(text):
    """Chuỗi emoji custom -> PartialEmoji cho nút; rỗng/unicode -> giữ."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        return discord.PartialEmoji.from_str(text)
    except Exception:
        return None


_CASINO_COGS = {"taixiu": "Neko", "baucua": "Games",
                "xocdia": "Minigames"}


class CasinoNewButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_casino_new:(?P<kind>taixiu|baucua|xocdia)"):
    """Nút Mở ván mới dưới tổng kết casino, sống qua restart.

    Dispatch một đường qua DynamicItem; cog tương ứng tự giữ luật
    1 phòng/kênh + khóa mở phòng chống spam bấm đôi.
    """

    def __init__(self, kind, emoji=None):
        super().__init__(discord.ui.Button(
            label="Mở ván mới", style=discord.ButtonStyle.success,
            emoji=_btn_emoji(emoji),
            custom_id=f"inky_casino_new:{kind}"))
        self.kind = kind

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["kind"])

    async def callback(self, interaction):
        # Ack NGAY trước get_cog/check phòng/khóa mở phòng/ghi store:
        # trước đây _open_* check list_all 4 collection + chờ khóa
        # kênh rồi mới ack, bấm lúc bot bận/restart là quá 3 giây
        # "không phản hồi kịp thời". Ack False = dispatch trùng,
        # bản đầu đang xử lý, dừng để không mở hai ván.
        if not await ack_interaction(interaction):
            return
        cog = interaction.client.get_cog(_CASINO_COGS[self.kind])
        try:
            if cog is None:
                raise RuntimeError("Casino cog chưa sẵn sàng")
            await cog.casino_reopen(interaction, self.kind)
        except Exception as exc:
            print(f"[inky] Lỗi mở ván mới {self.kind}: "
                  f"{type(exc).__name__}: {exc}")
            try:
                if interaction.response.is_done():
                    await interaction.followup.send(
                        "Mở ván mới lỗi rồi, gõ lệnh mở phòng nhé.",
                        ephemeral=True)
                else:
                    await interaction.response.send_message(
                        "Mở ván mới lỗi rồi, gõ lệnh mở phòng nhé.",
                        ephemeral=True)
            except Exception:
                pass


class CasinoBalButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_casino_bal"):
    """Nút Số dư của tôi dưới tổng kết: ai bấm xem số dư của mình."""

    def __init__(self, emoji=None, label="Số dư của tôi"):
        super().__init__(discord.ui.Button(
            label=label,
            style=discord.ButtonStyle.secondary,
            emoji=_btn_emoji(emoji), custom_id="inky_casino_bal"))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(label=item.label if item is not None and item.label
                   else "Số dư của tôi")

    async def callback(self, interaction):
        if not await ack_interaction(interaction, ephemeral=True):
            return  # dispatch trùng: bản đầu đã trả số dư
        bot = interaction.client
        user = bot.store.user(interaction.user.id)
        neko = bot.get_cog("Neko")
        gold = neko.emoji.get("yan8_gold", interaction.guild) \
            if neko else ""
        bag = neko.emoji.get("yan12_bag", interaction.guild) \
            if neko else ""
        ticket = neko.emoji.get("yan12_ticket", interaction.guild) \
            if neko else ""
        tickets = int(user.get("ticket_neko",
                               user.get("tickets", 0)) or 0)
        await interaction.followup.send(
            f"{bag} {interaction.user.mention}, bạn hiện có "
            f"**{int(user.get('gold', 0) or 0):,} $** {gold} và "
            f"**{tickets:,}** {ticket} trong tài khoản của mình.",
            ephemeral=True)


_CASINO_DETAIL = {
    "taixiu": ("**Tài Xỉu — chi tiết**\n"
               "• Tài 11-18, Xỉu 3-10, Chẵn/Lẻ: thắng nhận x2 "
               "(lời 1:1). Bão 3/18 Tài/Xỉu đều thua.\n"
               "• Số cụ thể 3-18: thắng nhận x11 (lời 1:10).\n"
               "• Tối đa 250,000 $/cửa, cược nhiều cửa được, "
               "cùng cửa gộp lại. Khóa cược sau 45 giây."),
    "baucua": ("**Bầu Cua — chi tiết**\n"
               "• Trúng 1/2/3 con nhận lại cược + 1/2/3 lần "
               "tiền cược (x2/x3/x4).\n"
               "• Tối đa 250,000 $/con, cược nhiều con được. "
               "Khóa cược sau 30 giây."),
    "xocdia": ("**Xóc Đĩa — chi tiết**\n"
               "• Chẵn/Lẻ nhận x2 • 3 Đỏ/3 Trắng nhận x3 • "
               "4 Đỏ/4 Trắng nhận x15.\n"
               "• Tối đa 250,000 $/cửa. Khóa cược sau 30 giây."),
    "nhacai": ("**Tài Xỉu Nhà Cái — chi tiết**\n"
               "• Tài/Xỉu/Chẵn/Lẻ thắng nhận x2, số cụ thể x11; "
               "bão 3/18 Tài/Xỉu đều thua.\n"
               "• Cược bị quỹ nhà cái bảo chứng: vượt khả năng "
               "trả của quỹ sẽ bị từ chối, không trừ tiền."),
}


class CasinoDetailButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_casino_detail:(?P<kind>taixiu|baucua|"
                 r"xocdia|nhacai)"):
    """Nút Chi tiết board casino: tỉ lệ/lưu ý dài nằm ở ephemeral
    riêng, board chính chỉ 3-4 dòng. Ack trước mọi việc."""

    def __init__(self, kind, emoji=None, disabled=False):
        super().__init__(discord.ui.Button(
            label="Chi tiết", style=discord.ButtonStyle.secondary,
            emoji=_btn_emoji(emoji), disabled=disabled,
            custom_id=f"inky_casino_detail:{kind}"))
        self.kind = kind

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["kind"])

    async def callback(self, interaction):
        if not await ack_interaction(interaction, ephemeral=True):
            return
        await interaction.followup.send(
            _CASINO_DETAIL[self.kind], ephemeral=True)


CASINO_DYNAMIC_ITEMS = (CasinoNewButton, CasinoBalButton,
                        CasinoDetailButton)


def casino_summary_view(kind, board: discord.Embed, *,
                        new_emoji="", bag_emoji="") -> BoardView:
    """Container tổng kết casino: nội dung embed + 2 nút trong khung."""
    return BoardView(timeout=None).set_board(
        board, rows=[[CasinoNewButton(kind, emoji=new_emoji),
                      CasinoBalButton(emoji=bag_emoji)]])


def casino_rows(bets, labels):
    """Cược đã chốt -> hàng theo người: cược/nhận/lời + chi tiết cửa.

    ``net`` từng cược đã lưu lúc trả tiền (payout = cược + net) nên
    dựng lại được cả sau restart từ room cũ, không trả tiền lần nữa.
    """
    per_user = {}
    for bet in bets or []:
        amount = int(bet.get("amount", 0))
        net = int(bet.get("net", 0))
        row = per_user.setdefault(
            bet["user_id"],
            {"uid": bet["user_id"], "stake": 0, "payout": 0,
             "net": 0, "detail": []})
        row["stake"] += amount
        row["payout"] += amount + net
        row["net"] += net
        row["detail"].append((labels.get(bet["choice"],
                                         bet["choice"]),
                              amount, amount + net))
    return sorted(per_user.values(), key=lambda r: -r["net"])


def casino_summary_embed(*, title, result_line, rows, gold,
                         crown="", confetti="", cross="",
                         empty_text="Không ai cược ván này."):
    """Embed tổng kết chung 3 game casino (chuyển thành container).

    Thắng: mention + nhận/lời + từng cửa cược -> nhận. Thua gọn một
    dòng/người. Không ai cược / không ai thắng / thua hết đều có
    dòng riêng, không để mục trống.
    """
    winners = [r for r in rows if r["net"] > 0]
    losers = [r for r in rows if r["net"] < 0]
    draws = [r for r in rows if r["net"] == 0]
    accent = HONEY if winners else (
        ROSE if losers else discord.Color.from_rgb(127, 140, 141))
    e = discord.Embed(title=title, description=result_line,
                      color=accent)
    if not rows:
        e.add_field(name="Tổng kết", value=empty_text, inline=False)
        return e
    if winners:
        lines = []
        for r in winners:
            detail = " • ".join(
                f"{label} {amount:,} → {payout:,}"
                for label, amount, payout in r["detail"])
            lines.append(
                f"{crown} <@{r['uid']}> nhận **{r['payout']:,}** "
                f"{gold} (lời **+{r['net']:,}**)\n{detail}")
        head = f"{confetti} Người thắng" if confetti \
            else "Người thắng"
        e.add_field(name=head, value="\n".join(lines), inline=False)
    else:
        e.add_field(name="Người thắng",
                    value="Không ai thắng ván này.", inline=False)
    tail = []
    for r in losers:
        detail = " • ".join(f"{label} {amount:,}"
                             for label, amount, _p in r["detail"])
        tail.append(f"{cross} <@{r['uid']}> ({detail}) mất "
                    f"**{-r['net']:,}** {gold}")
    for r in draws:
        detail = " • ".join(f"{label} {amount:,}"
                             for label, amount, _p in r["detail"])
        tail.append(f"<@{r['uid']}> ({detail}) hòa vốn, nhận lại "
                    f"**{r['payout']:,}** {gold}")
    if tail:
        e.add_field(name="Thua / hòa", value="\n".join(tail),
                    inline=False)
    total_stake = sum(r["stake"] for r in rows)
    total_payout = sum(r["payout"] for r in rows)
    e.add_field(
        name="Tổng ván",
        value=f"Tổng cược **{total_stake:,}** {gold} • "
              f"Tổng trả **{total_payout:,}** {gold}",
        inline=False)
    return e


def board_kwargs(view: BoardView, files=None) -> dict:
    """Kwargs sửa tin thành bảng container, gỡ content/embed cũ.
    ``files`` (list discord.File) thay toàn bộ đính kèm của tin —
    board có ảnh MediaGallery phải truyền kèm file cùng tên."""
    kwargs = {"content": None, "embed": None, "view": view}
    if files is not None:
        kwargs["attachments"] = list(files)
    return kwargs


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
