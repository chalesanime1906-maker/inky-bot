"""6 minigame mới: crash, hi-lo, plinko, roulette, đua thú, xóc đĩa.

Bảng Components V2 container nút trong khung, animation sửa bảng
từng nhịp, ván lưu store ``mini_games``/``xocdia_rooms`` bền qua
restart (nút DynamicItem theo game_id, animation khôi phục từ
bước đã lưu). Tiếng Việt, cược tối đa 250k, không footer mờ.
"""
import asyncio
import math
import random
import time
import uuid

import discord
from discord.ext import commands

from . import games_logic as gl, neko_logic as nk, util
from .cogs_games import parse_amount
from .common import (BoardView, ack_interaction, board_kwargs,
                     casino_rows, casino_summary_embed,
                     casino_summary_view, send_room_summary)

BLUE = discord.Color.from_rgb(0, 168, 255)
GREEN = discord.Color.from_rgb(46, 204, 113)
RED = discord.Color.from_rgb(231, 76, 60)
YELLOW = discord.Color.from_rgb(241, 196, 15)
PURPLE = discord.Color.from_rgb(155, 89, 182)
ORANGE = discord.Color.from_rgb(230, 126, 34)
PINK = discord.Color.from_rgb(236, 72, 153)
GREY = discord.Color.from_rgb(127, 140, 141)


def _mini_cog(interaction):
    return interaction.client.get_cog("Minigames")


async def _callback_error(interaction, exc, label):
    print(f"[inky] Lỗi {label}: {type(exc).__name__}: {exc}")
    try:
        if interaction.response.is_done():
            await interaction.followup.send(
                f"{label} lỗi rồi, bấm lại nhé.", ephemeral=True)
        else:
            await interaction.response.send_message(
                f"{label} lỗi rồi, bấm lại nhé.", ephemeral=True)
    except Exception:
        pass


