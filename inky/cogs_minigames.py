"""6 minigame mới: crash, hi-lo, plinko, roulette, đua thú, xóc đĩa.

Bảng Components V2 container nút trong khung, animation sửa bảng
từng nhịp, ván lưu store ``mini_games``/``xocdia_rooms`` bền qua
restart (nút DynamicItem theo game_id, animation khôi phục từ
bước đã lưu). Tiếng Việt, cược tối đa 250k, không footer mờ.
"""
import asyncio
import io
import math
import random
import re
import time
import uuid
from types import SimpleNamespace

import discord
from discord.ext import commands

from . import games_logic as gl, neko_logic as nk, util
from .cogs_games import parse_amount
from .common import (BoardView, CasinoBalButton, CasinoDetailButton,
                     _btn_emoji, ack_interaction, board_kwargs,
                     casino_rows, casino_summary_embed,
                     casino_summary_view, claim_response,
                     extend_restart_deadline, reply_ephemeral,
                     restart_notice_text, send_room_summary)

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
        self._race_locks: dict[int, asyncio.Lock] = {}
        self._settling: set[str] = set()
        self._bet_lock = asyncio.Lock()  # serialize cược xóc đĩa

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
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            coro.close()
            return
        except AttributeError:
            pass  # asyncio bị test monkeypatch (FastAsyncio)
        try:
            task = asyncio.create_task(coro)
        except RuntimeError:
            coro.close()
            return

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
            except Exception:
                return None
        if not game.get("message_id"):
            return None
        try:
            return await channel.fetch_message(game["message_id"])
        except Exception:
            return None

    async def _edit_board(self, game, view, files=None):
        msg = await self._fetch_message(game)
        if msg is None:
            return False
        try:
            await msg.edit(**board_kwargs(view, files=files))
            return True
        except Exception:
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
        for game in self.store.list_all("caro_games"):
            if game.get("status") in ("challenge", "playing"):
                self._schedule_once(f"caro:{game['_id']}",
                                    self._caro_timeout(game["_id"]))
                if game["status"] == "playing":
                    self._caro_schedule_bot(game["_id"], game)
        for room in self.store.list_all("race_rooms"):
            rid, status = room["_id"], room.get("status")
            if status == "open":
                extend_restart_deadline(
                    self.store, "race_rooms", room,
                    round_seconds=gl.RACE_ROOM_SECONDS)
                self._schedule_once(
                    f"race-room-count:{rid}",
                    self._race_room_countdown(rid))
            elif status == "running":
                self._schedule_once(f"race-room-run:{rid}",
                                    self._race_room_run(rid))
            elif status == "settled":
                self._schedule_once(f"race-room-run:{rid}",
                                    self._finish_race_room(rid))
            elif status == "cancelled":
                self.store.delete("race_rooms", rid)
        for room in self.store.list_all("xocdia_rooms"):
            if room.get("settled") and room.get("summary_sent"):
                self.store.delete("xocdia_rooms", room["_id"])
            elif room.get("status") in ("open", "locked"):
                if room.get("status") == "open":
                    extend_restart_deadline(
                        self.store, "xocdia_rooms", room,
                        round_seconds=gl.XOCDIA_SECONDS)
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
        game = self.store.get("mini_games", game_id) or game
        if game.get("kind") == "race":
            view, file = self._race_payload(game)
            await self._edit_board(
                game, view, files=[file] if file else [])
        else:
            await self._edit_board(
                game, self._final_view(game_id, game))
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
    @discord.app_commands.describe(cuoc="Số $ cược (tối đa 250.000)")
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
    @discord.app_commands.describe(cuoc="Số $ cược (tối đa 250.000)")
    async def hilo(self, ctx, cuoc: int):
        user, amount = await self._take_bet(ctx, cuoc)
        if user is None:
            return
        deck = gl.hilo_deck()
        rank, suit = gl.hilo_draw(deck=deck)
        game_id, game = self._new_game(
            "hilo", ctx, amount, rank=rank, suit=suit, deck=deck,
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
            deck = gl.hilo_remaining(game)
            nxt = []
            for choice, label in (("cao", "Cao hơn"), ("thap", "Thấp hơn")):
                step = gl.hilo_step_mult(game["rank"], choice, deck)
                nxt.append(f"{label} x{step:.3f}" if step
                           else f"{label} —")
            lines.append("Đoán đúng: " + " • ".join(nxt)
                         + f" • Còn {len(deck)} lá, bằng là thua")
        return "\n".join(lines)

    async def hilo_guess(self, interaction, game_id, choice):
        await self._ack(interaction)
        async with self._lock(game_id):
            game = self.store.get("mini_games", game_id)
            if not await self._guard(interaction, game, "hi-lo"):
                return
            if gl.hilo_prob(game["rank"], choice,
                            gl.hilo_remaining(game)) <= 0:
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
    @discord.app_commands.describe(cuoc="Số $ cược (tối đa 250.000)")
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
        cuoc="Số $ cược (tối đa 250.000)",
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

    # -- Đua thú: solo nhiều vé + trường đua chung nhiều người ----------
    # `iyduathu`: mở trường đua chung một trường/kênh, 30 giây mọi
    # người vào vé. `iyduathu 1000 3 5`: 1.000 $/con, tổng trừ
    # 2.000, chỉ vé con thắng trả x4.5, cược thêm/nhiều con được.
    # Hết giờ hoặc chủ trường bấm xuất phát thì cả kênh xem cùng
    # một cuộc đua. Ván solo cũ (mini_games race) chỉ còn đường
    # chốt tiền cho ván đang chạy lúc deploy bản này.
    # Board là ảnh sân đua (race_image) sửa mỗi nhịp; render lỗi thì
    # rơi về làn chữ emoji custom, không để ván chết vì ảnh.

    def _race_label(self, pick, guild=None):
        emoji = self.em(gl.RACE_EMOJI_NAMES[pick], guild) \
            or gl.RACE_ANIMALS[pick]
        return f"{emoji} {gl.RACE_NAMES[pick]}"

    @staticmethod
    def _race_game_bets(game):
        """Ván solo -> list vé {user_id,pick,amount} cho ảnh/tổng kết.
        Ván cũ trước bản nhiều vé chỉ có pick/bet vẫn đọc được."""
        picks = game.get("picks") or [game.get("pick", 0)]
        bet_per = int(game.get("bet_per") or game.get("bet", 0) or 0)
        return [{"user_id": game.get("owner"), "pick": int(p),
                 "amount": bet_per} for p in picks]

    def _race_tickets_text(self, bets, guild=None):
        parts = []
        for bet in sorted(bets or (), key=lambda b: b["pick"]):
            parts.append(
                f"{self._race_label(int(bet['pick']), guild)} "
                f"**{int(bet['amount']):,} $**")
        return " • ".join(parts)

    def _race_file(self, positions, bets, *, winner=None,
                   status="running", countdown=None,
                   title="TRƯỜNG ĐUA INKY"):
        try:
            from .race_image import race_image
            data = race_image(positions, bets, winner=winner,
                              status=status, countdown=countdown,
                              title=title)
        except Exception as exc:
            print(f"[inky] Render ảnh đua thú lỗi: "
                  f"{type(exc).__name__}: {exc}")
            return None
        return discord.File(io.BytesIO(data), "race.jpg")

    def _race_fallback_lanes(self, positions, bets, winner, guild):
        """Ảnh lỗi: làn chữ gọn, thú custom + thanh vị trí, vé ⭐."""
        picked = {int(b["pick"]) for b in bets or ()}
        lines = []
        for i in range(6):
            pos = max(0, min(gl.RACE_TRACK, int(positions[i] or 0)))
            bar = "▰" * pos + "▱" * (gl.RACE_TRACK - pos)
            mark = " ⭐" if i in picked else ""
            crown = f" {self.em('yan21_crown', guild) or '👑'}" \
                if winner == i else ""
            lines.append(
                f"**{i + 1}** {self._race_label(i, guild)} "
                f"`{bar}` 🏁"
                f"{mark}{crown}")
        return lines

    def race_board(self, game, guild=None, image=True):
        bets = self._race_game_bets(game)
        winner = game.get("winner")
        mention = f"<@{game['owner']}>"
        total = int(game.get("bet", 0) or 0)
        lines = []
        if winner is not None:
            payout = int(game.get("payout", 0) or 0)
            net = payout - total
            icon = self.em("yan21_trophy", guild) or "🏆"
            lines.append(
                f"# {icon} {self._race_label(winner, guild)} về nhất!")
            if payout:
                lines.append(
                    f"{mention} nhận **{payout:,} $** {self.gold(guild)}"
                    f" • Tổng vé **{total:,} $** • "
                    f"{'Lời' if net >= 0 else 'Lỗ'} "
                    f"**{net:+,} $**")
            else:
                lines.append(
                    f"{mention} mất **{total:,} $** {self.gold(guild)}"
                    " • Không vé nào trúng")
            accent = GREEN if payout else RED
            rows = [[CasinoBalButton(
                emoji=self.em("yan12_bag", guild))]]
        else:
            horse = self.em("yan18_horse", guild) or "🐎"
            lines.append(f"# {horse} ĐUA THÚ — {mention}")
            lines.append(
                f"Vé: {self._race_tickets_text(bets, guild)} • "
                f"Tổng **{total:,} $** • Vé thắng nhận **x4.5**")
            accent = ORANGE
            rows = []
        if not image:
            lines += self._race_fallback_lanes(
                game.get("positions") or [0] * 6, bets, winner, guild)
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=accent, rows=rows,
            image="race.jpg" if image else None)

    def _race_payload(self, game, guild=None):
        bets = self._race_game_bets(game)
        winner = game.get("winner")
        file = self._race_file(
            game.get("positions") or [0] * 6, bets, winner=winner,
            status="settled" if winner is not None else "running",
            title="ĐUA THÚ INKY")
        return self.race_board(game, guild, image=file is not None), file

    async def _race_run(self, game_id):
        while True:
            await asyncio.sleep(0.8)
            async with self._lock(game_id):
                game = self.store.get("mini_games", game_id)
                if not game or game.get("done"):
                    return
                winner = gl.race_tick(game["positions"])
                if winner is None:
                    self.store.put("mini_games", game_id, game)
                    view, file = self._race_payload(game)
                    await self._edit_board(
                        game, view, files=[file] if file else [])
                    continue
                game["winner"] = winner
                bets = self._race_game_bets(game)
                payout = gl.race_multi_payout(
                    int(game.get("bet_per") or game["bet"]),
                    [b["pick"] for b in bets], winner)
                self._settle(game_id, game, payout,
                             "win" if payout else "lose")
                game = self.store.get("mini_games", game_id) or game
                view, file = self._race_payload(game)
                await self._edit_board(
                    game, view, files=[file] if file else [])
                self.store.delete("mini_games", game_id)
                return

    # -- Trường đua chung -------------------------------------------------
    def _race_room_lock(self, channel_id):
        return self._race_locks.setdefault(channel_id, asyncio.Lock())

    def _active_race_room(self, channel_id):
        for room in self.store.list_all("race_rooms"):
            if room.get("channel_id") == channel_id and \
                    room.get("status") in ("open", "running",
                                           "settled"):
                return room
        return None

    def _race_room_board(self, room, guild=None, image=True):
        status = room.get("status", "open")
        bets = room.get("bets") or []
        total = sum(int(b.get("amount", 0) or 0) for b in bets)
        people = len({b.get("user_id") for b in bets})
        winner = room.get("winner")
        lines = []
        rows = []
        if status == "open":
            left = max(0, int(float(room.get("deadline", 0))
                              - time.time()))
            flag = self.em("yan18_horse", guild) or "🐎"
            lines.append(f"# {flag} TRƯỜNG ĐUA INKY — đang nhận cược")
            lines.append(
                f"Khóa cược sau **{left} giây** • **{people} người** • "
                f"Tổng vé **{total:,} $** • Vé thắng **x4.5**")
            lines.append(
                "Vào vé nhanh: `iyduathu 1000 3 5` "
                "(1.000 $/con) hoặc bấm thú bên dưới. "
                "Cược thêm/nhiều con đều được.")
            notice = restart_notice_text(room)
            if notice:
                lines.append(notice)
            accent = PINK
            buttons = []
            for i in range(6):
                buttons.append(RaceBetButton(
                    room["_id"], i,
                    label=f"{i + 1} {gl.RACE_NAMES[i]}",
                    emoji=self.em(gl.RACE_EMOJI_NAMES[i], guild)
                    or gl.RACE_ANIMALS[i]))
            rows = [buttons[:3], buttons[3:], [
                RaceActionButton(
                    "start", room["_id"], "Xuất phát ngay",
                    discord.ButtonStyle.success,
                    emoji=self.em("yan18_horse", guild) or "🐎",
                    disabled=not bets),
                CasinoBalButton(emoji=self.em("yan12_bag", guild)),
                RaceActionButton(
                    "detail", room["_id"], "Chi tiết",
                    discord.ButtonStyle.secondary,
                    emoji=self.em("yan31_star", guild) or "⭐"),
            ]]
        elif status == "running":
            horse = self.em("yan18_horse", guild) or "🐎"
            lines.append(f"# {horse} TRƯỜNG ĐUA INKY — đang đua!")
            lines.append(
                f"**{people} người** • Tổng vé **{total:,} $** • "
                "Con chạm đích trước trả **x4.5** cho vé trúng")
            accent = ORANGE
        elif status == "cancelled":
            lines.append("# Trường đua đã đóng")
            lines.append("Chưa ai vào vé nên cuộc đua bị hủy, "
                         "không ai mất tiền.")
            accent = GREY
            rows = [[RaceActionButton(
                "new", room["_id"], "Mở trường mới",
                discord.ButtonStyle.success,
                emoji=self.em("yan18_horse", guild) or "🐎"),
                CasinoBalButton(emoji=self.em("yan12_bag", guild))]]
        else:  # settled
            icon = self.em("yan21_trophy", guild) or "🏆"
            lines.append(
                f"# {icon} {self._race_label(winner, guild)} về nhất!")
            lines.append(
                f"**{people} người** • Tổng vé **{total:,} $** • "
                f"Đã trả **{int(room.get('total_payout', 0) or 0):,} $**")
            results = sorted(
                (room.get("results") or {}).values(),
                key=lambda r: (-int(r.get("payout", 0)),
                               -int(r.get("net", 0))))
            shown = []
            for row in results[:10]:
                net = int(row.get("net", 0))
                if int(row.get("payout", 0)):
                    shown.append(
                        f"<@{row['user_id']}> nhận "
                        f"**{int(row['payout']):,} $** "
                        f"({net:+,} $)")
                else:
                    shown.append(
                        f"<@{row['user_id']}> mất "
                        f"**{int(row.get('stake', 0)):,} $**")
            if shown:
                lines.append("\n".join(shown))
            if len(results) > 10:
                lines.append(f"…và {len(results) - 10} người nữa.")
            accent = GREEN
            rows = [[RaceActionButton(
                "new", room["_id"], "Mở trường mới",
                discord.ButtonStyle.success,
                emoji=self.em("yan18_horse", guild) or "🐎"),
                CasinoBalButton(emoji=self.em("yan12_bag", guild))]]
        if not image:
            lines += self._race_fallback_lanes(
                room.get("positions") or [0] * 6, bets, winner, guild)
        return BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=accent, rows=rows,
            image="race.jpg" if image else None)

    def _race_room_payload(self, room, guild=None):
        status = room.get("status", "open")
        left = None
        if status == "open":
            left = max(0, int(float(room.get("deadline", 0))
                              - time.time()))
        file = self._race_file(
            room.get("positions") or [0] * 6, room.get("bets") or [],
            winner=room.get("winner"),
            status=status if status in ("open", "running", "settled",
                                        "cancelled") else "running",
            countdown=left, title="TRƯỜNG ĐUA INKY")
        return (self._race_room_board(room, guild,
                                      image=file is not None), file)

    async def _edit_race_room(self, room, guild=None):
        view, file = self._race_room_payload(room, guild)
        return await self._edit_board(
            room, view, files=[file] if file else [])

    async def _create_race_room(self, channel, guild, host_id,
                                send_board):
        """Tạo trường + gửi board. Caller giữ khóa kênh suốt đoạn
        check-trùng/tạo/gửi để hai lệnh liên tiếp không mở hai trường."""
        room_id = uuid.uuid4().hex[:10]
        room = {"channel_id": channel.id,
                "guild_id": guild.id if guild else None,
                "host_id": host_id, "status": "open",
                "opened_at": time.time(),
                "deadline": time.time() + gl.RACE_ROOM_SECONDS,
                "positions": [0] * 6, "winner": None, "bets": [],
                "paid_users": [], "total_payout": 0, "results": {}}
        self.store.put("race_rooms", room_id, room)
        room["_id"] = room_id
        try:
            view, file = self._race_room_payload(room, guild)
            msg = await send_board(view=view, file=file)
        except Exception:
            self.store.delete("race_rooms", room_id)
            raise
        room = self.store.get("race_rooms", room_id) or room
        room.update(message_id=msg.id,
                    deadline=time.time() + gl.RACE_ROOM_SECONDS)
        self.store.put("race_rooms", room_id, room)
        room["_id"] = room_id
        self._schedule(f"race-room-count:{room_id}",
                       self._race_room_countdown(room_id))
        return room

    def _place_race_bets(self, room, user_id, bet_per, picks):
        """Trừ tiền + gộp vé một lượt ghi. Caller giữ khóa kênh.
        Trả (tổng_trừ, lỗi). Trần 250k tính gộp theo người/con."""
        user = self._user(user_id)
        balance = nk.gold_of(user)
        if bet_per <= 0 or bet_per > gl.MINI_MAX_BET:
            return None, (f"Cược mỗi con từ 1 đến "
                          f"{gl.MINI_MAX_BET:,} $ nhé.")
        bets = room.setdefault("bets", [])
        for pick in picks:
            already = sum(int(b["amount"]) for b in bets
                          if b["user_id"] == user_id
                          and int(b["pick"]) == pick)
            if already + bet_per > gl.MINI_MAX_BET:
                return None, (
                    f"{self._race_label(pick)} bạn đã cược "
                    f"{already:,} $, tối đa {gl.MINI_MAX_BET:,}/con, "
                    "chưa trừ đồng nào.")
        total = bet_per * len(picks)
        if total > balance:
            return None, (f"Không đủ $: {len(picks)} vé × "
                          f"{bet_per:,} = {total:,} $, bạn có "
                          f"{balance:,} $, chưa trừ đồng nào.")
        nk.add_gold(user, -total)
        for pick in picks:
            for bet in bets:
                if bet["user_id"] == user_id \
                        and int(bet["pick"]) == pick:
                    bet["amount"] = int(bet["amount"]) + bet_per
                    break
            else:
                bets.append({"user_id": user_id, "pick": pick,
                             "amount": bet_per})
        self.store.put_many([
            ("users", user["_id"], user),
            ("race_rooms", room["_id"], room),
        ])
        return total, None

    @commands.hybrid_command(
        name="duathu", aliases=["dua-thu"],
        description="Đua thú chung một trường: cược nhiều con, x4.5")
    @discord.app_commands.describe(
        cuoc="Số $ cược MỖI con (để trống = chỉ mở trường)",
        con="Một hoặc nhiều số 1-6, vd: 3 hoặc 3 5")
    async def duathu(self, ctx, cuoc: int | None = None,
                        *, con: str | None = None):
        picks = None
        if cuoc is not None or con is not None:
            picks = gl.parse_race_picks(con)
            if cuoc is None or picks is None:
                return await ctx.send(
                    "Vào vé trường đua: `iyduathu 1000 3 5` "
                    "(1.000 $/con, tổng 2.000 $). Chỉ mở trường "
                    "thì gõ `iyduathu`.",
                    ephemeral=bool(ctx.interaction))
        if ctx.interaction:
            await ctx.defer()
        async with self._race_room_lock(ctx.channel.id):
            room = self._active_race_room(ctx.channel.id)
            if room is not None and room.get("status") == "settled":
                # Đã trả tiền xong mà board tổng kết sửa không được
                # (tin bị xóa): dọn để kênh mở trường mới, không kẹt.
                await self._finish_race_room(room["_id"])
                room = self._active_race_room(ctx.channel.id)
                if room is not None:
                    self.store.delete("race_rooms", room["_id"])
                    room = None
            if room is None:
                room = await self._create_race_room(
                    ctx.channel, ctx.guild, ctx.author.id, ctx.send)
                if picks is None:
                    return
            elif picks is None:
                left = max(0, int(float(room.get("deadline", 0))
                                  - time.time()))
                link = ""
                if room.get("message_id") and ctx.guild:
                    link = (f"\nhttps://discord.com/channels/"
                            f"{ctx.guild.id}/{ctx.channel.id}/"
                            f"{room['message_id']}")
                status = room.get("status")
                text = (
                    f"Trường đua đang "
                    f"{'nhận cược, còn **' + str(left) + ' giây**' if status == 'open' else 'đua/chốt kết quả'}"
                    f" ở tin phía trên nhé.{link}\n"
                    "Vào vé: `iyduathu 1000 3 5` hoặc bấm thú "
                    "trên board.")
                return await ctx.send(
                    text, ephemeral=bool(ctx.interaction))
            if room.get("status") != "open" \
                    or time.time() >= float(room.get("deadline", 0)):
                return await ctx.send(
                    "Trường này khóa cược rồi, chờ cuộc đua xong "
                    "rồi mở trường mới nhé. Chưa trừ đồng nào.",
                    ephemeral=bool(ctx.interaction))
            total, error = self._place_race_bets(
                room, ctx.author.id, int(cuoc), picks)
            if error:
                return await ctx.send(
                    error, ephemeral=bool(ctx.interaction))
            room = self.store.get("race_rooms", room["_id"]) or room
            await self._edit_race_room(room, ctx.guild)
            tickets = self._race_tickets_text(
                [{"pick": p, "amount": int(cuoc)} for p in picks],
                ctx.guild)
            text = (f"Đã vào vé {tickets} • Tổng trừ "
                    f"**{total:,} $**. Vé thắng nhận x4.5.")
            if ctx.interaction:
                await ctx.send(text, ephemeral=True)
            else:
                await ctx.send(text, delete_after=10)

    async def place_race_room_bet(self, interaction, room_id, pick,
                                  raw):
        """Modal bấm thú trên board: ack ngay, khóa kênh, trừ+ghi vé
        một lượt, sửa board, xác nhận ephemeral."""
        if not await ack_interaction(interaction, ephemeral=True):
            return
        async with self._race_room_lock(interaction.channel.id):
            room = self.store.get("race_rooms", room_id)
            if not room or room.get("status") != "open" \
                    or time.time() >= float(room.get("deadline", 0)):
                return await reply_ephemeral(
                    interaction,
                    "Trường này khóa cược rồi, chưa trừ đồng nào. "
                    "Chờ đua xong rồi bấm **Mở trường mới** nhé.")
            user = self._user(interaction.user.id)
            amount, error = parse_amount(raw, nk.gold_of(user),
                                         gl.MINI_MAX_BET)
            if error:
                return await reply_ephemeral(interaction, error)
            total, error = self._place_race_bets(
                room, interaction.user.id, amount, [pick])
            if error:
                return await reply_ephemeral(interaction, error)
            room = self.store.get("race_rooms", room_id) or room
            await self._edit_race_room(room, interaction.guild)
            await reply_ephemeral(
                interaction,
                f"Đã vào vé {self._race_label(pick, interaction.guild)} "
                f"**{total:,} $**. Cược thêm con khác cứ bấm tiếp, "
                "vé thắng nhận x4.5.")

    async def race_room_action(self, interaction, action, room_id):
        if action == "detail":
            if not await ack_interaction(interaction, ephemeral=True):
                return
            return await reply_ephemeral(
                interaction,
                "**Trường đua chung — chi tiết**\n"
                "• 6 con đều nhau, mỗi con thắng khoảng 1/6. "
                "Vé trúng nhận **x4.5** (gồm vốn), vé khác mất.\n"
                "• Cược nhiều con cùng lúc được, cược thêm nhiều "
                "lần được; tối đa **250.000 $/người/con**.\n"
                "• `iyduathu 1000 3 5` = 1.000 $/con, tổng "
                "2.000 $. Bấm thú trên board để nhập số khác nhau "
                "từng con.\n"
                "• Nhận cược 30 giây. Chủ trường bấm **Xuất phát "
                "ngay** để đua sớm khi đã có vé.")
        if action == "new":
            if not await ack_interaction(interaction):
                return
            async with self._race_room_lock(interaction.channel.id):
                room = self._active_race_room(interaction.channel.id)
                if room is not None \
                        and room.get("status") == "settled":
                    await self._finish_race_room(room["_id"])
                    room = self._active_race_room(
                        interaction.channel.id)
                    if room is not None:
                        self.store.delete("race_rooms", room["_id"])
                        room = None
                if room is not None:
                    return await interaction.followup.send(
                        "Kênh này đang có trường đua chạy rồi, "
                        "chờ xong đã nhé.", ephemeral=True)
                await self._create_race_room(
                    interaction.channel, interaction.guild,
                    interaction.user.id, interaction.followup.send)
            return
        # start: chỉ chủ trường, đã có vé, còn đang nhận cược
        if not await ack_interaction(interaction, ephemeral=True):
            return
        async with self._race_room_lock(interaction.channel.id):
            room = self.store.get("race_rooms", room_id)
            if not room or room.get("status") != "open":
                return await reply_ephemeral(
                    interaction, "Trường này xuất phát/kết thúc rồi.")
            if interaction.user.id != room.get("host_id"):
                return await reply_ephemeral(
                    interaction,
                    f"Chỉ chủ trường <@{room.get('host_id')}> mới "
                    "bấm xuất phát sớm được. Hết giờ bot tự đua.")
            if not room.get("bets"):
                return await reply_ephemeral(
                    interaction,
                    "Chưa ai vào vé, chưa xuất phát được.")
            room["status"] = "running"
            room["positions"] = room.get("positions") or [0] * 6
            self.store.put("race_rooms", room_id, room)
            self._schedule_once(f"race-room-run:{room_id}",
                                self._race_room_run(room_id))
            await self._edit_race_room(room, interaction.guild)
            await reply_ephemeral(interaction, "Xuất phát!")

    async def _race_room_countdown(self, room_id):
        while True:
            room = self.store.get("race_rooms", room_id)
            if not room or room.get("status") != "open":
                return
            left = float(room.get("deadline", 0)) - time.time()
            if left > 0:
                await asyncio.sleep(min(5.0, left))
                room = self.store.get("race_rooms", room_id)
                if room and room.get("status") == "open" \
                        and time.time() < float(room["deadline"]):
                    await self._edit_race_room(room)
                continue
            async with self._race_room_lock(room["channel_id"]):
                room = self.store.get("race_rooms", room_id)
                if not room or room.get("status") != "open":
                    return
                if time.time() < float(room.get("deadline", 0)):
                    continue
                if not room.get("bets"):
                    room["status"] = "cancelled"
                    self.store.put("race_rooms", room_id, room)
                    await self._edit_race_room(room)
                    self.store.delete("race_rooms", room_id)
                    return
                room["status"] = "running"
                room["positions"] = room.get("positions") or [0] * 6
                self.store.put("race_rooms", room_id, room)
            await self._edit_race_room(room)
            self._schedule_once(f"race-room-run:{room_id}",
                                self._race_room_run(room_id))
            return

    def _settle_race_room(self, room, winner):
        """Chốt tiền trường chung đúng một lần/người: ghi kết quả +
        danh sách đã trả vào room trước, trả từng người kèm marker
        trong cùng lượt ghi, restart giữa chừng không trả đôi."""
        room_id = room["_id"]
        results = gl.race_room_results(room.get("bets") or [], winner)
        room.update(
            status="settled", winner=winner,
            results={str(uid): row for uid, row in results.items()},
            total_payout=sum(row["payout"]
                             for row in results.values()))
        paid = [int(uid) for uid in room.get("paid_users") or []]
        room["paid_users"] = paid
        self.store.put("race_rooms", room_id, room)
        for uid, row in results.items():
            if row["payout"] <= 0 or int(uid) in paid:
                continue
            user = self._user(int(uid))
            nk.add_gold(user, int(row["payout"]))
            paid.append(int(uid))
            room["paid_users"] = paid
            self.store.put_many([
                ("users", user["_id"], user),
                ("race_rooms", room_id, room),
            ])
        return room

    async def _finish_race_room(self, room_id):
        room = self.store.get("race_rooms", room_id)
        if not room:
            return
        if room.get("status") == "running" \
                and room.get("winner") is not None:
            room = self._settle_race_room(room, room["winner"])
        elif room.get("status") == "settled":
            room = self._settle_race_room(room, room["winner"])
        else:
            return
        if await self._edit_race_room(room):
            self.store.delete("race_rooms", room_id)

    async def _race_room_run(self, room_id):
        while True:
            await asyncio.sleep(0.8)
            async with self._lock(f"race-room:{room_id}"):
                room = self.store.get("race_rooms", room_id)
                if not room:
                    return
                if room.get("status") == "settled":
                    await self._finish_race_room(room_id)
                    return
                if room.get("status") != "running":
                    return
                winner = gl.race_tick(room["positions"])
                if winner is None:
                    self.store.put("race_rooms", room_id, room)
                    await self._edit_race_room(room)
                    continue
                room["winner"] = winner
                self.store.put("race_rooms", room_id, room)
                room = self._settle_race_room(room, winner)
                if await self._edit_race_room(room):
                    self.store.delete("race_rooms", room_id)
                return


    # -- Xóc đĩa: phòng chung kênh như tài xỉu/bầu cua ---------------------
    def _active_casino_room(self, channel_id):
        for coll, label in (("xocdia_rooms", "xóc đĩa"),
                            ("taixiu_rooms", "tài xỉu"),
                            ("baucua_rooms", "bầu cua"),
                            ("nhacai_rooms", "tài xỉu nhà cái")):
            for room in self.store.list_all(coll):
                if room.get("channel_id") != channel_id:
                    continue
                if coll != "nhacai_rooms" and room.get("settled") \
                        and room.get("summary_sent"):
                    self.store.delete(coll, room["_id"])
                    continue
                if room.get("status") in ("open", "locked",
                                          "between"):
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
        """Nút Mở ván mới dưới tổng kết xóc đĩa (DynamicItem).
        CasinoNewButton đã ack ngay nên trả lời qua followup."""
        async def existing(text):
            await interaction.followup.send(text, ephemeral=True)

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
                    "opened_at": time.time(),
                    "deadline": time.time() + gl.XOCDIA_SECONDS,
                    "bets": []}
            self.store.put("xocdia_rooms", room_id, room)
            msg = await send_board(view=XocDiaView(
                self, board=self.xocdia_embed(room),
                room_id=room_id))
            countdown = await channel.send(
                f"Đếm ngược: {gl.XOCDIA_SECONDS} giây")
            coins = await channel.send(self._shake_frame())
            # Đọc lại room kẻo ghi đè cược đã vào lúc gửi tin phụ;
            # deadline tính từ lúc board đã lên kênh.
            room = self.store.get("xocdia_rooms", room_id) or room
            room.update(message_id=msg.id, countdown_id=countdown.id,
                        coins_id=coins.id,
                        deadline=time.time() + gl.XOCDIA_SECONDS)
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
        # Board 3 dòng, tỉ lệ/lưu ý ở nút Chi tiết.
        return discord.Embed(
            title="# 🪙 Xóc Đĩa Inky - 4 đồng xu đỏ/trắng",
            description="Chọn cửa bên dưới rồi nhập $ cược • "
                        f"Tối đa **{gl.MINI_MAX_BET:,}** "
                        f"{self.gold()}/cửa\n"
                        "**Chẵn/Lẻ** x2 • **3 Đỏ/Trắng** x3 • "
                        "**4 Đỏ/Trắng** x15",
            color=BLUE)

    def xocdia_room_by_message(self, message_id):
        for room in self.store.list_all("xocdia_rooms"):
            if room.get("message_id") == message_id:
                return room
        return None

    async def place_xocdia_bet(self, interaction, room_id, choice, raw):
        # Ack ngay khi submit trước đọc/ghi store; dispatch trùng
        # dừng, lock serialize cược song song khỏi mất bet.
        if not await ack_interaction(interaction, ephemeral=True):
            return
        async with self._bet_lock:
            room = self.store.get("xocdia_rooms", room_id)
            if not room or room.get("status") != "open" \
                    or time.time() >= room["deadline"]:
                return await reply_ephemeral(
                    interaction, "Ván xóc đĩa này đã kết thúc/"
                    "khóa cược rồi, chưa trừ đồng nào. Bấm "
                    "**Mở ván mới** dưới tổng kết hoặc gõ "
                    "`iyxocdia` nhé.")
            user = self._user(interaction.user.id)
            amount, error = parse_amount(raw, nk.gold_of(user),
                                         gl.MINI_MAX_BET)
            if error:
                return await reply_ephemeral(interaction, error)
            nk.add_gold(user, -amount)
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
            self.store.put_many([
                ("users", str(interaction.user.id), user),
                ("xocdia_rooms", room_id, room)])
        await reply_ephemeral(
            interaction,
            f"{self.em('yan10_tick', interaction.guild) or '✅'} "
            f"Đã cược **{amount:,}** {self.gold(interaction.guild)} "
            f"vào **{gl.XOCDIA_LABELS[choice]}**.")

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
            notice = restart_notice_text(room)
            if notice and countdown_msg is not None:
                try:
                    await countdown_msg.edit(content=notice)
                except discord.HTTPException:
                    pass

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
                notice = restart_notice_text(current)
                await countdown_msg.edit(content=(
                    f"{notice}\nĐếm ngược: {mark} giây" if notice
                    else f"Đếm ngược: {mark} giây"))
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
                        room_id=room.get("_id"),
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

    # -- Caro PvP / đấu bot -------------------------------------------------
    def _caro_mark_emoji(self, mark, guild=None):
        if mark == "X":
            return self.em("yan22_x", guild) or "❌"
        return self.em("yan22_o", guild) or "⭕"

    def _caro_player_label(self, game, mark):
        uid = game["x_player"] if mark == "X" else game["o_player"]
        return "**Inky (bot)**" if not uid else f"<@{uid}>"

    def _caro_bet_line(self, game, guild=None):
        bet = int(game.get("bet", 0))
        if not bet:
            return "Không cược, chơi cho vui"
        return (f"Cược **{bet:,}** {self.gold(guild)}/người • "
                f"Thắng nhận **{gl.caro_payout(bet):,}** • Hòa hoàn cược")

    def caro_board_text(self, game, guild=None):
        vs = self.em("yan22_vs", guild) or "⚔️"
        x_em = self._caro_mark_emoji("X", guild)
        o_em = self._caro_mark_emoji("O", guild)
        status = game.get("status")
        if status == "challenge":
            # Người thách chưa chắc cầm X (chơi lại đổi người đi trước).
            c_mark = "X" if game["challenger"] == game["x_player"] else "O"
            c_em = self._caro_mark_emoji(c_mark, guild)
            p_em = self._caro_mark_emoji(
                "O" if c_mark == "X" else "X", guild)
            title = ("CHƠI LẠI CARO — CHỜ ĐỒNG Ý"
                     if game.get("source_game_id") else "THÁCH ĐẤU CARO")
            return (f"# {vs} {title}\n"
                    f"{c_em} <@{game['challenger']}> thách đấu "
                    f"{p_em} <@{game['opponent']}>\n"
                    f"{self._caro_bet_line(game, guild)}\n"
                    f"Bàn 5x5, **4 quân liên tiếp** ngang/dọc/chéo là "
                    f"thắng, {x_em} đi trước.\n"
                    f"Chưa giữ cược — <@{game['opponent']}> bấm "
                    f"**Chấp nhận** mới giữ cược và mở bàn, "
                    f"<t:{int(game['deadline'])}:R> nữa là hết hạn, "
                    f"không ai mất $.")
        head = (f"# {vs} CARO 5x5 — 4 quân thắng\n"
                f"{x_em} {self._caro_player_label(game, 'X')}  {vs}  "
                f"{o_em} {self._caro_player_label(game, 'O')}\n"
                f"{self._caro_bet_line(game, guild)} • "
                f"Nước **{game.get('moves', 0)}**")
        if status == "playing":
            mark = game["turn_mark"]
            turn_em = self._caro_mark_emoji(mark, guild)
            who = self._caro_player_label(game, mark)
            if game.get("thinking"):
                line = f"Lượt: {turn_em} {who} đang nghĩ…"
            else:
                line = (f"Lượt: {turn_em} {who} — hết giờ "
                        f"<t:{int(game['deadline'])}:R> "
                        f"(quá giờ thua ván)")
            return f"{head}\n{line}"
        # done
        result = game.get("result")
        trophy = self.em("yan21_trophy", guild) or "🏆"
        crown = self.em("yan21_crown", guild) or "👑"
        confetti = self.em("yan21_confetti", guild) or "🎉"
        flag = self.em("yan22_flag", guild) or "🏳️"
        if result in ("declined", "expired"):
            word = "đã từ chối" if result == "declined" else "hết hạn"
            c_mark = "X" if game["challenger"] == game["x_player"] else "O"
            c_em = self._caro_mark_emoji(c_mark, guild)
            p_em = self._caro_mark_emoji(
                "O" if c_mark == "X" else "X", guild)
            return (f"# {flag} THÁCH ĐẤU CARO {word.upper()}\n"
                    f"{c_em} <@{game['challenger']}> thách đấu "
                    f"{p_em} <@{game['opponent']}> — {word}, "
                    f"không ai mất $.")
        pending = ""
        if game.get("pending_opponent"):
            pending = (f"\n⏳ Đang chờ <@{game['pending_opponent']}> "
                       f"chấp nhận ván tiếp theo — chưa giữ cược.")
        if result == "draw":
            refund = (f" Hoàn **{game['bet']:,}** {self.gold(guild)}"
                      f"/người." if game.get("bet") else "")
            return (f"# {trophy} CARO — HÒA!\n{head.split(chr(10), 1)[1]}\n"
                    f"Bàn đầy không ai đủ 4 quân.{refund}{pending}")
        winner = game.get("winner")
        wmark = "X" if winner == game["x_player"] else "O"
        w_em = self._caro_mark_emoji(wmark, guild)
        who = self._caro_player_label(game, wmark)
        reason = {"win": "4 quân liên tiếp",
                  "surrender": "đối thủ đầu hàng",
                  "timeout": "đối thủ quá giờ"}.get(result, result)
        money = ""
        if game.get("bet") and winner:
            money = (f"\n{crown} {who} nhận "
                     f"**{gl.caro_payout(game['bet']):,}** "
                     f"{self.gold(guild)} "
                     f"(lời +{gl.caro_payout(game['bet']) - game['bet']:,})")
        elif game.get("bet"):
            money = f"\n{flag} Bot thắng, nhà cái giữ cược."
        return (f"# {trophy} CARO — {who} THẮNG!\n"
                f"{head.split(chr(10), 1)[1]}\n"
                f"{confetti} {w_em} thắng nhờ {reason} • "
                f"{game.get('moves', 0)} nước{money}{pending}")

    def caro_accent(self, game):
        if game.get("status") == "challenge":
            return PURPLE
        if game.get("status") == "playing":
            return PINK if game.get("turn_mark") == "X" else BLUE
        if game.get("result") == "draw":
            return GREY
        if game.get("result") in ("declined", "expired"):
            return GREY
        return YELLOW

    def _caro_save(self, game_id, game):
        self.store.put("caro_games", game_id, game)

    def _caro_new_record(self, channel_id, guild_id, challenger,
                         opponent, bet, x_player, source_game_id=None):
        game_id = uuid.uuid4().hex[:10]
        o_player = opponent if x_player == challenger else challenger
        game = {"status": "challenge", "challenger": challenger,
                "opponent": opponent, "vs_bot": opponent == 0,
                "bet": int(bet), "board": [""] * 25,
                "x_player": x_player, "o_player": o_player,
                "turn_mark": "X", "moves": 0, "escrow": False,
                "paid": False, "winner": None, "win_cells": [],
                "result": None, "thinking": False,
                "channel_id": channel_id, "guild_id": guild_id,
                "message_id": None,
                "deadline": time.time() + gl.CARO_CHALLENGE_SECONDS,
                "created_at": time.time(),
                "source_game_id": source_game_id,
                "pending_opponent": None,
                "rematch_used": False, "new_used": False}
        self._caro_save(game_id, game)
        return game_id, game

    def _caro_watch(self, game_id):
        self._schedule(f"caro:{game_id}", self._caro_timeout(game_id))

    def _caro_schedule_bot(self, game_id, game=None):
        """Lên lịch bot đánh ngay nếu đang lượt bot. Một key duy nhất
        mỗi ván: gọi trùng thay task cũ, không có hai bot cùng đánh.
        Chỉ gọi khi board đã gửi + lưu message_id, tránh bot đánh
        xong rồi bị bản record cũ (chưa có message_id) ghi đè mất
        nước đi — ván bot cầm X đi trước từng treo bàn trống."""
        if game is None:
            game = self.store.get("caro_games", game_id)
        if not game or game.get("status") != "playing":
            return False
        turn_uid = (game["x_player"] if game.get("turn_mark") == "X"
                    else game["o_player"])
        if turn_uid:
            return False
        self._schedule(f"caro-bot:{game_id}",
                       self._caro_bot_move(game_id))
        return True

    async def _caro_source_update(self, game, unlock):
        """Yêu cầu chơi lại từ board cũ đã xong chờ: bỏ dòng 'đang
        chờ' trên board cũ; từ chối/hết hạn (unlock) thì mở khóa
        hai nút để bấm lại được, chấp nhận thì giữ khóa một yêu cầu."""
        source_id = game.get("source_game_id")
        if not source_id:
            return
        source = self.store.get("caro_games", source_id)
        if not source or source.get("status") != "done":
            return
        source["pending_opponent"] = None
        if unlock:
            source["rematch_used"] = False
            source["new_used"] = False
        self._caro_save(source_id, source)
        await self._edit_board(source, CaroView(self, source_id, source))

    async def _caro_timeout(self, game_id):
        while True:
            game = self.store.get("caro_games", game_id)
            if not game or game.get("status") == "done":
                return
            wait = game["deadline"] - time.time()
            if wait > 0:
                await asyncio.sleep(wait + 0.05)
                continue
            async with self._lock(f"caro:{game_id}"):
                game = self.store.get("caro_games", game_id)
                if not game or game.get("status") == "done":
                    return
                if time.time() < game["deadline"]:
                    continue
                if game["status"] == "challenge":
                    game.update(status="done", result="expired")
                    self._caro_save(game_id, game)
                    await self._edit_board(
                        game, CaroView(self, game_id, game))
                    await self._caro_source_update(game, unlock=True)
                    return
                turn_uid = (game["x_player"]
                            if game["turn_mark"] == "X"
                            else game["o_player"])
                if not turn_uid:
                    # Lượt bot quá giờ: bot đi luôn, không phạt người.
                    self._caro_schedule_bot(game_id, game)
                    return
                winner = (game["o_player"]
                          if game["turn_mark"] == "X"
                          else game["x_player"])
                self._caro_finish(game_id, game, winner, "timeout")
                await self._edit_board(
                    game, CaroView(self, game_id, game))
                return

    def _caro_finish(self, game_id, game, winner, result,
                     win_cells=None):
        """Chốt ván đúng một lần: ghi done trước, trả tiền, ghi paid.
        winner: uid người thắng, 0 = bot, None = hòa."""
        if game.get("status") == "done" and game.get("paid"):
            return
        game.update(status="done", winner=winner, result=result,
                    win_cells=list(win_cells or []), thinking=False)
        self._caro_save(game_id, game)
        bet = int(game.get("bet", 0))
        if bet and game.get("escrow") and not game.get("paid"):
            if result == "draw":
                for uid in {game["x_player"], game["o_player"]} - {0}:
                    user = self._user(uid)
                    nk.add_gold(user, bet)
                    self._save(user)
            elif winner:
                user = self._user(winner)
                nk.add_gold(user, gl.caro_payout(bet))
                self._save(user)
        game["paid"] = True
        self._caro_save(game_id, game)

    def _caro_start_playing(self, game_id, game, schedule_bot=True):
        """Giữ cược (đã kiểm tra số dư) + mở lượt X. Trả lỗi hoặc None.
        schedule_bot=False khi board chưa gửi: caller phải gọi
        _caro_schedule_bot sau khi lưu message_id (bot đi trước)."""
        bet = int(game.get("bet", 0))
        players = [u for u in (game["x_player"], game["o_player"]) if u]
        users = {uid: self._user(uid) for uid in players}
        if bet:
            for uid, user in users.items():
                if nk.gold_of(user) < bet:
                    return (f"<@{uid}> không đủ $: có "
                            f"{nk.gold_of(user):,}, cần {bet:,}.")
            for user in users.values():
                nk.add_gold(user, -bet)
                self._save(user)
        game.update(status="playing", escrow=bool(bet),
                    turn_mark="X", moves=0,
                    deadline=time.time() + gl.CARO_TURN_SECONDS)
        self._caro_save(game_id, game)
        self._caro_watch(game_id)
        if schedule_bot:
            self._caro_schedule_bot(game_id, game)
        return None

    @commands.hybrid_command(
        name="caro",
        description="Caro 5x5 PvP/đấu bot: 4 quân liên tiếp thắng")
    @discord.app_commands.describe(
        doithu="@người chơi hoặc bot",
        cuoc="$ cược mỗi người (0 hoặc 30-250.000)")
    async def caro(self, ctx, doithu: str = None, cuoc: str = None):
        bet, error = _caro_parse_bet(cuoc)
        if error:
            return await ctx.send(error)
        raw = (doithu or "").strip().lower()
        if raw in ("bot", "may", "máy", "inky"):
            opponent = 0
        else:
            m = re.search(r"\d{5,}", doithu or "")
            if not m and ctx.guild:
                # Slash gõ tên thường: tra thành viên theo tên/hiển thị.
                member = next(
                    (mem for mem in ctx.guild.members
                     if raw.lstrip("@") in (mem.name.lower(),
                                            mem.display_name.lower())),
                    None)
                if member is not None:
                    m = SimpleNamespace(group=lambda: str(member.id))
            if not m:
                return await ctx.send(
                    "Cú pháp: `iycaro @user [cược]` hoặc "
                    "`iycaro bot [cược]` (cược 0 hoặc 30-250.000).")
            opponent = int(m.group())
            if opponent == ctx.author.id:
                return await ctx.send("Không tự thách đấu chính mình được.")
            if self.bot.user and opponent == self.bot.user.id:
                opponent = 0
            elif ctx.guild:
                member = ctx.guild.get_member(opponent)
                if member is not None and member.bot:
                    return await ctx.send(
                        "Đấu bot thì gõ `iycaro bot` nhé.")
        if bet and nk.gold_of(self._user(ctx.author.id)) < bet:
            return await ctx.send(
                f"Không đủ $: cậu có "
                f"{nk.gold_of(self._user(ctx.author.id)):,} $.")
        game_id, game = self._caro_new_record(
            ctx.channel.id, ctx.guild.id if ctx.guild else None,
            ctx.author.id, opponent, bet, ctx.author.id)
        if opponent == 0:
            error = self._caro_start_playing(
                game_id, game, schedule_bot=False)
            if error:
                self.store.delete("caro_games", game_id)
                return await ctx.send(error)
        msg = await ctx.send(view=CaroView(self, game_id, game))
        # Đọc lại record mới nhất trước khi gắn message_id, không
        # ghi đè trạng thái ván bằng bản cũ trong tay.
        game = self.store.get("caro_games", game_id) or game
        game["message_id"] = msg.id
        self._caro_save(game_id, game)
        if opponent:
            self._caro_watch(game_id)
        else:
            # Bot cầm X đi trước (nếu có): board đã lên mới cho đánh.
            self._caro_schedule_bot(game_id, game)

    async def caro_accept(self, interaction, game_id):
        await self._ack(interaction)
        async with self._lock(f"caro:{game_id}"):
            game = self.store.get("caro_games", game_id)
            if not game or game.get("status") != "challenge":
                return await self._ephemeral(
                    interaction, "Thách đấu này không còn hiệu lực.")
            if interaction.user.id != game["opponent"]:
                return await self._ephemeral(
                    interaction,
                    f"Chỉ <@{game['opponent']}> mới chấp nhận được.")
            if time.time() >= game["deadline"]:
                game.update(status="done", result="expired")
                self._caro_save(game_id, game)
                await self._edit_interaction(
                    interaction, CaroView(self, game_id, game))
                await self._caro_source_update(game, unlock=True)
                return
            error = self._caro_start_playing(
                game_id, game, schedule_bot=False)
            if error:
                return await self._ephemeral(interaction, error)
            await self._edit_interaction(
                interaction, CaroView(self, game_id, game))
            self._caro_schedule_bot(game_id, game)
            await self._caro_source_update(game, unlock=False)

    async def caro_decline(self, interaction, game_id):
        await self._ack(interaction)
        async with self._lock(f"caro:{game_id}"):
            game = self.store.get("caro_games", game_id)
            if not game or game.get("status") != "challenge":
                return await self._ephemeral(
                    interaction, "Thách đấu này không còn hiệu lực.")
            if interaction.user.id not in (game["opponent"],
                                           game["challenger"]):
                return await self._ephemeral(
                    interaction, "Đây không phải thách đấu của cậu.")
            game.update(status="done", result="declined")
            self._caro_save(game_id, game)
            await self._edit_interaction(
                interaction, CaroView(self, game_id, game))
            await self._caro_source_update(game, unlock=True)

    def _caro_apply_move(self, game_id, game, cell):
        """Đặt quân lượt hiện tại; trả True nếu ván đã kết thúc."""
        mark = game["turn_mark"]
        game["board"][cell] = mark
        game["moves"] = int(game.get("moves", 0)) + 1
        won = gl.caro_winner(game["board"])
        if won:
            winner = (game["x_player"] if won[0] == "X"
                      else game["o_player"])
            self._caro_finish(game_id, game, winner, "win", won[1])
            return True
        if all(game["board"]):
            self._caro_finish(game_id, game, None, "draw")
            return True
        game["turn_mark"] = "O" if mark == "X" else "X"
        game["deadline"] = time.time() + gl.CARO_TURN_SECONDS
        game["thinking"] = False
        self._caro_save(game_id, game)
        self._caro_watch(game_id)
        return False

    async def caro_cell(self, interaction, game_id, cell):
        await self._ack(interaction)
        async with self._lock(f"caro:{game_id}"):
            game = self.store.get("caro_games", game_id)
            if not game or game.get("status") != "playing":
                return await self._ephemeral(
                    interaction, "Ván Caro này kết thúc rồi.")
            turn_uid = (game["x_player"] if game["turn_mark"] == "X"
                        else game["o_player"])
            if interaction.user.id not in (game["x_player"],
                                           game["o_player"]):
                return await self._ephemeral(
                    interaction, "Cậu không ở trong ván Caro này.")
            if interaction.user.id != turn_uid:
                return await self._ephemeral(
                    interaction,
                    f"Chưa tới lượt cậu, đang lượt "
                    f"{self._caro_player_label(game, game['turn_mark'])}.")
            if game["board"][cell]:
                return await self._ephemeral(
                    interaction, "Ô này có quân rồi.")
            if time.time() >= game["deadline"]:
                winner = (game["o_player"] if game["turn_mark"] == "X"
                          else game["x_player"])
                self._caro_finish(game_id, game, winner, "timeout")
                return await self._edit_interaction(
                    interaction, CaroView(self, game_id, game))
            done = self._caro_apply_move(game_id, game, cell)
            await self._edit_interaction(
                interaction, CaroView(self, game_id, game))
            if not done:
                self._caro_schedule_bot(game_id, game)

    async def _caro_bot_move(self, game_id):
        game = self.store.get("caro_games", game_id)
        if not game or game.get("status") != "playing":
            return
        turn_uid = (game["x_player"] if game["turn_mark"] == "X"
                    else game["o_player"])
        if turn_uid:
            return
        game["thinking"] = True
        self._caro_save(game_id, game)
        await self._edit_board(game, CaroView(self, game_id, game))
        await asyncio.sleep(random.uniform(0.1, 0.3))
        async with self._lock(f"caro:{game_id}"):
            game = self.store.get("caro_games", game_id)
            if not game or game.get("status") != "playing":
                return
            mark = game["turn_mark"]
            turn_uid = (game["x_player"] if mark == "X"
                        else game["o_player"])
            if turn_uid:
                return
            # AI minimax ~0,75s: chạy thread riêng, không khóa gateway.
            # AI lỗi/trả ô sai: fallback ô trống tốt nhất (trung tâm
            # trước), không bao giờ treo lượt bot chờ timeout.
            try:
                cell = await asyncio.to_thread(
                    gl.caro_ai_move, list(game["board"]), mark,
                    "O" if mark == "X" else "X")
            except Exception as exc:
                print(f"[inky] Caro AI lỗi ván {game_id}: "
                      f"{type(exc).__name__}: {exc}")
                cell = None
            if not isinstance(cell, int) or isinstance(cell, bool) \
                    or not 0 <= cell < 25 or game["board"][cell]:
                cell = next(
                    (c for c in (12, 6, 7, 8, 11, 13, 16, 17, 18,
                                 0, 2, 4, 10, 14, 20, 22, 24,
                                 1, 3, 5, 9, 15, 19, 21, 23)
                     if not game["board"][c]), None)
            if cell is None:  # bàn đầy mà chưa chốt: hòa, gỡ thinking
                game["thinking"] = False
                self._caro_save(game_id, game)
                return
            self._caro_apply_move(game_id, game, cell)
            await self._edit_board(game, CaroView(self, game_id, game))

    async def caro_surrender(self, interaction, game_id):
        await self._ack(interaction)
        async with self._lock(f"caro:{game_id}"):
            game = self.store.get("caro_games", game_id)
            if not game or game.get("status") != "playing":
                return await self._ephemeral(
                    interaction, "Ván Caro này kết thúc rồi.")
            if interaction.user.id not in (game["x_player"],
                                           game["o_player"]):
                return await self._ephemeral(
                    interaction, "Cậu không ở trong ván Caro này.")
            winner = (game["o_player"]
                      if interaction.user.id == game["x_player"]
                      else game["x_player"])
            self._caro_finish(game_id, game, winner, "surrender")
            await self._edit_interaction(
                interaction, CaroView(self, game_id, game))

    async def caro_rematch(self, interaction, game_id, fresh=False):
        """Chơi lại/Mở ván mới PvP: chỉ gửi yêu cầu, đối thủ chấp
        nhận mới giữ cược + mở bàn (chơi lại đổi người đi trước,
        mở ván mới người bấm cầm X). Đấu bot mở ngay như cũ.
        Một yêu cầu chờ duy nhất mỗi board kết thúc."""
        await self._ack(interaction)
        async with self._lock(f"caro:{game_id}"):
            game = self.store.get("caro_games", game_id)
            if not game or game.get("status") != "done" \
                    or game.get("result") in ("declined", "expired"):
                return await self._ephemeral(
                    interaction, "Ván này chưa kết thúc để chơi lại.")
            players = {game["x_player"], game["o_player"]} - {0}
            if interaction.user.id not in players:
                return await self._ephemeral(
                    interaction, "Chỉ hai người chơi mới mở lại được.")
            if game.get("rematch_used") or game.get("new_used"):
                return await self._ephemeral(
                    interaction,
                    "Đã gửi yêu cầu ván tiếp theo từ bảng này rồi, "
                    "chờ đối thủ chấp nhận/từ chối nhé.")
            opponent = next(iter(players - {interaction.user.id}), 0) \
                if not game["vs_bot"] else 0
            challenger = interaction.user.id
            # Chơi lại đổi người đi trước; mở ván mới người bấm cầm X.
            x_player = challenger if fresh else game["o_player"]
            game["rematch_used"] = True
            game["new_used"] = True
            game["pending_opponent"] = opponent or None
            self._caro_save(game_id, game)
            new_id, new_game = self._caro_new_record(
                interaction.channel.id,
                interaction.guild.id if interaction.guild else None,
                challenger, opponent, game["bet"], x_player,
                source_game_id=game_id)
            if not opponent:
                # Đấu bot: mở ngay, chỉ giữ cược người chơi. Chưa
                # schedule bot: board chưa gửi, bot đi trước đánh
                # xong sẽ bị record cũ ghi đè (bug bàn trống treo).
                error = self._caro_start_playing(
                    new_id, new_game, schedule_bot=False)
                if error:
                    self.store.delete("caro_games", new_id)
                    game.update(rematch_used=False, new_used=False,
                                pending_opponent=None)
                    self._caro_save(game_id, game)
                    return await self._ephemeral(interaction, error)
            try:
                msg = await interaction.followup.send(
                    view=CaroView(self, new_id, new_game), wait=True)
            except Exception:
                if new_game.get("escrow"):
                    # Đã giữ cược mà không gửi được bàn: hoàn cược.
                    self._caro_finish(new_id, new_game, None, "draw")
                self.store.delete("caro_games", new_id)
                game.update(rematch_used=False, new_used=False,
                            pending_opponent=None)
                self._caro_save(game_id, game)
                raise
            # Đọc lại record mới nhất, gắn message_id, rồi mới cho
            # bot đánh nếu bot cầm X đi trước (chơi lại đổi lượt).
            new_game = self.store.get("caro_games", new_id) or new_game
            new_game["message_id"] = msg.id
            self._caro_save(new_id, new_game)
            if opponent:
                self._caro_watch(new_id)
            else:
                self._caro_schedule_bot(new_id, new_game)
            # Khóa hai nút trên board cũ + hiện dòng đang chờ.
            await self._edit_interaction(
                interaction, CaroView(self, game_id, game))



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
            f"💰 Rút {gl.crash_payout(game['bet'], mult):,} $")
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
        # Khóa cửa không còn lá thắng trong bộ bài còn lại (lá 2
        # không có cửa thấp, lá A không có cửa cao, cuối bộ bài
        # cũng vậy); chuỗi 0 chưa rút được. Nút khóa tô xám hẳn
        # (secondary) vì nút màu disabled trên mobile vẫn sáng như
        # bấm được.
        deck = gl.hilo_remaining(game)
        lock_cao = done or gl.hilo_prob(rank, "cao", deck) <= 0
        lock_thap = done or gl.hilo_prob(rank, "thap", deck) <= 0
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
            label="Số $ muốn cược",
            placeholder=f"Tối đa {gl.MINI_MAX_BET:,} $",
            max_length=9, required=True)
        self.add_item(self.amount)

    async def on_submit(self, interaction):
        await self.cog.place_xocdia_bet(interaction, self.room_id,
                                        self.choice, self.amount.value)


class XocDiaBetButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_xocdia_bet:(?P<room>[A-Za-z0-9_-]+):"
                 r"(?P<choice>chan|le|do3|trang3|do4|trang4)"):
    """Nút cược xóc đĩa board mới: room_id trong custom_id, modal
    ngay không đọc store; board cũ inky_xocdia:<cửa> vẫn do
    XocDiaView persistent nhận."""

    def __init__(self, room_id, choice, label, style,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, disabled=disabled,
            custom_id=f"inky_xocdia_bet:{room_id}:{choice}"))
        self.room_id, self.choice = room_id, choice

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["room"], match["choice"], item.label,
                   item.style, item.disabled)

    async def callback(self, interaction):
        async with claim_response(interaction) as claimed:
            if not claimed:
                return
            cog = interaction.client.get_cog("Minigames")
            if cog is None:
                return await interaction.response.send_message(
                    "Bot chưa sẵn sàng, bấm lại sau nhé.",
                    ephemeral=True)
            await interaction.response.send_modal(
                XocDiaModal(cog, self.room_id, self.choice))


class XocDiaLegacyBetButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_xocdia:(?P<choice>chan|le|do3|trang3|"
                 r"do4|trang4)"):
    """Nút xóc đĩa board cũ sau restart: ván mở -> modal, ván
    kết thúc -> ephemeral rõ thay interaction failed."""

    def __init__(self, choice, label="Cược", style=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style or discord.ButtonStyle.primary,
            disabled=disabled, custom_id=f"inky_xocdia:{choice}"))
        self.choice = choice

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["choice"], item.label, item.style,
                   item.disabled)

    async def callback(self, interaction):
        async with claim_response(interaction) as claimed:
            if not claimed:
                return
            cog = interaction.client.get_cog("Minigames")
            room = cog.xocdia_room_by_message(
                interaction.message.id) \
                if cog and interaction.message else None
            if not room or room.get("status") != "open" \
                    or time.time() >= room["deadline"]:
                return await interaction.response.send_message(
                    "Ván xóc đĩa này đã kết thúc/khóa cược rồi, "
                    "chưa trừ đồng nào. Bấm **Mở ván mới** dưới "
                    "tổng kết hoặc gõ `iyxocdia` nhé.",
                    ephemeral=True)
            await interaction.response.send_modal(
                XocDiaModal(cog, room["_id"], self.choice))


