"""Săn thú 180 loài: board container, dấu vết chọn hướng, album.

Kết quả/mồi/cooldown chốt + lưu trước animation; thú bắt được nằm
pending chờ Bán ngay/Giữ trưng bày, chốt đúng một lần.
"""
import asyncio
import random
import time
import unicodedata

import discord
from discord.ext import commands

from . import hunt_data as hd, neko_logic as nk
from .cogs_earn import COOLDOWNS, cooldown_left, fmt_left
from .common import BoardView, _btn_emoji, ack_interaction, board_kwargs

GREEN = discord.Color.from_rgb(74, 222, 128)
TEAL = discord.Color.from_rgb(45, 212, 191)
BLUE = discord.Color.from_rgb(56, 189, 248)
PURPLE = discord.Color.from_rgb(167, 139, 250)
GOLD = discord.Color.from_rgb(250, 204, 21)
PINK = discord.Color.from_rgb(244, 114, 182)
GREY = discord.Color.from_rgb(148, 163, 184)
RARITY_COLOR = {"thuong": TEAL, "hiem": BLUE, "sieu_hiem": PURPLE,
                "huyen_thoai": GOLD, "than_thoai": PINK}
PAGE = 8  # album 8 dòng/trang cho đỡ dày chữ


def _norm(text):
    text = unicodedata.normalize("NFD", str(text).lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn") \
        .replace("đ", "d")


def _query_token(query):
    """Query tìm loài -> token custom_id (không dấu, <=32 ký tự)."""
    import re as _re
    return _re.sub(r"[^a-z0-9]+", "_", _norm(query or "")) \
        .strip("_")[:32]


class HuntButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r"inky_hunt:(?P<uid>[0-9]+):(?P<action>[a-z]+)"
                          r":(?P<arg>[a-z0-9_-]*)"):
    def __init__(self, uid, action, label, style=None, emoji=None,
                 arg="", disabled=False):
        super().__init__(discord.ui.Button(
            label=label, emoji=_btn_emoji(emoji),
            style=style or discord.ButtonStyle.secondary,
            custom_id=f"inky_hunt:{uid}:{action}:{arg}",
            disabled=disabled))
        self.uid, self.action, self.arg = int(uid), action, arg

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]), match["action"], item.label,
                   item.style, arg=match["arg"])

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Hunt")
        if cog:
            await cog.handle(interaction, self.uid, self.action,
                             self.arg)


class HuntSelect(discord.ui.DynamicItem[discord.ui.Select],
                 template=r"inky_huntsel:(?P<uid>[0-9]+):(?P<kind>[a-z]+)"):
    def __init__(self, uid, kind, placeholder, options):
        super().__init__(discord.ui.Select(
            placeholder=placeholder, options=options,
            custom_id=f"inky_huntsel:{uid}:{kind}"))
        self.uid, self.kind = int(uid), kind

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]), match["kind"], item.placeholder,
                   item.options)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Hunt")
        if cog:
            await cog.handle_select(interaction, self.uid, self.kind,
                                    self.item.values[0])


HUNT_DYNAMIC_ITEMS = (HuntButton, HuntSelect)