class Minigames(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self._tasks: dict[str, asyncio.Task] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._room_locks: dict[int, asyncio.Lock] = {}
        self._settling: set[str] = set()

    # -- hạ tầng chung ----------------------------------------------------
    @property
    def emoji(self):
        neko = self.bot.get_cog("Neko")
        return neko.emoji if neko else None

    def em(self, name, guild=None):
        return self.emoji.get(name, guild) if self.emoji else ""

    def gold(self, guild=None):
        return self.em("yan8_gold", guild) or "💸"

    def _user(self, uid):
        return self.store.user(uid)

    def _save(self, user):
        self.store.save_user(user)

    async def _ack(self, interaction, ephemeral=False):
        await ack_interaction(interaction, ephemeral=ephemeral)

    async def _ephemeral(self, interaction, text):
        if interaction.response.is_done():
            await interaction.followup.send(text, ephemeral=True)
        else:
            await interaction.response.send_message(text, ephemeral=True)

    async def _edit_interaction(self, interaction, view):
        if interaction.response.is_done():
            await interaction.edit_original_response(**board_kwargs(view))
        else:
            await interaction.response.edit_message(**board_kwargs(view))

    def _spawn(self, key, coro):
        task = asyncio.create_task(coro)

        def _log(t, key=key):
            if not t.cancelled() and t.exception() is not None:
                print(f"[inky] Task {key} chết: "
                      f"{type(t.exception()).__name__}: "
                      f"{t.exception()}")

        task.add_done_callback(_log)
        self._tasks[key] = task

    def _schedule(self, key, coro):
        old = self._tasks.get(key)
        if old and not old.done():
            old.cancel()
        self._spawn(key, coro)

    def _schedule_once(self, key, coro):
        old = self._tasks.get(key)
        if old and not old.done():
            coro.close()
            return
        self._spawn(key, coro)

    def _lock(self, game_id):
        return self._locks.setdefault(game_id, asyncio.Lock())

    async def _take_bet(self, ctx, raw):
        user = self._user(ctx.author.id)
        amount, error = parse_amount(raw, nk.gold_of(user),
                                     gl.MINI_MAX_BET)
        if error:
            await ctx.send(error)
            return None, None
        nk.add_gold(user, -amount)
        self._save(user)
        return user, amount

    def _new_game(self, kind, ctx, bet, **extra):
        game_id = uuid.uuid4().hex[:10]
        game = {"kind": kind, "owner": ctx.author.id, "bet": bet,
                "channel_id": ctx.channel.id,
                "guild_id": ctx.guild.id if ctx.guild else None,
                "done": False, "paid": False, "result": None,
                "payout": 0, "created_at": time.time(), **extra}
        self.store.put("mini_games", game_id, game)
        return game_id, game

    def _settle(self, game_id, game, payout, result):
        """Chốt tiền đúng một lần: ghi done/payout trước, trả tiền,
        ghi paid. Restart giữa chừng gọi lại không trả đôi."""
        if game.get("done") and game.get("paid"):
            return game.get("payout", 0)
        game.update(done=True, result=result, payout=int(payout))
        self.store.put("mini_games", game_id, game)
        if payout and not game.get("paid"):
            user = self._user(game["owner"])
            nk.add_gold(user, int(payout))
            self._save(user)
        game["paid"] = True
        self.store.put("mini_games", game_id, game)
        return int(payout)

    async def _fetch_message(self, game):
        channel = self.bot.get_channel(game["channel_id"])
        if channel is None:
            try:
                channel = await self.bot.fetch_channel(game["channel_id"])
            except discord.HTTPException:
                return None
        if not game.get("message_id"):
            return None
        try:
            return await channel.fetch_message(game["message_id"])
        except discord.HTTPException:
            return None

    async def _edit_board(self, game, view):
        msg = await self._fetch_message(game)
        if msg is None:
            return False
        try:
            await msg.edit(**board_kwargs(view))
            return True
        except discord.HTTPException:
            return False

    async def _guard(self, interaction, game, label):
        if not game or game.get("done"):
            await self._ephemeral(interaction, f"Ván {label} này "
                                  "kết thúc rồi.")
            return False
        if interaction.user.id != game["owner"]:
            await self._ephemeral(
                interaction,
                f"Đây là ván {label} của <@{game['owner']}>.")
            return False
        return True

    @commands.Cog.listener()
    async def on_ready(self):
        # Khôi phục animation ván dở sau restart từ bước đã lưu.
        for game in self.store.list_all("mini_games"):
            gid, kind = game["_id"], game.get("kind")
            if game.get("done"):
                self._schedule_once(f"mini:{gid}",
                                    self._finish_stale(gid))
            elif kind == "crash":
                self._schedule_once(f"mini:{gid}", self._crash_tick(gid))
            elif kind == "plinko":
                self._schedule_once(f"mini:{gid}",
                                    self._plinko_run(gid))
            elif kind == "roulette":
                self._schedule_once(f"mini:{gid}",
                                    self._roulette_run(gid))
            elif kind == "race":
                self._schedule_once(f"mini:{gid}", self._race_run(gid))
            # hilo: chờ người chơi bấm nút, không cần timer.
        for room in self.store.list_all("xocdia_rooms"):
            if room.get("settled") and room.get("summary_sent"):
                self.store.delete("xocdia_rooms", room["_id"])
            elif room.get("status") in ("open", "locked"):
                self._schedule_once(f"xd:{room['_id']}",
                                    self._xocdia_countdown(room["_id"]))

    async def _finish_stale(self, game_id):
        """Ván đã chốt tiền nhưng chưa sửa bảng/xóa record (restart
        đúng lúc chốt): trả nốt nếu chưa paid, sửa bảng cuối, xóa."""
        game = self.store.get("mini_games", game_id)
        if not game:
            return
        self._settle(game_id, game, game.get("payout", 0),
                     game.get("result") or "done")
        await self._edit_board(game, self._final_view(game_id, game))
        self.store.delete("mini_games", game_id)

    def _final_view(self, game_id, game):
        kind = game.get("kind")
        if kind == "crash":
            return CrashView(self, game_id, game)
        if kind == "hilo":
            return HiloView(self, game_id, game)
        if kind == "plinko":
            return self.plinko_board(game, step=gl.PLINKO_ROWS)
        if kind == "roulette":
            return self.roulette_board(game, game["number"], final=True)
        if kind == "race":
            return self.race_board(game)
        return BoardView().set_board(text="Ván đã kết thúc.",
                                     accent=GREY)

    # -- Crash --------------------------------------------------------------
    @commands.hybrid_command(
        name="crash", description="Crash: hệ số tăng dần, rút trước khi nổ")
    @discord.app_commands.describe(cuoc="Số Gold cược (tối đa 250.000)")
    async def crash(self, ctx, cuoc: int):
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        game_id, game = self._new_game(
            "crash", ctx, amount, crash_at=gl.crash_point(),
            started_at=time.time(), cashed_mult=0.0)
        msg = await ctx.send(view=CrashView(self, game_id, game))
        game["message_id"] = msg.id
        self.store.put("mini_games", game_id, game)
        self._schedule(f"mini:{game_id}", self._crash_tick(game_id))

    def crash_board_text(self, game, mult=None):
        mention = f"<@{game['owner']}>"
        gold = self.gold()
        boom = self.em("yan18_boom") or "💥"
        rocket = self.em("yan18_rocket") or "🚀"
        if game.get("result") == "boom":
            return (f"# {boom} NỔ ở {game['crash_at']:.2f}x!\n"
                    f"**{mention}** mất **{game['bet']:,}** {gold}\n"
                    f"{boom}{boom}{boom} {'▓' * 12} {boom}")
        if game.get("result") == "cashed":
            m = game.get("cashed_mult", 0)
            return (f"# 💰 Rút ở {m:.2f}x!\n"
                    f"**{mention}** nhận **{game['payout']:,}** {gold} "
                    f"(lời +{game['payout'] - game['bet']:,})\n"
                    f"{rocket} {'▓' * min(12, int(math.log2(max(m, 1)) * 4) + 2)}")
        mult = mult if mult is not None else gl.crash_mult(
            time.time() - game["started_at"])
        bars = min(12, int(math.log2(max(mult, 1.0)) * 4) + 1)
        graph = "▓" * bars + "░" * (12 - bars)
        return (f"**{mention} đang bay — rút trước khi nổ!**\n"
                f"Cược: `{game['bet']:,}`  "
                f"Rút ngay: `{gl.crash_payout(game['bet'], mult):,}`\n"
                f"# {rocket} {mult:.2f}x\n"
                f"`{graph}` {rocket}")

    def crash_accent(self, game, mult=None):
        if game.get("result") == "boom":
            return RED
        if game.get("done"):
            return GREEN
        mult = mult if mult is not None else gl.crash_mult(
            time.time() - game["started_at"])
        return GREEN if mult < 2 else YELLOW if mult < 5 else RED

    async def _crash_tick(self, game_id):
        while True:
            await asyncio.sleep(gl.CRASH_TICK_SECONDS)
            async with self._lock(game_id):
                game = self.store.get("mini_games", game_id)
                if not game or game.get("done"):
                    return
                mult = gl.crash_mult(time.time() - game["started_at"])
                if mult >= game["crash_at"]:
                    self._settle(game_id, game, 0, "boom")
                    await self._edit_board(
                        game, CrashView(self, game_id, game))
                    self.store.delete("mini_games", game_id)
                    return
                await self._edit_board(
                    game, CrashView(self, game_id, game, mult=mult))

    async def crash_cashout(self, interaction, game_id):
        await self._ack(interaction)
        async with self._lock(game_id):
            game = self.store.get("mini_games", game_id)
            if not await self._guard(interaction, game, "crash"):
                return
            mult = gl.crash_mult(time.time() - game["started_at"])
            if mult >= game["crash_at"]:
                self._settle(game_id, game, 0, "boom")
            else:
                game["cashed_mult"] = round(mult, 2)
                self._settle(game_id, game,
                             gl.crash_payout(game["bet"], mult),
                             "cashed")
            await self._edit_interaction(
                interaction, CrashView(self, game_id, game))
            self.store.delete("mini_games", game_id)
        task = self._tasks.get(f"mini:{game_id}")
        if task and not task.done():
            task.cancel()

    # -- Hi-Lo ----------------------------------------------------------------
    @commands.hybrid_command(
        name="hilo", aliases=["hi-lo"],
        description="Hi-Lo: đoán lá sau cao hay thấp hơn")
    @discord.app_commands.describe(cuoc="Số Gold cược (tối đa 250.000)")
    async def hilo(self, ctx, cuoc: int):
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        rank, suit = gl.hilo_draw()
        game_id, game = self._new_game(
            "hilo", ctx, amount, rank=rank, suit=suit,
            prev_rank=None, prev_suit=None, mult=1.0, streak=0)
        msg = await ctx.send(view=HiloView(self, game_id, game))
        game["message_id"] = msg.id
        self.store.put("mini_games", game_id, game)

    def hilo_board_text(self, game, flipping=False):
        mention = f"<@{game['owner']}>"
        gold = self.gold()
        card = (self.em("yan18_cards") or "🂠") if flipping else gl.hilo_label(game["rank"],
                                                  game["suit"])
        fire = "🔥" * min(5, game.get("streak", 0))
        lines = []
        if game.get("result") == "lose":
            prev = gl.hilo_label(game["prev_rank"], game["prev_suit"]) \
                if game.get("prev_rank") else "?"
            lines.append(f"💥 **{mention} đoán sai!** "
                         f"{prev} → {card}, mất "
                         f"**{game['bet']:,}** {gold}")
        elif game.get("result") == "cashed":
            lines.append(f"💰 **{mention} đã rút tiền!** "
                         f"Chuỗi {game['streak']} {fire}")
        else:
            lines.append(f"**{mention} đoán lá tiếp theo!** {fire}")
        lines.append(f"# 🃏 {card}")
        lines.append(f"Cược: `{game['bet']:,}`  "
                     f"Chuỗi: `{game.get('streak', 0)}`  "
                     f"Hệ số: `{game['mult']:.2f}x`")
        if game.get("done"):
            lines.append(f"Tiền thắng: `{game.get('payout', 0):,}`")
        else:
            lines.append(f"Rút tiền: `{gl.hilo_payout(game):,}`")
            nxt = []
            for choice, label in (("cao", "Cao hơn"), ("thap", "Thấp hơn")):
                step = gl.hilo_step_mult(game["rank"], choice)
                nxt.append(f"{label} x{step:.2f}" if step
                           else f"{label} —")
            lines.append("Đoán đúng: " + " • ".join(nxt)
                         + " • Bằng hạng là thua")
        return "\n".join(lines)

    async def hilo_guess(self, interaction, game_id, choice):
        await self._ack(interaction)
        async with self._lock(game_id):
            game = self.store.get("mini_games", game_id)
            if not await self._guard(interaction, game, "hi-lo"):
                return
            if gl.hilo_prob(game["rank"], choice) <= 0:
                return await self._ephemeral(
                    interaction, "Cửa này không có lá nào thắng được.")
            # Animation lật bài: úp bài -> lấp lánh -> mở lá mới.
            for frame in (True, False):
                view = HiloView(self, game_id, game, flipping=frame,
                                disabled=True)
                if frame:
                    await self._edit_interaction(interaction, view)
                    await asyncio.sleep(0.35)
            won = gl.hilo_guess(game, choice)
            if won:
                self.store.put("mini_games", game_id, game)
            else:
                self._settle(game_id, game, 0, "lose")
            await self._edit_interaction(
                interaction, HiloView(self, game_id, game))
            if not won:
                self.store.delete("mini_games", game_id)

    async def hilo_cashout(self, interaction, game_id):
        await self._ack(interaction)
        async with self._lock(game_id):
            game = self.store.get("mini_games", game_id)
            if not await self._guard(interaction, game, "hi-lo"):
                return
            if not game.get("streak"):
                return await self._ephemeral(
                    interaction,
                    "Đoán đúng ít nhất một lượt rồi mới rút được.")
            self._settle(game_id, game, gl.hilo_payout(game), "cashed")
            await self._edit_interaction(
                interaction, HiloView(self, game_id, game))
            self.store.delete("mini_games", game_id)

    # -- Plinko ---------------------------------------------------------------
    @commands.hybrid_command(
        name="plinko", description="Plinko: thả bóng qua 8 hàng đinh")
    @discord.app_commands.describe(cuoc="Số Gold cược (tối đa 250.000)")
    async def plinko(self, ctx, cuoc: int):
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        game_id, game = self._new_game(
            "plinko", ctx, amount, path=gl.plinko_path(), step=0)
        msg = await ctx.send(view=self.plinko_board(game, step=0))
        game["message_id"] = msg.id
        self.store.put("mini_games", game_id, game)
        self._schedule(f"mini:{game_id}", self._plinko_run(game_id))

    def plinko_board(self, game, step):
        path = game["path"]
        slot = sum(path)
        trail = {(r, sum(path[:r])) for r in range(min(step, 8))}
        # Trong code block Discord KHÔNG render emoji custom (hiện nguyên
        # '<a:yan18_ball:...>') nên lưới chỉ dùng ký tự unicode một ô:
        # ● bóng, ◆ vệt đường đã qua, · đinh. Emoji animated để ở tiêu
        # đề ngoài code block.
        rows = []
        for r in range(gl.PLINKO_ROWS):
            cells = []
            for c in range(r + 1):
                if step == r and c == sum(path[:r]):
                    cells.append("●")
                elif (r, c) in trail and r < step:
                    cells.append("◆")
                else:
                    cells.append("·")
            rows.append("  " * (gl.PLINKO_ROWS - 1 - r)
                        + "   ".join(cells))
        bins = []
        for i, m in enumerate(gl.PLINKO_MULTS):
            label = f"{m:g}"
            bins.append(f"**【{label}】**" if step >= 8 and i == slot
                        else label)
        mention = f"<@{game['owner']}>"
        ball = self.em("yan18_ball") or "🔴"
        if step >= 8:
            head = (f"🎯 **{mention}** bóng rơi ô **{slot + 1}** "
                    f"({gl.PLINKO_MULTS[slot]:g}x) — nhận "
                    f"**{game.get('payout', 0):,}** {self.gold()}")
            accent = GREEN if game.get("payout", 0) >= game["bet"] \
                else ORANGE
        else:
            head = (f"{ball} **{mention} thả bóng Plinko!**\n"
                    f"Cược: `{game['bet']:,}`  Hàng: `{step}/8`")
            accent = PURPLE
        text = (head + "\n```\n" + "\n".join(rows) + "\n```\n"
                + "│".join(bins))
        return BoardView().set_board(text=text, accent=accent)

    async def _plinko_run(self, game_id):
        while True:
            await asyncio.sleep(0.45)
            async with self._lock(game_id):
                game = self.store.get("mini_games", game_id)
                if not game or game.get("done"):
                    return
                game["step"] = min(8, game.get("step", 0) + 1)
                step = game["step"]
                if step >= 8:
                    payout = gl.plinko_payout(game["bet"],
                                              sum(game["path"]))
                    self._settle(game_id, game, payout,
                                 "win" if payout >= game["bet"]
                                 else "lose")
                    await self._edit_board(
                        game, self.plinko_board(game, step=8))
                    self.store.delete("mini_games", game_id)
                    return
                self.store.put("mini_games", game_id, game)
                await self._edit_board(
                    game, self.plinko_board(game, step=step))

    # -- Roulette -------------------------------------------------------------
    @commands.hybrid_command(
        name="roulette",
        description="Roulette: cược đỏ/đen/xanh hoặc số 0-36")
    @discord.app_commands.describe(
        cuoc="Số Gold cược (tối đa 250.000)",
        cua="đỏ / đen / xanh / số 0-36")
    async def roulette(self, ctx, cuoc: int, cua: str):
        parsed = gl.roulette_parse(cua)
        if parsed is None:
            return await ctx.send(
                "Cửa không hợp lệ: `iyroulette 1000 đỏ` / `đen` / "
                "`xanh` / số `0-36`.")
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        choice, pick = parsed
        game_id, game = self._new_game(
            "roulette", ctx, amount, choice=choice, pick=pick,
            number=random.randrange(37), step=0, shown=[])
        msg = await ctx.send(view=self.roulette_board(
            game, random.randrange(37)))
        game["message_id"] = msg.id
        self.store.put("mini_games", game_id, game)
        self._schedule(f"mini:{game_id}", self._roulette_run(game_id))

    @staticmethod
    def _roulette_dot(number):
        return {"do": "🔴", "den": "⚫", "xanh": "🟢"}[
            gl.roulette_color(number)]

    def roulette_board(self, game, shown_number, final=False):
        mention = f"<@{game['owner']}>"
        labels = {"do": "🔴 Đỏ", "den": "⚫ Đen", "xanh": "🟢 Xanh (0)"}
        choice = labels.get(game["choice"],
                            f"🎯 Số {game['pick']}")
        dot = self._roulette_dot(shown_number)
        if final:
            payout = game.get("payout", 0)
            head = (f"{'🎉' if payout else '💥'} **{mention}** "
                    f"cược {choice} — ra {dot} **{shown_number}**")
            tail = (f"Nhận **{payout:,}** {self.gold()}"
                    if payout else
                    f"Mất **{game['bet']:,}** {self.gold()}")
            accent = GREEN if payout else RED
        else:
            head = f"**{mention} quay Roulette!** Cược {choice}"
            tail = "Vòng quay đang chạy chậm dần..."
            accent = PURPLE
        strip = " ".join(
            f"{self._roulette_dot(n)}{n}"
            for n in game.get("shown", [])[-6:])
        reds = "·".join(str(n) for n in sorted(gl.ROULETTE_RED))
        text = (f"{head}\nCược: `{game['bet']:,}`\n"
                f"# {self.em('yan18_chip') or '🎡'} {dot} {shown_number}\n{tail}\n"
                + (f"{strip}\n" if strip else "")
                + f"🔴 {reds}\n"
                "Đỏ/Đen x2 • Xanh x14 • Số đích danh x36")
        return BoardView().set_board(text=text, accent=accent)

    async def _roulette_run(self, game_id):
        frames = 9
        while True:
            async with self._lock(game_id):
                game = self.store.get("mini_games", game_id)
                if not game or game.get("done"):
                    return
                step = game.get("step", 0)
            # Chậm dần: nhịp sau dài hơn nhịp trước.
            await asyncio.sleep(0.22 + 0.07 * step)
            async with self._lock(game_id):
                game = self.store.get("mini_games", game_id)
                if not game or game.get("done"):
                    return
                step = game.get("step", 0) + 1
                game["step"] = step
                if step >= frames:
                    payout = gl.roulette_payout(
                        game["bet"], game["choice"], game["pick"],
                        game["number"])
                    game.setdefault("shown", []).append(game["number"])
                    self._settle(game_id, game, payout,
                                 "win" if payout else "lose")
                    await self._edit_board(game, self.roulette_board(
                        game, game["number"], final=True))
                    self.store.delete("mini_games", game_id)
                    return
                shown = random.randrange(37)
                game.setdefault("shown", []).append(shown)
                self.store.put("mini_games", game_id, game)
                await self._edit_board(
                    game, self.roulette_board(game, shown))

    # -- Đua thú --------------------------------------------------------------
    @commands.hybrid_command(
        name="duathu", aliases=["dua-thu"],
        description="Đua thú: cược 1 trong 6 con, thắng x5.4")
    @discord.app_commands.describe(
        cuoc="Số Gold cược (tối đa 250.000)", con="Số thứ tự thú 1-6")
    async def duathu(self, ctx, cuoc: int, con: int):
        if not 1 <= con <= 6:
            return await ctx.send(
                "Chọn thú từ 1 đến 6: `iyduathu 1000 3` "
                "(1🐎 2🐇 3🐢 4🦊 5🐼 6🐸).")
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        game_id, game = self._new_game(
            "race", ctx, amount, pick=con - 1,
            positions=[0] * 6, winner=None)
        msg = await ctx.send(view=self.race_board(game))
        game["message_id"] = msg.id
        self.store.put("mini_games", game_id, game)
        self._schedule(f"mini:{game_id}", self._race_run(game_id))

    def race_board(self, game):
        mention = f"<@{game['owner']}>"
        pick = game["pick"]
        winner = game.get("winner")
        lines = []
        if winner is not None:
            won = winner == pick
            lines.append(
                f"{'🏆' if won else '💥'} **{mention}** cược "
                f"{gl.RACE_ANIMALS[pick]} {gl.RACE_NAMES[pick]} — "
                f"{gl.RACE_ANIMALS[winner]} {gl.RACE_NAMES[winner]} "
                f"về nhất! "
                + (f"Nhận **{game.get('payout', 0):,}** {self.gold()}"
                   if won else
                   f"Mất **{game['bet']:,}** {self.gold()}"))
            accent = GREEN if won else RED
        else:
            lines.append(f"{self.em('yan18_horse') or '🐎'} **{mention}** cược "
                         f"{gl.RACE_ANIMALS[pick]} "
                         f"{gl.RACE_NAMES[pick]} (x5.4) — đua!")
            lines.append(f"Cược: `{game['bet']:,}`")
            accent = ORANGE
        leader = max(game["positions"])
        for i, animal in enumerate(gl.RACE_ANIMALS):
            pos = min(gl.RACE_TRACK, game["positions"][i])
            bar = "▓" * pos + "░" * (gl.RACE_TRACK - pos)
            dust = "💨" if winner is None and pos == leader and pos \
                else ""
            mark = " ⭐" if i == pick else ""
            crown = " 👑" if winner == i else ""
            lines.append(f"`{i + 1}` {animal}{dust} `{bar}` 🏁"
                         f"{mark}{crown}")
        return BoardView().set_board(text="\n".join(lines),
                                     accent=accent)

    async def _race_run(self, game_id):
        while True:
            await asyncio.sleep(0.55)
            async with self._lock(game_id):
                game = self.store.get("mini_games", game_id)
                if not game or game.get("done"):
                    return
                winner = gl.race_tick(game["positions"])
                if winner is None:
                    self.store.put("mini_games", game_id, game)
                    await self._edit_board(game, self.race_board(game))
                    continue
                game["winner"] = winner
                payout = gl.race_payout(game["bet"], game["pick"],
                                        winner)
                self._settle(game_id, game, payout,
                             "win" if payout else "lose")
                await self._edit_board(game, self.race_board(game))
                self.store.delete("mini_games", game_id)
                return

    # -- Xóc đĩa: phòng chung kênh như tài xỉu/bầu cua ---------------------
    def _active_casino_room(self, channel_id):
        for coll, label in (("xocdia_rooms", "xóc đĩa"),
                            ("taixiu_rooms", "tài xỉu"),
                            ("baucua_rooms", "bầu cua")):
            for room in self.store.list_all(coll):
                if room.get("channel_id") != channel_id:
                    continue
                if room.get("settled") and room.get("summary_sent"):
                    self.store.delete(coll, room["_id"])
                    continue
                if room.get("status") in ("open", "locked"):
                    return label, room
        return None, None

    @commands.hybrid_command(
        name="xocdia", aliases=["xoc-dia"],
        description="Mở phòng xóc đĩa 30 giây")
    async def xocdia(self, ctx):
        async def existing(text):
            if ctx.interaction:
                await ctx.send(text, ephemeral=True)
            else:
                await ctx.send(text)

        async def prepare():
            if ctx.interaction:
                await ctx.defer()

        await self._open_xocdia(ctx.channel, ctx.guild,
                                send_board=ctx.send,
                                existing=existing, prepare=prepare)

    async def casino_reopen(self, interaction, kind):
        """Nút Mở ván mới dưới tổng kết xóc đĩa (DynamicItem)."""
        async def existing(text):
            await interaction.response.send_message(
                text, ephemeral=True)

        async def prepare():
            await ack_interaction(interaction)

        await self._open_xocdia(
            interaction.channel, interaction.guild,
            send_board=interaction.followup.send,
            existing=existing, prepare=prepare)

    async def _open_xocdia(self, channel, guild, *, send_board,
                           existing, prepare):
        # Một kênh một phòng casino, khóa suốt check+tạo+gửi bảng:
        # lệnh/nút bấm liên tiếp không lọt hai phòng.
        lock = self._room_locks.setdefault(channel.id,
                                           asyncio.Lock())
        async with lock:
            label, room = self._active_casino_room(channel.id)
            if room is not None:
                if label == "xóc đĩa" and room.get("status") == "open":
                    self._schedule_once(
                        f"xd:{room['_id']}",
                        self._xocdia_countdown(room["_id"]))
                left = max(0, int(room.get("deadline", 0) - time.time()))
                link = ""
                if room.get("message_id") and guild:
                    link = (f"\nhttps://discord.com/channels/"
                            f"{guild.id}/{channel.id}/"
                            f"{room['message_id']}")
                text = (f"{self.em('yan18_coin_red', guild) or '🪙'} "
                        f"Phòng {label} đang chạy rồi"
                        + (f", còn **{left} giây** để cược"
                           if room.get("status") == "open" and left
                           else ", đang chốt kết quả")
                        + f" ở tin phía trên nhé.{link}")
                return await existing(text)
            await prepare()
            room_id = uuid.uuid4().hex[:10]
            room = {"channel_id": channel.id, "status": "open",
                    "deadline": time.time() + gl.XOCDIA_SECONDS,
                    "bets": []}
            self.store.put("xocdia_rooms", room_id, room)
            msg = await send_board(view=XocDiaView(
                self, board=self.xocdia_embed(room)))
            countdown = await channel.send(
                f"Đếm ngược: {gl.XOCDIA_SECONDS} giây")
            coins = await channel.send(self._shake_frame())
            room.update(message_id=msg.id, countdown_id=countdown.id,
                        coins_id=coins.id)
            self.store.put("xocdia_rooms", room_id, room)
            self._schedule(f"xd:{room_id}",
                           self._xocdia_countdown(room_id))

    def xocdia_embed(self, room, locked=False):
        if locked:
            return discord.Embed(
                title="# 🪙 Xóc Đĩa Inky - Đã khóa cược!",
                description="Đã hết thời gian đặt cược. "
                            "Đang mở đĩa...",
                color=BLUE)
        e = discord.Embed(
            title="# 🪙 Xóc Đĩa Inky - 4 đồng xu đỏ/trắng",
            description="Chọn cửa bên dưới rồi nhập số Gold muốn "
                        f"cược!\nTối đa **{gl.MINI_MAX_BET:,}** "
                        f"{self.gold()} / cửa.",
            color=BLUE)
        e.add_field(
            name="🏆 Trả thưởng",
            value="**Chẵn/Lẻ** 1:1 • **3 Đỏ/3 Trắng** x3 • "
                  "**4 Đỏ/4 Trắng** x15",
            inline=False)
        e.add_field(
            name="⚠️ Lưu ý",
            value="Không spam bấm nút để tránh lập form làm độn "
                  "tiền cược!",
            inline=False)
        return e

    def xocdia_room_by_message(self, message_id):
        for room in self.store.list_all("xocdia_rooms"):
            if room.get("message_id") == message_id:
                return room
        return None

    async def place_xocdia_bet(self, interaction, room_id, choice, raw):
        room = self.store.get("xocdia_rooms", room_id)
        if not room or room.get("status") != "open" \
                or time.time() >= room["deadline"]:
            return await interaction.response.send_message(
                "Phòng này khóa cược rồi.", ephemeral=True)
        user = self._user(interaction.user.id)
        amount, error = parse_amount(raw, nk.gold_of(user),
                                     gl.MINI_MAX_BET)
        if error:
            return await interaction.response.send_message(
                error, ephemeral=True)
        nk.add_gold(user, -amount)
        self._save(user)
        bets = room.get("bets", [])
        for bet in bets:
            if bet["user_id"] == interaction.user.id \
                    and bet["choice"] == choice:
                bet["amount"] += amount
                break
        else:
            bets.append({"user_id": interaction.user.id,
                         "choice": choice, "amount": amount})
        room["bets"] = bets
        self.store.put("xocdia_rooms", room_id, room)
        await interaction.response.send_message(
            f"{self.em('yan10_tick', interaction.guild) or '✅'} "
            f"Đã cược **{amount:,}** {self.gold(interaction.guild)} "
            f"vào **{gl.XOCDIA_LABELS[choice]}**.", ephemeral=True)

    async def _ensure_xocdia_msgs(self, room, channel):
        found = {}
        for key in ("countdown_id", "coins_id"):
            msg = None
            if room.get(key):
                try:
                    msg = await channel.fetch_message(room[key])
                except discord.HTTPException:
                    msg = None
            found[key] = msg
        left = max(0, int(room.get("deadline", 0) - time.time()))
        if found["countdown_id"] is None:
            found["countdown_id"] = await channel.send(
                f"Đếm ngược: {left} giây")
            room["countdown_id"] = found["countdown_id"].id
        if found["coins_id"] is None:
            found["coins_id"] = await channel.send(
                self._shake_frame())
            room["coins_id"] = found["coins_id"].id
        return found["countdown_id"], found["coins_id"]

    def _shake_frame(self, offset=0):
        """Đĩa lắc ngoài khung: 4 đồng xu đỏ/trắng đảo ngẫu nhiên
        theo nhịp đếm ngược (jumbo vì tin chỉ có emoji)."""
        rng = random.Random(offset * 7919 + int(time.time()))
        return " ".join(rng.choice((self.em("yan18_coin_red") or "🔴",
                                    self.em("yan18_coin_white") or "⚪"))
                        for _ in range(4))

    async def _xocdia_countdown(self, room_id):
        room = self.store.get("xocdia_rooms", room_id)
        if not room:
            return
        if room.get("status") == "locked":
            await self._xocdia_roll(room_id)
            return
        if room.get("status") != "open":
            return
        channel = self.bot.get_channel(room["channel_id"])
        countdown_msg = coins_msg = None
        if channel is not None:
            countdown_msg, coins_msg = await self._ensure_xocdia_msgs(
                room, channel)
            self.store.put("xocdia_rooms", room_id, room)

        async def tick(mark):
            nonlocal countdown_msg, coins_msg
            current = self.store.get("xocdia_rooms", room_id)
            if not current or current.get("status") != "open":
                return False
            channel = self.bot.get_channel(current["channel_id"])
            if not channel:
                return True
            try:
                if countdown_msg is None or coins_msg is None:
                    countdown_msg, coins_msg = \
                        await self._ensure_xocdia_msgs(current, channel)
                    self.store.put("xocdia_rooms", room_id, current)
                await countdown_msg.edit(
                    content=f"Đếm ngược: {mark} giây")
                await coins_msg.edit(
                    content=self._shake_frame(offset=mark))
            except discord.HTTPException:
                countdown_msg = coins_msg = None
            return True

        await util.countdown_ticks(room["deadline"],
                                   gl.XOCDIA_SECONDS, tick)
        room = self.store.get("xocdia_rooms", room_id)
        if not room or room.get("status") not in ("open", "locked"):
            return
        wait = room["deadline"] - time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        await self._xocdia_roll(room_id)

    async def _xocdia_roll(self, room_id):
        """Khóa + chốt xóc đĩa idempotent qua restart như bầu cua:
        locked+coins lưu trước reveal, paid từng cược, claim tổng
        kết trước khi gửi chống trùng."""
        if room_id in self._settling:
            return
        self._settling.add(room_id)
        try:
            room = self.store.get("xocdia_rooms", room_id)
            if not room or room.get("status") not in ("open", "locked"):
                return
            if room.get("settled") and room.get("summary_sent"):
                self.store.delete("xocdia_rooms", room_id)
                return
            channel = self.bot.get_channel(room["channel_id"])
            if channel is None:
                try:
                    channel = await self.bot.fetch_channel(
                        room["channel_id"])
                except discord.HTTPException:
                    return
            fresh = room.get("status") == "open"
            coins = room.get("coins")
            if coins is None:
                coins = [random.random() < 0.5 for _ in range(4)]
            room.update(status="locked", coins=coins)
            self.store.put("xocdia_rooms", room_id, room)
            if room.get("message_id"):
                try:
                    msg = await channel.fetch_message(room["message_id"])
                    await msg.edit(**board_kwargs(XocDiaView(
                        self, disabled=True,
                        board=self.xocdia_embed(room, locked=True))))
                except discord.HTTPException:
                    pass
            countdown_msg, coins_msg = await self._ensure_xocdia_msgs(
                room, channel)
            self.store.put("xocdia_rooms", room_id, room)
            try:
                await countdown_msg.edit(content="Đếm ngược: 0 giây")
                # Lắc đĩa vài nhịp trước khi mở từng đồng.
                if fresh:
                    for i in range(3):
                        await coins_msg.edit(
                            content=self._shake_frame(offset=i + 1))
                        await asyncio.sleep(0.4)
            except Exception as exc:  # lắc lỗi không được chặn chốt
                print(f"[inky] Xóc đĩa lắc đĩa lỗi {room_id}: "
                      f"{type(exc).__name__}: {exc}")
            if room.get("payout_done") and room.get("result_text"):
                result = room["result_text"]
            else:
                result = self.xocdia_result(room, coins)
                room = self.store.get("xocdia_rooms", room_id) or room
                room.update(payout_done=True, settled=True,
                            result_text=result)
                self.store.put("xocdia_rooms", room_id, room)
            faces = [(self.em("yan18_coin_red") or "🔴") if c
                     else (self.em("yan18_coin_white") or "⚪")
                     for c in coins]
            frames = util.reveal_frames(
                faces, self.em("yan18_coin_white") or "⚪")
            revealed = coins_msg is not None and \
                await util.reveal_steps(coins_msg, frames)
            if not room.get("summary_sent"):
                # Claim trước khi gửi chống tổng kết đôi khi crash/
                # restart đúng lúc gửi; gửi lỗi rõ thì nhả claim.
                room["summary_sent"] = True
                room["summary_claimed_at"] = time.time()
                self.store.put("xocdia_rooms", room_id, room)
                try:
                    await send_room_summary(
                        channel, room.get("message_id"),
                        view=self.xocdia_summary_view(room, coins))
                except Exception:
                    room["summary_sent"] = False
                    self.store.put("xocdia_rooms", room_id, room)
                    raise
            self.store.delete("xocdia_rooms", room_id)
        finally:
            self._settling.discard(room_id)

    def xocdia_summary_view(self, room, coins):
        """Container tổng kết xóc đĩa + nút Mở ván mới/Số dư.

        Dựng từ bets đã chốt (net từng cược) nên restart giữa
        reveal vẫn đúng bảng, không trả tiền lần nữa.
        """
        reds = sum(1 for c in coins if c)
        faces = " ".join((self.em("yan18_coin_red") or "🔴") if c
                         else (self.em("yan18_coin_white") or "⚪")
                         for c in coins)
        kind = "CHẴN" if reds % 2 == 0 else "LẺ"
        trophy = self.em("yan21_trophy")
        board = casino_summary_embed(
            title=f"# {trophy} XÓC ĐĨA — {kind}",
            result_line=(f"## {faces}\n"
                         f"**{reds} Đỏ • {4 - reds} Trắng** "
                         f"— **{kind.title()}**"),
            rows=casino_rows(room.get("bets"), gl.XOCDIA_LABELS),
            gold=self.gold(),
            crown=self.em("yan21_crown"),
            confetti=self.em("yan21_confetti"),
            cross=self.em("yan10_cross") or "❌",
            empty_text="Không ai cược ván này, đĩa úp nguyên. "
                       "Bấm Mở ván mới làm ván nữa nhé!")
        return casino_summary_view(
            "xocdia", board,
            new_emoji=self.em("yan18_coin_red"),
            bag_emoji=self.em("yan12_bag"))

    def xocdia_result(self, room, coins):
        reds = sum(1 for c in coins if c)
        faces = " ".join((self.em("yan18_coin_red") or "🔴") if c
                         else (self.em("yan18_coin_white") or "⚪")
                         for c in coins)
        kind = "Chẵn" if reds % 2 == 0 else "Lẻ"
        lines = [f"Kết quả: {faces} — **{reds} Đỏ {4 - reds} Trắng "
                 f"({kind})**"]
        bets = room.get("bets", [])
        if not bets:
            lines.append("Không ai cược ván này.")
            return "\n".join(lines)
        per_user = {}
        for bet in bets:
            if bet.get("paid"):
                net = int(bet.get("net", 0))
            else:
                payout = gl.xocdia_payout(bet["choice"],
                                          bet["amount"], reds)
                if payout:
                    user = self._user(bet["user_id"])
                    nk.add_gold(user, payout)
                    self._save(user)
                net = payout - bet["amount"]
                bet.update(paid=True, net=net)
                if room.get("_id"):
                    self.store.put("xocdia_rooms", room["_id"], room)
            row = per_user.setdefault(bet["user_id"],
                                      {"net": 0, "d": []})
            row["net"] += net
            row["d"].append(f"{gl.XOCDIA_LABELS[bet['choice']]} "
                            f"{bet['amount']:,}")
        lines.append("**Tổng kết:**")
        for uid, row in per_user.items():
            detail = ", ".join(row["d"])
            if row["net"] > 0:
                lines.append(f"{self.em('yan10_tick') or '✅'} <@{uid}> "
                             f"({detail}) thắng **+{row['net']:,}** "
                             f"{self.gold()}")
            elif row["net"] < 0:
                lines.append(f"{self.em('yan10_cross') or '❌'} <@{uid}> "
                             f"({detail}) toạch **{row['net']:,}** "
                             f"{self.gold()}")
            else:
                lines.append(f"<@{uid}> ({detail}) hòa vốn")
        return "\n".join(lines)


# -- View + nút DynamicItem (một đường dispatch, sống qua restart) --------
class CrashCashButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_crash_cash:(?P<gid>[0-9a-f]{6,})"):
    def __init__(self, game_id, disabled=False, label="💰 Rút tiền"):
        super().__init__(discord.ui.Button(
            label=label, style=discord.ButtonStyle.success,
            custom_id=f"inky_crash_cash:{game_id}", disabled=disabled))
        self.game_id = game_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["gid"])

    async def callback(self, interaction):
        cog = _mini_cog(interaction)
        try:
            if cog is None:
                raise RuntimeError("Minigames cog chưa sẵn sàng")
            await cog.crash_cashout(interaction, self.game_id)
        except Exception as exc:
            await _callback_error(interaction, exc, "Crash")