class XocDiaView(BoardView):
    """6 nút cửa xóc đĩa TRONG container, persistent custom_id cố
    định (đăng ký add_view trong setup_hook như bầu cua)."""

    def __init__(self, cog, disabled=False, board=None,
                 room_id=None):
        super().__init__(timeout=None)
        self.cog = cog
        styles = {"chan": discord.ButtonStyle.success,
                  "le": discord.ButtonStyle.danger}
        grouped = [[], [], []]
        for i, choice in enumerate(gl.XOCDIA_CHOICES):
            emoji = {"chan": "🔴⚪", "le": "⚪🔴", "do3": "🔴",
                     "trang3": "⚪", "do4": "🔴", "trang4": "⚪"}[choice]
            label = f"{emoji} {gl.XOCDIA_LABELS[choice]}"
            style = styles.get(choice, discord.ButtonStyle.primary)
            if room_id:
                button = XocDiaBetButton(room_id, choice, label,
                                         style, disabled=disabled)
                button.item.row = i // 3
            else:
                button = discord.ui.Button(
                    label=label, style=style,
                    custom_id=f"inky_xocdia:{choice}",
                    row=i // 3, disabled=disabled)
                button.callback = self._make(choice)
            grouped[i // 3].append(button)
        detail = CasinoDetailButton("xocdia", disabled=disabled)
        detail.item.row = 2
        grouped[2].append(detail)
        self.set_board(board, text=None if board else
                       "# 🪙 Xóc Đĩa Inky",
                       accent=BLUE, rows=grouped)

    def _make(self, choice):
        async def callback(interaction):
            async with claim_response(interaction) as claimed:
                if not claimed:
                    return
                room = self.cog.xocdia_room_by_message(
                    interaction.message.id)
                if not room or room.get("status") != "open" \
                        or time.time() >= room["deadline"]:
                    return await interaction.response.send_message(
                        "Phòng này khóa cược rồi.", ephemeral=True)
                await interaction.response.send_modal(
                    XocDiaModal(self.cog, room["_id"], choice))
        return callback




def _caro_parse_bet(raw):
    """Cược Caro: trống/0 = không cược, còn lại 30..250.000 (2k được)."""
    text = str(raw or "").strip().lower().replace(",", "").replace(".", "")
    if text in ("", "0"):
        return 0, None
    mult = 1
    if text.endswith("k"):
        mult, text = 1000, text[:-1]
    if not text.isdigit():
        return None, "Cược nhập số $ nhé, vd `iycaro @user 1000`."
    bet = int(text) * mult
    if bet < gl.CARO_MIN_BET or bet > gl.MINI_MAX_BET:
        return None, (f"Cược Caro 0 hoặc {gl.CARO_MIN_BET:,}-"
                      f"{gl.MINI_MAX_BET:,} $ thôi.")
    return bet, None


class CaroCellButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_caro_cell:(?P<gid>[0-9a-f]{6,}):(?P<cell>\d+)"):
    """Ô bàn Caro: chỉ emoji quân/ô trống, dispatch một đường."""

    def __init__(self, game_id, cell, emoji=None, style=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=None, emoji=_btn_emoji(emoji),
            style=style or discord.ButtonStyle.secondary,
            custom_id=f"inky_caro_cell:{game_id}:{cell}",
            disabled=disabled))
        self.game_id, self.cell = game_id, int(cell)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["gid"], int(match["cell"]))

    async def callback(self, interaction):
        cog = _mini_cog(interaction)
        try:
            if cog is None:
                raise RuntimeError("Minigames cog chưa sẵn sàng")
            await cog.caro_cell(interaction, self.game_id, self.cell)
        except Exception as exc:
            await _callback_error(interaction, exc, "Caro")


class CaroActionButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_caro:(?P<action>accept|decline|surrender|"
                 r"rematch|new):(?P<gid>[0-9a-f]{6,})"):
    def __init__(self, action, game_id, label, style, emoji=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            custom_id=f"inky_caro:{action}:{game_id}",
            disabled=disabled))
        self.action, self.game_id = action, game_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], match["gid"], "Caro",
                   discord.ButtonStyle.secondary)

    async def callback(self, interaction):
        cog = _mini_cog(interaction)
        try:
            if cog is None:
                raise RuntimeError("Minigames cog chưa sẵn sàng")
            if self.action == "accept":
                await cog.caro_accept(interaction, self.game_id)
            elif self.action == "decline":
                await cog.caro_decline(interaction, self.game_id)
            elif self.action == "surrender":
                await cog.caro_surrender(interaction, self.game_id)
            else:
                await cog.caro_rematch(
                    interaction, self.game_id,
                    fresh=self.action == "new")
        except Exception as exc:
            await _callback_error(interaction, exc, "Caro")


class CaroView(BoardView):
    """Bàn Caro container: thách đấu 2 nút; đang chơi 25 ô (5 hàng)
    + Đầu hàng/Số dư; kết thúc highlight 4 ô thắng xanh lá +
    Chơi lại/Mở ván mới/Số dư. Nút DynamicItem sống qua restart."""

    def __init__(self, cog, game_id, game, guild=None):
        super().__init__(timeout=None)
        status = game.get("status")
        if status == "challenge":
            rows = [[
                CaroActionButton(
                    "accept", game_id, "Chấp nhận",
                    discord.ButtonStyle.success,
                    emoji=cog.em("yan22_vs", guild) or "⚔️"),
                CaroActionButton(
                    "decline", game_id, "Từ chối",
                    discord.ButtonStyle.danger,
                    emoji=cog.em("yan22_flag", guild) or "🏳️"),
            ]]
        else:
            win = set(game.get("win_cells") or [])
            rows = []
            for r in range(gl.CARO_SIZE):
                row = []
                for c in range(gl.CARO_SIZE):
                    cell = r * gl.CARO_SIZE + c
                    mark = game["board"][cell]
                    if mark:
                        emoji = cog._caro_mark_emoji(mark, guild)
                        style = (discord.ButtonStyle.success
                                 if cell in win
                                 else discord.ButtonStyle.secondary)
                        row.append(CaroCellButton(
                            game_id, cell, emoji=emoji, style=style,
                            disabled=True))
                    else:
                        row.append(CaroCellButton(
                            game_id, cell,
                            emoji=cog.em("yan22_empty", guild) or "·",
                            disabled=status != "playing"))
                rows.append(row)
            bal = CasinoBalButton(emoji=cog.em("yan12_bag", guild))
            if status == "playing":
                rows.append([
                    CaroActionButton(
                        "surrender", game_id, "Đầu hàng",
                        discord.ButtonStyle.danger,
                        emoji=cog.em("yan22_flag", guild) or "🏳️"),
                    bal])
            elif game.get("result") in ("declined", "expired"):
                rows.append([bal])
            else:
                # Đã gửi một yêu cầu ván tiếp theo: khóa cả hai nút
                # tới khi đối thủ từ chối/hết hạn mới mở lại.
                locked = bool(game.get("rematch_used")
                              or game.get("new_used"))
                rows.append([
                    CaroActionButton(
                        "rematch", game_id, "Chơi lại",
                        discord.ButtonStyle.success,
                        emoji=cog.em("yan22_vs", guild) or "⚔️",
                        disabled=locked),
                    CaroActionButton(
                        "new", game_id, "Mở ván mới",
                        discord.ButtonStyle.primary,
                        emoji=cog._caro_mark_emoji("X", guild),
                        disabled=locked),
                    bal])
        self.set_board(text=cog.caro_board_text(game, guild),
                       accent=cog.caro_accent(game), rows=rows)


