"""Bot riêng Động Yan của Inky — prefix `iy`."""
import discord
from discord.ext import commands

from . import config
from .cogs_community import Community, PickRolesView, TicketPanelView, CloseTicketView
from .cogs_leveling import Leveling
from .cogs_moderation import Moderation
from .cogs_stats import Stats
from .common import embed
from .store import make_store

HELP_TEXT = """**Cấp độ:** `iy rank` • `iy top [chat|voice]` • `iy quest` • `iy topweek`
**Thống kê:** `iy stats` • `iy yt`
**Cộng đồng:** `iy confess <nội dung>` • `iy birthday DD/MM` • `iy birthdays`
**Nối từ:** `iy noitu start/stop` • `iy goiy <âm>`
**Khác:** `iy snipe` • `iy tag @ai <lời nhắn>`
**Ban kỷ luật:** `iy mute/unmute/clear/lock/unlock` • `iy trigger add từ -> đáp`
`iy announce #kênh <nội dung>` • `iy schedule YYYY-MM-DD HH:MM #kênh <nội dung>`
`iy giveaway 2h 1 5 <quà>` • `iy reroll <id tin>` • `iy ticketpanel` • `iy pickroles`"""


class InkyBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        intents.voice_states = True
        super().__init__(
            command_prefix=commands.when_mentioned_or(
                f"{config.PREFIX} ", f"{config.PREFIX.capitalize()} "),
            intents=intents, help_command=None)
        self.store = make_store()

    async def setup_hook(self):
        community = Community(self)
        await self.add_cog(Leveling(self))
        await self.add_cog(Moderation(self))
        await self.add_cog(community)
        await self.add_cog(Stats(self))
        # View persistent để nút/select sống qua restart.
        self.add_view(PickRolesView())
        self.add_view(TicketPanelView(community))
        self.add_view(CloseTicketView(community))

    async def on_ready(self):
        print(f"[inky] Đã đăng nhập {self.user} — Động Yan sẵn sàng 🖤")
        await self.change_presence(activity=discord.Activity(
            type=discord.ActivityType.watching, name="Động Yan của Inky"))

    async def on_command_error(self, ctx, error):
        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, (commands.CheckFailure, commands.MissingPermissions)):
            return await ctx.send(str(error) or "Cậu không có quyền dùng lệnh này.")
        if isinstance(error, commands.BadArgument):
            return await ctx.send(f"Sai cú pháp rồi. Gõ `iy help` xem lại nhé.")
        print(f"[inky] Lỗi lệnh {ctx.command}: {type(error).__name__}: {error}")
        await ctx.send("Có lỗi xảy ra, Inky xử lý chưa được. Thử lại sau nhé.")


def build_bot() -> InkyBot:
    bot = InkyBot()

    @bot.command(name="help", aliases=["trogiup"])
    async def help_cmd(ctx):
        await ctx.send(embed=embed("🖤 Lệnh của Inky (prefix iy)", HELP_TEXT))

    @bot.command(name="ping")
    async def ping(ctx):
        await ctx.send(f"Pong! {round(bot.latency * 1000)}ms 🖤")

    return bot


def main():
    build_bot().run(config.require_env("DISCORD_TOKEN"))


if __name__ == "__main__":
    main()
