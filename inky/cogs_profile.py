"""Hồ sơ iyme đẹp: container viền theo rarity thú trưng bày,
danh hiệu tự động theo tài sản/bộ sưu tập, trường tách rõ emoji
custom, nút Số dư/Bộ sưu tập/Gacha/Daily/Nông trại mở đúng board
của người bấm (xem hồ sơ người khác nút vẫn của mình).
"""
import time
from datetime import datetime, timedelta

import discord
from discord.ext import commands

from . import copy_logic as cl, fishing_data as fd, games_logic as gl, neko_logic as nk, util
from .cogs_gacha import (ANIMAL, RARITY_COLORS, RARITY_ORDER,
                         collection_progress, gacha_state)
from .common import BoardView, _btn_emoji, ack_interaction

PINK = discord.Color.from_rgb(244, 114, 182)


def profile_title(user: dict, guild_id=None) -> str:
    """Danh hiệu tự động, xét từ cao xuống thấp:
    có SSS -> Chúa tể SSS; sưu tập >=80 -> Nhà sưu tầm huyền
    thoại; $ >=1tr -> Đại gia; sưu tập >=50 -> Nhà sưu tầm;
    $ >=250k -> Phú hộ; thắng nối từ server này >=50 -> Cao
    thủ nối từ; sưu tập >=25 -> Người nuôi thú; streak daily
    >=30 -> Siêng năng; có thú/$ >=10k -> Người chơi; còn
    lại Tân thủ."""
    state = gacha_state(user)
    collection = state.get("collection", {})
    owned, _total = collection_progress(user)
    has_sss = any(ANIMAL[slug][1] == "SSS"
                  and int(collection.get(slug, 0)) > 0
                  for slug in ANIMAL)
    gold = nk.gold_of(user)
    stats = {}
    if guild_id is not None:
        stats = (user.get("rank_stats") or {}).get(str(guild_id)) \
            or {}
    vn_wins = int(stats.get("vn_wins",
                            user.get("noitu_wins", 0)) or 0)
    if has_sss:
        return "Chúa tể SSS"
    if owned >= 80:
        return "Nhà sưu tầm huyền thoại"
    if gold >= 1_000_000:
        return "Đại gia"
    if owned >= 50:
        return "Nhà sưu tầm"
    if gold >= 250_000:
        return "Phú hộ"
    if vn_wins >= 50:
        return "Cao thủ nối từ"
    if owned >= 25:
        return "Người nuôi thú"
    if int(user.get("daily_streak", 0)) >= 30:
        return "Siêng năng"
    if owned >= 1 or gold >= 10_000:
        return "Người chơi"
    return "Tân thủ"


def profile_accent(user: dict):
    frame = user.get("equipped_frame")
    if frame in cl.FRAMES:
        return discord.Color.from_rgb(*cl.FRAMES[frame][3])
    featured = gacha_state(user).get("featured")
    if featured in ANIMAL:
        return RARITY_COLORS[ANIMAL[featured][1]]
    return PINK


class ProfileButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_profile:(?P<action>bal|zoo|gacha|daily|farm)"):
    def __init__(self, action, label, style, emoji=None):
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            custom_id=f"inky_profile:{action}"))
        self.action = action

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], item.label, item.style)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("Profile")
        if cog is None:
            return await interaction.response.send_message(
                "Bot chưa sẵn sàng, bấm lại sau nhé.", ephemeral=True)
        await cog.button(interaction, self.action)


PROFILE_DYNAMIC_ITEMS = (ProfileButton,)


