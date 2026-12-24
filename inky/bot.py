"""Bot hỗ trợ quản lý Động Yan của Inky — slash `/`, prefix `iy` dự phòng."""
import discord
from discord.ext import commands

from . import config
from .cogs_community import Community, PickRolesView, TicketPanelView, CloseTicketView
from .cogs_moderation import Moderation
from .cogs_games import BauCuaView, Games, LobbyView
from .cogs_neko import Neko, TaiXiuView
from .cogs_stats import Stats
from .common import InkyContext, embed
from .store import make_store

HELP_FIELDS = [
    ("Thống kê", "`/stats` • `/yt`", True),
    ("Cộng đồng", "`/confess` • `/birthday` • `/birthdays`", True),
    ("Nối từ & Vua Tiếng Việt",
     "`/noitu start` • `/noitu english` • `stop!` đổi ván nối từ mới\n"
     "Từ đúng +300 Gold • từ thắng tổng +1.600 Gold\n"
     "`start!` Vua Tiếng Việt • `stop!` dừng Vua", True),
    ("Gold & tài xỉu",
     "`/daily` • `/bal` • `/give @user <số>` • `/me` • `/taixiu` • `/goldtop`\nDự phòng: `iy daily` • `iy bal` • `iy give @user <số>` • `iy taixiu`", True),
    ("Khác", "`/snipe` • `/tag` • `/ping`", True),
    ("Ban kỷ luật",
     "`/mute` `/unmute` `/clear` `/lock` `/unlock` • `/trigger add`", False),
    ("Thông báo & lịch",
     "`/announce` • `/schedule` • `/schedules` • `/unschedule`", False),
    ("Casino", "`/baucua` • `/taixiu` • `/xu-xi cuoc:<số>` xù xì "
     "30-250k thắng x2 • `/bj cuoc:<số>` Blackjack Hit/Stand thắng x2, "
     "blackjack x2.5 • `iy slot <cược>` • `iy cf <số/all> [ngua/up]` • "
     "`iy txx <số> <cược>` • `iy mine <cược> <mìn>`", False),
    ("Farm & cá", "`iy farm` nút trồng/thu/nhổ • `iy farm shop` 4 món "
     "đổi mỗi giờ, refresh 10k • `iy farm buy <1-4> <số>` • đất 1 "
     "ticket • `iy fish` • `iy craft` • `iy army` • `iy boss fight` • "
     "`iy pvp @user` • `/pvptop`", False),
    ("Party", "`/masoi` ma sói 8-35 • `/spyfall` Cổ Điển hỏi 5p+vote/"
     "CSBĐ1 từ khóa gần giống/CSBĐ2 nhiều gián điệp 7-8 vòng • "
     "`/meono` Mèo Nổ 2-10: Favor/Nope/combo mèo, lượt 60s, "
     "`nmn stop` dừng khẩn", False),
    ("Giveaway & ticket",
     "`/giveaway` • `/reroll` • `/ticketpanel` • `/pickroles`", False),
]


class InkyBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(
            command_prefix=commands.when_mentioned_or(
                f"{config.PREFIX} ", f"{config.PREFIX.capitalize()} "),
            intents=intents, help_command=None)
        self.store = make_store()
        self.tree.on_error = self.on_app_command_error

    async def get_context(self, origin, *, cls=InkyContext):
        return await super().get_context(origin, cls=cls)

    async def setup_hook(self):
        community = Community(self)
        neko = Neko(self)
        games = Games(self)
        await self.add_cog(Moderation(self))
        await self.add_cog(neko)
        await self.add_cog(community)
        await self.add_cog(games)
        await self.add_cog(Stats(self))
        # View persistent để nút/select sống qua restart.
        self.add_view(PickRolesView())
        self.add_view(TicketPanelView(community))
        self.add_view(CloseTicketView(community))
        self.add_view(TaiXiuView(neko))
        self.add_view(BauCuaView(games))
        self.add_view(LobbyView(games, "ww"))
        self.add_view(LobbyView(games, "spy"))
        self.add_view(LobbyView(games, "ek"))
        # Slash đồng bộ toàn cục: mọi server bot có mặt đều dùng được `/`.
        # Sau đó xoá bản guild cũ ở Động Yan để không hiện trùng 2 bộ lệnh.
        try:
            synced = await self.tree.sync()
            print(f"[inky] Đã đồng bộ {len(synced)} lệnh slash toàn cục.")
            guild = discord.Object(id=config.GUILD_ID)
            self.tree.clear_commands(guild=guild)
            await self.tree.sync(guild=guild)
        except Exception as exc:  # test offline / chưa login
            print(f"[inky] Chưa đồng bộ slash: {type(exc).__name__}: {exc}")

    async def on_app_command_error(self, interaction, error):
        msg = str(error) or "Cậu không có quyền dùng lệnh này."
        if isinstance(error, discord.app_commands.CheckFailure):
            pass
        else:
            print(f"[inky] Lỗi slash: {type(error).__name__}: {error}")
            msg = "Có lỗi xảy ra, Inky xử lý chưa được. Thử lại sau nhé."
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)

    async def on_ready(self):
        print(f"[inky] Đã đăng nhập {self.user} — Động Yan sẵn sàng")
        await self.change_presence(activity=discord.Activity(
            type=discord.ActivityType.watching, name="Động Yan của Inky"))

    async def on_command_error(self, ctx, error):
        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, (commands.CheckFailure, commands.MissingPermissions)):
            return await ctx.send(str(error) or "Cậu không có quyền dùng lệnh này.")
        if isinstance(error, commands.BadArgument):
            return await ctx.send("Sai cú pháp rồi. Gõ `/help` xem lại nhé.")
        print(f"[inky] Lỗi lệnh {ctx.command}: {type(error).__name__}: {error}")
        await ctx.send("Có lỗi xảy ra, Inky xử lý chưa được. Thử lại sau nhé.")


def build_bot() -> InkyBot:
    bot = InkyBot()

    @bot.hybrid_command(name="help", aliases=["trogiup"], description="Xem lệnh của Inky")
    async def help_cmd(ctx):
        await ctx.send(embed=embed("Lệnh của Inky",
                                   "Bot hỗ trợ quản lý Động Yan của Inky. Lệnh slash `/`, dự phòng prefix `iy` (vd `iy daily`, `iy bal`).",
                                   fields=HELP_FIELDS))

    @bot.hybrid_command(name="ping", description="Kiểm tra bot")
    async def ping(ctx):
        await ctx.send(f"Pong! {round(bot.latency * 1000)}ms")

    return bot


def main():
    build_bot().run(config.require_env("DISCORD_TOKEN"))


if __name__ == "__main__":
    main()
