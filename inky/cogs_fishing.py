"""Câu cá 320 loài: board container, nút persistent, animation tại chỗ.

Kết quả/mồi/tiền chốt + lưu store TRƯỚC animation phao; khóa theo
người dùng chống bấm đôi. Sự kiện cá vàng theo kênh lưu store
``fish_events`` (hết hạn 10 phút, người câu đầu nhận bonus).
"""
import asyncio
import random
import time
import unicodedata

import discord
from discord.ext import commands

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


class Fishing(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self.rng = random.Random()
        self._locks: dict[int, asyncio.Lock] = {}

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
        lines = [
            f"# {self.em(self._rod_icon(data), guild)} Câu Cá — "
            f"{zone['label']}",
            f"Cấp **{level}** • Album "
            f"**{len(data['collection'])}/320** • Túi "
            f"**{len(data['bag_items'])}/{fd.BAG_MAX}**",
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
             self._btn(uid, "bal", "Số dư", guild, "yan12_bag")],
        ]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=BLUE, rows=rows)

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
        lines += [
            "**Cách chơi:** Câu ngay tốn 1 mồi. Cá Thường/Hiếm tự "
            "bán, cá quý vào Túi cá (Khóa cá quý để không bán nhầm).",
            "Người mới tặng cần tre + 20 mồi, 5 lần đầu chắc có cá. "
            "Hết mồi bấm Mồi free (10/giờ) hoặc Shop.",
            "Lên cấp mở Sông Quê → Bờ Biển → Biển Sâu → Đảo Thần "
            "Thoại. SHINY bán x5. Pity 25 lần chắc Siêu hiếm+.",
            "Lệnh: `iyfish` • `iyfish album <tên>` • `iyfish bag`",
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
                 f"({len(items)}/{fd.BAG_MAX})"]
        if not items:
            lines.append("Túi trống — cá quý sẽ vào đây.")
        for item in items[:8]:
            sp = fd.SPECIES[item["kind"]]
            lock = " • đã khóa" if item["kind"] in data["locked"] else ""
            shiny = " • SHINY x5" if item.get("shiny") else ""
            lines.append(
                f"{self.fish_em(item['kind'], guild)} "
                f"**{sp['label']}** [{fd.RARITY_LABEL[sp['rarity']]}] "
                f"{item['cm']:.0f}cm • **{item['value']:,} $** "
                f"{self.gold(guild)}{shiny}{lock}")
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
            f"{'' if data.get('autosell') else ' (đang tắt)'}")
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
                       "yan28_ui_wave")],
        ]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=TEAL, rows=rows)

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
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PURPLE, rows=rows)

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
            state = ("đang dùng" if data["rod"] == key else
                     "đã có" if key in data["rods"] else
                     f"{rod['price']:,} $")
            lines.append(f"{self.em(rod['emoji'], guild)} "
                         f"**{rod['label']}** — {state} • hiếm "
                         f"x{rod['rare']} • chờ {rod['cd']}s")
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
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=rows)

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
            lines = [f"# {self.em(rod['emoji'], guild)} "
                     f"{rod['label']}",
                     f"Giá **{price:,} $** {self.gold(guild)} • "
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
                             disabled=using or balance < price)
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
                 f"Nhiệm Vụ Câu Cá"]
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
        if note:
            lines.append(note)
        rows = [buttons,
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
    async def _cast(self, interaction, member, guild, edit):
        lock = self._locks.setdefault(member.id, asyncio.Lock())
        if lock.locked():
            return await interaction.followup.send(
                "Đang câu rồi, chờ cá cắn xong đã nhé.", ephemeral=True)
        async with lock:
            now = time.time()
            channel_id = str(interaction.channel_id or 0)
            event = self.store.get("fish_events", channel_id) or {}
            golden = bool(event.get("until", 0) > now
                          and not event.get("claimed_by"))
            user = self._user(member.id)
            result, error = gl.catch_fish_v2(
                user, now, self.rng, golden_event=golden)
            if error:
                self._save(user)
                return await edit(self.home_view(member, guild, error))
            if golden:
                event["claimed_by"] = str(member.id)
                self.store.put("fish_events", channel_id, event)
            elif self.rng.random() < fd.GOLDEN_EVENT_RATE:
                self.store.put("fish_events", channel_id, {
                    "until": now + 600, "claimed_by": None})
                golden_started = True
            else:
                golden_started = False
            self._save(user)  # chốt tiền/mồi trước animation
            sp = fd.SPECIES[result["kind"]]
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
            for frame in frames:
                await edit(BoardView(timeout=None).set_board(
                    text=frame, accent=BLUE, rows=[]))
                await asyncio.sleep(0.85)
            shiny = (f" {self.em('yan28_ui_sparkles', guild)} "
                     f"**SHINY x5!**" if result["shiny"] else "")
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
            if golden_started:
                extras.append("Cá vàng xuất hiện 10 phút, câu tiếp "
                              f"nhận +{fd.GOLDEN_BONUS:,} $")
            text = (
                f"# {self.fish_em(result['kind'], guild)} "
                f"{sp['label']}\n"
                f"**{fd.RARITY_LABEL[sp['rarity']]}** • "
                f"**{result['cm']:.1f} cm**{shiny} • {sold_text}\n"
                f"Số dư **{nk.gold_of(user):,} $** "
                f"{self.gold(guild)} • +{result['xp']} XP • "
                f"Chuỗi x{result['combo']}"
                + ("\n" + " • ".join(extras) if extras else ""))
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
            await edit(BoardView(timeout=None).set_board(
                text=text, accent=RARITY_COLOR[sp["rarity"]],
                rows=rows))

    async def handle(self, interaction, uid, action, arg):
        if interaction.user.id != uid:
            return await interaction.response.send_message(
                "Board này của người khác. Gõ `iyfish` mở board của "
                "cậu nhé.", ephemeral=True)
        await ack_interaction(interaction)
        member, guild = interaction.user, interaction.guild

        async def edit(view):
            await interaction.edit_original_response(
                **board_kwargs(view))

        user = self._user(uid)
        data = gl.fish_of(user)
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
                **board_kwargs(view))
            return await interaction.followup.send(
                f"{self.fish_em(value, guild)} Đã trưng bày "
                f"**{fd.SPECIES[value]['label']}** lên `iyme`.",
                ephemeral=True)
        else:
            view = self.home_view(member, guild)
        await interaction.edit_original_response(**board_kwargs(view))

    # -- lệnh ---------------------------------------------------------------
    @commands.hybrid_group(
        name="fish", description="Câu cá 320 loài kiếm $",
        invoke_without_command=True, aliases=["cauca"])
    async def fish(self, ctx):
        await ctx.send(view=self.home_view(ctx.author, ctx.guild))

    @fish.command(name="bag", aliases=["inv"], description="Túi cá")
    async def fish_bag(self, ctx):
        await ctx.send(view=self.bag_view(ctx.author, ctx.guild))

    @fish.command(name="album", description="Album 320 loài, tìm theo tên")
    @discord.app_commands.describe(tim="Tên cá muốn tìm (không dấu cũng được)")
    async def fish_album(self, ctx, *, tim: str = ""):
        await ctx.send(view=self.album_view(ctx.author, ctx.guild,
                                            query=tim))

    @fish.command(name="sell", description="Bán hết cá trong túi (né khóa)")
    async def fish_sell(self, ctx):
        user = self._user(ctx.author.id)
        total = gl.sell_fish(user, now=time.time())
        self._save(user)
        await ctx.send(view=self.bag_view(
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
        await ctx.send(view=self.bag_view(ctx.author, ctx.guild,
                                          "Đã khóa cá."))
    @fish.command(name="unlock", description="Mở khóa loài cá")
    async def fish_unlock(self, ctx, ca: str):
        user = self._user(ctx.author.id)
        data = gl.fish_of(user)
        data["locked"] = [] if ca == "all" else [
            k for k in data["locked"] if k != ca]
        self._save(user)
        await ctx.send(view=self.bag_view(ctx.author, ctx.guild,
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
        await ctx.send(view=self.bag_view(ctx.author, ctx.guild))

    @commands.hybrid_command(
        name="craft", description="Shop cần câu và mồi câu cá")
    async def craft(self, ctx, can: str = ""):
        if can in fd.RODS:
            user = self._user(ctx.author.id)
            error = gl.buy_rod(user, can)
            self._save(user)
            return await ctx.send(view=self.shop_view(
                ctx.author, ctx.guild,
                error or f"Đang dùng **{fd.RODS[can]['label']}**."))
        await ctx.send(view=self.shop_view(ctx.author, ctx.guild))
