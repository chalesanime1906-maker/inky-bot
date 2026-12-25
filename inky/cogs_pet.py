"""Đợt copy Neko: Pet từ gacha zoo, kết hôn, shop danh hiệu/
khung/vật phẩm + kho đồ, tiện ích avatar/banner/userinfo/
serverinfo/afk/nhắc việc/truth/dare/ship/choose.

Board chính tối đa tiêu đề + 3 dòng + nút icon custom; tiền $;
nút DynamicItem persistent qua restart; tiền/vật phẩm chốt +
lưu store trước khi sửa board, khóa theo người chống bấm đôi.
"""
import asyncio
import io
import random
import time
from datetime import datetime

import discord
from discord.ext import commands, tasks
from PIL import Image, ImageDraw

from . import copy_logic as cl, games_logic as gl, hunt_data as hd
from . import neko_logic as nk, util
from .cogs_gacha import (ANIMAL, RARITY_COLORS, RARITY_ORDER,
                         _animal_image, _gfont, _gradient, _pill,
                         apply_pulls, gacha_state)
from .common import BoardView, _btn_emoji, ack_interaction, board_kwargs

PINK = discord.Color.from_rgb(244, 114, 182)
GOLD = discord.Color.from_rgb(250, 204, 21)
TEAL = discord.Color.from_rgb(45, 212, 191)
PURPLE = discord.Color.from_rgb(167, 139, 250)
GREY = discord.Color.from_rgb(148, 163, 184)
RED = discord.Color.from_rgb(244, 63, 94)


class PetButton(discord.ui.DynamicItem[discord.ui.Button],
                template=r"inky_pet:(?P<uid>[0-9]+):(?P<action>[a-z][a-z0-9]*)"
                         r":(?P<arg>[a-z0-9_-]*)"):
    def __init__(self, uid, action, label, style=None, emoji=None,
                 arg="", disabled=False):
        super().__init__(discord.ui.Button(
            label=label, emoji=_btn_emoji(emoji),
            style=style or discord.ButtonStyle.secondary,
            custom_id=f"inky_pet:{uid}:{action}:{arg}",
            disabled=disabled))
        self.uid, self.action, self.arg = int(uid), action, arg

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]), match["action"], item.label,
                   item.style, arg=match["arg"])

    async def callback(self, interaction):
        cog = interaction.client.get_cog("PetLife")
        if cog:
            await cog.handle(interaction, self.uid, self.action,
                             self.arg)


class PetSelect(discord.ui.DynamicItem[discord.ui.Select],
                template=r"inky_petsel:(?P<uid>[0-9]+):(?P<kind>[a-z]+)"):
    def __init__(self, uid, kind, placeholder, options):
        super().__init__(discord.ui.Select(
            placeholder=placeholder, options=options,
            custom_id=f"inky_petsel:{uid}:{kind}"))
        self.uid, self.kind = int(uid), kind

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]), match["kind"], item.placeholder,
                   item.options)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("PetLife")
        if cog:
            await cog.handle_select(interaction, self.uid, self.kind,
                                    self.item.values[0])


PET_DYNAMIC_ITEMS = (PetButton, PetSelect)


def _bar(value: int, width: int = 10) -> str:
    filled = max(0, min(width, round(int(value) * width / 100)))
    return "▓" * filled + "░" * (width - filled)


