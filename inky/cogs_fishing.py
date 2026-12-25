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
PAGE = 12


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn") \
        .replace("đ", "d")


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
        return self.em(fd.FAMILY_FALLBACK[sp["family"]], guild) or got

    def gold(self, guild=None):
        return self.em("yan8_gold", guild)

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
        user = self._user(member.id)
        data = gl.fish_of(user)
        level, xp_in, xp_need = gl.fish_level(int(data["xp"]))
        zone = fd.ZONES[data["zone"]]
        rod = fd.RODS[data["rod"]]
        bait = fd.BAITS[data["bait"]]
        bait_qty = int(data["baits"].get(data["bait"], 0))
        weather = gl.fishing_weather(time.time())
        ev = fd.expected_value(data["zone"], rod["rare"], bait["rare"])
        weights = zone["weights"]
        total_w = sum(weights)
        chance = " • ".join(
            f"{fd.RARITIES[i][1]} {weights[i] / total_w * 100:.1f}%"
            for i in range(5) if weights[i] / total_w >= 0.001)
        tutorial = ""
        if int(data["caught"]) < 5:
            tutorial = (f"\n**Người mới ({data['caught']}/5):** bấm "
                        f"**Câu ngay** — 5 lần đầu chắc chắn có cá, "
                        f"lần 5 có cá Hiếm. Cá thường tự bán lấy Gold, "
                        f"cá quý bot giữ trong Túi cá cho cậu.")
        missing = [k for k in fd.zone_species(data["zone"])
                   if k not in data["collection"]]
        hint = ""
        if missing:
            k = missing[0]
            hint = (f"\nAlbum còn thiếu ở khu này: "
                    f"{self.fish_em(k, guild)} **{fd.SPECIES[k]['label']}**"
                    f" ({fd.RARITY_LABEL[fd.SPECIES[k]['rarity']]}) "
                    f"và {len(missing) - 1} loài nữa.")
        event = self._event(interaction_channel=None)
        text = (
            f"# {self.em('yan28_ui_rod', guild)} Câu Cá — "
            f"{zone['label']}\n"
            f"{member.mention} • Cấp câu cá **{level}** "
            f"({xp_in}/{xp_need} XP) • Đã câu **{data['caught']}** lần • "
            f"Album **{len(data['collection'])}/320** loài\n"
            f"{self.em('yan28_ui_wave', guild)} {zone['desc']}\n"
            f"**Cần:** {rod['label']} (cá hiếm x{rod['rare']}, chờ "
            f"{rod['cd']}s) • **Mồi:** {bait['label']} x{bait_qty} "
            f"(mua {bait['price']} Gold/cái, cá hiếm x{bait['rare']})\n"
            f"**Cơ hội khu này:** {chance}\n"
            f"**Ước tính:** trung bình khoảng **{ev:.0f}** "
            f"{self.gold(guild)}/lần trước tiền mồi • "
            f"Thời tiết: **{weather['label']}**"
            f"{' (cá hiếm dễ cắn hơn)' if weather['rare'] > 1 else ''}\n"
            f"Pity: còn **{max(0, fd.PITY_RARE - data['pity_rare'])}** "
            f"lần nữa chắc chắn Siêu hiếm+ • Chuỗi câu "
            f"**x{data['combo']}** • Túi **{len(data['bag_items'])}"
            f"/{fd.BAG_MAX}** • Số dư **{nk.gold_of(user):,}** "
            f"{self.gold(guild)}"
            f"{tutorial}{hint}"
            + (f"\n{note}" if note else ""))
        uid = member.id
        rows = [
            [self._btn(uid, "cast", "Câu ngay", guild, "yan28_ui_rod",
                       style=discord.ButtonStyle.success),
             self._btn(uid, "zones", "Đổi khu", guild,
                       "yan28_ui_compass"),
             self._btn(uid, "bag", "Túi cá", guild, "yan28_ui_basket"),
             self._btn(uid, "album", "Album 320", guild,
                       "yan28_ui_star")],
            [self._btn(uid, "shop", "Shop cần/mồi", guild,
                       "yan28_ui_bag"),
             self._btn(uid, "quest", "Nhiệm vụ ngày", guild,
                       "yan28_ui_sparkles"),
             self._btn(uid, "sellall", "Bán hết", guild,
                       "yan28_ui_coin"),
             self._btn(uid, "bal", "Số dư", guild, "yan12_bag")],
            [self._btn(uid, "freebait", "Nhận mồi miễn phí", guild,
                       "yan28_ui_bait"),
             self._btn(uid, "top", "Cá to/hiếm", guild,
                       "yan28_ui_crown"),
             self._btn(uid, "help", "Hướng dẫn", guild,
                       "yan28_ui_hook")],
        ]
        return BoardView(timeout=None).set_board(
            text=text, accent=BLUE, rows=rows)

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
                f"{mark} **{info['label']}** — {count} loài "
                f"(đã có {owned}) • {info['desc']}"
                + ("" if unlocked else f"\nMở khóa: {why}"))
            options.append(discord.SelectOption(
                label=info["label"] + ("" if unlocked else " (chưa mở)"),
                value=key, description=f"{count} loài • cấp "
                f"{info['level']} • {info['caught']} lần câu"))
        if note:
            lines.append(note)
        uid = member.id
        rows = [[FishSelect(uid, "zone", "Chọn khu câu", options)],
                [self._btn(uid, "home", "Về board câu", guild,
                           "yan28_ui_rod",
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
            lines.append("Túi trống. Cá Thường/Hiếm đang tự bán; "
                         "cá quý hơn sẽ vào túi. Bấm Câu ngay nhé.")
        for item in items[:15]:
            sp = fd.SPECIES[item["kind"]]
            lock = " • đã khóa" if item["kind"] in data["locked"] else ""
            shiny = " • SHINY x5" if item.get("shiny") else ""
            lines.append(
                f"{self.fish_em(item['kind'], guild)} "
                f"**{sp['label']}** [{fd.RARITY_LABEL[sp['rarity']]}] "
                f"{item['cm']:.0f}cm • **{item['value']:,}** "
                f"{self.gold(guild)}{shiny}{lock}")
        if len(items) > 15:
            lines.append(f"…và {len(items) - 15} con nữa "
                         f"(bán hết vẫn tính đủ).")
        total = sum(i["value"] for i in items
                    if i["kind"] not in data["locked"])
        tier = data.get("autosell_tier", "all")
        tier_label = {"all": "tất cả", "thuong": "Thường",
                      "hiem": "Thường+Hiếm",
                      "sieu_hiem": "tới Siêu hiếm"}.get(tier, tier)
        lines.append(
            f"Bán được ngay: **{total:,}** {self.gold(guild)} • "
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
            [self._btn(uid, "cast", "Câu ngay", guild, "yan28_ui_rod"),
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
                f"[{fd.RARITY_LABEL[sp['rarity']]} • "
                f"{fd.ZONES[sp['zone']]['label']}] {state} • "
                f"~{sp['sell']:,} {self.gold(guild)}{rec_text}")
        lines.append(f"Trang {page + 1}/{pages} • "
                     f"Bấm Trưng bày để hiện cá đẹp nhất lên iyme "
                     f"(chọn loài đã bắt ở trang này).")
        uid = member.id
        options = [discord.SelectOption(label="Tất cả bậc", value="all")]
        options += [discord.SelectOption(label=label, value=key)
                    for key, _l, *_ in [(r[0], r[1]) for r in fd.RARITIES]
                    for label in [_l]]
        feature_opts = [
            discord.SelectOption(
                label=fd.SPECIES[k]["label"][:100], value=k,
                description=fd.RARITY_LABEL[fd.SPECIES[k]["rarity"]])
            for k in chunk if k in data["collection"]][:25]
        rows = [[FishSelect(uid, "rarity", "Lọc theo bậc", options)]]
        if feature_opts:
            rows.append([FishSelect(uid, "feature",
                                    "Chọn cá trưng bày (iyme)",
                                    feature_opts)])
        rows.append([
            self._btn(uid, "album", "Trước", guild, arg=f"{rarity}-{page - 1}",
                      disabled=page <= 0),
            self._btn(uid, "album", "Sau", guild, arg=f"{rarity}-{page + 1}",
                      disabled=page >= pages - 1),
            self._btn(uid, "home", "Về board câu", guild,
                      "yan28_ui_rod")])
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PURPLE, rows=rows)

    def shop_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        lines = [f"# {self.em('yan28_ui_bag', guild)} Shop Cần & Mồi",
                 f"Số dư **{nk.gold_of(user):,}** {self.gold(guild)} • "
                 f"Mồi miễn phí: 10 mồi thường mỗi giờ.",
                 "**Cần câu** (mua 1 lần, bấm để dùng):"]
        for key, rod in fd.RODS.items():
            state = ("đang dùng" if data["rod"] == key else
                     "đã có" if key in data["rods"] else
                     f"{rod['price']:,} Gold")
            lines.append(f"{self.em('yan28_ui_rod', guild)} "
                         f"**{rod['label']}** — {state} • cá hiếm "
                         f"x{rod['rare']} • chờ {rod['cd']}s • "
                         f"{rod['desc']}")
        lines.append("**Mồi** (bấm mua x10 và dùng luôn):")
        for key, bait in fd.BAITS.items():
            qty = int(data["baits"].get(key, 0))
            lines.append(f"{self.em('yan28_ui_bait', guild)} "
                         f"**{bait['label']}** x{qty} — "
                         f"{bait['price']} Gold/cái • cá hiếm "
                         f"x{bait['rare']} • shiny x{bait['shiny']} • "
                         f"{bait['desc']}")
        if note:
            lines.append(note)
        uid = member.id
        rod_row = [self._btn(uid, "buyrod", rod["label"].replace(
            "Cần ", ""), guild, arg=key,
            style=discord.ButtonStyle.success
            if data["rod"] == key else None)
            for key, rod in list(fd.RODS.items())[:3]]
        rod_row2 = [self._btn(uid, "buyrod", rod["label"].replace(
            "Cần ", ""), guild, arg=key,
            style=discord.ButtonStyle.success
            if data["rod"] == key else None)
            for key, rod in list(fd.RODS.items())[3:]]
        bait_row = [self._btn(uid, "buybait",
                              bait["label"].replace("Mồi ", "") + " x10",
                              guild, arg=key)
                    for key, bait in list(fd.BAITS.items())[:3]]
        bait_row2 = [self._btn(uid, "buybait",
                               bait["label"].replace("Mồi ", "") + " x10",
                               guild, arg=key)
                     for key, bait in list(fd.BAITS.items())[3:]]
        bait_row2.append(self._btn(uid, "freebait", "Mồi miễn phí",
                                   guild, "yan28_ui_bait"))
        rows = [rod_row, rod_row2, bait_row, bait_row2,
                [self._btn(uid, "home", "Về board câu", guild,
                           "yan28_ui_rod",
                           style=discord.ButtonStyle.primary)]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=rows)

    def quest_view(self, member, guild=None, note=""):
        user = self._user(member.id)
        data = gl.fish_of(user)
        items = gl.fish_quests(data, time.time())
        self._save(user)
        lines = [f"# {self.em('yan28_ui_sparkles', guild)} "
                 f"Nhiệm Vụ Câu Cá Hôm Nay",
                 "Nhiệm vụ dễ cho mọi người, không bắt săn cá thần thoại."]
        buttons = []
        for i, q in enumerate(items):
            state = ("đã nhận" if q["claimed"] else
                     "xong — bấm nhận" if q["progress"] >= q["target"]
                     else f"{q['progress']}/{q['target']}")
            lines.append(f"**{i + 1}. {q['label']}** — {state} • "
                         f"thưởng **{q['reward']:,}** {self.gold(guild)}")
            buttons.append(self._btn(
                member.id, "claimquest", f"Nhận {i + 1}", guild,
                arg=str(i), disabled=q["claimed"]
                or q["progress"] < q["target"],
                style=discord.ButtonStyle.success))
        if note:
            lines.append(note)
        rows = [buttons,
                [self._btn(member.id, "cast", "Câu ngay", guild,
                           "yan28_ui_rod"),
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
                f"{value:,} {self.gold(guild)} • album {owned}/320")
        if not rows:
            lines.append("Chưa ai câu được cá. Bấm Câu ngay mở hàng nhé.")
        view_rows = [[self._btn(member.id, "cast", "Câu ngay", guild,
                                "yan28_ui_rod"),
                      self._btn(member.id, "home", "Về board câu",
                                guild, "yan28_ui_wave")]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=view_rows)

    def help_view(self, member, guild=None):
        text = (
            f"# {self.em('yan28_ui_hook', guild)} Hướng Dẫn Câu Cá\n"
            "**1.** Bấm **Câu ngay**. Mỗi lần tốn 1 mồi, chờ vài chục "
            "giây rồi câu tiếp.\n"
            "**2.** Người mới được tặng cần tre + 20 mồi thường, "
            "5 lần đầu chắc chắn có cá.\n"
            "**3.** Cá Thường/Hiếm tự bán lấy Gold. Cá quý vào "
            "**Túi cá**, bấm **Bán hết** khi muốn bán; **Khóa cá quý** "
            "để không bán nhầm.\n"
            "**4.** Lên cấp câu cá để mở **Sông Quê → Bờ Biển → "
            "Biển Sâu → Đảo Thần Thoại** (nút Đổi khu).\n"
            "**5.** Hết mồi: **Nhận mồi miễn phí** 10 cái mỗi giờ "
            "hoặc vào Shop. Cần/mồi xịn giúp cá hiếm cắn dễ hơn.\n"
            "**6.** Cá **SHINY** lấp lánh bán gấp 5. Câu 25 lần "
            "không ra Siêu hiếm+ thì lần sau chắc chắn có (pity).\n"
            "**7.** **Album** có 320 loài, lọc theo bậc, chọn cá "
            "trưng bày hiện lên `iyme`. **Nhiệm vụ ngày** thưởng thêm.\n"
            "Lệnh nhanh: `iyfish` board • `iyfish album <tên>` tìm cá • "
            "`iyfish bag` túi • `iycraft` shop cần.")
        rows = [[self._btn(member.id, "cast", "Câu ngay", guild,
                           "yan28_ui_rod",
                           style=discord.ButtonStyle.success),
                 self._btn(member.id, "home", "Về board câu", guild,
                           "yan28_ui_wave")]]
        return BoardView(timeout=None).set_board(
            text=text, accent=BLUE, rows=rows)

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
            rod_em = self.em("yan28_ui_rod", guild)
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
                     f"**SHINY lấp lánh — giá x5!**"
                     if result["shiny"] else "")
            sold_text = (f"Đã bán luôn: **+{result['value']:,}** "
                         f"{self.gold(guild)}"
                         if result["sold"] else
                         f"Đã vào Túi cá (giá khoảng "
                         f"**{result['value']:,}** {self.gold(guild)})")
            extras = []
            if result["is_new"]:
                extras.append(f"Loài mới vào album "
                              f"({result['collection']}/320)")
            if result["is_record"]:
                extras.append("Kỷ lục kích thước mới")
            if result["level_up"]:
                extras.append(f"Lên cấp câu cá {result['level']} "
                              f"— kiểm tra Đổi khu mở khu mới chưa")
            if result["combo_bonus"]:
                extras.append(f"Chuỗi x{result['combo']} thưởng "
                              f"+{result['combo_bonus']:,} Gold")
            if result["golden_bonus"]:
                extras.append(f"Bắt trúng sự kiện cá vàng cả kênh "
                              f"+{result['golden_bonus']:,} Gold")
            if golden_started:
                extras.append("Cá vàng vừa xuất hiện ở kênh này 10 "
                              "phút — ai câu tiếp đầu tiên nhận "
                              f"+{fd.GOLDEN_BONUS:,} Gold")
            if result["beginner"]:
                extras.append("Mẹo: cá quý bot giữ trong Túi cá, "
                              "bấm Túi cá để xem/bán")
            text = (
                f"# {self.fish_em(result['kind'], guild)} "
                f"{sp['label']}\n"
                f"{member.mention} câu được cá "
                f"**{fd.RARITY_LABEL[sp['rarity']]}** • "
                f"**{result['cm']:.1f} cm**{shiny}\n"
                f"{sold_text} • +{result['xp']} XP • Chuỗi "
                f"x{result['combo']} • Số dư "
                f"**{nk.gold_of(user):,}** {self.gold(guild)}"
                + ("\n" + " • ".join(extras) if extras else ""))
            uid = member.id
            rows = [
                [self._btn(uid, "cast", "Câu tiếp", guild,
                           "yan28_ui_rod",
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
        if action == "album":
            rarity, page = "all", 0
            if "-" in arg:
                rarity, page_s = arg.rsplit("-", 1)
                page = int(page_s) if page_s.lstrip("-").isdigit() else 0
            return await edit(self.album_view(member, guild, page,
                                              rarity))
        if action == "shop":
            return await edit(self.shop_view(member, guild))
        if action == "quest":
            return await edit(self.quest_view(member, guild))
        if action == "top":
            return await edit(self.top_view(member, guild))
        if action == "help":
            return await edit(self.help_view(member, guild))
        if action == "bal":
            return await interaction.followup.send(
                f"{self.em('yan12_bag', guild)} {member.mention} có "
                f"**{nk.gold_of(user):,}** {self.gold(guild)}.",
                ephemeral=True)
        if action == "freebait":
            qty, error = gl.claim_free_bait(user, time.time())
            self._save(user)
            note = error or (f"Đã nhận **{qty} mồi thường miễn phí**. "
                             f"Bấm Câu ngay nhé.")
            return await edit(self.home_view(member, guild, note))
        if action == "sellall":
            total = gl.sell_fish(user, now=time.time())
            self._save(user)
            note = (f"Đã bán cá được **+{total:,}** "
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
                             f"**+{q['reward']:,}** {self.gold(guild)}.")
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
        if kind == "zone":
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
        name="fish", description="Câu cá 320 loài kiếm Gold",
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
            f"Đã bán được **+{total:,}** {self.gold(ctx.guild)}."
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