class Hunt(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self.rng = random.Random()
        self._locks = {}

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def animal_em(self, kind, guild=None):
        sp = hd.SPECIES[kind]
        got = self.em(sp["emoji"], guild)
        if got.startswith("<"):
            return got
        fam = self.em(hd.FAMILY_FALLBACK[sp["family"]], guild)
        if fam.startswith("<"):
            return fam
        # Họ chưa attach xong: emoji thú cũ đã gắn, không để trống.
        old = {"rabbit": "yan19_rabbit", "wolf": "yan5_wolf",
               "deer": "yan19_deer"}
        return self.em(old.get(sp["family"], "yan19_deer"), guild)

    def gold(self, guild=None):
        return self.em("yan8_gold", guild)

    def _trap_icon(self, data=None, uid=None):
        """Icon yan35 bẫy ĐANG trang bị (không icon bẫy generic)."""
        if data is None:
            data = hd.state_of(self._user(uid))
        return hd.TRAPS[data["trap"]]["emoji"]

    def _user(self, uid):
        return self.store.user(uid)

    def _save(self, user):
        self.store.save_user(user)

    def _btn(self, uid, action, label, guild, icon=None, arg="",
             style=None, disabled=False):
        return HuntButton(uid, action, label, style,
                          self.em(icon, guild) if icon else None,
                          arg, disabled)

    def home_view(self, member, guild=None, note=""):
        """Board chính gọn: tiêu đề + 3 dòng + nút icon. Cơ hội/EV/
        hướng dẫn nằm ở nút Chi tiết (ephemeral)."""
        user = self._user(member.id)
        data = hd.state_of(user)
        if data.get("pending"):
            return self.pending_view(member, guild, note)
        level, _xp_in, _xp_need = hd.hunt_level(int(data["xp"]))
        zone = hd.ZONES[data["zone"]]
        trap, bait = hd.TRAPS[data["trap"]], hd.BAITS[data["bait"]]
        bait_qty = int(data["baits"].get(data["bait"], 0))
        left = cooldown_left(user, "hunt")
        lines = [
            f"# {self.em('yan29_ui_forest', guild)} Săn Thú — "
            f"{zone['label']}",
            f"Cấp **{level}** • Album "
            f"**{len(data['collection'])}/180** • Đã bắt "
            f"**{data['caught']}** con",
            f"{self.em(trap['emoji'], guild)} {trap['label']} • "
            f"{self.em(bait['emoji'], guild)} {bait['label']} "
            f"x{bait_qty} • "
            f"**{nk.gold_of(user):,} $** {self.gold(guild)}",
            (f"Hồi chiêu, mở lại <t:{int(time.time() + left)}:R> • "
             if left > 0 else "Sẵn sàng đi săn • ")
            + f"Pity Siêu hiếm+ còn "
              f"**{max(0, hd.PITY_RARE - data['pity'])}** lượt",
        ]
        if int(data["caught"]) == 0:
            lines.append("Người mới: lần đầu chắc bắt được thú.")
        if note:
            lines.append(note)
        uid = member.id
        rows = [
            [self._btn(uid, "tracks", "Đi săn", guild,
                       "yan29_ui_tracks",
                       style=discord.ButtonStyle.success,
                       disabled=left > 0),
             self._btn(uid, "zones", "Đổi khu", guild,
                       "yan29_ui_compass"),
             self._btn(uid, "album", "Album", guild,
                       "yan29_ui_album"),
             self._btn(uid, "shop", "Shop", guild, self._trap_icon(data))],
            [self._btn(uid, "quest", "Nhiệm vụ", guild,
                        "yan29_ui_quest"),
             self._btn(uid, "freebait", "Mồi free", guild,
                        hd.BAITS[hd.FREE_BAIT]["emoji"]),
             self._btn(uid, "top", "Top thú", guild,
                        "yan29_ui_crown"),
             self._btn(uid, "detail", "Chi tiết", guild,
                        "yan29_ui_leaf")],
        ]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GREEN, rows=rows)

    def detail_view(self, member, guild=None):
        """Chi tiết ephemeral: cơ hội/EV/dấu vết/hướng dẫn."""
        user = self._user(member.id)
        data = hd.state_of(user)
        zone = hd.ZONES[data["zone"]]
        trap, bait = hd.TRAPS[data["trap"]], hd.BAITS[data["bait"]]
        ev = hd.expected_value(data["zone"], trap["rare"] * bait["rare"])
        weights, total = zone["weights"], sum(zone["weights"])
        chance = " • ".join(
            f"{hd.RARITIES[i][1]} {weights[i] / total * 100:.1f}%"
            for i in range(5) if weights[i] / total >= 0.001)
        missing = [k for k in hd.zone_species(data["zone"])
                   if k not in data["collection"]]
        lines = [
            f"# {self.em('yan29_ui_leaf', guild)} Chi Tiết Săn Thú",
            f"**{zone['label']}:** {zone['desc']}",
            f"Cơ hội: {chance}",
            f"Ước tính ~**{ev:.0f} $**/lượt trước tiền mồi • "
            f"hồi chiêu 30 phút",
            f"Bẫy {trap['label']}: bắt +{trap['catch']}%, hiếm "
            f"x{trap['rare']} • Mồi {bait['label']}: "
            f"{bait['price']} $/cái, hiếm x{bait['rare']}",
            "**Theo dấu:** bắt ~85%, hiếm x1.8. **Đặt bẫy:** bắt "
            "~97%. **Bỏ qua:** không tốn mồi/hồi chiêu.",
        ]
        if missing:
            k = missing[0]
            lines.append(
                f"Khu này còn thiếu {len(missing)} loài, vd "
                f"{self.animal_em(k, guild)} "
                f"**{hd.SPECIES[k]['label']}**")
        lines += [
            "Người mới tặng bẫy gỗ + 10 lá thơm, lần đầu chắc bắt "
            "được. Bắt xong chọn Bán ngay hoặc Giữ trưng bày.",
            "SHINY bán x5. Pity 20 lượt chắc Siêu hiếm+. Hết mồi "
            "bấm Mồi free hoặc Shop.",
        ]
        rows = [[self._btn(member.id, "tracks", "Đi săn", guild,
                           "yan29_ui_tracks",
                           style=discord.ButtonStyle.success),
                 self._btn(member.id, "home", "Board săn", guild,
                           "yan29_ui_forest")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GREEN, rows=rows)

    def tracks_view(self, member, guild=None):
        user = self._user(member.id)
        data = hd.state_of(user)
        zone = hd.ZONES[data["zone"]]
        text = (
            f"# {self.em('yan29_ui_tracks', guild)} Dấu Vết — "
            f"{zone['label']}\n"
            f"**Theo dấu** bắt ~85%, hiếm x1.8 • **Đặt bẫy** bắt "
            f"~97% • **Bỏ qua** không tốn lượt")
        uid = member.id
        rows = [[
            self._btn(uid, "hunt", "Theo dấu", guild,
                      "yan29_ui_tracks",
                      style=discord.ButtonStyle.danger, arg="track"),
            self._btn(uid, "hunt", "Đặt bẫy", guild, self._trap_icon(data),
                      style=discord.ButtonStyle.success, arg="trap"),
            self._btn(uid, "home", "Bỏ qua", guild, "yan29_ui_leaf"),
        ]]
        return BoardView(timeout=None).set_board(
            text=text, accent=TEAL, rows=rows)

    def pending_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = hd.state_of(user)
        pending = data.get("pending")
        if not pending:
            return self.home_view(member, guild, note)
        sp = hd.SPECIES[pending["kind"]]
        shiny = (f" {self.em('yan29_ui_sparkles', guild)} "
                 f"**SHINY x5!**" if pending.get("shiny") else "")
        text = (
            f"# {self.animal_em(pending['kind'], guild)} {sp['label']}\n"
            f"**{hd.RARITY_LABEL[sp['rarity']]}** • "
            f"**{pending['kg']:.1f} kg**{shiny} • Bán "
            f"**+{pending['value']:,} $** {self.gold(guild)} hoặc "
            f"giữ trưng bày\n"
            f"Album **{len(data['collection'])}/180** • Số dư "
            f"**{nk.gold_of(user):,} $** {self.gold(guild)}"
            + (f"\n{note}" if note else ""))
        uid = member.id
        rows = [[
            self._btn(uid, "sell", "Bán ngay", guild, "yan29_ui_bag",
                      style=discord.ButtonStyle.success),
            self._btn(uid, "keep", "Giữ trưng bày", guild,
                      "yan29_ui_crown",
                      style=discord.ButtonStyle.primary),
            self._btn(uid, "album", "Album", guild, "yan29_ui_album"),
        ]]
        return BoardView(timeout=None).set_board(
            text=text, accent=RARITY_COLOR[sp["rarity"]], rows=rows)

    def zones_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = hd.state_of(user)
        lines = [f"# {self.em('yan29_ui_compass', guild)} Chọn Khu Săn"]
        options = []
        for key in hd.ZONE_ORDER:
            info = hd.ZONES[key]
            unlocked, why = hd.zone_unlocked(data, key)
            owned = sum(1 for k in hd.zone_species(key)
                        if k in data["collection"])
            mark = self.em("yan10_tick" if unlocked else "yan10_cross",
                           guild)
            lines.append(
                f"{mark} **{info['label']}** — đã có {owned}/30"
                + ("" if unlocked else f" • {why}"))
            options.append(discord.SelectOption(
                label=info["label"] + ("" if unlocked else " (chưa mở)"),
                value=key,
                emoji=_btn_emoji(self.em(
                    "yan10_tick" if unlocked else "yan10_cross",
                    guild)),
                description=f"30 loài • cấp {info['level']} • "
                            f"{info['caught']} lần bắt"))
        if note:
            lines.append(note)
        rows = [[HuntSelect(member.id, "zone", "Chọn khu săn",
                            options)],
                [self._btn(member.id, "home", "Về board săn", guild,
                           "yan29_ui_forest",
                           style=discord.ButtonStyle.primary)]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=TEAL, rows=rows)

    def album_view(self, member, guild=None, page=0, rarity="all",
                   query=""):
        user = self._user(member.id)
        data = hd.state_of(user)
        keys = list(hd.SPECIES)
        if rarity != "all":
            keys = [k for k in keys if hd.SPECIES[k]["rarity"] == rarity]
        if query:
            q = _norm(query)
            keys = [k for k in keys
                    if q in _norm(hd.SPECIES[k]["label"]) or q in k]
        pages = max(1, (len(keys) + PAGE - 1) // PAGE)
        page = max(0, min(page, pages - 1))
        chunk = keys[page * PAGE:(page + 1) * PAGE]
        lines = [f"# {self.em('yan29_ui_album', guild)} Album Thú "
                 f"{len(data['collection'])}/180 loài"]
        if query:
            lines.append(f"Tìm: **{query}** — {len(keys)} kết quả")
        for k in chunk:
            sp = hd.SPECIES[k]
            got = int(data["collection"].get(k, 0))
            rec = data["records"].get(k)
            lines.append(
                f"{self.animal_em(k, guild)} **{sp['label']}** "
                f"[{hd.RARITY_LABEL[sp['rarity']]}] "
                f"{'x' + str(got) if got else 'chưa có'} • "
                f"~{sp['sell']:,} $ {self.gold(guild)}"
                + (f" • kỷ lục {rec['kg']:.1f}kg" if rec else ""))
        lines.append(f"Trang {page + 1}/{pages}")
        options = [discord.SelectOption(
            label="Tất cả bậc", value="all",
            emoji=_btn_emoji(self.em("yan29_ui_album", guild)),
            description="180 loài mọi bậc")]
        options += [discord.SelectOption(
            label=r[1], value=r[0],
            emoji=_btn_emoji(self.em("yan29_ui_sparkles", guild)),
            description=f"Chỉ thú bậc {r[1]}") for r in hd.RARITIES]
        feature = [discord.SelectOption(
            label=hd.SPECIES[k]["label"][:100], value=k,
            emoji=_btn_emoji(self.animal_em(k, guild)),
            description=f"{hd.RARITY_LABEL[hd.SPECIES[k]['rarity']]}"
                        f" • ~{hd.SPECIES[k]['sell']:,} $ • "
                        "trưng bày iyme")
            for k in chunk if k in data["collection"]][:25]
        rows = [[HuntSelect(member.id, "rarity", "Lọc theo bậc",
                            options)]]
        if feature:
            rows.append([HuntSelect(member.id, "feature",
                                    "Chọn thú trưng bày (iyme)",
                                    feature)])
        rows.append([
            self._btn(member.id, "albumprev", "Trước", guild,
                      "yan29_ui_compass",
                      arg=f"{rarity}-{max(0, page - 1)}"
                      + (f"-{_query_token(query)}"
                         if _query_token(query) else ""),
                      disabled=page <= 0),
            self._btn(member.id, "albumnext", "Sau", guild,
                      "yan29_ui_leaf",
                      arg=f"{rarity}-{min(pages - 1, page + 1)}"
                      + (f"-{_query_token(query)}"
                         if _query_token(query) else ""),
                      disabled=page >= pages - 1),
            self._btn(member.id, "home", "Về board săn", guild,
                      "yan29_ui_forest")])
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PURPLE, rows=rows)

    def shop_view(self, member, guild=None, note=""):
        """Shop bẫy/mồi: list gọn để nhìn + 1 select kiểu help
        'Chọn món muốn mua' (bẫy/mồi/mồi miễn phí), chọn xong
        qua board xác nhận Mua ngay/Hủy, không lưới nút dài."""
        user = self._user(member.id)
        data = hd.state_of(user)
        lines = [f"# {self.em(self._trap_icon(data), guild)} Shop Bẫy & Mồi",
                 f"Số dư **{nk.gold_of(user):,} $** {self.gold(guild)}",
                 "**Bẫy săn** — chọn ở menu dưới để mua/dùng:"]
        options = []
        for key, trap in hd.TRAPS.items():
            state = ("đang dùng" if data["trap"] == key else
                     "đã có" if key in data["traps"] else
                     f"{trap['price']:,} $")
            lines.append(f"{self.em(trap['emoji'], guild)} "
                         f"**{trap['label']}** — {state} • bắt "
                         f"+{trap['catch']}% • hiếm x{trap['rare']}")
            # Giá một lần: chưa có state đã là giá.
            desc = (f"{state} • bắt +{trap['catch']}% • "
                    f"hiếm x{trap['rare']}")
            options.append(discord.SelectOption(
                label=trap["label"][:100], value=f"trap:{key}",
                emoji=_btn_emoji(self.em(trap["emoji"], guild)),
                description=f"Bẫy săn • {desc}"[:100]))
        lines.append("**Mồi săn** — mua x10, dùng luôn:")
        for key, bait in hd.BAITS.items():
            qty = int(data["baits"].get(key, 0))
            lines.append(f"{self.em(bait['emoji'], guild)} "
                         f"**{bait['label']}** x{qty} — "
                         f"{bait['price']} $/cái • hiếm x{bait['rare']}")
            options.append(discord.SelectOption(
                label=f"{bait['label']} x10"[:100],
                value=f"bait:{key}",
                emoji=_btn_emoji(self.em(bait["emoji"], guild)),
                description=f"Mồi săn • {bait['price'] * 10:,} $ "
                            f"• kho x{qty} • hiếm x{bait['rare']}"
                            [:100]))
        options.append(discord.SelectOption(
            label="Mồi miễn phí", value="free:",
            emoji=_btn_emoji(self.em(
                hd.BAITS[hd.FREE_BAIT]["emoji"], guild)),
            description=f"Mồi săn • 0 $ • nhận "
                        f"{hd.FREE_BAIT_QTY} lá thơm, hồi "
                        f"{hd.FREE_BAIT_CD // 3600} giờ"[:100]))
        if note:
            lines.append(note)
        uid = member.id
        rows = [[HuntSelect(uid, "shopbuy", "Chọn món muốn mua",
                            options)],
                [self._btn(uid, "home", "Về board săn", guild,
                           "yan29_ui_forest",
                           style=discord.ButtonStyle.primary)]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=rows)

    def shop_confirm_view(self, member, guild, kind, key):
        """Xác nhận mua bẫy/mồi: giá + số dư, Mua ngay/Hủy.
        Bẫy đã có thì nút thành Dùng bẫy này, đang dùng/thiếu $
        thì khóa nút và ghi rõ lý do."""
        user = self._user(member.id)
        data = hd.state_of(user)
        uid = member.id
        balance = nk.gold_of(user)
        if kind == "trap":
            trap = hd.TRAPS[key]
            owned = key in data["traps"]
            using = data["trap"] == key
            price = 0 if owned else trap["price"]
            lines = [f"# {self.em(trap['emoji'], guild)} "
                     f"{trap['label']}",
                     f"Giá **{price:,} $** {self.gold(guild)} • "
                     f"số dư **{balance:,} $**"
                     + (" • đang dùng" if using else
                        " • đã có" if owned else ""),
                     f"Bắt +{trap['catch']}% • hiếm x{trap['rare']}. "
                     f"{trap['desc']}"]
            label = ("Đang dùng" if using else
                     "Dùng bẫy này" if owned else
                     f"Mua ngay • {price:,} $")
            main = self._btn(uid, "buytrap", label, guild,
                             trap["emoji"], arg=key,
                             style=discord.ButtonStyle.success,
                             disabled=using or balance < price)
        elif kind == "bait":
            bait = hd.BAITS[key]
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
            lines = [f"# {self.em(hd.BAITS[hd.FREE_BAIT]['emoji'], guild)} "
                     "Mồi miễn phí",
                     f"Nhận **{hd.FREE_BAIT_QTY} lá thơm** • 0 $ • "
                     f"hồi {hd.FREE_BAIT_CD // 3600} giờ/lần"]
            main = self._btn(uid, "freebaitshop", "Nhận mồi", guild,
                             hd.BAITS[hd.FREE_BAIT]["emoji"],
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
        data = hd.state_of(user)
        items = hd.daily_quests(data, time.time())
        self._save(user)
        lines = [f"# {self.em('yan29_ui_quest', guild)} "
                 f"Nhiệm Vụ Săn Thú"]
        buttons = []
        for i, q in enumerate(items):
            state = ("đã nhận" if q["claimed"] else
                     "xong — bấm nhận" if q["progress"] >= q["target"]
                     else f"{q['progress']}/{q['target']}")
            lines.append(f"**{i + 1}. {q['label']}** — {state} • "
                         f"thưởng **{q['reward']:,} $** {self.gold(guild)}")
            buttons.append(self._btn(
                member.id, "claimquest", f"Nhận {i + 1}", guild,
                "yan29_ui_quest",
                arg=str(i), disabled=q["claimed"]
                or q["progress"] < q["target"],
                style=discord.ButtonStyle.success))
        if note:
            lines.append(note)
        rows = [buttons,
                [self._btn(member.id, "tracks", "Đi săn", guild,
                           "yan29_ui_tracks"),
                 self._btn(member.id, "home", "Về board săn", guild,
                           "yan29_ui_forest")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PINK, rows=rows)

    def top_view(self, member, guild=None):
        rows = []
        for u in self.store.list_all("users"):
            data = u.get("hunt") or {}
            best = data.get("best")
            if best and best.get("kind") in hd.SPECIES:
                rows.append((int(best.get("value", 0)), u["_id"], best,
                             len(data.get("collection") or {})))
        rows.sort(reverse=True)
        lines = [f"# {self.em('yan29_ui_crown', guild)} "
                 f"Bảng Thú To & Hiếm (toàn cục)"]
        for i, (value, uid, best, owned) in enumerate(rows[:10], 1):
            sp = hd.SPECIES[best["kind"]]
            name = f"Người chơi #{str(uid)[-4:]}"
            if guild:
                m = guild.get_member(int(uid))
                if m:
                    name = m.display_name
            lines.append(
                f"**{i}.** {name} — {self.animal_em(best['kind'], guild)} "
                f"**{sp['label']}** {best['kg']:.1f}kg • "
                f"{value:,} $ {self.gold(guild)}")
        if not rows:
            lines.append("Chưa ai bắt được thú.")
        rows_btn = [[self._btn(member.id, "tracks", "Đi săn", guild,
                               "yan29_ui_tracks"),
                     self._btn(member.id, "home", "Về board săn",
                               guild, "yan29_ui_forest")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=rows_btn)

    async def _do_hunt(self, interaction, choice):
        member, guild = interaction.user, interaction.guild
        lock = self._locks.setdefault(member.id, asyncio.Lock())
        if lock.locked():
            return await interaction.followup.send(
                "Đang săn rồi, chờ chút nhé.", ephemeral=True)
        async with lock:
            user = self._user(member.id)
            left = cooldown_left(user, "hunt")
            if left > 0:
                return await interaction.edit_original_response(
                    **board_kwargs(self.home_view(member, guild)))
            # Ghi cooldown trước, kết quả chốt + lưu trước animation.
            user["earn_cd_hunt"] = time.time()
            result, error = hd.hunt_once(user, time.time(), choice,
                                         self.rng)
            if error:
                user.pop("earn_cd_hunt", None)
                self._save(user)
                return await interaction.edit_original_response(
                    **board_kwargs(self.home_view(member, guild, error)))
            self._save(user)
            zone = hd.ZONES[result["zone"]]
            frames = [
                f"# {self.em('yan29_ui_forest', guild)} Vào "
                f"{zone['label']}...\n{member.mention} "
                f"{'lần theo dấu chân trong rừng' if choice == 'track' else 'đặt bẫy rồi nấp sau bụi cây'}...",
                f"# {self.em('yan29_ui_tracks', guild)} Bụi cây rung động!\n"
                f"Có gì đó đang tới gần...",
            ]
            for frame in frames:
                await interaction.edit_original_response(**board_kwargs(
                    BoardView(timeout=None).set_board(
                        text=frame, accent=GREEN, rows=[])))
                await asyncio.sleep(0.8)
            if not result["ok"]:
                text = (
                    f"# {self.em('yan29_ui_leaf', guild)} Thú chạy mất!\n"
                    f"+3 XP • pity +1 • hồi "
                    f"{fmt_left(COOLDOWNS['hunt'])} • Số dư "
                    f"**{nk.gold_of(user):,} $** {self.gold(guild)}")
                rows = [[self._btn(member.id, "home", "Về board săn",
                                   guild, "yan29_ui_forest"),
                         self._btn(member.id, "album", "Album", guild,
                                   "yan29_ui_album")]]
                return await interaction.edit_original_response(
                    **board_kwargs(BoardView(timeout=None).set_board(
                        text=text, accent=GREY, rows=rows)))
            extras = []
            if result["is_new"]:
                extras.append(f"Loài mới ({result['collection']}/180)")
            if result["is_record"]:
                extras.append("Kỷ lục mới")
            if result["level_up"]:
                extras.append(f"Lên cấp {result['level']}")
            note = " • ".join(extras)
            await interaction.edit_original_response(**board_kwargs(
                self.pending_view(member, guild, note)))

    async def handle(self, interaction, uid, action, arg):
        if interaction.user.id != uid:
            return await interaction.response.send_message(
                "Board này của người khác. Gõ `iyhunt` mở board của "
                "cậu nhé.", ephemeral=True)
        await ack_interaction(interaction)
        member, guild = interaction.user, interaction.guild

        async def edit(view):
            await interaction.edit_original_response(
                **board_kwargs(view))

        user = self._user(uid)
        data = hd.state_of(user)
        if action == "tracks":
            if data.get("pending"):
                return await edit(self.pending_view(member, guild))
            return await edit(self.tracks_view(member, guild))
        if action == "hunt" and arg in ("track", "trap"):
            return await self._do_hunt(interaction, arg)
        if action == "detail":
            return await interaction.followup.send(
                view=self.detail_view(member, guild), ephemeral=True)
        if action == "home":
            return await edit(self.home_view(member, guild))
        if action == "zones":
            return await edit(self.zones_view(member, guild))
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
        if action == "bal":
            return await interaction.followup.send(
                f"{self.em('yan29_ui_bag', guild)} {member.mention} có "
                f"**{nk.gold_of(user):,} $** {self.gold(guild)}.",
                ephemeral=True)
        if action == "sell" or action == "keep":
            pending = data.get("pending")
            if not pending:
                return await edit(self.home_view(
                    member, guild, "Không còn thú chờ quyết định."))
            data["pending"] = None  # chốt một lần trước cộng tiền
            if action == "sell":
                nk.add_gold(user, int(pending["value"]))
                hd._quest_progress(data, time.time(), "sell",
                                   int(pending["value"]))
                note = (f"Đã bán **{hd.SPECIES[pending['kind']]['label']}**"
                        f" được **+{pending['value']:,} $** "
                        f"{self.gold(guild)}.")
            else:
                data["featured"] = pending["kind"]
                note = (f"Đã giữ **{hd.SPECIES[pending['kind']]['label']}**"
                        f" làm thú trưng bày trên `iyme`.")
            self._save(user)
            return await edit(self.home_view(member, guild, note))
        if action == "freebaitshop":
            wait = hd.FREE_BAIT_CD - (time.time()
                                      - float(data.get("free_bait_at", 0)))
            if wait > 0 and data.get("free_bait_at"):
                note = (f"Mồi miễn phí hồi sau "
                        f"{int(wait // 60) + 1} phút nữa.")
            else:
                data["free_bait_at"] = time.time()
                data["baits"][hd.FREE_BAIT] = int(
                    data["baits"].get(hd.FREE_BAIT, 0)) \
                    + hd.FREE_BAIT_QTY
                note = f"Đã nhận **{hd.FREE_BAIT_QTY} lá thơm miễn phí**."
            self._save(user)
            return await edit(self.shop_view(member, guild, note))
        if action == "freebait":
            wait = hd.FREE_BAIT_CD - (time.time()
                                      - float(data.get("free_bait_at", 0)))
            if wait > 0 and data.get("free_bait_at"):
                note = (f"Mồi miễn phí hồi sau "
                        f"{int(wait // 60) + 1} phút nữa.")
            else:
                data["free_bait_at"] = time.time()
                data["baits"][hd.FREE_BAIT] = int(
                    data["baits"].get(hd.FREE_BAIT, 0)) \
                    + hd.FREE_BAIT_QTY
                note = f"Đã nhận **{hd.FREE_BAIT_QTY} lá thơm miễn phí**."
            self._save(user)
            return await edit(self.home_view(member, guild, note))
        if action == "buytrap":
            trap = hd.TRAPS.get(arg)
            if not trap:
                return await edit(self.shop_view(member, guild))
            if arg not in data["traps"]:
                if nk.gold_of(user) < trap["price"]:
                    return await edit(self.shop_view(
                        member, guild,
                        f"Không đủ $: cần {trap['price']:,}, cậu có "
                        f"{nk.gold_of(user):,} $."))
                nk.add_gold(user, -trap["price"])
                data["traps"].append(arg)
            data["trap"] = arg
            self._save(user)
            return await edit(self.shop_view(
                member, guild, f"Đang dùng **{trap['label']}**."))
        if action == "buybait":
            bait = hd.BAITS.get(arg)
            if not bait:
                return await edit(self.shop_view(member, guild))
            cost = bait["price"] * 10
            if nk.gold_of(user) < cost:
                return await edit(self.shop_view(
                    member, guild,
                    f"Không đủ $: cần {cost:,}, cậu có "
                    f"{nk.gold_of(user):,} $."))
            nk.add_gold(user, -cost)
            data["baits"][arg] = int(data["baits"].get(arg, 0)) + 10
            data["bait"] = arg
            self._save(user)
            return await edit(self.shop_view(
                member, guild,
                f"Đã mua 10 **{bait['label']}** và dùng luôn."))
        if action == "claimquest":
            items = hd.daily_quests(data, time.time())
            idx = int(arg or 0)
            if not (0 <= idx < len(items)):
                return await edit(self.quest_view(member, guild))
            q = items[idx]
            if q["claimed"] or q["progress"] < q["target"]:
                note = "Nhiệm vụ chưa xong hoặc đã nhận rồi."
            else:
                q["claimed"] = True
                nk.add_gold(user, q["reward"])
                note = (f"Nhận thưởng **+{q['reward']:,} $** "
                        f"{self.gold(guild)}.")
            self._save(user)
            return await edit(self.quest_view(member, guild, note))
        return await edit(self.home_view(member, guild))

    async def handle_select(self, interaction, uid, kind, value):
        if interaction.user.id != uid:
            return await interaction.response.send_message(
                "Board này của người khác. Gõ `iyhunt` nhé.",
                ephemeral=True)
        await ack_interaction(interaction)
        member, guild = interaction.user, interaction.guild
        user = self._user(uid)
        data = hd.state_of(user)
        if kind == "shopbuy":
            skind, _, key = value.partition(":")
            catalog = {"trap": hd.TRAPS, "bait": hd.BAITS}.get(skind)
            if skind != "free" and (catalog is None
                                    or key not in catalog):
                view = self.shop_view(member, guild)
            else:
                view = self.shop_confirm_view(member, guild,
                                              skind, key)
        elif kind == "zone":
            unlocked, why = hd.zone_unlocked(data, value)
            if unlocked:
                data["zone"] = value
                self._save(user)
                view = self.home_view(
                    member, guild,
                    f"Đã tới **{hd.ZONES[value]['label']}**.")
            else:
                view = self.zones_view(
                    member, guild,
                    f"{hd.ZONES[value]['label']} chưa mở: {why}")
        elif kind == "rarity":
            view = self.album_view(member, guild, 0, value)
        elif kind == "feature" and value in hd.SPECIES:
            data["featured"] = value
            self._save(user)
            await interaction.edit_original_response(**board_kwargs(
                self.album_view(member, guild)))
            return await interaction.followup.send(
                f"{self.animal_em(value, guild)} Đã trưng bày "
                f"**{hd.SPECIES[value]['label']}** lên `iyme`.",
                ephemeral=True)
        else:
            view = self.home_view(member, guild)
        await interaction.edit_original_response(**board_kwargs(view))

    @commands.hybrid_group(
        name="hunt", description="Săn thú 180 loài kiếm $",
        invoke_without_command=True, aliases=["santhu"])
    async def hunt(self, ctx):
        await ctx.send(view=self.home_view(ctx.author, ctx.guild))

    @hunt.command(name="album", description="Album 180 loài thú")
    @discord.app_commands.describe(tim="Tên thú muốn tìm")
    async def hunt_album(self, ctx, *, tim: str = ""):
        await ctx.send(view=self.album_view(ctx.author, ctx.guild,
                                            query=tim))