class RaceBetModal(discord.ui.Modal):
    def __init__(self, cog, room_id, pick):
        super().__init__(
            title=f"Cược {pick + 1} {gl.RACE_NAMES[pick]} — x4.5")
        self.cog, self.room_id, self.pick = cog, room_id, pick
        self.amount = discord.ui.TextInput(
            label="Số $ muốn cược con này",
            placeholder=f"Tối đa {gl.MINI_MAX_BET:,} $/con",
            max_length=9, required=True)
        self.add_item(self.amount)

    async def on_submit(self, interaction):
        await self.cog.place_race_room_bet(
            interaction, self.room_id, self.pick, self.amount.value)


class RaceBetButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_race_bet:(?P<room>[A-Za-z0-9_-]+):"
                 r"(?P<pick>[0-5])"):
    """Nút thú trên board trường đua chung: mở modal nhập cược ngay,
    room_id+con nằm trong custom_id nên sống qua restart."""

    def __init__(self, room_id, pick, label="Cược", emoji=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label, emoji=_btn_emoji(emoji),
            style=discord.ButtonStyle.primary, disabled=disabled,
            custom_id=f"inky_race_bet:{room_id}:{pick}"))
        self.room_id, self.pick = room_id, int(pick)

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["room"], int(match["pick"]),
                   label=item.label or "Cược",
                   emoji=str(item.emoji) if item.emoji else None,
                   disabled=item.disabled)

    async def callback(self, interaction):
        async with claim_response(interaction) as claimed:
            if not claimed:
                return
            cog = _mini_cog(interaction)
            room = cog.store.get("race_rooms", self.room_id) \
                if cog else None
            if not room or room.get("status") != "open" \
                    or time.time() >= float(room.get("deadline", 0)):
                return await interaction.response.send_message(
                    "Trường này khóa cược rồi, chưa trừ đồng nào. "
                    "Chờ đua xong rồi bấm **Mở trường mới** nhé.",
                    ephemeral=True)
            await interaction.response.send_modal(
                RaceBetModal(cog, self.room_id, self.pick))


