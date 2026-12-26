"""Câu cá 320 loài: board container, nút persistent, animation tại chỗ.

Kết quả/mồi/tiền chốt + lưu store TRƯỚC animation phao; khóa theo
người dùng chống bấm đôi. Sự kiện cá vàng theo kênh lưu store
``fish_events`` (hết hạn 10 phút, người câu đầu nhận bonus).
"""
import asyncio
import io
import random
import time
import unicodedata

import discord
from discord.ext import commands

from . import fish_image as fimg
from . import fishing_data as fd, games_logic as gl, neko_logic as nk
from .common import BoardView, _btn_emoji, ack_interaction, board_kwargs

BLUE = discord.Color.from_rgb(56, 189, 248)
TEAL = discord.Color.from_rgb(45, 212, 191)
GOLD = discord.Color.from_rgb(250, 204, 21)
PINK = discord.Color.from_rgb(244, 114, 182)
PURPLE = discord.Color.from_rgb(167, 139, 250)
GREY = discord.Color.from_rgb(148, 163, 184)
RARITY_COLOR = {"thuong": TEAL, "hiem": BLUE, "sieu_hiem": PURPLE,
                "huyen_thoai": GOLD, "than_thoai": PINK}
PAGE = 8  # album 8 dòng/trang cho đỡ dày chữ


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn") \
        .replace("đ", "d")


def _query_token(query):
    """Query tìm loài -> token custom_id (không dấu, <=32 ký tự)."""
    import re as _re
    return _re.sub(r"[^a-z0-9]+", "_", _norm(query or "")) \
        .strip("_")[:32]


class FishButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r"inky_fish:(?P<uid>[0-9]+):(?P<action>[a-z]+)"
                          r":(?P<arg>[a-z0-9_-]*)"):
    def __init__(self, uid, action, label, style=None, emoji=None,
                 arg="", disabled=False):
        super().__init__(discord.ui.Button(
            label=label, emoji=_btn_emoji(emoji),
            style=style or discord.ButtonStyle.secondary,
            custom_id=f"inky_fish:{uid}:{action}:{arg}",
            disabled=disabled))
        self.uid, self.action, self.arg = int(uid), action, arg

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]), match["action"], item.label,
                   item.style, arg=match["arg"])

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Fishing")
        if cog:
            await cog.handle(interaction, self.uid, self.action, self.arg)


class FishSelect(discord.ui.DynamicItem[discord.ui.Select],
                 template=r"inky_fishsel:(?P<uid>[0-9]+):(?P<kind>[a-z]+)"):
    def __init__(self, uid, kind, placeholder, options):
        super().__init__(discord.ui.Select(
            placeholder=placeholder, options=options,
            custom_id=f"inky_fishsel:{uid}:{kind}"))
        self.uid, self.kind = int(uid), kind

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]), match["kind"], item.placeholder,
                   item.options)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Fishing")
        if cog:
            await cog.handle_select(interaction, self.uid, self.kind,
                                    self.item.values[0])


FISHING_DYNAMIC_ITEMS = (FishButton, FishSelect)



class _WaitInteraction:
    """Interaction tối thiểu để vòng câu liên tục tự thả câu tiếp
    (chỉ cần channel/message cũ để sửa board)."""

    def __init__(self, state):
        self.channel_id = int(state.get("channel_id") or 0)
        self.channel = None
        self.message = None
        if state.get("message_id"):
            from types import SimpleNamespace
            self.message = SimpleNamespace(
                id=int(state["message_id"]))