class Profile(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store

    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def profile_text(self, member, guild=None) -> str:
        user = self.store.user(member.id)
        state = gacha_state(user)
        gold = self.em("yan8_gold", guild)
        tickets = int(user.get("ticket_neko",
                               user.get("tickets", 0)) or 0)
        guild_id = guild.id if guild else None
        stats = {}
        if guild_id is not None:
            stats = (user.get("rank_stats") or {}).get(
                str(guild_id)) or {}
        vn_wins = int(stats.get("vn_wins",
                                user.get("noitu_wins", 0)) or 0)
        vn_moves = int(stats.get("vn_moves",
                                 user.get("noitu_moves", 0)) or 0)
        vua_wins = int(stats.get("vua_wins",
                                 user.get("vua_wins", 0)) or 0)
        now = datetime.now(util.TZ)
        if user.get("daily_last") == now.date().isoformat():
            tomorrow = (now + timedelta(days=1)).replace(
                hour=0, minute=0, second=0, microsecond=0)
            daily_next = f"mai <t:{int(tomorrow.timestamp())}:R>"
        else:
            daily_next = "**nhận được ngay**"
        farm = user.get("farm") or {}
        plots = farm.get("plots") or []
        ready = sum(1 for p in plots
                    if gl.plot_state(p, time.time())
                    in ("ripe", "wilted"))
        owned, total = collection_progress(user)
        bar_len = 20
        filled = max(1 if owned else 0,
                     round(owned * bar_len / total))
        bar = "▓" * filled + "░" * (bar_len - filled)
        featured = state.get("featured")
        if featured in ANIMAL:
            name, rarity, _e = ANIMAL[featured]
            pet = (f"{self.em(f'yan25_{featured}', guild)} "
                   f"**{name}** [{rarity}]")
        else:
            pet = "chưa có — gõ `iygacha` quay thú rồi vào `iyzoo` " \
                  "chọn trưng bày nhé"
        fish = user.get("fish") or {}
        featured_fish = fish.get("featured")
        if featured_fish in fd.SPECIES:
            fsp = fd.SPECIES[featured_fish]
            fish_line = (f"\n**{self.em('yan28_ui_rod', guild)} "
                         f"Câu cá**\nAlbum "
                         f"**{len(fish.get('collection') or {})}/320** "
                         f"loài • Cá trưng bày: "
                         f"{self.em(fsp['emoji'], guild)} "
                         f"**{fsp['label']}** "
                         f"[{fd.RARITY_LABEL[fsp['rarity']]}]")
        elif fish.get("collection"):
            fish_line = (f"\n**{self.em('yan28_ui_rod', guild)} "
                         f"Câu cá**\nAlbum "
                         f"**{len(fish.get('collection') or {})}/320** "
                         f"loài • chọn cá trưng bày trong `iyfish` "
                         f"Album nhé")
        else:
            fish_line = ""
        hunt = user.get("hunt") or {}
        if hunt.get("collection"):
            try:
                from . import hunt_data as hd
                feat_hunt = hunt.get("featured")
                hunt_line = (f"\n**{self.em('yan29_ui_forest', guild)} "
                             f"Săn thú**\nAlbum "
                             f"**{len(hunt.get('collection') or {})}"
                             f"/{len(hd.SPECIES)}** loài")
                if feat_hunt in hd.SPECIES:
                    hsp = hd.SPECIES[feat_hunt]
                    hunt_line += (f" • Thú trưng bày: "
                                  f"{self.em(hsp['emoji'], guild)} "
                                  f"**{hsp['label']}** "
                                  f"[{hd.RARITY_LABEL[hsp['rarity']]}]")
            except Exception:
                hunt_line = ""
        else:
            hunt_line = ""
        name = getattr(member, "display_name", str(member.id))
        equipped = user.get("equipped_title")
        shown_title = cl.TITLES[equipped][0] \
            if equipped in cl.TITLES else profile_title(user, guild_id)
        pet_state = cl.pet_state(user)
        marry = cl.marry_state(user)
        life_line = ""
        if pet_state:
            life_line += (
                f"\n**{self.em('yan24_cage', guild)} Pet** "
                f"**{pet_state.get('name') or ANIMAL[pet_state['slug']][0]}** "
                f"Lv{cl.pet_level(pet_state.get('xp', 0))}")
        if marry:
            ring_icon = cl.ITEMS.get(
                marry.get("ring"), ("", 0, "yan32_ring_silver"))[2]
            life_line += (
                f" • {self.em(ring_icon, guild)} Đã cưới "
                f"<@{marry['partner']}> {cl.marry_days(marry)} ngày")
        return (
            f"# {self.em('yan21_crown', guild)} {name}\n"
            f"{self.em('yan21_trophy', guild)} Danh hiệu: "
            f"**{shown_title}** • <@{member.id}>{life_line}\n"
            f"**{self.em('yan12_bag', guild)} Tài sản**\n"
            f"{gold} $ **{nk.gold_of(user):,}** • "
            f"{self.em('yan12_ticket', guild)} Ticket "
            f"**{tickets:,}** • Mảnh gacha "
            f"**{int(state.get('shards', 0)):,}**\n"
            f"**{self.em('yan10_tick', guild)} Nối từ / Vua**"
            f"{' (server này)' if guild_id else ''}\n"
            f"Thắng nối từ **{vn_wins}**/{vn_moves} từ • Vua thắng "
            f"**{vua_wins}** hiệp • Tổng $ kiếm từ nối từ "
            f"**{int(user.get('noitu_gold_earned', 0)):,}** {gold}\n"
            f"**{self.em('yan5_calendar', guild)} Điểm danh**\n"
            f"Chuỗi **{int(user.get('daily_streak', 0))} ngày** • "
            f"Lần tiếp theo: {daily_next}\n"
            f"**{self.em('yan20_sprout', guild)} Nông trại**\n"
            f"Đang trồng **{len(plots)}/{int(farm.get('land', 3))}** "
            f"ô • Sẵn sàng thu **{ready}** cây"
            + (f" {self.em('yan20_ripe', guild)}" if ready else "")
            + f"\n**{self.em('yan24_cage', guild)} Bộ sưu tập "
              f"động vật**\n"
              f"**{owned}/{total}** ({owned * 100 // total}%) "
              f"`{bar}` • Pity SSR+ còn "
              f"**{31 - int(state.get('pity_ssr', 0))}** lượt • "
              f"SSS còn **{91 - int(state.get('pity_sss', 0))}** "
              f"lượt\n"
              f"Thú trưng bày: {pet}{fish_line}{hunt_line}")

    def profile_view(self, member, guild=None):
        user = self.store.user(member.id)
        text = self.profile_text(member, guild)
        rows = [[
            ProfileButton("bal", "Số dư",
                          discord.ButtonStyle.secondary,
                          emoji=self.em("yan12_bag", guild)),
            ProfileButton("zoo", "Bộ sưu tập",
                          discord.ButtonStyle.primary,
                          emoji=self.em("yan24_ticket", guild)),
            ProfileButton("gacha", "Quay gacha",
                          discord.ButtonStyle.success,
                          emoji=self.em("yan24_cage", guild)),
        ], [
            ProfileButton("daily", "Daily",
                          discord.ButtonStyle.secondary,
                          emoji=self.em("yan5_calendar", guild)),
            ProfileButton("farm", "Nông trại",
                          discord.ButtonStyle.success,
                          emoji=self.em("yan20_sprout", guild)),
        ]]
        view = BoardView(timeout=None)
        children = []
        avatar = getattr(member, "display_avatar", None)
        if avatar is not None and getattr(avatar, "url", None):
            try:
                children.append(discord.ui.Section(
                    discord.ui.TextDisplay(text),
                    accessory=discord.ui.Thumbnail(avatar.url)))
            except Exception:
                children.append(discord.ui.TextDisplay(text))
        else:
            children.append(discord.ui.TextDisplay(text))
        children.append(discord.ui.Separator())
        children += [discord.ui.ActionRow(*row) for row in rows]
        view.add_item(discord.ui.Container(
            *children, accent_color=profile_accent(user)))
        return view

    @commands.hybrid_command(
        name="me", description="Hồ sơ đẹp: tài sản, thú cưng, danh hiệu",
        aliases=["profile"])
    @discord.app_commands.describe(
        nguoidung="Xem hồ sơ người khác (bỏ trống xem của mình)")
    async def me(self, ctx, nguoidung: discord.Member = None):
        member = nguoidung or ctx.author
        await ctx.send(view=self.profile_view(member, ctx.guild))

    async def button(self, interaction, action):
        """Nút hồ sơ luôn mở board của chính người bấm."""
        guild = interaction.guild
        user = self.store.user(interaction.user.id)
        if action == "bal":
            tickets = int(user.get("ticket_neko",
                                   user.get("tickets", 0)) or 0)
            return await interaction.response.send_message(
                f"{self.em('yan12_bag', guild)} "
                f"{interaction.user.mention}, bạn hiện có "
                f"**{nk.gold_of(user):,} $** "
                f"{self.em('yan8_gold', guild)} và **{tickets:,}** "
                f"{self.em('yan12_ticket', guild)} trong tài khoản "
                f"của mình.", ephemeral=True)
        await ack_interaction(interaction)
        if action == "zoo":
            gacha = self.bot.get_cog("Gacha")
            return await interaction.followup.send(
                view=gacha.zoo_view(interaction.user, "all", 0,
                                    guild))
        if action == "gacha":
            gacha = self.bot.get_cog("Gacha")
            return await interaction.followup.send(
                view=gacha.board_view(interaction.user, guild))
        if action == "daily":
            now = datetime.now(util.TZ)
            result = nk.claim_daily(user, now.date())
            if result is None:
                return await interaction.followup.send(
                    f"{self.em('yan5_calendar', guild)} Hôm nay cậu "
                    f"điểm danh rồi (chuỗi "
                    f"**{int(user.get('daily_streak', 0))} ngày**), "
                    f"mai nhận tiếp nhé.", ephemeral=True)
            reward, streak = result
            self.store.save_user(user)
            return await interaction.followup.send(
                f"{self.em('yan12_bag', guild)} "
                f"{interaction.user.mention} nhận **{reward:,}** "
                f"{self.em('yan8_gold', guild)} • Điểm danh "
                f"**{streak} ngày**.", ephemeral=True)
        if action == "farm":
            games = self.bot.get_cog("Games")
            gl.farm_shop(user, time.time())
            self.store.save_user(user)
            return await interaction.followup.send(
                view=games.farm_view(user, interaction.user, guild))