class PetLife(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self.rng = random.Random()
        self._locks: dict[int, asyncio.Lock] = {}

    def cog_load(self):
        self.reminder_loop.start()

    def cog_unload(self):
        self.reminder_loop.cancel()

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def gold(self, guild=None):
        return self.em("yan8_gold", guild)

    def _btn(self, uid, action, label, guild, icon=None, arg="",
             style=None, disabled=False):
        return PetButton(uid, action, label, style,
                         self.em(icon, guild) if icon else None,
                         arg, disabled)

    def _lock(self, uid):
        return self._locks.setdefault(int(uid), asyncio.Lock())

    # -- thẻ pet ảnh -------------------------------------------------------
    def pet_card(self, user, member_name="") -> bytes:
        pet = cl.pet_state(user)
        slug = pet["slug"]
        name, rarity, _ext = ANIMAL[slug]
        level = cl.pet_level(pet.get("xp", 0))
        evo, _evo_label = cl.pet_evo(level)
        tops = {"N": (71, 85, 105), "R": (37, 99, 235),
                "SR": (124, 58, 237), "SSR": (217, 119, 6),
                "UR": (219, 39, 119), "SSS": (180, 83, 9)}
        img = _gradient(760, 520, tops[rarity], (15, 23, 42))
        d = ImageDraw.Draw(img, "RGBA")
        # Hào quang tiến hóa: vòng sáng sau thú, cấp càng cao càng rõ.
        glow = [(148, 163, 184), (226, 232, 240), (252, 211, 77),
                (244, 114, 182)][evo]
        for r in range(210, 120, -18):
            alpha = 26 + evo * 22
            d.ellipse([380 - r, 235 - r, 380 + r, 235 + r],
                      outline=glow + (alpha,), width=10)
        animal = _animal_image(slug, 340)
        if animal is not None:
            img.paste(animal, (380 - animal.width // 2,
                               235 - animal.height // 2), animal)
        display = pet.get("name") or name
        _pill(d, 380, 462, f"{display} • Lv{level} [{rarity}]",
              (255, 255, 255), size=36)
        out = io.BytesIO()
        img.save(out, "PNG")
        return out.getvalue()

    # -- Pet board ---------------------------------------------------------
    def pet_view(self, member, guild=None, note=""):
        user = self.store.user(member.id)
        pet = cl.pet_state(user)
        uid = member.id
        if not pet:
            state = gacha_state(user)
            collection = state.get("collection", {})
            owned = sorted(
                (s for s in ANIMAL if int(collection.get(s, 0)) > 0),
                key=lambda s: -RARITY_ORDER[ANIMAL[s][1]])[:25]
            text = (f"# {self.em('yan24_cage', guild)} Pet của cậu\n"
                    "Chọn 1 thú gacha đã sở hữu làm pet: cho ăn, "
                    "lên cấp, tiến hóa, đấu pet.\n"
                    "Chưa có thú? Quay `iygacha` 500 $/lượt trước "
                    "nhé, thua đấu không mất thú đâu.")
            rows = []
            if owned:
                options = []
                for slug in owned:
                    name, rarity, _e = ANIMAL[slug]
                    options.append(discord.SelectOption(
                        label=f"{name} [{rarity}]"[:100], value=slug))
                rows.append([PetSelect(
                    uid, "petpick", "Chọn thú làm pet (25 con hiếm nhất)",
                    options)])
            rows.append([self._btn(
                uid, "gacha", "Quay gacha", guild, "yan24_cage",
                style=discord.ButtonStyle.success)])
            return BoardView(timeout=None).set_board(
                text=text, accent=PINK, rows=rows), None
        cl.pet_decay(pet)
        self.store.save_user(user)
        slug = pet["slug"]
        name, rarity, _e = ANIMAL[slug]
        level = cl.pet_level(pet.get("xp", 0))
        _evo, evo_label = cl.pet_evo(level)
        power = cl.pet_power(pet, rarity)
        food = int(cl.inv_of(user).get("petfood", 0)) \
            + int(cl.inv_of(user).get("petfood_pro", 0))
        display = pet.get("name") or name
        lines = [
            f"# {self.em('yan24_cage', guild)} {display} "
            f"[{rarity}] Lv{level}",
            f"Sức mạnh **{power}** • {cl.RARITY_SKILL[rarity]} • "
            f"{evo_label}",
            f"No `{_bar(pet['hunger'])}` {pet['hunger']} • "
            f"Vui `{_bar(pet['happy'])}` {pet['happy']} • "
            f"Khỏe `{_bar(pet['health'])}` {pet['health']}",
            f"Thắng **{pet.get('wins', 0)}**/Thua "
            f"**{pet.get('losses', 0)}** • Thức ăn x{food} • "
            f"Số dư **{nk.gold_of(user):,} $** {self.gold(guild)}",
        ]
        if note:
            lines.append(note)
        rows = [
            [self._btn(uid, "feed", "Cho ăn", guild, "yan20_carot",
                       arg="petfood",
                       style=discord.ButtonStyle.success),
             self._btn(uid, "feed", "Ăn cao cấp", guild,
                       "yan31_chef", arg="petfood_pro"),
             self._btn(uid, "play", "Chơi cùng", guild,
                       "yan31_party"),
             self._btn(uid, "foodfree", "Thức ăn free", guild,
                       "yan12_bag")],
            [self._btn(uid, "battlebot", "Đấu bot 100 $", guild,
                       "yan22_vs", style=discord.ButtonStyle.primary),
             self._btn(uid, "pettop", "Top pet", guild,
                       "yan21_trophy"),
             self._btn(uid, "petpick2", "Đổi pet", guild,
                       "yan24_cage"),
             self._btn(uid, "shop", "Shop", guild, "yan20_shop")],
        ]
        view = BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=RARITY_COLORS[rarity],
            rows=rows, image="pet.png")
        return view, discord.File(io.BytesIO(self.pet_card(user)),
                                  "pet.png")

    @commands.hybrid_command(
        name="pet", description="Pet từ thú gacha: cho ăn, tiến hóa, đấu",
        aliases=["thucung"])
    @discord.app_commands.describe(
        ten="Đặt tên pet: gõ 'ten <tên mới>' (vd: ten Mochi)")
    async def pet_cmd(self, ctx, *, ten: str = ""):
        if ten.lower().startswith(("ten ", "tên ", "name ")):
            new_name = ten.split(None, 1)[1].strip()[:24]
            user = self.store.user(ctx.author.id)
            pet = cl.pet_state(user)
            if not pet:
                return await ctx.send(
                    "Chưa có pet để đặt tên. Gõ `iypet` chọn thú "
                    "trước nhé.")
            pet["name"] = new_name
            self.store.save_user(user)
            return await ctx.send(
                f"{self.em('yan24_cage', ctx.guild)} Pet của cậu "
                f"giờ tên là **{new_name}**.")
        view, file = self.pet_view(ctx.author, ctx.guild)
        await ctx.send(view=view, file=file) if file else \
            await ctx.send(view=view)

    @commands.command(
        name="pettop", description="Bảng xếp hạng pet mạnh nhất")
    async def pettop_cmd(self, ctx):
        await ctx.send(view=self.pettop_view(ctx.author, ctx.guild))

    def pettop_view(self, member, guild=None):
        rows_data = []
        for user in self.store.list_all("users"):
            pet = cl.pet_state(user)
            if pet and pet.get("slug") in ANIMAL:
                rarity = ANIMAL[pet["slug"]][1]
                rows_data.append((
                    cl.pet_power(pet, rarity), pet.get("wins", 0),
                    user["_id"], pet.get("name")
                    or ANIMAL[pet["slug"]][0], rarity,
                    cl.pet_level(pet.get("xp", 0))))
        rows_data.sort(reverse=True)
        lines = [f"# {self.em('yan21_trophy', guild)} Top Pet"]
        medals = ["yan31_medal1", "yan31_medal2", "yan31_medal3"]
        for i, (power, wins, uid, name, rarity, level) in \
                enumerate(rows_data[:10]):
            icon = self.em(medals[i], guild) if i < 3 else \
                self.em("yan24_cage", guild)
            lines.append(f"{icon} **{i + 1}.** <@{uid}> • {name} "
                         f"[{rarity}] Lv{level} • sức mạnh "
                         f"**{power}** • thắng {wins}")
        if not rows_data:
            lines.append("Chưa ai nuôi pet. Gõ `iypet` chọn thú "
                         "gacha làm pet nhé.")
        rows = [[self._btn(member.id, "petboard", "Pet của tôi",
                           guild, "yan24_cage",
                           style=discord.ButtonStyle.success)]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=rows)

    @commands.command(
        name="petbattle",
        description="Thách đấu pet PvP cược $ (thua không mất thú)",
        aliases=["daupet"])
    @discord.app_commands.describe(
        nguoi="Người bị thách", cuoc="Cược $ (0 = đấu vui)")
    async def petbattle_cmd(self, ctx, nguoi: discord.Member,
                            cuoc: int = 0):
        guild = ctx.guild
        if nguoi.bot or nguoi.id == ctx.author.id:
            return await ctx.send("Thách người thật khác cậu nhé.")
        if cuoc < 0 or cuoc > 250_000:
            return await ctx.send("Cược pet từ 0 tới 250,000 $ thôi.")
        challenger = self.store.user(ctx.author.id)
        target = self.store.user(nguoi.id)
        if not cl.pet_state(challenger):
            return await ctx.send(
                "Cậu chưa có pet. Gõ `iypet` chọn thú trước nhé.")
        if not cl.pet_state(target):
            return await ctx.send(
                f"{nguoi.mention} chưa có pet nên chưa đấu được.")
        if nk.gold_of(challenger) < cuoc:
            return await ctx.send(
                f"Không đủ $: cược **{cuoc:,} $**, cậu có "
                f"**{nk.gold_of(challenger):,} $**.")
        # Giữ cược người thách ngay; từ chối/hết hạn hoàn lại.
        nk.add_gold(challenger, -cuoc)
        self.store.save_user(challenger)
        arg = f"{ctx.author.id}_{nguoi.id}_{cuoc}_{int(time.time())}"
        text = (f"# {self.em('yan22_vs', guild)} Thách đấu Pet\n"
                f"{ctx.author.mention} thách {nguoi.mention} đấu "
                f"pet, cược **{cuoc:,} $** mỗi người.\n"
                "Thắng nhận 95% quỹ, thua không mất thú. "
                "Hết hạn 5 phút hoàn cược người thách.")
        rows = [[
            PetButton(nguoi.id, "petaccept", "Chấp nhận",
                      discord.ButtonStyle.success,
                      self.em("yan10_tick", guild), arg),
            PetButton(nguoi.id, "petdecline", "Từ chối",
                      discord.ButtonStyle.danger,
                      self.em("yan10_cross", guild), arg),
        ]]
        await ctx.send(view=BoardView(timeout=None).set_board(
            text=text, accent=PURPLE, rows=rows))

    # -- Kết hôn -----------------------------------------------------------
    def couple_view(self, member, guild=None, note=""):
        user = self.store.user(member.id)
        marry = cl.marry_state(user)
        uid = member.id
        if not marry:
            ring_lines = "\n".join(
                f"{self.em(cl.ITEMS[k][2], guild)} "
                f"**{cl.ITEMS[k][0]}** {cl.ITEMS[k][1]:,} $"
                for k in cl.RINGS)
            text = (f"# {self.em('yan5_heart', guild)} Kết hôn\n"
                    "Cầu hôn: `iymarry @người [nhan_bac/nhan_vang/"
                    "nhan_kimcuong]`\n"
                    f"{ring_lines}\n"
                    "Đồng ý mới trừ tiền nhẫn; tặng quà "
                    "`iygift hoa/socola/gauteddy`.")
            rows = [[self._btn(uid, "shop", "Shop nhẫn/quà", guild,
                               "yan20_shop",
                               style=discord.ButtonStyle.success)]]
            return BoardView(timeout=None).set_board(
                text=text, accent=PINK, rows=rows)
        partner_id = int(marry["partner"])
        days = cl.marry_days(marry)
        ring_item = cl.ITEMS.get(marry.get("ring"),
                                 ("Nhẫn", 0, "yan32_ring_silver"))
        ring = (f"{self.em(ring_item[2], guild)} {ring_item[0]}")
        due = cl.marry_milestone_due(marry)
        lines = [
            f"# {self.em('yan5_heart', guild)} Cặp đôi",
            f"<@{uid}> {self.em('yan5_heart', guild)} "
            f"<@{partner_id}> • cưới **{days} ngày** • {ring}",
            f"Thân mật **{int(marry.get('intimacy', 0))}** • "
            f"kỷ niệm: 7/30/100/365 ngày nhận thưởng $",
        ]
        if note:
            lines.append(note)
        rows = [[
            self._btn(uid, "gift", "Tặng hoa", guild, "yan32_rose",
                      arg="hoa", style=discord.ButtonStyle.success),
            self._btn(uid, "shop", "Shop quà", guild, "yan20_shop"),
            self._btn(uid, "milestone", "Nhận kỷ niệm", guild,
                      "yan21_confetti", disabled=due is None),
            self._btn(uid, "divorce", "Ly hôn", guild,
                      "yan10_cross", style=discord.ButtonStyle.danger),
        ]]
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PINK, rows=rows)

    @commands.hybrid_command(
        name="marry", description="Cầu hôn / xem hồ sơ cặp đôi",
        aliases=["cuoi", "kethon"])
    @discord.app_commands.describe(
        nguoi="Người muốn cầu hôn (bỏ trống xem cặp đôi của mình)",
        nhan="nhan_bac / nhan_vang / nhan_kimcuong")
    async def marry_cmd(self, ctx, nguoi: discord.Member = None,
                        nhan: str = "nhan_bac"):
        guild = ctx.guild
        if nguoi is None:
            return await ctx.send(
                view=self.couple_view(ctx.author, guild))
        if nhan not in cl.RINGS:
            return await ctx.send(
                "Nhẫn chọn: `nhan_bac` 5,000 $ • `nhan_vang` "
                "25,000 $ • `nhan_kimcuong` 100,000 $.")
        if nguoi.bot or nguoi.id == ctx.author.id:
            return await ctx.send("Cầu hôn người thật khác cậu nhé.")
        me = self.store.user(ctx.author.id)
        them = self.store.user(nguoi.id)
        if cl.marry_state(me):
            return await ctx.send(
                "Cậu đã kết hôn rồi. Ly hôn ở `iycouple` trước nhé.")
        if cl.marry_state(them):
            return await ctx.send(
                f"{nguoi.mention} đã kết hôn với người khác rồi.")
        price = cl.ITEMS[nhan][1]
        has_ring = int(cl.inv_of(me).get(nhan, 0)) > 0
        if not has_ring and nk.gold_of(me) < price:
            return await ctx.send(
                f"Nhẫn {cl.ITEMS[nhan][0]} giá **{price:,} $**, "
                f"cậu có **{nk.gold_of(me):,} $**. Kiếm thêm rồi "
                "cầu hôn nhé.")
        arg = f"{ctx.author.id}_{nguoi.id}_{nhan}_{int(time.time())}"
        text = (f"# {self.em('yan5_heart', guild)} Cầu hôn\n"
                f"{ctx.author.mention} cầu hôn {nguoi.mention} "
                f"bằng {self.em(cl.ITEMS[nhan][2], guild)} "
                f"**{cl.ITEMS[nhan][0]}** "
                f"({cl.ITEMS[nhan][1]:,} $).\n"
                "Đồng ý thì hai người thành cặp đôi, tiền nhẫn "
                "mới bị trừ. Hết hạn 5 phút.")
        rows = [[
            PetButton(nguoi.id, "marryaccept", "Đồng ý",
                      discord.ButtonStyle.success,
                      self.em("yan5_heart", guild), arg),
            PetButton(nguoi.id, "marrydecline", "Từ chối",
                      discord.ButtonStyle.danger,
                      self.em("yan10_cross", guild), arg),
        ]]
        await ctx.send(view=BoardView(timeout=None).set_board(
            text=text, accent=PINK, rows=rows))

    @commands.command(
        name="couple", description="Hồ sơ cặp đôi, tặng quà, ly hôn",
        aliases=["capdoi"])
    async def couple_cmd(self, ctx):
        await ctx.send(view=self.couple_view(ctx.author, ctx.guild))

    @commands.command(
        name="divorce", description="Ly hôn (có xác nhận)",
        aliases=["lyhon"])
    async def divorce_cmd(self, ctx):
        user = self.store.user(ctx.author.id)
        if not cl.marry_state(user):
            return await ctx.send("Cậu chưa kết hôn với ai.")
        rows = [[self._btn(
            ctx.author.id, "divorceyes", "Xác nhận ly hôn", ctx.guild,
            "yan10_cross", style=discord.ButtonStyle.danger)]]
        await ctx.send(view=BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan10_cross', ctx.guild)} Ly hôn\n"
                  "Chắc chắn ly hôn? Nhẫn và thân mật mất hết, "
                  "không hoàn $."), accent=RED, rows=rows))

    @commands.command(
        name="gift", description="Tặng quà cho bạn đời tăng thân mật",
        aliases=["tangqua"])
    @discord.app_commands.describe(
        mon="hoa / socola / gauteddy (mua ở iyshop)")
    async def gift_cmd(self, ctx, mon: str = "hoa"):
        user = self.store.user(ctx.author.id)
        ok, msg = self._give_gift(user, mon)
        if ok:
            self.store.save_user(user)
            partner = cl.marry_state(user)
            if partner:
                other = self.store.user(int(partner["partner"]))
                if cl.marry_state(other):
                    other["marry"]["intimacy"] = int(
                        other["marry"].get("intimacy", 0)) \
                        + cl.GIFTS[mon]
                    self.store.save_user(other)
        await ctx.send(msg)

    def _give_gift(self, user, mon):
        marry = cl.marry_state(user)
        if not marry:
            return False, "Chưa kết hôn thì tặng quà cho ai? `iymarry @người` trước nhé."
        if mon not in cl.GIFTS:
            return False, "Quà chọn: `hoa` +10 • `socola` +25 • `gauteddy` +70 thân mật (mua ở `iyshop`)."
        if not cl.inv_use(user, mon):
            return False, (f"Chưa có {cl.ITEMS[mon][0]} trong kho. "
                           "Mua ở `iyshop` mục Vật phẩm nhé.")
        marry["intimacy"] = int(marry.get("intimacy", 0)) \
            + cl.GIFTS[mon]
        return True, (f"Tặng {self.em(cl.ITEMS[mon][2])} "
                      f"**{cl.ITEMS[mon][0]}** cho bạn đời: "
                      f"+{cl.GIFTS[mon]} thân mật "
                      f"(tổng {marry['intimacy']}).")

    # -- Shop / kho ----------------------------------------------------------
    def shop_view(self, member, guild=None, page="danhhieu", note=""):
        user = self.store.user(member.id)
        uid = member.id
        lines = [f"# {self.em('yan20_shop', guild)} Shop Inky • "
                 f"Số dư **{nk.gold_of(user):,} $** "
                 f"{self.gold(guild)}"]
        buy_buttons = []
        if page == "danhhieu":
            owned = user.get("titles_owned") or []
            for key, (name, price, icon) in cl.TITLES.items():
                mark = "đã có" if key in owned else f"{price:,} $"
                lines.append(f"{self.em(icon, guild)} **{name}** "
                             f"• {mark}")
                buy_buttons.append(self._btn(
                    uid, "buy", name[:18], guild, icon,
                    arg=f"danhhieu-{key}", disabled=key in owned))
        elif page == "khung":
            owned = user.get("frames_owned") or []
            for key, (name, price, icon, _rgb) in cl.FRAMES.items():
                mark = "đã có" if key in owned else f"{price:,} $"
                lines.append(f"{self.em(icon, guild)} **{name}** "
                             f"• {mark}")
                buy_buttons.append(self._btn(
                    uid, "buy", name.replace("Khung ", "")[:18],
                    guild, icon, arg=f"khung-{key}",
                    disabled=key in owned))
        else:
            keys = list(cl.ITEMS)
            start = 0 if page == "vatpham" else 7
            for key in keys[start:start + 7]:
                name, price, icon, desc = cl.ITEMS[key]
                have = int(cl.inv_of(user).get(key, 0))
                lines.append(f"{self.em(icon, guild)} **{name}** "
                             f"{price:,} $ • {desc}"
                             + (f" • kho x{have}" if have else ""))
                buy_buttons.append(self._btn(
                    uid, "buy", name[:18], guild, icon,
                    arg=f"vatpham-{key}"))
        if note:
            lines.append(note)
        rows = []
        for i in range(0, len(buy_buttons), 4):
            rows.append(buy_buttons[i:i + 4])
        nav = [
            self._btn(uid, "shopp", "Danh hiệu", guild,
                      "yan31_star", arg="danhhieu",
                      style=discord.ButtonStyle.primary
                      if page == "danhhieu" else None),
            self._btn(uid, "shopp", "Khung", guild, "yan31_party",
                      arg="khung",
                      style=discord.ButtonStyle.primary
                      if page == "khung" else None),
            self._btn(uid, "shopp", "Vật phẩm", guild,
                      "yan12_bag",
                      arg=page if page.startswith("vatpham")
                      else "vatpham",
                      style=discord.ButtonStyle.primary
                      if page.startswith("vatpham") else None),
            self._btn(uid, "inv", "Kho đồ", guild, "yan12_bag"),
        ]
        if page.startswith("vatpham"):
            nav.append(self._btn(
                uid, "shopp", "Trang sau" if page == "vatpham"
                else "Trang trước", guild, "yan31_refresh",
                arg="vatpham2" if page == "vatpham" else "vatpham"))
        rows.append(nav)
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, rows=rows)

    @commands.hybrid_command(
        name="shop", description="Shop danh hiệu, khung, vật phẩm",
        aliases=["cuahang"])
    async def shop_cmd(self, ctx):
        await ctx.send(view=self.shop_view(ctx.author, ctx.guild))

    def inv_view(self, member, guild=None, note=""):
        user = self.store.user(member.id)
        uid = member.id
        inv = cl.inv_of(user)
        title = user.get("equipped_title")
        frame = user.get("equipped_frame")
        lines = [
            f"# {self.em('yan12_bag', guild)} Kho đồ • "
            f"**{nk.gold_of(user):,} $** {self.gold(guild)}",
            "Danh hiệu: **"
            + (cl.TITLES[title][0] if title in cl.TITLES
               else "tự động") + "** • Khung: **"
            + (cl.FRAMES[frame][0] if frame in cl.FRAMES
               else "mặc định") + "**",
        ]
        usable = []
        for key, qty in sorted(inv.items()):
            if key not in cl.ITEMS or int(qty) <= 0:
                continue
            name, _price, icon, _desc = cl.ITEMS[key]
            lines.append(f"{self.em(icon, guild)} **{name}** x{qty}")
            if key not in cl.RINGS:
                usable.append(self._btn(
                    uid, "use", f"Dùng {name}"[:24], guild, icon,
                    arg=key, style=discord.ButtonStyle.success))
        if len(lines) == 2:
            lines.append("Kho trống. Mua đồ ở `iyshop` nhé.")
        if note:
            lines.append(note)
        rows = []
        for i in range(0, min(len(usable), 8), 4):
            rows.append(usable[i:i + 4])
        titles_owned = [t for t in (user.get("titles_owned") or [])
                        if t in cl.TITLES]
        if titles_owned:
            rows.append([PetSelect(uid, "title", "Trang bị danh hiệu",
                                   [discord.SelectOption(
                                       label=cl.TITLES[t][0],
                                       value=t)
                                    for t in titles_owned])])
        frames_owned = [f for f in (user.get("frames_owned") or [])
                        if f in cl.FRAMES]
        if frames_owned:
            rows.append([PetSelect(uid, "frame", "Trang bị khung",
                                   [discord.SelectOption(
                                       label=cl.FRAMES[f][0],
                                       value=f)
                                    for f in frames_owned])])
        rows.append([self._btn(uid, "shop", "Shop", guild,
                               "yan20_shop",
                               style=discord.ButtonStyle.primary)])
        return BoardView(timeout=None).set_board(
            text="\n".join(lines[:14]), accent=TEAL, rows=rows[:5])

    @commands.hybrid_command(
        name="inv", description="Kho đồ: vật phẩm, danh hiệu, khung",
        aliases=["kho", "khodo"])
    async def inv_cmd(self, ctx):
        await ctx.send(view=self.inv_view(ctx.author, ctx.guild))

    async def use_item(self, user, item, guild=None, channel=None):
        """Dùng vật phẩm từ kho. Trả (ok, msg). Caller lưu user
        (trừ vé gacha/boss tự lưu bên trong khi cần)."""
        now = time.time()
        if item in ("petfood", "petfood_pro"):
            luck = float(user.get("luck_until", 0)) > now
            ok, msg, level = cl.pet_feed(user, item, luck)
            if ok and level:
                _evo, label = cl.pet_evo(level)
                msg += f" Lên **Lv{level}** — {label}!"
            return ok, msg
        if item in cl.GIFTS:
            return self._give_gift(user, item)
        if item == "gachave":
            if not cl.inv_use(user, item):
                return False, "Chưa có vé quay gacha. Mua ở `iyshop` (450 $, tối đa 3/ngày)."
            results = apply_pulls(user, 1, self.rng)
            r = results[0]
            tail = (f"trùng +{r['shards']} mảnh" if r["dup"]
                    else "thẻ mới")
            return True, (f"Dùng vé quay được **{r['name']}** "
                          f"[{r['rarity']}] • {tail}. Xem `iyzoo`.")
        if item == "moica20":
            if not cl.inv_use(user, item):
                return False, "Chưa có gói mồi cá trong kho."
            data = gl.fish_of(user)
            data["baits"]["moi_thuong"] = int(
                data["baits"].get("moi_thuong", 0)) + 20
            return True, "Cộng **20 mồi thường** vào túi câu cá (`iyfish`)."
        if item == "lathom20":
            if not cl.inv_use(user, item):
                return False, "Chưa có gói lá thơm trong kho."
            data = hd.state_of(user)
            data["baits"][hd.FREE_BAIT] = int(
                data["baits"].get(hd.FREE_BAIT, 0)) + 20
            return True, "Cộng **20 lá thơm** vào túi săn thú (`iyhunt`)."
        if item == "khien":
            if not cl.inv_use(user, item):
                return False, "Chưa có khiên chống cướp trong kho."
            user["shield_until"] = now + 24 * 3600
            user["shield_charges"] = 1
            return True, "Khiên chống cướp bật 24 giờ (chặn 1 lần cướp là hết)."
        if item == "mayman":
            if not cl.inv_use(user, item):
                return False, "Chưa có bùa may mắn trong kho."
            user["luck_until"] = now + 2 * 3600
            return True, "Bùa may mắn 2 giờ: pet XP x2 khi ăn, boss chí mạng 20%."
        if item == "bosshorn":
            games = self.bot.get_cog("CopyGames")
            if games is None or channel is None:
                return False, "Chưa gọi boss ở đây được."
            if not cl.inv_use(user, item):
                return False, "Chưa có tù và gọi boss trong kho."
            self.store.save_user(user)
            ok, msg = await games.spawn_boss(channel, force=True)
            if not ok:
                cl.inv_add(user, item)
                self.store.save_user(user)
            return ok, msg
        return False, "Vật phẩm này dùng bằng lệnh riêng (nhẫn: `iymarry @người`)."

    @commands.command(
        name="use", description="Dùng vật phẩm trong kho",
        aliases=["dung"])
    @discord.app_commands.describe(
        mon="Tên vật phẩm trong iyinv (vd petfood, gachave, khien)")
    async def use_cmd(self, ctx, mon: str):
        async with self._lock(ctx.author.id):
            user = self.store.user(ctx.author.id)
            ok, msg = await self.use_item(user, mon.lower(),
                                          ctx.guild, ctx.channel)
            self.store.save_user(user)
        await ctx.send(msg)

    # -- Tiện ích ------------------------------------------------------------
    @commands.command(
        name="avatar", description="Xem avatar lớn của người dùng")
    @discord.app_commands.describe(nguoi="Bỏ trống xem của mình")
    async def avatar_cmd(self, ctx, nguoi: discord.Member = None):
        member = nguoi or ctx.author
        url = member.display_avatar.url
        rows = [[discord.ui.Button(
            label="Tải avatar", style=discord.ButtonStyle.link,
            url=url)]]
        view = BoardView(timeout=None).set_board(
            text=f"# {self.em('yan31_artist', ctx.guild)} "
                 f"Avatar {member.display_name}",
            accent=PURPLE, rows=rows)
        # Ảnh lớn qua embed image trong container không gắn URL ngoài
        # được, gửi kèm embed ảnh + board nút tải.
        embed = discord.Embed(color=PURPLE)
        embed.set_image(url=url)
        await ctx.send(embed=embed, view=view)

    @commands.command(
        name="banner", description="Xem banner lớn của người dùng")
    @discord.app_commands.describe(nguoi="Bỏ trống xem của mình")
    async def banner_cmd(self, ctx, nguoi: discord.Member = None):
        member = nguoi or ctx.author
        try:
            fetched = await self.bot.fetch_user(member.id)
        except Exception:
            fetched = member
        banner = getattr(fetched, "banner", None)
        if banner is None:
            return await ctx.send(
                f"{member.mention} chưa đặt banner hồ sơ.")
        embed = discord.Embed(color=PURPLE)
        embed.set_image(url=banner.url)
        rows = [[discord.ui.Button(
            label="Tải banner", style=discord.ButtonStyle.link,
            url=banner.url)]]
        view = BoardView(timeout=None).set_board(
            text=f"# {self.em('yan31_artist', ctx.guild)} "
                 f"Banner {member.display_name}",
            accent=PURPLE, rows=rows)
        await ctx.send(embed=embed, view=view)

    @commands.command(
        name="userinfo", description="Thông tin người dùng gọn")
    @discord.app_commands.describe(nguoi="Bỏ trống xem của mình")
    async def userinfo_cmd(self, ctx, nguoi: discord.Member = None):
        member = nguoi or ctx.author
        user = self.store.user(member.id)
        pet = cl.pet_state(user)
        marry = cl.marry_state(user)
        title = user.get("equipped_title")
        lines = [
            f"# {self.em('yan31_briefcase', ctx.guild)} "
            f"{member.display_name}",
            f"<@{member.id}> • vào server "
            + (f"<t:{int(member.joined_at.timestamp())}:R>"
               if getattr(member, "joined_at", None) else "—")
            + f" • tài khoản <t:{int(member.created_at.timestamp())}:R>",
            f"Số dư **{nk.gold_of(user):,} $** {self.gold(ctx.guild)}"
            + (f" • Danh hiệu **{cl.TITLES[title][0]}**"
               if title in cl.TITLES else "")
            + (f" • Pet **{pet.get('name') or ANIMAL[pet['slug']][0]}**"
               if pet else "")
            + (f" • Đã cưới <@{marry['partner']}>" if marry else ""),
        ]
        rows = [[
            self._btn(ctx.author.id, "avatarof", "Avatar", ctx.guild,
                      "yan31_artist", arg=str(member.id)),
            self._btn(ctx.author.id, "meof", "Hồ sơ iyme", ctx.guild,
                      "yan21_crown", arg=str(member.id)),
        ]]
        await ctx.send(view=BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PURPLE, rows=rows))

    @commands.command(
        name="serverinfo", description="Thông tin server gọn")
    async def serverinfo_cmd(self, ctx):
        guild = ctx.guild
        if guild is None:
            return await ctx.send("Lệnh này dùng trong server nhé.")
        lines = [
            f"# {self.em('yan31_calendar', guild)} {guild.name}",
            f"Thành viên **{guild.member_count:,}** • Kênh "
            f"**{len(guild.channels)}** • Role "
            f"**{len(guild.roles)}** • Emoji "
            f"**{len(guild.emojis)}**",
            f"Chủ server <@{guild.owner_id}> • tạo "
            f"<t:{int(guild.created_at.timestamp())}:R> • "
            f"Boost Lv{guild.premium_tier}",
        ]
        await ctx.send(view=BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=TEAL))

    @commands.command(
        name="afk", description="Đặt trạng thái AFK, nhắn lại tự gỡ")
    @discord.app_commands.describe(lydo="Lý do AFK")
    async def afk_cmd(self, ctx, *, lydo: str = "Đang bận"):
        user = self.store.user(ctx.author.id)
        user["afk"] = {"reason": lydo[:120], "ts": time.time()}
        self.store.save_user(user)
        await ctx.send(
            f"{self.em('yan31_moon', ctx.guild)} {ctx.author.mention} "
            f"AFK: {lydo[:120]}. Nhắn lại là tự gỡ nhé.")

    @commands.Cog.listener()
    async def on_message(self, message):
        if message.author.bot or not message.guild:
            return
        author = self.store.user(message.author.id)
        afk = author.get("afk")
        is_afk_cmd = message.content.lower().startswith(
            ("iyafk", "iy afk"))
        if afk and not is_afk_cmd:
            author.pop("afk", None)
            self.store.save_user(author)
            mins = max(1, int((time.time()
                               - float(afk.get("ts", time.time())))
                              // 60))
            try:
                note = await message.channel.send(
                    f"{self.em('yan31_moon', message.guild)} "
                    f"{message.author.mention} hết AFK sau "
                    f"~{mins} phút.")
                await note.delete(delay=8)
            except Exception:
                pass
            return
        for member in message.mentions[:3]:
            if member.bot or member.id == message.author.id:
                continue
            target = self.store.user(member.id)
            target_afk = target.get("afk")
            if target_afk:
                try:
                    await message.channel.send(
                        f"{self.em('yan31_moon', message.guild)} "
                        f"{member.mention} đang AFK: "
                        f"{target_afk.get('reason', 'Đang bận')} "
                        f"(<t:{int(float(target_afk.get('ts', 0)))}:R>)",
                        reference=message.to_reference(
                            fail_if_not_exists=False),
                        mention_author=False)
                except Exception:
                    pass
                break

    @commands.command(
        name="nhac", description="Nhắc việc: iynhac 10m nội dung",
        aliases=["remind", "nhacviec"])
    @discord.app_commands.describe(
        thoigian="30s / 10m / 2h / 1d, hoặc 'list' / 'huy <mã>'",
        noidung="Nội dung nhắc")
    async def nhac_cmd(self, ctx, thoigian: str = "list",
                       *, noidung: str = ""):
        uid = str(ctx.author.id)
        if thoigian.lower() == "list":
            mine = [r for r in self.store.list_all("reminders")
                    if r.get("uid") == uid]
            mine.sort(key=lambda r: r.get("due", 0))
            lines = [f"# {self.em('yan31_clock', ctx.guild)} "
                     "Nhắc việc của cậu"]
            for r in mine[:10]:
                lines.append(
                    f"`{r['_id'][-6:]}` <t:{int(r['due'])}:R> • "
                    f"{r.get('text', '')[:80]}")
            if not mine:
                lines.append("Chưa có nhắc nào. Tạo: "
                             "`iynhac 10m uống nước`.")
            return await ctx.send(view=BoardView(
                timeout=None).set_board(text="\n".join(lines),
                                        accent=TEAL))
        if thoigian.lower() in ("huy", "hủy", "cancel"):
            code = noidung.strip()
            for r in self.store.list_all("reminders"):
                if r.get("uid") == uid and r["_id"].endswith(code):
                    self.store.delete("reminders", r["_id"])
                    return await ctx.send(f"Đã hủy nhắc `{code}`.")
            return await ctx.send("Không thấy mã nhắc đó. "
                                  "Xem `iynhac list`.")
        seconds = cl.parse_remind_duration(thoigian)
        if seconds is None or not noidung.strip():
            return await ctx.send(
                "Cú pháp: `iynhac 10m uống nước` (30s/10m/2h/1d, "
                "tối đa 30 ngày). Xem: `iynhac list`.")
        rid = f"{uid}-{int(time.time() * 1000)}"
        due = time.time() + seconds
        self.store.put("reminders", rid, {
            "uid": uid, "due": due, "text": noidung.strip()[:300],
            "channel_id": str(ctx.channel.id)})
        await ctx.send(
            f"{self.em('yan31_clock', ctx.guild)} Sẽ nhắc cậu "
            f"<t:{int(due)}:R>: {noidung.strip()[:120]} "
            f"(mã `{rid[-6:]}`).")

    @tasks.loop(seconds=20)
    async def reminder_loop(self):
        now = time.time()
        for r in self.store.list_all("reminders"):
            if float(r.get("due", 0)) > now:
                continue
            # Xóa trước khi gửi: restart giữa chừng không nhắc đôi.
            self.store.delete("reminders", r["_id"])
            text = (f"{self.em('yan31_clock')} <@{r['uid']}> "
                    f"Nhắc việc: {r.get('text', '')}")
            sent = False
            try:
                user = self.bot.get_user(int(r["uid"])) or \
                    await self.bot.fetch_user(int(r["uid"]))
                await user.send(text)
                sent = True
            except Exception:
                pass
            if not sent:
                channel = self.bot.get_channel(
                    int(r.get("channel_id", 0) or 0))
                if channel is not None:
                    try:
                        await channel.send(text)
                    except Exception:
                        pass

    @reminder_loop.before_loop
    async def _before_reminders(self):
        try:
            await self.bot.wait_until_ready()
        except RuntimeError:
            # Bot chưa login (test offline): chờ rồi loop tự chạy,
            # store rỗng nên không nhắc nhầm.
            await asyncio.sleep(5)

    @commands.command(
        name="truth", description="Câu hỏi thật lòng ngẫu nhiên")
    async def truth_cmd(self, ctx):
        await ctx.send(view=BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan31_sparkles', ctx.guild)} Truth\n"
                  f"{ctx.author.mention} {self.rng.choice(cl.TRUTHS)}"),
            accent=PURPLE,
            rows=[[self._btn(ctx.author.id, "truth", "Câu khác",
                             ctx.guild, "yan31_refresh"),
                   self._btn(ctx.author.id, "dare", "Thử thách",
                             ctx.guild, "yan31_fire")]]))

    @commands.command(
        name="dare", description="Thử thách ngẫu nhiên")
    async def dare_cmd(self, ctx):
        await ctx.send(view=BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan31_fire', ctx.guild)} Dare\n"
                  f"{ctx.author.mention} {self.rng.choice(cl.DARES)}"),
            accent=RED,
            rows=[[self._btn(ctx.author.id, "dare", "Thử thách khác",
                             ctx.guild, "yan31_refresh"),
                   self._btn(ctx.author.id, "truth", "Thật lòng",
                             ctx.guild, "yan31_sparkles")]]))

    @commands.command(
        name="ship", description="Đo độ hợp cặp đôi",
    )
    @discord.app_commands.describe(a="Người thứ nhất",
                                   b="Người thứ hai")
    async def ship_cmd(self, ctx, a: discord.Member,
                       b: discord.Member = None):
        b = b or ctx.author
        percent = cl.ship_percent(a.id, b.id)
        verdict = ("Trời sinh một cặp!" if percent >= 90 else
                   "Rất hợp, cưới luôn đi `iymarry`." if percent >= 70
                   else "Có tiềm năng, tặng quà `iygift` tăng thân mật."
                   if percent >= 45 else
                   "Hơi lệch sóng, làm bạn thân trước nhé."
                   if percent >= 20 else "Oan gia ngõ hẹp rồi.")
        text = (f"# {self.em('yan5_heart', ctx.guild)} Ship\n"
                f"{a.mention} {self.em('yan5_heart', ctx.guild)} "
                f"{b.mention}: **{percent}%**\n"
                f"`{_bar(percent, 20)}` {verdict}")
        await ctx.send(view=BoardView(timeout=None).set_board(
            text=text, accent=PINK))

    @commands.command(
        name="choose", description="Bot chọn giúp: iychoose trà, cà phê",
        aliases=["chon"])
    @discord.app_commands.describe(
        luachon="Các lựa chọn cách nhau bằng dấu phẩy hoặc 'hay'")
    async def choose_cmd(self, ctx, *, luachon: str):
        options = cl.parse_choose(luachon)
        if len(options) < 2:
            return await ctx.send(
                "Cho ít nhất 2 lựa chọn: `iychoose trà sữa, cà phê`.")
        picked = self.rng.choice(options)
        await ctx.send(view=BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan31_sparkles', ctx.guild)} "
                  f"Inky chọn\n**{picked}** "
                  f"(trong {len(options)} lựa chọn)"),
            accent=TEAL))

    # -- xử lý nút/select ------------------------------------------------------
    async def handle_select(self, interaction, uid, kind, value):
        if interaction.user.id != uid:
            return await interaction.response.send_message(
                "Board của người khác, gõ lệnh mở board của cậu nhé.",
                ephemeral=True)
        await ack_interaction(interaction)
        guild = interaction.guild
        async with self._lock(uid):
            user = self.store.user(uid)
            if kind == "petpick":
                state = gacha_state(user)
                if int(state.get("collection", {}).get(value, 0)) <= 0 \
                        or value not in ANIMAL:
                    return await interaction.followup.send(
                        "Thú này cậu chưa sở hữu.", ephemeral=True)
                old = cl.pet_state(user)
                if old and old.get("slug") == value:
                    note = "Đang là pet của cậu rồi."
                else:
                    cl.pet_new(user, value)
                    state["featured"] = value
                    note = (f"Đã chọn **{ANIMAL[value][0]}** làm pet. "
                            "Đặt tên: `iypet ten Mochi`.")
                self.store.save_user(user)
                view, file = self.pet_view(interaction.user, guild,
                                           note)
                return await interaction.edit_original_response(
                    **board_kwargs(view, [file] if file else []))
            if kind == "title":
                if value in (user.get("titles_owned") or []):
                    user["equipped_title"] = value
                    self.store.save_user(user)
                return await interaction.edit_original_response(
                    **board_kwargs(self.inv_view(
                        interaction.user, guild,
                        f"Đã trang bị danh hiệu **{cl.TITLES[value][0]}**."
                        if value in cl.TITLES else "")))
            if kind == "frame":
                if value in (user.get("frames_owned") or []):
                    user["equipped_frame"] = value
                    self.store.save_user(user)
                return await interaction.edit_original_response(
                    **board_kwargs(self.inv_view(
                        interaction.user, guild,
                        f"Đã trang bị **{cl.FRAMES[value][0]}**."
                        if value in cl.FRAMES else "")))

    async def handle(self, interaction, uid, action, arg):
        guild = interaction.guild
        # Nút thách đấu/cầu hôn: uid là người được mời bấm.
        if action in ("petaccept", "petdecline",
                      "marryaccept", "marrydecline"):
            return await self._handle_invite(interaction, uid,
                                             action, arg)
        if interaction.user.id != uid:
            return await interaction.response.send_message(
                "Board của người khác, gõ lệnh mở board của cậu nhé.",
                ephemeral=True)
        await ack_interaction(interaction)
        async with self._lock(uid):
            user = self.store.user(uid)
            if action == "truth" or action == "dare":
                pool = cl.TRUTHS if action == "truth" else cl.DARES
                title = "Truth" if action == "truth" else "Dare"
                icon = "yan31_sparkles" if action == "truth" \
                    else "yan31_fire"
                view = BoardView(timeout=None).set_board(
                    text=(f"# {self.em(icon, guild)} {title}\n"
                          f"{interaction.user.mention} "
                          f"{self.rng.choice(pool)}"),
                    accent=PURPLE if action == "truth" else RED,
                    rows=[[self._btn(uid, "truth", "Thật lòng",
                                     guild, "yan31_sparkles"),
                           self._btn(uid, "dare", "Thử thách",
                                     guild, "yan31_fire")]])
                return await interaction.edit_original_response(
                    **board_kwargs(view))
            if action == "avatarof":
                member = guild.get_member(int(arg)) if guild else None
                url = (member or interaction.user).display_avatar.url
                embed = discord.Embed(color=PURPLE)
                embed.set_image(url=url)
                return await interaction.followup.send(
                    embed=embed, ephemeral=True)
            if action == "meof":
                profile = self.bot.get_cog("Profile")
                member = guild.get_member(int(arg)) if guild else None
                if profile and member:
                    return await interaction.followup.send(
                        view=profile.profile_view(member, guild),
                        ephemeral=True)
                return await interaction.followup.send(
                    "Gõ `iyme` xem hồ sơ nhé.", ephemeral=True)
            if action == "gacha":
                gacha = self.bot.get_cog("Gacha")
                return await interaction.followup.send(
                    view=gacha.board_view(interaction.user, guild),
                    ephemeral=True)
            if action == "shop":
                return await interaction.edit_original_response(
                    **board_kwargs(self.shop_view(
                        interaction.user, guild)))
            if action == "shopp":
                return await interaction.edit_original_response(
                    **board_kwargs(self.shop_view(
                        interaction.user, guild, arg)))
            if action == "inv":
                return await interaction.edit_original_response(
                    **board_kwargs(self.inv_view(
                        interaction.user, guild)))
            if action == "buy":
                kind, _, key = arg.partition("-")
                today = datetime.now(util.TZ).date().isoformat()
                ok, msg = cl.shop_buy(user, kind, key, today)
                self.store.save_user(user)
                page = {"danhhieu": "danhhieu", "khung": "khung"}.get(
                    kind, "vatpham")
                return await interaction.edit_original_response(
                    **board_kwargs(self.shop_view(
                        interaction.user, guild, page, msg)))
            if action == "use":
                ok, msg = await self.use_item(
                    user, arg, guild, interaction.channel)
                self.store.save_user(user)
                return await interaction.edit_original_response(
                    **board_kwargs(self.inv_view(
                        interaction.user, guild, msg)))
            if action == "petboard" or action == "petpick2":
                if action == "petpick2":
                    # Đổi pet: giữ XP/thắng thua? Pet mới bắt đầu lại,
                    # thú cũ vẫn trong zoo, không mất gì.
                    user.pop("pet", None)
                    self.store.save_user(user)
                view, file = self.pet_view(interaction.user, guild)
                return await interaction.edit_original_response(
                    **board_kwargs(view, [file] if file else []))
            if action == "pettop":
                return await interaction.edit_original_response(
                    **board_kwargs(self.pettop_view(
                        interaction.user, guild), []))
            if action == "feed":
                ok, msg = await self.use_item(user, arg, guild)
                self.store.save_user(user)
                view, file = self.pet_view(interaction.user, guild,
                                           msg)
                return await interaction.edit_original_response(
                    **board_kwargs(view, [file] if file else []))
            if action == "foodfree":
                pet = cl.pet_state(user)
                today = datetime.now(util.TZ).date().isoformat()
                if pet is None:
                    note = "Chưa có pet. Chọn thú trước nhé."
                elif pet.get("food_date") == today:
                    note = "Hôm nay nhận thức ăn free rồi, mai nhé."
                else:
                    pet["food_date"] = today
                    cl.inv_add(user, "petfood", 2)
                    note = "Nhận **2 thức ăn pet** miễn phí hôm nay."
                self.store.save_user(user)
                view, file = self.pet_view(interaction.user, guild,
                                           note)
                return await interaction.edit_original_response(
                    **board_kwargs(view, [file] if file else []))
            if action == "play":
                pet = cl.pet_state(user)
                now = time.time()
                if pet is None:
                    note = "Chưa có pet."
                elif now - float(pet.get("last_play", 0)) < 600:
                    left = int(600 - (now - float(pet["last_play"])))
                    note = f"Pet đang nghỉ, chơi tiếp sau {left // 60 + 1} phút."
                else:
                    cl.pet_decay(pet, now)
                    pet["last_play"] = now
                    pet["happy"] = min(100, int(pet["happy"]) + 15)
                    pet["hunger"] = max(0, int(pet["hunger"]) - 5)
                    luck = float(user.get("luck_until", 0)) > now
                    pet["xp"] = int(pet.get("xp", 0)) + (20 if luck
                                                         else 10)
                    note = "Chơi vui vẻ: +15 vui, +10 XP."
                self.store.save_user(user)
                view, file = self.pet_view(interaction.user, guild,
                                           note)
                return await interaction.edit_original_response(
                    **board_kwargs(view, [file] if file else []))
            if action == "battlebot":
                note = self._battle_bot(user)
                self.store.save_user(user)
                view, file = self.pet_view(interaction.user, guild,
                                           note)
                return await interaction.edit_original_response(
                    **board_kwargs(view, [file] if file else []))
            if action == "gift":
                ok, msg = self._give_gift(user, arg)
                self.store.save_user(user)
                if ok:
                    marry = cl.marry_state(user)
                    other = self.store.user(int(marry["partner"]))
                    if cl.marry_state(other):
                        other["marry"]["intimacy"] = int(
                            other["marry"].get("intimacy", 0)) \
                            + cl.GIFTS[arg]
                        self.store.save_user(other)
                return await interaction.edit_original_response(
                    **board_kwargs(self.couple_view(
                        interaction.user, guild, msg)))
            if action == "milestone":
                marry = cl.marry_state(user)
                due = cl.marry_milestone_due(marry) if marry else None
                if not due:
                    note = "Chưa tới mốc kỷ niệm nào (7/30/100/365 ngày)."
                else:
                    need, reward = due
                    marry.setdefault("claimed", []).append(need)
                    nk.add_gold(user, reward)
                    other = self.store.user(int(marry["partner"]))
                    if cl.marry_state(other):
                        other["marry"].setdefault(
                            "claimed", []).append(need)
                        nk.add_gold(other, reward)
                        self.store.save_user(other)
                    note = (f"Kỷ niệm {need} ngày: cả hai nhận "
                            f"**{reward:,} $**!")
                self.store.save_user(user)
                return await interaction.edit_original_response(
                    **board_kwargs(self.couple_view(
                        interaction.user, guild, note)))
            if action == "divorce":
                rows = [[self._btn(
                    uid, "divorceyes", "Xác nhận ly hôn", guild,
                    "yan10_cross", style=discord.ButtonStyle.danger),
                    self._btn(uid, "coupleboard", "Hủy", guild,
                              "yan5_heart")]]
                return await interaction.edit_original_response(
                    **board_kwargs(BoardView(timeout=None).set_board(
                        text=(f"# {self.em('yan10_cross', guild)} "
                              "Ly hôn\nChắc chắn ly hôn? Nhẫn và "
                              "thân mật mất hết, không hoàn $."),
                        accent=RED, rows=rows)))
            if action == "coupleboard":
                return await interaction.edit_original_response(
                    **board_kwargs(self.couple_view(
                        interaction.user, guild)))
            if action == "divorceyes":
                marry = cl.marry_state(user)
                if marry:
                    other = self.store.user(int(marry["partner"]))
                    cl.marry_clear(user, other)
                    self.store.save_user(other)
                self.store.save_user(user)
                return await interaction.edit_original_response(
                    **board_kwargs(self.couple_view(
                        interaction.user, guild,
                        "Đã ly hôn. Chúc cậu sớm tìm được người hợp hơn.")))

    def _battle_bot(self, user) -> str:
        pet = cl.pet_state(user)
        if not pet:
            return "Chưa có pet."
        bet = 100
        if nk.gold_of(user) < bet:
            return f"Đấu bot cược {bet} $, cậu còn {nk.gold_of(user):,} $."
        cl.pet_decay(pet)
        rarity = ANIMAL[pet["slug"]][1]
        my_power = cl.pet_power(pet, rarity)
        bot_power = max(8, int(my_power * self.rng.uniform(0.75, 1.2)))
        won, log = cl.pet_battle(my_power, bot_power, self.rng)
        nk.add_gold(user, -bet)
        pet["xp"] = int(pet.get("xp", 0)) + (25 if won else 10)
        pet["happy"] = max(0, int(pet["happy"]) - 5)
        if won:
            pet["wins"] = int(pet.get("wins", 0)) + 1
            prize = int(bet * 1.9)
            nk.add_gold(user, prize)
            result = f"Thắng pet bot (sức mạnh {bot_power}) nhận **{prize:,} $**!"
        else:
            pet["losses"] = int(pet.get("losses", 0)) + 1
            result = f"Thua pet bot (sức mạnh {bot_power}), mất {bet} $. Thú vẫn nguyên."
        return result + "\n" + " • ".join(log)

    async def _handle_invite(self, interaction, uid, action, arg):
        guild = interaction.guild
        if interaction.user.id != uid:
            return await interaction.response.send_message(
                "Lời mời này dành cho người được tag thôi.",
                ephemeral=True)
        parts = arg.split("_")
        await ack_interaction(interaction)
        if action in ("petaccept", "petdecline"):
            challenger_id, target_id, bet, ts = (
                int(parts[0]), int(parts[1]), int(parts[2]),
                int(parts[3]))
            async with self._lock(challenger_id):
                challenger = self.store.user(challenger_id)
                target = self.store.user(target_id)
                expired = time.time() - ts > 300
                if action == "petdecline" or expired:
                    nk.add_gold(challenger, bet)
                    self.store.save_user(challenger)
                    text = ("Thách đấu hết hạn, đã hoàn cược."
                            if expired else
                            "Đã từ chối thách đấu, hoàn cược "
                            "người thách.")
                    return await interaction.edit_original_response(
                        **board_kwargs(BoardView(
                            timeout=None).set_board(
                                text=f"# {self.em('yan22_vs', guild)} "
                                     f"Đấu Pet\n{text}",
                                accent=GREY)))
                if nk.gold_of(target) < bet:
                    nk.add_gold(challenger, bet)
                    self.store.save_user(challenger)
                    return await interaction.edit_original_response(
                        **board_kwargs(BoardView(
                            timeout=None).set_board(
                                text=(f"# {self.em('yan22_vs', guild)} "
                                      "Đấu Pet\nNgười bị thách "
                                      "không đủ $ cược, đã hoàn "
                                      "cược người thách."),
                                accent=GREY)))
                nk.add_gold(target, -bet)
                pet_a = cl.pet_state(challenger)
                pet_b = cl.pet_state(target)
                cl.pet_decay(pet_a)
                cl.pet_decay(pet_b)
                power_a = cl.pet_power(pet_a, ANIMAL[pet_a["slug"]][1])
                power_b = cl.pet_power(pet_b, ANIMAL[pet_b["slug"]][1])
                a_wins, log = cl.pet_battle(power_a, power_b,
                                            self.rng)
                winner, loser = ((challenger, target) if a_wins
                                 else (target, challenger))
                prize = int(bet * 2 * 0.95)
                nk.add_gold(winner, prize)
                for u, won in ((challenger, a_wins),
                               (target, not a_wins)):
                    pet = cl.pet_state(u)
                    pet["xp"] = int(pet.get("xp", 0)) + (30 if won
                                                         else 12)
                    pet["wins" if won else "losses"] = int(
                        pet.get("wins" if won else "losses", 0)) + 1
                    self.store.save_user(u)
                text = (f"# {self.em('yan21_trophy', guild)} "
                        f"Đấu Pet kết quả\n"
                        f"<@{winner['_id']}> thắng nhận "
                        f"**{prize:,} $** (quỹ {bet * 2:,} $, "
                        f"sức mạnh {power_a} vs {power_b}).\n"
                        + " • ".join(log))
                return await interaction.edit_original_response(
                    **board_kwargs(BoardView(timeout=None).set_board(
                        text=text, accent=GOLD)))
        # Cầu hôn
        proposer_id, target_id = int(parts[0]), int(parts[1])
        ring = "_".join(parts[2:-1])
        ts = int(parts[-1])
        async with self._lock(proposer_id):
            proposer = self.store.user(proposer_id)
            target = self.store.user(target_id)
            if action == "marrydecline" or time.time() - ts > 300:
                text = ("Lời cầu hôn hết hạn." if time.time() - ts > 300
                        else "Đã từ chối lời cầu hôn. Chưa trừ $ nhẫn.")
                return await interaction.edit_original_response(
                    **board_kwargs(BoardView(timeout=None).set_board(
                        text=f"# {self.em('yan5_heart', guild)} "
                             f"Cầu hôn\n{text}", accent=GREY)))
            if cl.marry_state(proposer) or cl.marry_state(target):
                return await interaction.edit_original_response(
                    **board_kwargs(BoardView(timeout=None).set_board(
                        text=(f"# {self.em('yan5_heart', guild)} "
                              "Cầu hôn\nMột trong hai người đã kết "
                              "hôn rồi."), accent=GREY)))
            price = cl.ITEMS[ring][1]
            if int(cl.inv_of(proposer).get(ring, 0)) > 0:
                cl.inv_use(proposer, ring)
            elif nk.gold_of(proposer) >= price:
                nk.add_gold(proposer, -price)
            else:
                return await interaction.edit_original_response(
                    **board_kwargs(BoardView(timeout=None).set_board(
                        text=(f"# {self.em('yan5_heart', guild)} "
                              "Cầu hôn\nNgười cầu hôn không còn đủ "
                              "$ mua nhẫn."), accent=GREY)))
            cl.marry_apply(proposer, target, ring)
            self.store.save_user(proposer)
            self.store.save_user(target)
            text = (f"# {self.em('yan21_confetti', guild)} "
                    f"Chúc mừng cưới!\n<@{proposer_id}> "
                    f"{self.em('yan5_heart', guild)} <@{target_id}> "
                    f"đã thành cặp đôi với "
                    f"{self.em(cl.ITEMS[ring][2], guild)} "
                    f"**{cl.ITEMS[ring][0]}**.\n"
                    "Tặng quà `iygift`, xem cặp đôi `iycouple`, "
                    "kỷ niệm 7 ngày nhận thưởng $.")
            return await interaction.edit_original_response(
                **board_kwargs(BoardView(timeout=None).set_board(
                    text=text, accent=PINK)))