class CrashView(BoardView):
    def __init__(self, cog, game_id, game, mult=None):
        super().__init__(timeout=None)
        done = bool(game.get("done"))
        if not done and mult is None:
            mult = gl.crash_mult(time.time() - game["started_at"])
        label = "💰 Rút tiền" if done else (
            f"💰 Rút {gl.crash_payout(game['bet'], mult):,} Gold")
        self.set_board(text=cog.crash_board_text(game, mult=mult),
                       accent=cog.crash_accent(game, mult=mult),
                       rows=[[CrashCashButton(game_id, disabled=done,
                                              label=label)]])


class HiloButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_hilo:(?P<action>cao|thap|cash):(?P<gid>[0-9a-f]{6,})"):
    def __init__(self, action, game_id, label, style, disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style,
            custom_id=f"inky_hilo:{action}:{game_id}",
            disabled=disabled))
        self.action, self.game_id = action, game_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], match["gid"], "Hi-Lo",
                   discord.ButtonStyle.secondary)

    async def callback(self, interaction):
        cog = _mini_cog(interaction)
        try:
            if cog is None:
                raise RuntimeError("Minigames cog chưa sẵn sàng")
            if self.action == "cash":
                await cog.hilo_cashout(interaction, self.game_id)
            else:
                await cog.hilo_guess(interaction, self.game_id,
                                     self.action)
        except Exception as exc:
            await _callback_error(interaction, exc, "Hi-Lo")