class Fishing(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self.rng = random.Random()
        self._locks: dict[int, asyncio.Lock] = {}
        # Khóa theo kênh cho cá vàng (claim nguyên tử, một người
        # nhận) và theo server cho giải tuần (chốt/cộng điểm).
        self._channel_locks: dict[int, asyncio.Lock] = {}
        self._guild_locks: dict[int, asyncio.Lock] = {}

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def fish_em(self, kind, guild=None):
        """Emoji riêng loài; chưa gắn xong thì emoji họ cùng hình dáng."""
        sp = fd.SPECIES[kind]
        got = self.em(sp["emoji"], guild)
        if got.startswith("<"):
            return got
        fam = self.em(fd.FAMILY_FALLBACK[sp["family"]], guild)
        if fam.startswith("<"):
            return fam
        big = any(k in sp["family"] for k in
                  ("shark", "whale", "orca", "stingray"))
        return self.em("yan5_shark" if big else "yan5_fish", guild)

    def gold(self, guild=None):
        return self.em("yan8_gold", guild)

    def _rod_icon(self, data=None, uid=None):
        """Icon yan35 cần ĐANG trang bị (không icon cần generic)."""
        if data is None:
            data = gl.fish_of(self._user(uid))
        return fd.RODS[data["rod"]]["emoji"]

    def _user(self, uid):
        return self.store.user(uid)

    def _save(self, user):
        self.store.save_user(user)

    def _btn(self, uid, action, label, guild, icon=None, arg="",
             style=None, disabled=False):
        return FishButton(uid, action, label, style,
                          self.em(icon, guild) if icon else None,
                          arg, disabled)

    # -- thẻ ảnh ---------------------------------------------------------
    def _card(self, fn, *args, **kwargs):
        """Render thẻ ảnh; lỗi/thiếu asset thì None -> board chữ
        thuần như cũ, không bao giờ vỡ board vì ảnh."""
        try:
            return fn(*args, **kwargs)
        except Exception:
            return None

    def _board(self, lines, accent, rows, card=None, short=None):
        """Board có thẻ ảnh: chữ rút gọn (tiêu đề + dòng phụ),
        ảnh qua MediaGallery + file đính kèm gắn trên view để mọi
        đường edit/send mang theo. Không thẻ: chữ đầy đủ như cũ."""
        if card:
            view = BoardView(timeout=None).set_board(
                text="\n".join(short or lines[:2]), accent=accent,
                rows=rows, image="fish.jpg")
            view.fish_file = discord.File(io.BytesIO(card),
                                          filename="fish.jpg")
            return view
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=accent, rows=rows)

    @staticmethod
    def _files(view):
        file = getattr(view, "fish_file", None)
        return [file] if file else []

    async def _send(self, ctx, view):
        file = getattr(view, "fish_file", None)
        if file:
            return await ctx.send(view=view, file=file)
        return await ctx.send(view=view)

    # -- board chính -----------------------------------------------------
    def home_view(self, member, guild=None, note=""):
        """Board chính gọn: tiêu đề + 3 dòng + nút icon. Cơ hội/EV/
        thời tiết/hướng dẫn nằm ở nút Chi tiết (ephemeral)."""
        user = self._user(member.id)
        data = gl.fish_of(user)
        level, _xp_in, _xp_need = gl.fish_level(int(data["xp"]))
        zone = fd.ZONES[data["zone"]]
        rod = fd.RODS[data["rod"]]
        bait = fd.BAITS[data["bait"]]
        bait_qty = int(data["baits"].get(data["bait"], 0))
        title = gl.fish_title(data)
        lines = [
            f"# {self.em(self._rod_icon(data), guild)} Câu Cá — "
            f"{zone['label']}",
            f"Cấp **{level}** • Album "
            f"**{len(data['collection'])}/320** • Túi "
            f"**{len(data['bag_items'])}/{gl.fish_bag_max(data)}**"
            + (f" • {self.em('yan21_trophy', guild)} {title}"
               if title else ""),
            f"{self.em(rod['emoji'], guild)} {rod['label']} • "
            f"{self.em(bait['emoji'], guild)} {bait['label']} "
            f"x{bait_qty} • "
            f"**{nk.gold_of(user):,} $** {self.gold(guild)}",
            f"Pity Siêu hiếm+ còn "
            f"**{max(0, fd.PITY_RARE - data['pity_rare'])}** lần • "
            f"Chuỗi x{data['combo']}",
        ]
        if int(data["caught"]) < 5:
            lines.append("Người mới: 5 lần đầu chắc có cá, "
                         "lần 5 cá Hiếm.")
        if note:
            lines.append(note)
        uid = member.id
        rows = [
            [self._btn(uid, "cast", "Câu ngay", guild, self._rod_icon(data),
                       style=discord.ButtonStyle.success),
             self._btn(uid, "zones", "Đổi khu", guild,
                       "yan28_ui_compass"),
             self._btn(uid, "bag", "Túi cá", guild, "yan28_ui_basket"),
             self._btn(uid, "album", "Album", guild,
                       "yan28_ui_star")],
            [self._btn(uid, "shop", "Shop", guild, "yan28_ui_bag"),
             self._btn(uid, "quest", "Nhiệm vụ", guild,
                        "yan28_ui_sparkles"),
             self._btn(uid, "freebait", "Mồi free", guild,
                        fd.BAITS[fd.FREE_BAIT]["emoji"]),
             self._btn(uid, "detail", "Chi tiết", guild,
                        "yan28_ui_hook")],
            [self._btn(uid, "top", "Top cá", guild, "yan28_ui_crown"),
             self._btn(uid, "bal", "Số dư", guild, "yan12_bag"),
             self._btn(uid, "more", "Thêm: nâng cấp, giải tuần",
                       guild, "yan28_ui_gem"),
             self._btn(uid, "wait", "Câu chờ cắn", guild,
                       "yan28_ui_hook",
                       style=discord.ButtonStyle.primary)],
        ]
        reps = [fd.SPECIES[k]["emoji"]
                for k in fd.zone_species(data["zone"])
                if fd.SPECIES[k]["variant"] == 0][:3]
        featured = data.get("featured")
        if featured in fd.SPECIES:
            reps = [fd.SPECIES[featured]["emoji"]] + reps[:2]
        card = self._card(
            fimg.home_card, data["zone"], zone["label"],
            zone["desc"], level, len(data["collection"]),
            len(data["bag_items"]), gl.fish_bag_max(data),
            rod["label"], rod["emoji"], bait["label"], bait_qty,
            nk.gold_of(user), max(0, fd.PITY_RARE - data["pity_rare"]),
            data["combo"], title, reps)
        short = [lines[0],
                 f"{self.em(rod['emoji'], guild)} {rod['label']} • "
                 f"{self.em(bait['emoji'], guild)} {bait['label']} "
                 f"x{bait_qty}",
                 f"Số dư **{nk.gold_of(user):,} $** "
                 f"{self.gold(guild)} • Pity Siêu hiếm+ còn "
                 f"**{max(0, fd.PITY_RARE - data['pity_rare'])}** "
                 f"lần • Chuỗi x{data['combo']}"]
        short += [note] if note else [
            "Bấm **Câu ngay** để thả câu, **Câu chờ cắn** để "
            "canh phao."]
        return self._board(lines, BLUE, rows, card, short)

    def detail_view(self, member, guild=None):
        """Chi tiết ephemeral: cơ hội/EV/thời tiết/còn thiếu/hướng dẫn."""
        user = self._user(member.id)
        data = gl.fish_of(user)
        zone = fd.ZONES[data["zone"]]
        rod = fd.RODS[data["rod"]]
        bait = fd.BAITS[data["bait"]]
        weather = gl.fishing_weather(time.time())
        ev = fd.expected_value(data["zone"], rod["rare"], bait["rare"])
        weights, total_w = zone["weights"], sum(zone["weights"])
        chance = " • ".join(
            f"{fd.RARITIES[i][1]} {weights[i] / total_w * 100:.1f}%"
            for i in range(5) if weights[i] / total_w >= 0.001)
        missing = [k for k in fd.zone_species(data["zone"])
                   if k not in data["collection"]]
        lines = [
            f"# {self.em('yan28_ui_hook', guild)} Chi Tiết Câu Cá",
            f"**{zone['label']}:** {zone['desc']}",
            f"Cơ hội: {chance}",
            f"Ước tính ~**{ev:.0f} $**/lần trước tiền mồi • "
            f"Thời tiết **{weather['label']}**"
            f"{' (cá hiếm dễ cắn)' if weather['rare'] > 1 else ''}",
            f"Cần {rod['label']}: hiếm x{rod['rare']}, chờ "
            f"{rod['cd']}s • Mồi {bait['label']}: {bait['price']} $"
            f"/cái, hiếm x{bait['rare']}",
        ]
        if missing:
            k = missing[0]
            lines.append(
                f"Khu này còn thiếu {len(missing)} loài, vd "
                f"{self.fish_em(k, guild)} **{fd.SPECIES[k]['label']}**")
        title = gl.fish_title(data)
        lines += [
            f"Pity Siêu hiếm+ còn "
            f"**{max(0, fd.PITY_RARE - data['pity_rare'])}** lần • "
            f"Pity Huyền thoại+ còn "
            f"**{max(0, fd.PITY_LEGEND - data['pity_legend'])}** lần"
            + (f" • Danh hiệu: **{title}**" if title else ""),
            "**Câu chờ cắn** (nút trên board): thả câu canh phao, "
            "cá cắn bấm Giật cần trong 4 giây; hụt không mất mồi. "
            "Bật Câu liên tục bot tự thả tiếp.",
            "**Cách chơi:** Câu ngay tốn 1 mồi. Cá Thường/Hiếm tự "
            "bán, cá quý vào Túi cá (Khóa cá quý để không bán nhầm).",
            "Người mới tặng cần tre + 20 mồi, 5 lần đầu chắc có cá. "
            "Hết mồi bấm Mồi free (10/giờ) hoặc Shop.",
            "Lên cấp mở Sông Quê → Bờ Biển → Biển Sâu → Đảo Thần "
            "Thoại. SHINY bán x5.",
            f"{self.em('yan28_ui_gem', guild)} **Vảy ngọc** "
            f"(đang có **{int(data.get('scales', 0)):,}**): tiền "
            "riêng của câu cá, dùng nâng cấp túi/bùa, không đổi "
            "ra $ được. Lấy vảy bằng thả cá trong Túi cá.",
            f"{self.em('yan19_chest', guild)} Câu cá thỉnh thoảng "
            "vớt được **rương kho báu**: vảy ngọc + ít $ + có khi "
            "kèm gói mồi. Cá **đột biến** là cá đặc biệt, bán đắt "
            "gấp 3-5 lần.",
            f"{self.em('yan21_trophy', guild)} **Giải tuần:** câu "
            "trong server là tự có điểm, cá càng hiếm điểm càng "
            "cao (vd cá Hiếm 3 điểm, Huyền thoại 40 điểm). Cuối "
            "tuần hạng 1/2/3 nhận 25.000/15.000/10.000 $.",
            f"Cá đang mùa tuần này: họ **{gl.seasonal_fish(time.time())['label']}** "
            f"ở **{gl.seasonal_fish(time.time())['zone_label']}** — "
            "câu ở đó dễ gặp họ cá này hơn, điểm giải tuần của "
            "chúng nhân đôi.",
            "Album đủ 25/50/100… loài được thưởng $ + danh hiệu "
            "câu cá. Lệnh: `iyfish` • `iyfish album <tên>` • "
            "`iyfish bag`",
        ]
        rows = [[self._btn(member.id, "cast", "Câu ngay", guild,
                           self._rod_icon(data),
                           style=discord.ButtonStyle.success),
                 self._btn(member.id, "home", "Board câu", guild,
                           "yan28_ui_wave")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=BLUE, rows=rows)

    def _event(self, interaction_channel=None):
        return None

    # -- các board phụ ----------------------------------------------------
    def zones_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        lines = [f"# {self.em('yan28_ui_compass', guild)} Chọn Khu Câu"]
        options = []
        for key in fd.ZONE_ORDER:
            info = fd.ZONES[key]
            unlocked, why = gl.zone_unlocked(data, key)
            count = len(fd.zone_species(key))
            owned = sum(1 for k in fd.zone_species(key)
                        if k in data["collection"])
            mark = self.em("yan10_tick" if unlocked else "yan10_cross",
                           guild)
            lines.append(
                f"{mark} **{info['label']}** — đã có {owned}/{count}"
                + ("" if unlocked else f" • {why}"))
            options.append(discord.SelectOption(
                label=info["label"] + ("" if unlocked else " (chưa mở)"),
                value=key,
                emoji=_btn_emoji(self.em(
                    "yan10_tick" if unlocked else "yan10_cross",
                    guild)),
                description=f"{count} loài • cấp {info['level']} • "
                            f"{info['caught']} lần câu"))
        if note:
            lines.append(note)
        uid = member.id
        rows = [[FishSelect(uid, "zone", "Chọn khu câu", options)],
                [self._btn(uid, "home", "Về board câu", guild,
                           self._rod_icon(data),
                           style=discord.ButtonStyle.primary)]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=TEAL, rows=rows)

    def bag_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        items = sorted(data["bag_items"], key=lambda i: -i["value"])
        lines = [f"# {self.em('yan28_ui_basket', guild)} Túi Cá "
                 f"({len(items)}/{gl.fish_bag_max(data)})"]
        if not items:
            lines.append("Túi trống — cá quý sẽ vào đây.")
        for item in items[:8]:
            sp = fd.SPECIES[item["kind"]]
            lock = " • đã khóa" if item["kind"] in data["locked"] else ""
            shiny = " • SHINY x5" if item.get("shiny") else ""
            mut = item.get("mutation")
            mut_text = (f" • {self.em(fd.MUTATIONS[mut][2], guild)} "
                        f"đột biến {fd.MUTATIONS[mut][0]} "
                        f"x{fd.MUTATIONS[mut][1]}"
                        if mut in fd.MUTATIONS else "")
            lines.append(
                f"{self.fish_em(item['kind'], guild)} "
                f"**{sp['label']}** [{fd.RARITY_LABEL[sp['rarity']]}] "
                f"{item['cm']:.0f}cm • **{item['value']:,} $** "
                f"{self.gold(guild)}{shiny}{mut_text}{lock}")
        if len(items) > 8:
            lines.append(f"…và {len(items) - 8} con nữa.")
        total = sum(i["value"] for i in items
                    if i["kind"] not in data["locked"])
        tier = data.get("autosell_tier", "all")
        tier_label = {"all": "tất cả", "thuong": "Thường",
                      "hiem": "Thường+Hiếm",
                      "sieu_hiem": "tới Siêu hiếm"}.get(tier, tier)
        lines.append(
            f"Bán được ngay: **{total:,} $** {self.gold(guild)} • "
            f"Tự bán: **{tier_label}**"
            f"{'' if data.get('autosell') else ' (đang tắt)'} • "
            f"{self.em('yan28_ui_gem', guild)} Vảy ngọc: "
            f"**{int(data.get('scales', 0)):,}**")
        if note:
            lines.append(note)
        uid = member.id
        rows = [
            [self._btn(uid, "sellall", "Bán hết (né khóa)", guild,
                       "yan28_ui_coin",
                       style=discord.ButtonStyle.success),
             self._btn(uid, "autosell", "Đổi tự bán", guild,
                       "yan28_ui_sparkles"),
             self._btn(uid, "lockall", "Khóa cá quý", guild,
                       "yan28_ui_gem")],
            [self._btn(uid, "cast", "Câu ngay", guild, self._rod_icon(data)),
             self._btn(uid, "home", "Về board câu", guild,
                       "yan28_ui_wave"),
             self._btn(uid, "release", "Thả cá lấy vảy ngọc", guild,
                       "yan28_ui_gem")],
        ]
        cells = []
        for item in items[:8]:
            sp = fd.SPECIES[item["kind"]]
            badge = ("SHINY" if item.get("shiny") else
                     "Đột biến" if item.get("mutation") else
                     "Đã khóa" if item["kind"] in data["locked"]
                     else "")
            cells.append({
                "emoji": sp["emoji"], "name": sp["label"],
                "sub": f"{item['cm']:.0f}cm • {item['value']:,} $",
                "badge": badge})
        card = self._card(fimg.bag_card, data["zone"], cells,
                          total, int(data.get("scales", 0)),
                          gl.fish_bag_max(data))
        short = [lines[0], lines[-2] if note else lines[-1]]
        if note:
            short.append(note)
        return self._board(lines, TEAL, rows, card, short)

    # -- tính năng mới: board phụ (không đụng nút/board cũ) -------------
    def _upgrade_effect(self, key, level):
        """Mô tả hiệu quả nâng cấp ở cấp cho trước, nói đời thường."""
        if key == "bag":
            return f"túi chứa {fd.BAG_MAX + 10 * level} ô"
        if key == "luck":
            return f"cá hiếm +{3 * level}%"
        return f"SHINY dễ ra hơn +{10 * level}%"

    def more_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        lines = [
            f"# {self.em('yan28_ui_gem', guild)} Thêm Cho Câu Cá",
            f"{self.em('yan28_ui_gem', guild)} Vảy ngọc đang có: "
            f"**{int(data.get('scales', 0)):,}** — tiền riêng của "
            "câu cá, dùng nâng cấp túi/bùa, không đổi ra $ được.",
            "Câu cá thỉnh thoảng vớt được rương kho báu (vảy ngọc "
            "+ ít $), cá đột biến bán đắt gấp 3-5 lần.",
            f"Cá đang mùa tuần này: họ "
            f"**{gl.seasonal_fish(time.time())['label']}** ở "
            f"**{gl.seasonal_fish(time.time())['zone_label']}** "
            "(điểm giải tuần nhân đôi).",
        ]
        if note:
            lines.append(note)
        uid = member.id
        rows = [
            [self._btn(uid, "upgrade", "Nâng cấp bằng vảy ngọc",
                       guild, "yan28_ui_gem",
                       style=discord.ButtonStyle.success),
             self._btn(uid, "weekly", "Giải tuần này", guild,
                       "yan21_trophy")],
            [self._btn(uid, "release", "Thả cá lấy vảy ngọc", guild,
                       "yan28_ui_wave"),
             self._btn(uid, "home", "Về board câu", guild,
                       self._rod_icon(data))],
        ]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PURPLE, rows=rows)

    def upgrade_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        have = int(data.get("scales", 0))
        lines = [
            f"# {self.em('yan28_ui_gem', guild)} Nâng Cấp Bằng "
            "Vảy Ngọc",
            f"Đang có **{have:,} vảy ngọc**. Nâng cấp là vĩnh "
            "viễn, mua xong không mất khi câu.",
        ]
        buttons = []
        for key, info in fd.UPGRADES.items():
            level = int(data["upgrades"].get(key, 0))
            top = len(info["prices"])
            if level >= top:
                lines.append(
                    f"{self.em(info['icon'], guild)} "
                    f"**{info['label']}** cấp {level}/{top} — "
                    f"{self._upgrade_effect(key, level)} (tối đa)")
                label, disabled = f"{info['label']} đã tối đa", True
            else:
                price = info["prices"][level]
                lines.append(
                    f"{self.em(info['icon'], guild)} "
                    f"**{info['label']}** cấp {level}/{top} — "
                    f"{self._upgrade_effect(key, level)} → lên cấp "
                    f"{level + 1}: "
                    f"{self._upgrade_effect(key, level + 1)}, giá "
                    f"**{price:,} vảy**"
                    + ("" if have >= price
                       else f" (thiếu {price - have:,})"))
                label = f"Lên {info['label']} cấp {level + 1}"
                disabled = have < price
            buttons.append(self._btn(
                member.id, "upgradeconfirm", label, guild,
                info["icon"], arg=key, disabled=disabled,
                style=discord.ButtonStyle.success))
        if note:
            lines.append(note)
        rows = [buttons,
                [self._btn(member.id, "release",
                           "Thả cá lấy vảy ngọc", guild,
                           "yan28_ui_wave"),
                 self._btn(member.id, "home", "Về board câu", guild,
                           self._rod_icon(data))]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PURPLE, rows=rows)

    def upgrade_confirm_view(self, member, guild, key):
        user = self._user(member.id)
        data = gl.fish_of(user)
        info = fd.UPGRADES[key]
        level = int(data["upgrades"].get(key, 0))
        have = int(data.get("scales", 0))
        if level >= len(info["prices"]):
            return self.upgrade_view(
                member, guild, f"{info['label']} đã cấp tối đa rồi.")
        price = info["prices"][level]
        lines = [
            f"# {self.em(info['icon'], guild)} Mua {info['label']} "
            f"cấp {level + 1}?",
            f"Hiệu quả: {self._upgrade_effect(key, level)} → "
            f"**{self._upgrade_effect(key, level + 1)}** (vĩnh viễn)",
            f"Giá **{price:,} vảy ngọc** • đang có {have:,} → "
            f"còn lại **{have - price:,}** sau khi mua",
        ]
        if have < price:
            lines.append(f"Thiếu **{price - have:,} vảy** nữa. "
                         "Thả cá trong Túi cá để lấy thêm nhé.")
        rows = [[
            self._btn(member.id, "upgradedo",
                      f"Mua ngay • {price:,} vảy", guild,
                      info["icon"], arg=key,
                      style=discord.ButtonStyle.success,
                      disabled=have < price),
            self._btn(member.id, "upgrade", "Hủy", guild,
                      "yan10_cross")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PURPLE, rows=rows)

    def release_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        common_n, common_s = gl.release_preview(data, "common")
        all_n, all_s = gl.release_preview(data, "all")
        lines = [
            f"# {self.em('yan28_ui_gem', guild)} Thả Cá Lấy "
            "Vảy Ngọc",
            f"Đang có **{int(data.get('scales', 0)):,} vảy ngọc** "
            "— tiền riêng của câu cá để nâng cấp túi/bùa, không "
            "đổi ra $ được.",
            f"Thả cá Thường+Hiếm: **{common_n} con** → nhận "
            f"**{common_s:,} vảy** (cá quý giữ lại)",
            f"Thả hết trừ cá khóa: **{all_n} con** → nhận "
            f"**{all_s:,} vảy** (cá khóa luôn được giữ)",
            "Cá bậc càng cao vảy càng nhiều, cá SHINY gấp 3 vảy.",
        ]
        if note:
            lines.append(note)
        uid = member.id
        rows = [
            [self._btn(uid, "releaseconfirm",
                       "Thả Thường+Hiếm", guild, "yan28_ui_wave",
                       arg="common", disabled=common_n == 0),
             self._btn(uid, "releaseconfirm",
                       "Thả hết trừ cá khóa", guild,
                       "yan28_ui_gem", arg="all",
                       disabled=all_n == 0)],
            [self._btn(uid, "bag", "Về Túi cá", guild,
                       "yan28_ui_basket"),
             self._btn(uid, "home", "Về board câu", guild,
                       self._rod_icon(data))],
        ]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=TEAL, rows=rows)

    def release_confirm_view(self, member, guild, mode):
        user = self._user(member.id)
        data = gl.fish_of(user)
        count, scales = gl.release_preview(data, mode)
        have = int(data.get("scales", 0))
        what = ("cá Thường+Hiếm" if mode == "common"
                else "mọi cá trừ cá khóa")
        lines = [
            f"# {self.em('yan28_ui_gem', guild)} Thả {count} con "
            f"{what}?",
            f"Nhận **{scales:,} vảy ngọc**: đang có {have:,} → "
            f"thành **{have + scales:,}**",
            f"Túi cá còn lại **{len(data['bag_items']) - count} "
            "con**. Cá đã thả không lấy lại được.",
        ]
        rows = [[
            self._btn(member.id, "releasedo",
                      f"Thả ngay, nhận {scales:,} vảy", guild,
                      "yan28_ui_gem", arg=mode,
                      style=discord.ButtonStyle.success,
                      disabled=count == 0),
            self._btn(member.id, "release", "Hủy", guild,
                      "yan10_cross")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=TEAL, rows=rows)

    def _weekly_doc(self, guild_id, week):
        return self.store.get("fish_weekly",
                              f"{guild_id}:{week}") or {
            "guild": str(guild_id), "week": week, "scores": {},
            "settled": False, "winners": []}

    def _settle_old_weeks(self, guild_id, now):
        """Chốt mọi tuần cũ chưa chốt của server, trả thưởng đúng
        một lần. Trả list dòng thông báo cho người kích hoạt."""
        current = gl.fish_week_key(now)
        notes = []
        for doc in self.store.list_all("fish_weekly"):
            if str(doc.get("guild")) != str(guild_id):
                continue
            if doc.get("week", "") >= current or doc.get("settled"):
                continue
            winners = gl.weekly_settle(doc)
            self.store.put("fish_weekly", doc["_id"], doc)
            for uid, rank, prize, points in winners:
                winner = self._user(int(uid))
                nk.add_gold(winner, prize)
                self._save(winner)
                notes.append(
                    f"Giải tuần {doc['week']} đã chốt: hạng {rank} "
                    f"<@{uid}> nhận **{prize:,} $** "
                    f"({points:,} điểm)")
        return notes

    def weekly_view(self, member, guild=None, note=""):
        uid = member.id
        if guild is None:
            lines = [
                f"# {self.em('yan21_trophy', guild)} Giải Câu Cá "
                "Tuần",
                "Giải tuần tính riêng từng server: câu cá trong "
                "server là tự có điểm. Vào server câu để tranh "
                "hạng nhé.",
                "Hạng 1/2/3 mỗi tuần nhận 25.000/15.000/10.000 $.",
            ]
            rows = [[self._btn(uid, "home", "Về board câu", guild,
                               self._rod_icon(uid=uid))]]
            return BoardView(timeout=None).set_board(
                text="\n".join(lines), accent=GOLD, rows=rows)
        now = time.time()
        week = gl.fish_week_key(now)
        doc = self._weekly_doc(guild.id, week)
        ranking = gl.weekly_ranking(doc)
        lines = [
            f"# {self.em('yan21_trophy', guild)} Giải Câu Cá Tuần "
            f"Này ({guild.name})",
            "Câu trong server này là tự có điểm: cá Thường 1, "
            "Hiếm 3, Siêu hiếm 10, Huyền thoại 40, Thần thoại "
            "150 điểm, cá to/SHINY/đột biến điểm cao hơn.",
        ]
        medals = ["yan31_medal1", "yan31_medal2", "yan31_medal3"]
        for i, (wuid, points, casts) in enumerate(ranking[:10], 1):
            name = f"Người chơi #{str(wuid)[-4:]}"
            m = guild.get_member(int(wuid))
            if m:
                name = m.display_name
            icon = self.em(medals[i - 1], guild) if i <= 3 else ""
            lines.append(f"{icon} **{i}.** {name} — "
                         f"**{points:,} điểm** ({casts} lượt câu)")
        if not ranking:
            lines.append("Chưa ai có điểm tuần này — câu một "
                         "lượt là lên bảng ngay.")
        mine = next((i for i, r in enumerate(ranking, 1)
                     if str(r[0]) == str(uid)), None)
        if mine:
            lines.append(
                f"Cậu đang **hạng {mine}** với "
                f"**{ranking[mine - 1][1]:,} điểm**.")
        else:
            lines.append("Cậu chưa có điểm tuần này.")
        lines.append("Cuối tuần (hết Chủ nhật) hạng 1/2/3 nhận "
                     "**25.000/15.000/10.000 $**.")
        if note:
            lines.append(note)
        rows = [[self._btn(uid, "cast", "Câu ngay", guild,
                           self._rod_icon(uid=uid),
                           style=discord.ButtonStyle.success),
                 self._btn(uid, "home", "Về board câu", guild,
                           "yan28_ui_wave")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=rows)

    def album_view(self, member, guild=None, page=0, rarity="all",
                   query=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        keys = list(fd.SPECIES)
        if rarity != "all":
            keys = [k for k in keys if fd.SPECIES[k]["rarity"] == rarity]
        if query:
            q = _norm(query)
            keys = [k for k in keys
                    if q in _norm(fd.SPECIES[k]["label"]) or q in k]
        pages = max(1, (len(keys) + PAGE - 1) // PAGE)
        page = max(0, min(page, pages - 1))
        chunk = keys[page * PAGE:(page + 1) * PAGE]
        lines = [f"# {self.em('yan28_ui_star', guild)} Album Cá "
                 f"{len(data['collection'])}/320 loài"]
        if query:
            lines.append(f"Tìm: **{query}** — {len(keys)} kết quả")
        for k in chunk:
            sp = fd.SPECIES[k]
            got = int(data["collection"].get(k, 0))
            rec = data["records"].get(k)
            rec_text = f" • kỷ lục {rec['cm']:.0f}cm" if rec else ""
            if rec and rec.get("mutation") in fd.MUTATIONS:
                mut = rec["mutation"]
                rec_text += (f" • {self.em(fd.MUTATIONS[mut][2], guild)}"
                             f" đột biến {fd.MUTATIONS[mut][0]}")
            state = f"x{got}" if got else "chưa có"
            lines.append(
                f"{self.fish_em(k, guild)} **{sp['label']}** "
                f"[{fd.RARITY_LABEL[sp['rarity']]}] {state} • "
                f"~{sp['sell']:,} $ {self.gold(guild)}{rec_text}")
        lines.append(f"Trang {page + 1}/{pages}")
        uid = member.id
        options = [discord.SelectOption(
            label="Tất cả bậc", value="all",
            emoji=_btn_emoji(self.em("yan28_ui_star", guild)),
            description="320 loài mọi bậc")]
        options += [discord.SelectOption(
            label=label, value=key,
            emoji=_btn_emoji(self.em("yan28_ui_sparkles", guild)),
            description=f"Chỉ cá bậc {label}")
                    for key, _l, *_ in [(r[0], r[1]) for r in fd.RARITIES]
                    for label in [_l]]
        feature_opts = [
            discord.SelectOption(
                label=fd.SPECIES[k]["label"][:100], value=k,
                emoji=_btn_emoji(self.fish_em(k, guild)),
                description=f"{fd.RARITY_LABEL[fd.SPECIES[k]['rarity']]}"
                            f" • ~{fd.SPECIES[k]['sell']:,} $ • "
                            "trưng bày iyme")
            for k in chunk if k in data["collection"]][:25]
        rows = [[FishSelect(uid, "rarity", "Lọc theo bậc", options)]]
        if feature_opts:
            rows.append([FishSelect(uid, "feature",
                                    "Chọn cá trưng bày (iyme)",
                                    feature_opts)])
        rows.append([
            self._btn(uid, "albumprev", "Trước", guild, "yan28_ui_compass",
                      arg=f"{rarity}-{max(0, page - 1)}"
                      + (f"-{_query_token(query)}"
                         if _query_token(query) else ""),
                      disabled=page <= 0),
            self._btn(uid, "albumnext", "Sau", guild, "yan28_ui_wave",
                      arg=f"{rarity}-{min(pages - 1, page + 1)}"
                      + (f"-{_query_token(query)}"
                         if _query_token(query) else ""),
                      disabled=page >= pages - 1),
            self._btn(uid, "home", "Về board câu", guild,
                      self._rod_icon(data))])
        cells = []
        for k in chunk:
            sp = fd.SPECIES[k]
            got = int(data["collection"].get(k, 0))
            cells.append({
                "emoji": sp["emoji"], "name": sp["label"],
                "sub": (f"{fd.RARITY_LABEL[sp['rarity']]} • "
                        f"~{sp['sell']:,} $ • x{got}"
                        if got else
                        f"{fd.RARITY_LABEL[sp['rarity']]} • "
                        f"~{sp['sell']:,} $ • chưa có"),
                "dim": not got})
        card = self._card(fimg.album_card, data["zone"],
                          len(data["collection"]), cells,
                          page + 1, pages)
        short = [lines[0], f"Trang {page + 1}/{pages} — lọc bậc "
                           "hoặc chọn cá trưng bày ở menu dưới."]
        return self._board(lines, PURPLE, rows, card, short)

    def shop_view(self, member, guild=None, note=""):
        """Shop cần/mồi: list gọn để nhìn + 1 select kiểu help
        'Chọn món muốn mua' (cần/mồi/mồi miễn phí), chọn xong
        qua board xác nhận Mua ngay/Hủy, không lưới nút dài."""
        user = self._user(member.id)
        data = gl.fish_of(user)
        lines = [f"# {self.em('yan28_ui_bag', guild)} Shop Cần & Mồi",
                 f"Số dư **{nk.gold_of(user):,} $** {self.gold(guild)}",
                 "**Cần câu** — chọn ở menu dưới để mua/dùng:"]
        options = []
        for key, rod in fd.RODS.items():
            price_text = f"{rod['price']:,} $" + (
                f" + {rod['scales']:,} vảy ngọc"
                if rod.get("scales") else "")
            state = ("đang dùng" if data["rod"] == key else
                     "đã có" if key in data["rods"] else price_text)
            effect = (f" • {rod['desc']}"
                      if rod.get("effect") else "")
            lines.append(f"{self.em(rod['emoji'], guild)} "
                         f"**{rod['label']}** — {state} • hiếm "
                         f"x{rod['rare']} • chờ {rod['cd']}s{effect}")
            # Giá chỉ một lần: chưa có thì state đã là giá, đã có/
            # đang dùng thì state là trạng thái, không lặp giá.
            desc = (f"{state} • hiếm x{rod['rare']} • "
                    f"chờ {rod['cd']}s")
            options.append(discord.SelectOption(
                label=rod["label"][:100], value=f"rod:{key}",
                emoji=_btn_emoji(self.em(rod["emoji"], guild)),
                description=f"Cần câu • {desc}"[:100]))
        lines.append("**Mồi câu** — mua x10, dùng luôn:")
        for key, bait in fd.BAITS.items():
            qty = int(data["baits"].get(key, 0))
            lines.append(f"{self.em(bait['emoji'], guild)} "
                         f"**{bait['label']}** x{qty} — "
                         f"{bait['price']} $/cái • hiếm x{bait['rare']}")
            options.append(discord.SelectOption(
                label=f"{bait['label']} x10"[:100],
                value=f"bait:{key}",
                emoji=_btn_emoji(self.em(bait["emoji"], guild)),
                description=f"Mồi câu • {bait['price'] * 10:,} $ "
                            f"• kho x{qty} • hiếm x{bait['rare']}"
                            [:100]))
        options.append(discord.SelectOption(
            label="Mồi miễn phí", value="free:",
            emoji=_btn_emoji(self.em(
                fd.BAITS[fd.FREE_BAIT]["emoji"], guild)),
            description=f"Mồi câu • 0 $ • nhận "
                        f"{fd.FREE_BAIT_QTY} mồi thường, hồi "
                        f"{fd.FREE_BAIT_CD // 3600} giờ"[:100]))
        if note:
            lines.append(note)
        uid = member.id
        rows = [[FishSelect(uid, "shopbuy", "Chọn món muốn mua",
                            options)],
                [self._btn(uid, "home", "Về board câu", guild,
                           self._rod_icon(data),
                           style=discord.ButtonStyle.primary)]]
        cells = []
        for key, rod in fd.RODS.items():
            price_text = f"{rod['price']:,} $" + (
                f" + {rod['scales']} vảy" if rod.get("scales")
                else "")
            cells.append({
                "emoji": rod["emoji"], "name": rod["label"],
                "sub": ("đang dùng" if data["rod"] == key else
                        "đã có" if key in data["rods"]
                        else price_text),
                "badge": "Đang dùng" if data["rod"] == key else ""})
        card = self._card(fimg.shop_card, data["zone"],
                          nk.gold_of(user), cells)
        bait_line = " • ".join(
            f"{b['label']} x{int(data['baits'].get(k, 0))}"
            for k, b in fd.BAITS.items())
        short = [lines[0],
                 f"Số dư **{nk.gold_of(user):,} $** "
                 f"{self.gold(guild)} — **Cần câu** xem trong "
                 "thẻ trên, chọn món ở menu dưới để mua/dùng.",
                 f"**Mồi câu** trong kho: {bait_line}"]
        if note:
            short.append(note)
        return self._board(lines, GOLD, rows, card, short)

    def shop_confirm_view(self, member, guild, kind, key):
        """Xác nhận mua cần/mồi: giá + số dư, Mua ngay/Hủy.
        Cần đã có thì nút thành Dùng cần này, đang dùng/thiếu $
        thì khóa nút và ghi rõ lý do."""
        user = self._user(member.id)
        data = gl.fish_of(user)
        uid = member.id
        balance = nk.gold_of(user)
        if kind == "rod":
            rod = fd.RODS[key]
            owned = key in data["rods"]
            using = data["rod"] == key
            price = 0 if owned else rod["price"]
            scales_price = 0 if owned else int(rod.get("scales", 0))
            have_scales = int(data.get("scales", 0))
            price_text = f"**{price:,} $** {self.gold(guild)}" + (
                f" + **{scales_price:,} vảy ngọc** "
                f"(đang có {have_scales:,})" if scales_price else "")
            lines = [f"# {self.em(rod['emoji'], guild)} "
                     f"{rod['label']}",
                     f"Giá {price_text} • "
                     f"số dư **{balance:,} $**"
                     + (" • đang dùng" if using else
                        " • đã có" if owned else ""),
                     f"Hiếm x{rod['rare']} • chờ {rod['cd']}s. "
                     f"{rod['desc']}"]
            label = ("Đang dùng" if using else
                     "Dùng cần này" if owned else
                     f"Mua ngay • {price:,} $")
            main = self._btn(uid, "buyrod", label, guild,
                             rod["emoji"], arg=key,
                             style=discord.ButtonStyle.success,
                             disabled=using or balance < price
                             or have_scales < scales_price)
        elif kind == "bait":
            bait = fd.BAITS[key]
            price = bait["price"] * 10
            qty = int(data["baits"].get(key, 0))
            lines = [f"# {self.em(bait['emoji'], guild)} "
                     f"{bait['label']} x10",
                     f"Giá **{price:,} $** {self.gold(guild)} • "
                     f"số dư **{balance:,} $** • kho x{qty}",
                     f"Hiếm x{bait['rare']}. {bait['desc']} "
                     "Mua xong dùng luôn."]
            main = self._btn(uid, "buybait",
                             f"Mua ngay • {price:,} $", guild,
                             bait["emoji"], arg=key,
                             style=discord.ButtonStyle.success,
                             disabled=balance < price)
        else:
            price = 0
            lines = [f"# {self.em(fd.BAITS[fd.FREE_BAIT]['emoji'], guild)} "
                     "Mồi miễn phí",
                     f"Nhận **{fd.FREE_BAIT_QTY} mồi thường** • "
                     f"0 $ • hồi {fd.FREE_BAIT_CD // 3600} giờ/lần"]
            main = self._btn(uid, "freebaitshop", "Nhận mồi", guild,
                             fd.BAITS[fd.FREE_BAIT]["emoji"],
                             style=discord.ButtonStyle.success)
        if price and balance < price:
            lines.append(f"Thiếu **{price - balance:,} $** nữa mới "
                         "mua được.")
        if kind == "rod" and scales_price > have_scales:
            lines.append(
                f"Thiếu **{scales_price - have_scales:,} vảy ngọc** "
                "nữa — thả cá trong Túi cá để lấy thêm nhé.")
        rows = [[main,
                 self._btn(uid, "shop", "Hủy", guild, "yan10_cross")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=rows)

    def quest_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        items = gl.fish_quests(data, time.time())
        self._save(user)
        lines = [f"# {self.em('yan28_ui_sparkles', guild)} "
                 f"Nhiệm Vụ Câu Cá",
                 "**Nhiệm vụ ngày** (thưởng $):"]
        buttons = []
        for i, q in enumerate(items):
            state = ("đã nhận" if q["claimed"] else
                     "xong — bấm nhận" if q["progress"] >= q["target"]
                     else f"{q['progress']}/{q['target']}")
            lines.append(f"**{i + 1}. {q['label']}** — {state} • "
                         f"thưởng **{q['reward']:,} $** {self.gold(guild)}")
            buttons.append(self._btn(
                member.id, "claimquest", f"Nhận {i + 1}", guild,
                "yan28_ui_sparkles",
                arg=str(i), disabled=q["claimed"]
                or q["progress"] < q["target"],
                style=discord.ButtonStyle.success))
        weekly = gl.fish_weekly_quests(data, time.time())
        self._save(user)
        lines.append("**Nhiệm vụ tuần** (thưởng vảy ngọc, reset "
                     "thứ Hai):")
        wbuttons = []
        for i, q in enumerate(weekly):
            state = ("đã nhận" if q["claimed"] else
                     "xong — bấm nhận" if q["progress"] >= q["target"]
                     else f"{q['progress']}/{q['target']}")
            lines.append(
                f"**Tuần {i + 1}. {q['label']}** — {state} • "
                f"thưởng **{q['reward']:,} vảy ngọc** "
                f"{self.em('yan28_ui_gem', guild)}")
            wbuttons.append(self._btn(
                member.id, "claimwquest", f"Nhận tuần {i + 1}",
                guild, "yan28_ui_gem", arg=str(i),
                disabled=q["claimed"]
                or q["progress"] < q["target"],
                style=discord.ButtonStyle.success))
        if note:
            lines.append(note)
        rows = [buttons, wbuttons,
                [self._btn(member.id, "cast", "Câu ngay", guild,
                           self._rod_icon(data)),
                 self._btn(member.id, "home", "Về board câu", guild,
                           "yan28_ui_wave")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PINK, rows=rows)

    def top_view(self, member, guild=None):
        rows = []
        for u in self.store.list_all("users"):
            data = (u.get("fish") or {})
            best = data.get("best")
            if best and best.get("kind") in fd.SPECIES:
                rows.append((int(best.get("value", 0)), u["_id"], best,
                             len(data.get("collection") or {})))
        rows.sort(reverse=True)
        lines = [f"# {self.em('yan28_ui_crown', guild)} "
                 f"Bảng Cá To & Hiếm (toàn cục)"]
        for i, (value, uid, best, owned) in enumerate(rows[:10], 1):
            sp = fd.SPECIES[best["kind"]]
            name = f"Người chơi #{str(uid)[-4:]}"
            if guild:
                m = guild.get_member(int(uid))
                if m:
                    name = m.display_name
            lines.append(
                f"**{i}.** {name} — {self.fish_em(best['kind'], guild)} "
                f"**{sp['label']}** {best['cm']:.0f}cm • "
                f"{value:,} $ {self.gold(guild)}")
        if not rows:
            lines.append("Chưa ai câu được cá.")
        view_rows = [[self._btn(member.id, "cast", "Câu ngay", guild,
                                self._rod_icon(uid=member.id)),
                      self._btn(member.id, "home", "Về board câu",
                                guild, "yan28_ui_wave")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=view_rows)

    def help_view(self, member, guild=None):
        return self.detail_view(member, guild)

    # -- câu cá ------------------------------------------------------------
    # -- Câu chờ cắn (tùy chọn, không thay Câu ngay) -------------------
    WAIT_JERK_WINDOW = 4.0   # giây bấm Giật cần khi cá cắn
    WAIT_MAX_MISSES = 3      # hụt liên tục 3 lần tự tắt liên tục

    def _bite_delay(self, data):
        """Giây chờ cá cắn: quanh cooldown cần (lượt/giờ không vượt
        Câu ngay quá nhiều), cần/mồi xịn cắn nhanh hơn chút, sàn
        tối thiểu để vẫn là chờ thật."""
        import math
        rod = fd.RODS[data["rod"]]
        bait = fd.BAITS[data["bait"]]
        lo, hi = max(3.0, rod["cd"] * 0.5), max(12.0, float(rod["cd"]))
        delay = self.rng.uniform(lo, hi)
        boost = rod["rare"] * bait["rare"]
        delay /= 1 + 0.10 * math.log2(max(1.0, boost))
        return max(2.5, delay)

    def wait_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        cont = bool(data.get("wait_continuous"))
        lines = [
            f"# {self.em('yan28_ui_hook', guild)} Câu Chờ Cắn",
            "Thả câu rồi canh phao: cá cắn thì board hiện "
            "**Cá cắn câu!**, bấm **Giật cần!** trong 4 giây là "
            "cá lên. Bấm hụt/quá giờ cá thoát, không mất mồi.",
            f"Câu liên tục đang **{'BẬT' if cont else 'TẮT'}**"
            + (" — giật xong bot tự thả câu tiếp, cậu chỉ canh "
               "bấm Giật cần." if cont else
               " — mỗi lượt bấm Thả câu một lần."),
        ]
        if note:
            lines.append(note)
        uid = member.id
        rows = [
            [self._btn(uid, "waitcast", "Thả câu", guild,
                       self._rod_icon(data),
                       style=discord.ButtonStyle.success),
             self._btn(uid, "waittoggle",
                       "Tắt câu liên tục" if cont
                       else "Bật câu liên tục", guild,
                       "yan28_ui_wave",
                       style=discord.ButtonStyle.primary)],
            [self._btn(uid, "home", "Về board câu", guild,
                       "yan28_ui_wave")],
        ]
        card = self._card(fimg.wait_card, data["zone"], "waiting",
                          cont)
        return self._board(lines, TEAL, rows, card, lines[:2])

    def _waiting_view(self, member, guild, state, bite=False,
                      note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        zone = fd.ZONES[data["zone"]]["label"]
        if bite:
            head = (f"# {self.em('yan28_ui_hook', guild)} "
                    "Cá cắn câu!")
            line = ("Giật cần ngay trong 4 giây, chậm là cá "
                    "thoát nhé!")
        else:
            head = (f"# {self.em(self._rod_icon(data), guild)} "
                    f"Đang chờ cá cắn ở {zone}…")
            line = (f"{self.em('yan28_ui_wave', guild)} Phao "
                    "đang trôi, cá cắn board sẽ báo. Đừng giật "
                    "sớm kẻo cá thoát.")
        lines = [head, line]
        if state.get("continuous"):
            lines.append("Câu liên tục đang bật — bấm Dừng câu "
                         "khi muốn nghỉ.")
        if note:
            lines.append(note)
        uid = member.id
        rows = [[
            self._btn(uid, "waitjerk", "Giật cần!", guild,
                      "yan28_ui_hook", arg=state["token"],
                      style=discord.ButtonStyle.danger),
            self._btn(uid, "waitstop", "Dừng câu", guild,
                      "yan10_cross")]]
        card = self._card(fimg.wait_card, data["zone"],
                          "bite" if bite else "waiting",
                          bool(state.get("continuous")))
        return self._board(lines, GOLD if bite else BLUE, rows,
                           card, lines[:2])

    def _escaped_view(self, member, guild, note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        lines = [f"# {self.em('yan28_ui_wave', guild)} Cá thoát "
                 "mất rồi",
                 note or "Không mất mồi đâu, thả câu lại nhé."]
        uid = member.id
        rows = [[
            self._btn(uid, "waitcast", "Thả câu lại", guild,
                      self._rod_icon(data),
                      style=discord.ButtonStyle.success),
            self._btn(uid, "home", "Về board câu", guild,
                      "yan28_ui_wave")]]
        card = self._card(fimg.wait_card, data["zone"], "escaped")
        return self._board(lines, GREY, rows, card, lines[:2])

    def _wait_stop_reason(self, data):
        """Lý do không thả câu được nữa (hết mồi/túi đầy), '' nếu
        câu tiếp được. Kèm ghi chú rơi về mồi thường."""
        bait_key = data["bait"]
        if int(data["baits"].get(bait_key, 0)) <= 0:
            if int(data["baits"].get(fd.FREE_BAIT, 0)) > 0:
                return ("", "Mồi đang chọn hết, dùng mồi thường "
                        "nhé.")
            return ("Hết mồi rồi nên dừng câu. Bấm Mồi free hoặc "
                    "vào Shop mua mồi nhé.", "")
        if (len(data["bag_items"]) >= gl.fish_bag_max(data)
                and not data.get("autosell")):
            return ("Túi cá đầy mà tự bán đang tắt nên dừng câu. "
                    "Bán/thả bớt cá trong Túi cá nhé.", "")
        return ("", "")

    async def _start_wait(self, interaction, member, guild, edit,
                          misses=0, streak=0):
        user = self._user(member.id)
        data = gl.fish_of(user)
        stop, note = self._wait_stop_reason(data)
        if stop:
            data["wait"] = None
            self._save(user)
            return await edit(self._escaped_view(member, guild,
                                                 stop))
        now = time.time()
        delay = self._bite_delay(data)
        token = f"{int(now * 1000):x}{self.rng.randrange(16 ** 4):x}"
        message = getattr(interaction, "message", None)
        state = {
            "token": token, "bite_at": now + delay,
            "jerk_until": now + delay + self.WAIT_JERK_WINDOW,
            "continuous": bool(data.get("wait_continuous")),
            "misses": misses, "streak": streak,
            "channel_id": str(interaction.channel_id or 0),
            "message_id": str(message.id) if message else None,
            "guild_id": str(guild.id) if guild else None,
        }
        data["wait"] = state
        self._save(user)
        if await edit(self._waiting_view(member, guild, state,
                                         note=note)) is False:
            # Board đã bị xóa: dừng chờ, không vòng lặp sửa tin chết.
            data["wait"] = None
            self._save(user)
            return
        asyncio.create_task(self._wait_task(member.id, token))

    async def _edit_wait_message(self, state, view):
        channel = self.bot.get_channel(
            int(state.get("channel_id") or 0)) \
            if hasattr(self.bot, "get_channel") else None
        if channel is None or not state.get("message_id"):
            return False
        try:
            message = await channel.fetch_message(
                int(state["message_id"]))
            await message.edit(**board_kwargs(
                view, self._files(view)))
            return True
        except Exception:
            return False

    def _wait_member_guild(self, uid, state):
        from types import SimpleNamespace
        guild = self.bot.get_guild(int(state["guild_id"])) \
            if state.get("guild_id") and hasattr(
                self.bot, "get_guild") else None
        member = guild.get_member(uid) if guild else None
        if member is None:
            member = SimpleNamespace(id=uid, mention=f"<@{uid}>")
        return member, guild

    async def _wait_task(self, uid, token):
        """Theo mốc cắn câu: sửa board thành Cá cắn câu!, quá hạn
        giật thì cá thoát (liên tục thì thả vòng sau)."""
        user = self._user(uid)
        state = (gl.fish_of(user).get("wait") or {})
        if state.get("token") != token:
            return
        await asyncio.sleep(max(0.0, state["bite_at"] - time.time()))
        user = self._user(uid)
        state = (gl.fish_of(user).get("wait") or {})
        if state.get("token") != token:
            return
        member, guild = self._wait_member_guild(uid, state)
        if not await self._edit_wait_message(
                state, self._waiting_view(member, guild, state,
                                          bite=True)):
            _u = self._user(uid)
            gl.fish_of(_u)["wait"] = None
            self._save(_u)
            return
        await asyncio.sleep(
            max(0.0, state["jerk_until"] - time.time()))
        user = self._user(uid)
        data = gl.fish_of(user)
        state = data.get("wait") or {}
        if state.get("token") != token:
            return
        await self._wait_miss(member, guild, state)

    async def _wait_miss(self, member, guild, state, edit=None):
        """Cá thoát (bấm sớm/quá giờ): không mất mồi/tiền. Liên
        tục thì thả vòng sau, hụt 3 lần liên tiếp tự tắt."""
        user = self._user(member.id)
        data = gl.fish_of(user)
        misses = int(state.get("misses", 0)) + 1
        continuous = bool(state.get("continuous"))
        if continuous and misses >= self.WAIT_MAX_MISSES:
            data["wait"] = None
            data["wait_continuous"] = False
            self._save(user)
            view = self._escaped_view(
                member, guild,
                "Hụt 3 lần liên tiếp nên bot tắt câu liên tục. "
                "Không mất mồi đâu, thả câu lại khi sẵn sàng nhé.")
            if edit:
                return await edit(view)
            return await self._edit_wait_message(state, view)
        if continuous:
            interaction = _WaitInteraction(state)
            async def _edit(view):
                if edit:
                    await edit(view)
                else:
                    await self._edit_wait_message(state, view)
            return await self._start_wait(
                interaction, member, guild, _edit,
                misses=misses, streak=0)
        data["wait"] = None
        self._save(user)
        view = self._escaped_view(member, guild)
        if edit:
            return await edit(view)
        return await self._edit_wait_message(state, view)

    async def _continuous_next(self, uid, marker):
        """Câu liên tục: xem kết quả ít giây rồi tự thả câu tiếp,
        trừ khi người chơi đã bấm Dừng/mở board khác."""
        await asyncio.sleep(2.5)
        user = self._user(uid)
        state = (gl.fish_of(user).get("wait") or {})
        if state.get("token") != marker or not state.get("pending"):
            return
        member, guild = self._wait_member_guild(uid, state)
        interaction = _WaitInteraction(state)

        async def _edit(view):
            await self._edit_wait_message(state, view)
        await self._start_wait(interaction, member, guild, _edit,
                               misses=0,
                               streak=int(state.get("streak", 0)))

    @commands.Cog.listener()
    async def on_ready(self):
        """Restart giữa lúc chờ cắn: nối lại task theo trạng thái
        đã lưu, trạng thái hết hạn thì dọn để board không kẹt."""
        if getattr(self, "_wait_recovered", False):
            return
        self._wait_recovered = True
        now = time.time()
        for user in self.store.list_all("users"):
            data = user.get("fish") or {}
            state = data.get("wait")
            if not state:
                continue
            if float(state.get("jerk_until", 0)) <= now:
                data["wait"] = None
                self._save(user)
            else:
                asyncio.create_task(
                    self._wait_task(int(user["_id"]),
                                    state["token"]))

    async def _do_catch(self, interaction, member, guild,
                        bypass_cooldown=False):
        """Câu một lượt chốt tiền/mồi ngay: cá vàng claim nguyên tử
        theo kênh, điểm giải tuần theo server. Trả dict kết quả
        hoặc {'error': ...}. Dùng chung Câu ngay + Câu chờ cắn."""
        now = time.time()
        channel_key = int(interaction.channel_id or 0)
        channel_id = str(channel_key)
        chan_lock = self._channel_locks.setdefault(
            channel_key, asyncio.Lock())
        settle_notes = []
        async with chan_lock:
            event = self.store.get("fish_events", channel_id) or {}
            golden = bool(event.get("until", 0) > now
                          and not event.get("claimed_by"))
            user = self._user(member.id)
            if bypass_cooldown:
                # Chế độ chờ cắn: thời gian chờ thay cooldown cần.
                gl.fish_of(user)["last"] = 0
            result, error = gl.catch_fish_v2(
                user, now, self.rng, golden_event=golden)
            if error:
                self._save(user)
                return {"error": error, "user": user}
            golden_started = False
            if golden:
                event["claimed_by"] = str(member.id)
                self.store.put("fish_events", channel_id, event)
            elif self.rng.random() < fd.GOLDEN_EVENT_RATE:
                self.store.put("fish_events", channel_id, {
                    "until": now + 600, "claimed_by": None})
                golden_started = True
            self._save(user)  # chốt tiền/mồi trước animation
            if guild is not None:
                guild_lock = self._guild_locks.setdefault(
                    int(guild.id), asyncio.Lock())
                async with guild_lock:
                    settle_notes = self._settle_old_weeks(
                        guild.id, now)
                    week = gl.fish_week_key(now)
                    doc = self._weekly_doc(guild.id, week)
                    gl.weekly_add_points(doc, member.id,
                                         result["points"])
                    self.store.put("fish_weekly",
                                   f"{guild.id}:{week}", doc)
        if golden_started:
            channel = getattr(interaction, "channel", None)
            if channel is not None:
                try:
                    await channel.send(
                        f"{self.em('yan28_ui_gem', guild)} "
                        f"**Cá vàng xuất hiện ở kênh này!** Ai "
                        f"câu tiếp theo trong 10 phút nhận thêm "
                        f"**+{fd.GOLDEN_BONUS:,} $** "
                        f"{self.gold(guild)} — bấm Câu ngay "
                        "trên board câu cá nhé.")
                except Exception:
                    pass
        return {"result": result, "user": user,
                "golden_started": golden_started,
                "settle_notes": settle_notes}

    def _result_view(self, member, guild, user, result,
                     golden_started=False, settle_notes=(),
                     extra_line="", stop_button=False):
        """Board kết quả 1 lượt câu, mỗi sự kiện phụ 1 dòng ngắn."""
        sp = fd.SPECIES[result["kind"]]
        data = gl.fish_of(user)
        shiny = (f" {self.em('yan28_ui_sparkles', guild)} "
                 f"**SHINY x5!**" if result["shiny"] else "")
        mut = result.get("mutation")
        mut_text = ""
        if mut in fd.MUTATIONS:
            mut_text = (f" {self.em(fd.MUTATIONS[mut][2], guild)} "
                        f"**Đột biến {fd.MUTATIONS[mut][0]} "
                        f"x{fd.MUTATIONS[mut][1]}** (cá đặc "
                        "biệt, bán đắt hơn)")
        sold_text = (f"Bán luôn **+{result['value']:,} $** "
                     f"{self.gold(guild)}"
                     if result["sold"] else
                     f"Vào Túi cá ~**{result['value']:,} $** "
                     f"{self.gold(guild)}")
        extras = []
        if result["is_new"]:
            extras.append(f"Loài mới ({result['collection']}/320)")
        if result["is_record"]:
            extras.append("Kỷ lục mới")
        if result["level_up"]:
            extras.append(f"Lên cấp {result['level']}")
        if result["combo_bonus"]:
            extras.append(f"Chuỗi +{result['combo_bonus']:,} $")
        if result["golden_bonus"]:
            extras.append(f"Cá vàng +{result['golden_bonus']:,} $")
        treasure = result.get("treasure")
        if treasure:
            line = (f"{self.em('yan19_chest', guild)} Vớt được "
                    f"**rương kho báu**: +{treasure['scales']} "
                    f"vảy ngọc, +{treasure['gold']:,} $")
            if treasure.get("bait"):
                line += (f", +{treasure['bait_qty']} "
                         f"{fd.BAITS[treasure['bait']]['label']}")
            extras.append(line)
        for hit in result.get("milestones") or []:
            extras.append(
                f"{self.em('yan21_trophy', guild)} Album đủ "
                f"{hit['count']} loài: nhận "
                f"**+{hit['reward']:,} $**, danh hiệu "
                f"**{hit['title']}**")
        if result.get("season"):
            extras.append(
                "Cá đang mùa tuần này: điểm giải tuần nhân đôi")
        if guild is not None:
            extras.append(
                f"{self.em('yan21_trophy', guild)} Giải tuần: "
                f"+{result['points']} điểm")
        extras.extend(settle_notes)
        if extra_line:
            extras.append(extra_line)
        # Giật cần phụ: cá Siêu hiếm+ hoặc ~15% lượt thường, bấm
        # trong 10 giây nhận thêm vảy ngọc. Không bấm không mất gì.
        rarity_i = fd.RARITY_INDEX[sp["rarity"]]
        jerk = None
        if rarity_i >= 2 or self.rng.random() < 0.15:
            token = f"{int(time.time() * 1000):x}" \
                f"{self.rng.randrange(16 ** 4):x}"
            jerk = {"token": token, "until": time.time() + 10,
                    "scales": [2, 2, 4, 7, 12][rarity_i],
                    "points": result["points"],
                    "guild": str(guild.id) if guild else None}
            data["jerk"] = jerk
            self._save(user)
            extras.append(
                f"{self.em('yan28_ui_hook', guild)} Cá đang "
                "giãy! Bấm **Giật cần!** trong 10 giây nhận "
                f"thêm **{jerk['scales']} vảy ngọc**"
                + (" + điểm giải tuần" if guild else "")
                + " — không bấm cũng không mất gì.")
        if golden_started:
            extras.append("Cá vàng xuất hiện 10 phút, câu tiếp "
                          f"nhận +{fd.GOLDEN_BONUS:,} $")
        text = (
            f"# {self.fish_em(result['kind'], guild)} "
            f"{sp['label']}\n"
            f"**{fd.RARITY_LABEL[sp['rarity']]}** • "
            f"**{result['cm']:.1f} cm**{shiny}{mut_text} • "
            f"{sold_text}\n"
            f"Số dư **{nk.gold_of(user):,} $** "
            f"{self.gold(guild)} • +{result['xp']} XP • "
            f"Chuỗi x{result['combo']}"
            + ("\n" + "\n".join(extras) if extras else ""))
        uid = member.id
        rows = [
            [self._btn(uid, "cast", "Câu tiếp", guild,
                       self._rod_icon(data),
                       style=discord.ButtonStyle.success),
             self._btn(uid, "bag", "Túi cá", guild,
                       "yan28_ui_basket"),
             self._btn(uid, "album", "Album", guild,
                       "yan28_ui_star"),
             self._btn(uid, "home", "Board câu", guild,
                       "yan28_ui_wave")],
        ]
        second = []
        if jerk:
            second.append(self._btn(
                uid, "jerk", "Giật cần!", guild, "yan28_ui_hook",
                arg=jerk["token"],
                style=discord.ButtonStyle.danger))
        if stop_button:
            second.append(self._btn(
                uid, "waitstop", "Dừng câu liên tục", guild,
                "yan10_cross", style=discord.ButtonStyle.danger))
        if second:
            rows.append(second)
        import re as _re
        clean = [_re.sub(r"<[^>]+>|\*\*", "", e).strip()
                 for e in extras
                 if "Giật cần" not in e]
        card = self._card(
            fimg.result_card, result["zone"], sp["emoji"],
            sp["label"], sp["rarity"],
            fd.RARITY_LABEL[sp["rarity"]], result["cm"],
            result["value"], result["sold"], nk.gold_of(user),
            result["xp"], result["combo"], shiny=result["shiny"],
            mutation_label=(f"Đột biến {fd.MUTATIONS[mut][0]} "
                            f"x{fd.MUTATIONS[mut][1]}"
                            if mut in fd.MUTATIONS else ""),
            extras=clean)
        short = [f"# {self.fish_em(result['kind'], guild)} "
                 f"{sp['label']} — {sold_text}"]
        short += extras
        return self._board(text.split("\n"),
                           RARITY_COLOR[sp["rarity"]], rows, card,
                           short)

    async def _cast(self, interaction, member, guild, edit):
        lock = self._locks.setdefault(member.id, asyncio.Lock())
        if lock.locked():
            return await interaction.followup.send(
                "Đang câu rồi, chờ cá cắn xong đã nhé.", ephemeral=True)
        async with lock:
            got = await self._do_catch(interaction, member, guild)
            if got.get("error"):
                return await edit(
                    self.home_view(member, guild, got["error"]))
            result, user = got["result"], got["user"]
            data = gl.fish_of(user)
            rod_em = self.em(self._rod_icon(data), guild)
            wave = self.em("yan28_ui_wave", guild)
            frames = [
                f"# {rod_em} Đang câu ở "
                f"{fd.ZONES[result['zone']]['label']}…\n"
                f"{wave} Phao đang trôi, chờ cá cắn nhé {member.mention}.",
                f"# {rod_em} Phao động đậy!\n"
                f"{self.em('yan28_ui_sparkles', guild)} "
                f"Có gì đó cắn mồi rồi…",
            ]
            for i, frame in enumerate(frames):
                card = self._card(
                    fimg.wait_card, result["zone"],
                    "waiting" if i == 0 else "bite")
                await edit(self._board(frame.split("\n"), BLUE,
                                       [], card, [frame]))
                await asyncio.sleep(0.85)
            await edit(self._result_view(
                member, guild, user, result,
                golden_started=got["golden_started"],
                settle_notes=got["settle_notes"]))

    async def handle(self, interaction, uid, action, arg):
        if interaction.user.id != uid:
            return await interaction.response.send_message(
                "Board này của người khác. Gõ `iyfish` mở board của "
                "cậu nhé.", ephemeral=True)
        await ack_interaction(interaction)
        member, guild = interaction.user, interaction.guild

        async def edit(view):
            await interaction.edit_original_response(
                **board_kwargs(view, self._files(view)))

        user = self._user(uid)
        data = gl.fish_of(user)
        if not action.startswith("wait") and action != "jerk" \
                and data.get("wait"):
            data["wait"] = None
            self._save(user)
        if action == "wait":
            return await edit(self.wait_view(member, guild))
        if action == "waittoggle":
            data["wait_continuous"] = not bool(
                data.get("wait_continuous"))
            if data.get("wait"):
                data["wait"]["continuous"] = \
                    data["wait_continuous"]
            self._save(user)
            if data.get("wait"):
                return await interaction.followup.send(
                    "Đã " + ("bật" if data["wait_continuous"]
                             else "tắt")
                    + " câu liên tục từ vòng sau nhé.",
                    ephemeral=True)
            return await edit(self.wait_view(member, guild))
        if action == "waitcast":
            if data.get("wait"):
                return await interaction.followup.send(
                    "Đang chờ cá cắn rồi, canh phao nhé.",
                    ephemeral=True)
            return await self._start_wait(interaction, member,
                                          guild, edit)
        if action == "waitstop":
            data["wait"] = None
            data["wait_continuous"] = False
            self._save(user)
            return await edit(self.wait_view(
                member, guild, "Đã dừng câu. Nghỉ chút nhé."))
        if action == "waitjerk":
            state = data.get("wait") or {}
            if state.get("token") != arg or state.get("pending"):
                return await interaction.followup.send(
                    "Lượt chờ này hết hạn rồi. Thả câu lại nhé.",
                    ephemeral=True)
            now = time.time()
            if now < float(state.get("bite_at", 0)) or \
                    now > float(state.get("jerk_until", 0)):
                # Giật sớm/quá giờ: cá thoát, không mất mồi.
                return await self._wait_miss(member, guild, state,
                                             edit=edit)
            continuous = bool(state.get("continuous"))
            streak = int(state.get("streak", 0)) + 1
            data["wait"] = None
            self._save(user)
            got = await self._do_catch(interaction, member, guild,
                                       bypass_cooldown=True)
            if got.get("error"):
                return await edit(self._escaped_view(
                    member, guild, got["error"]))
            user = got["user"]
            data = gl.fish_of(user)
            extra = ""
            if streak % 5 == 0:
                data["scales"] = int(data.get("scales", 0)) + 3
                self._save(user)
                extra = (f"Giật kịp {streak} lần liên tiếp: "
                         "thưởng thêm 3 vảy ngọc")
            if continuous:
                marker = f"next{int(now * 1000):x}"
                data["wait"] = {
                    "token": marker, "pending": True,
                    "continuous": True, "misses": 0,
                    "streak": streak,
                    "channel_id": state.get("channel_id"),
                    "message_id": state.get("message_id"),
                    "guild_id": state.get("guild_id"),
                    "jerk_until": now + 30}
                self._save(user)
                asyncio.create_task(self._continuous_next(
                    uid, marker))
                extra = (extra + " • " if extra else "") + \
                    "Câu liên tục: bot tự thả câu tiếp sau ít giây"
            return await edit(self._result_view(
                member, guild, user, got["result"],
                golden_started=got["golden_started"],
                settle_notes=got["settle_notes"],
                extra_line=extra, stop_button=continuous))
        if action == "cast":
            return await self._cast(interaction, member, guild, edit)
        if action == "home":
            return await edit(self.home_view(member, guild))
        if action == "zones":
            return await edit(self.zones_view(member, guild))
        if action == "bag":
            return await edit(self.bag_view(member, guild))
        if action in ("album", "albumprev", "albumnext"):
            # arg = rarity-page[-querytoken]; albumprev/next tách
            # action để board 1 trang Trước/Sau không trùng custom_id.
            rarity, page, query = "all", 0, ""
            parts = arg.split("-", 2) if arg else []
            if len(parts) >= 2:
                rarity = parts[0] or "all"
                page = int(parts[1]) if parts[1].isdigit() else 0
                query = parts[2] if len(parts) > 2 else ""
            return await edit(self.album_view(member, guild, page,
                                              rarity, query=query))
        if action == "shop":
            return await edit(self.shop_view(member, guild))
        if action == "quest":
            return await edit(self.quest_view(member, guild))
        if action == "top":
            return await edit(self.top_view(member, guild))
        if action == "jerk":
            jerk = data.get("jerk") or {}
            if jerk.get("token") != arg:
                return await interaction.followup.send(
                    "Hết lúc giật cần rồi, cá đã yên. Câu tiếp "
                    "lượt nữa nhé.", ephemeral=True)
            data["jerk"] = None
            if time.time() > float(jerk.get("until", 0)):
                self._save(user)
                return await interaction.followup.send(
                    "Chậm một chút rồi, hết 10 giây giật cần. "
                    "Không mất gì đâu, câu tiếp nhé.",
                    ephemeral=True)
            data["scales"] = int(data.get("scales", 0)) \
                + int(jerk.get("scales", 0))
            self._save(user)
            points_note = ""
            if jerk.get("guild"):
                gid = int(jerk["guild"])
                guild_lock = self._guild_locks.setdefault(
                    gid, asyncio.Lock())
                async with guild_lock:
                    self._settle_old_weeks(gid, time.time())
                    week = gl.fish_week_key(time.time())
                    doc = self._weekly_doc(gid, week)
                    gl.weekly_add_points(doc, uid,
                                         int(jerk.get("points", 0)))
                    self.store.put("fish_weekly", f"{gid}:{week}", doc)
                points_note = (f" và +{int(jerk.get('points', 0))} "
                               "điểm giải tuần")
            return await interaction.followup.send(
                f"{self.em('yan28_ui_hook', guild)} Giật trúng! "
                f"Nhận **+{int(jerk.get('scales', 0))} vảy ngọc**"
                f"{points_note}.", ephemeral=True)
        if action == "more":
            return await edit(self.more_view(member, guild))
        if action == "upgrade":
            return await edit(self.upgrade_view(member, guild))
        if action == "upgradeconfirm" and arg in fd.UPGRADES:
            return await edit(
                self.upgrade_confirm_view(member, guild, arg))
        if action == "upgradedo" and arg in fd.UPGRADES:
            level, paid = gl.buy_fish_upgrade(user, arg)
            self._save(user)
            note = (paid if level is None else
                    f"Đã mua **{fd.UPGRADES[arg]['label']} cấp "
                    f"{level}** hết {paid:,} vảy ngọc — "
                    f"{self._upgrade_effect(arg, level)}.")
            return await edit(self.upgrade_view(member, guild, note))
        if action == "release":
            return await edit(self.release_view(member, guild))
        if action == "releaseconfirm" and arg in ("common", "all"):
            return await edit(
                self.release_confirm_view(member, guild, arg))
        if action == "releasedo" and arg in ("common", "all"):
            count, scales = gl.release_fish(user, arg,
                                            now=time.time())
            self._save(user)
            note = (scales if count == 0 else
                    f"Đã thả **{count} con cá**, nhận "
                    f"**{scales:,} vảy ngọc**.")
            return await edit(self.release_view(member, guild, note))
        if action == "weekly":
            note = ""
            if guild is not None:
                guild_lock = self._guild_locks.setdefault(
                    int(guild.id), asyncio.Lock())
                async with guild_lock:
                    notes = self._settle_old_weeks(
                        guild.id, time.time())
                note = "\n".join(notes)
            return await edit(self.weekly_view(member, guild, note))
        if action in ("help", "detail"):
            return await interaction.followup.send(
                view=self.detail_view(member, guild), ephemeral=True)
        if action == "bal":
            return await interaction.followup.send(
                f"{self.em('yan12_bag', guild)} {member.mention} có "
                f"**{nk.gold_of(user):,} $** {self.gold(guild)}.",
                ephemeral=True)
        if action == "freebaitshop":
            qty, error = gl.claim_free_bait(user, time.time())
            self._save(user)
            note = error or (f"Đã nhận **{qty} mồi thường "
                             "miễn phí**.")
            return await edit(self.shop_view(member, guild, note))
        if action == "freebait":
            qty, error = gl.claim_free_bait(user, time.time())
            self._save(user)
            note = error or (f"Đã nhận **{qty} mồi thường miễn phí**. "
                             f"Bấm Câu ngay nhé.")
            return await edit(self.home_view(member, guild, note))
        if action == "sellall":
            total = gl.sell_fish(user, now=time.time())
            self._save(user)
            note = (f"Đã bán cá được **+{total:,} $** "
                    f"{self.gold(guild)} (cá khóa được giữ lại)."
                    if total else "Không có cá nào bán được "
                    "(túi trống hoặc cá đã khóa).")
            return await edit(self.bag_view(member, guild, note))
        if action == "autosell":
            order = ["thuong", "hiem", "sieu_hiem", "all"]
            cur = data.get("autosell_tier", "hiem")
            data["autosell"] = True
            data["autosell_tier"] = order[
                (order.index(cur) + 1) % len(order)] \
                if cur in order else "hiem"
            self._save(user)
            return await edit(self.bag_view(member, guild))
        if action == "lockall":
            locked = set(data.get("locked", []))
            for item in data["bag_items"]:
                if fd.RARITY_INDEX[fd.SPECIES[item["kind"]]["rarity"]] >= 2:
                    locked.add(item["kind"])
            data["locked"] = sorted(locked)
            self._save(user)
            return await edit(self.bag_view(
                member, guild,
                "Đã khóa mọi cá Siêu hiếm trở lên trong túi."))
        if action == "buyrod":
            error = gl.buy_rod(user, arg)
            self._save(user)
            note = error or f"Đang dùng **{fd.RODS[arg]['label']}**."
            return await edit(self.shop_view(member, guild, note))
        if action == "buybait":
            error = gl.buy_bait(user, arg, 10)
            if not error:
                data["bait"] = arg
            self._save(user)
            note = error or (f"Đã mua 10 **{fd.BAITS[arg]['label']}** "
                             f"và dùng luôn.")
            return await edit(self.shop_view(member, guild, note))
        if action == "claimwquest":
            q, error = gl.claim_fish_weekly_quest(
                user, int(arg or 0), time.time())
            self._save(user)
            note = error or (
                f"Nhận thưởng nhiệm vụ tuần "
                f"**+{q['reward']:,} vảy ngọc** "
                f"{self.em('yan28_ui_gem', guild)}.")
            return await edit(self.quest_view(member, guild, note))
        if action == "claimquest":
            q, error = gl.claim_fish_quest(
                user, int(arg or 0), time.time())
            self._save(user)
            note = error or (f"Nhận thưởng nhiệm vụ "
                             f"**+{q['reward']:,} $** {self.gold(guild)}.")
            return await edit(self.quest_view(member, guild, note))
        return await edit(self.home_view(member, guild))

    async def handle_select(self, interaction, uid, kind, value):
        if interaction.user.id != uid:
            return await interaction.response.send_message(
                "Board này của người khác. Gõ `iyfish` mở board của "
                "cậu nhé.", ephemeral=True)
        await ack_interaction(interaction)
        member, guild = interaction.user, interaction.guild
        user = self._user(uid)
        data = gl.fish_of(user)
        if kind == "shopbuy":
            skind, _, key = value.partition(":")
            catalog = {"rod": fd.RODS, "bait": fd.BAITS}.get(skind)
            if skind != "free" and (catalog is None
                                    or key not in catalog):
                view = self.shop_view(member, guild)
            else:
                view = self.shop_confirm_view(member, guild,
                                              skind, key)
        elif kind == "zone":
            unlocked, why = gl.zone_unlocked(data, value)
            if unlocked:
                data["zone"] = value
                self._save(user)
                view = self.home_view(
                    member, guild,
                    f"Đã tới **{fd.ZONES[value]['label']}**. "
                    f"Bấm Câu ngay nhé.")
            else:
                view = self.zones_view(
                    member, guild,
                    f"{fd.ZONES[value]['label']} chưa mở: {why}")
        elif kind == "rarity":
            view = self.album_view(member, guild, 0, value)
        elif kind == "feature" and value in fd.SPECIES:
            data["featured"] = value
            self._save(user)
            view = self.album_view(member, guild)
            await interaction.edit_original_response(
                **board_kwargs(view, self._files(view)))
            return await interaction.followup.send(
                f"{self.fish_em(value, guild)} Đã trưng bày "
                f"**{fd.SPECIES[value]['label']}** lên `iyme`.",
                ephemeral=True)
        else:
            view = self.home_view(member, guild)
        await interaction.edit_original_response(
            **board_kwargs(view, self._files(view)))

    # -- lệnh ---------------------------------------------------------------
    @commands.hybrid_group(
        name="fish", description="Câu cá 320 loài kiếm $",
        invoke_without_command=True, aliases=["cauca"])
    async def fish(self, ctx):
        await self._send(ctx, self.home_view(ctx.author,
                                            ctx.guild))

    @fish.command(name="bag", aliases=["inv"], description="Túi cá")
    async def fish_bag(self, ctx):
        await self._send(ctx, self.bag_view(ctx.author,
                                           ctx.guild))

    @fish.command(name="album", description="Album 320 loài, tìm theo tên")
    @discord.app_commands.describe(tim="Tên cá muốn tìm (không dấu cũng được)")
    async def fish_album(self, ctx, *, tim: str = ""):
        await self._send(ctx, self.album_view(ctx.author, ctx.guild,
                                              query=tim))

    @fish.command(name="sell", description="Bán hết cá trong túi (né khóa)")
    async def fish_sell(self, ctx):
        user = self._user(ctx.author.id)
        total = gl.sell_fish(user, now=time.time())
        self._save(user)
        await self._send(ctx, self.bag_view(
            ctx.author, ctx.guild,
            f"Đã bán được **+{total:,} $** {self.gold(ctx.guild)}."
            if total else "Không có cá nào bán được."))

    @fish.command(name="lock", description="Khóa loài cá khỏi bị bán")
    async def fish_lock(self, ctx, ca: str):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
        if ca == "all":
            data["locked"] = sorted({i["kind"]
                                     for i in data["bag_items"]})
        elif ca in fd.SPECIES:
            data["locked"] = sorted(set(data["locked"]) | {ca})
        else:
            return await ctx.send(
                "Gõ đúng mã loài trong Album hoặc `all`, vd "
                "`iyfish lock ca_chep`.")
        self._save(user)
        await self._send(ctx, self.bag_view(ctx.author, ctx.guild,
                                            "Đã khóa cá."))
    @fish.command(name="unlock", description="Mở khóa loài cá")
    async def fish_unlock(self, ctx, ca: str):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
        data["locked"] = [] if ca == "all" else [
            k for k in data["locked"] if k != ca]
        self._save(user)
        await self._send(ctx, self.bag_view(ctx.author, ctx.guild,
                                            "Đã mở khóa cá."))

    @fish.command(name="autosell",
                  description="Tự bán: thuong/hiem/sieu_hiem/all/off")
    async def fish_autosell(self, ctx, bac: str = "hiem"):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
        bac = bac.strip().lower()
        if bac == "off":
            data["autosell"] = False
        elif bac in ("thuong", "hiem", "sieu_hiem", "all"):
            data["autosell"] = True
            data["autosell_tier"] = bac
        else:
            return await ctx.send(
                "Chọn `thuong`, `hiem`, `sieu_hiem`, `all` hoặc `off`.")
        self._save(user)
        await self._send(ctx, self.bag_view(ctx.author,
                                           ctx.guild))

    @commands.hybrid_command(
        name="craft", description="Shop cần câu và mồi câu cá")
    async def craft(self, ctx, can: str = ""):
        if can in fd.RODS:
            user = self._user(ctx.author.id)
            error = gl.buy_rod(user, can)
            self._save(user)
            return await self._send(ctx, self.shop_view(
                ctx.author, ctx.guild,
                error or f"Đang dùng **{fd.RODS[can]['label']}**."))
        await self._send(ctx, self.shop_view(ctx.author,
                                             ctx.guild))