class RaceActionButton(
        discord.ui.DynamicItem[discord.ui.Button],
        template=r"inky_race:(?P<action>start|detail|new):"
                 r"(?P<room>[A-Za-z0-9_-]+)"):
    """Xuất phát ngay / Chi tiết / Mở trường mới, persistent."""

    def __init__(self, action, room_id, label, style, emoji=None,
                 disabled=False):
        super().__init__(discord.ui.Button(
            label=label, style=style, emoji=_btn_emoji(emoji),
            disabled=disabled,
            custom_id=f"inky_race:{action}:{room_id}"))
        self.action, self.room_id = action, room_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(match["action"], match["room"],
                   item.label or "Trường đua", item.style,
                   emoji=str(item.emoji) if item.emoji else None,
                   disabled=item.disabled)

    async def callback(self, interaction):
        cog = _mini_cog(interaction)
        try:
            if cog is None:
                raise RuntimeError("Minigames cog chưa sẵn sàng")
            await cog.race_room_action(interaction, self.action,
                                       self.room_id)
        except Exception as exc:
            await _callback_error(interaction, exc, "Trường đua")


MINI_DYNAMIC_ITEMS = (XocDiaBetButton, XocDiaLegacyBetButton,
                      CrashCashButton, HiloButton,
                      CaroCellButton, CaroActionButton,
                      RaceBetButton, RaceActionButton)