class HiloView(BoardView):
    def __init__(self, cog, game_id, game, flipping=False,
                 disabled=False):
        super().__init__(timeout=None)
        done = bool(game.get("done")) or disabled
        rank = game["rank"]
        # Lá 2 không có cửa thấp, lá A không có cửa cao; chưa đoán đúng
        # lượt nào (chuỗi 0) thì chưa rút được. Nút khóa tô xám hẳn
        # (secondary) vì nút màu disabled trên mobile vẫn sáng như bấm
        # được.
        lock_cao = done or rank >= 14
        lock_thap = done or rank <= 2
        lock_cash = done or not game.get("streak")
        grey = discord.ButtonStyle.secondary
        rows = [[
            HiloButton("cao", game_id, "🔼 Cao hơn",
                       grey if lock_cao else discord.ButtonStyle.success,
                       disabled=lock_cao),
            HiloButton("thap", game_id, "🔽 Thấp hơn",
                       grey if lock_thap else discord.ButtonStyle.danger,
                       disabled=lock_thap),
            HiloButton("cash", game_id, "💰 Rút tiền",
                       grey if lock_cash else discord.ButtonStyle.primary,
                       disabled=lock_cash),
        ]]
        accent = RED if game.get("result") == "lose" else \
            GREEN if game.get("done") else BLUE
        self.set_board(text=cog.hilo_board_text(game,
                                                flipping=flipping),
                       accent=accent, rows=rows)


class XocDiaModal(discord.ui.Modal):
    def __init__(self, cog, room_id, choice):
        super().__init__(title=f"Cược {gl.XOCDIA_LABELS[choice]}")
        self.cog, self.room_id, self.choice = cog, room_id, choice
        self.amount = discord.ui.TextInput(
            label="Số Gold muốn cược",
            placeholder=f"Tối đa {gl.MINI_MAX_BET:,} Gold",
            max_length=9, required=True)
        self.add_item(self.amount)

    async def on_submit(self, interaction):
        await self.cog.place_xocdia_bet(interaction, self.room_id,
                                        self.choice, self.amount.value)


class XocDiaView(BoardView):
    """6 nút cửa xóc đĩa TRONG container, persistent custom_id cố
    định (đăng ký add_view trong setup_hook như bầu cua)."""

    def __init__(self, cog, disabled=False, board=None):
        super().__init__(timeout=None)
        self.cog = cog
        styles = {"chan": discord.ButtonStyle.success,
                  "le": discord.ButtonStyle.danger}
        grouped = [[], []]
        for i, choice in enumerate(gl.XOCDIA_CHOICES):
            emoji = {"chan": "🔴⚪", "le": "⚪🔴", "do3": "🔴",
                     "trang3": "⚪", "do4": "🔴", "trang4": "⚪"}[choice]
            button = discord.ui.Button(
                label=f"{emoji} {gl.XOCDIA_LABELS[choice]}",
                style=styles.get(choice, discord.ButtonStyle.primary),
                custom_id=f"inky_xocdia:{choice}",
                row=i // 3, disabled=disabled)
            button.callback = self._make(choice)
            grouped[i // 3].append(button)
        self.set_board(board, text=None if board else
                       "# 🪙 Xóc Đĩa Inky",
                       accent=BLUE, rows=grouped)

    def _make(self, choice):
        async def callback(interaction):
            room = self.cog.xocdia_room_by_message(
                interaction.message.id)
            if not room or room.get("status") != "open" \
                    or time.time() >= room["deadline"]:
                return await interaction.response.send_message(
                    "Phòng này khóa cược rồi.", ephemeral=True)
            await interaction.response.send_modal(
                XocDiaModal(self.cog, room["_id"], choice))
        return callback


MINI_DYNAMIC_ITEMS = (CrashCashButton, HiloButton)
