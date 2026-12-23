"""Chức năng kiểu Neko: nối từ VN/EN, Vua Tiếng Việt, Gold, tài xỉu.

Slash `/` + prefix `N`/`n` dự phòng (Ndaily, Nbal, Ngold, Ntaixiu…).
Emoji GoldCoinomy/tuivang/check_nk/no_nk/loadingbc: ưu tiên application
emoji của bot / emoji cùng tên trong server / ID trong env, không có thì
unicode. Thả file PNG vào assets/emoji/<tên>.png là bot tự gắn làm
application emoji khi khởi động.
"""
import asyncio
import io
import os
import random
import uuid
from datetime import datetime, timezone
from pathlib import Path

import discord
from discord.ext import commands

from . import cards, config, neko_logic as nk, noi_tu, util
from .common import embed, find_channel

EMOJI_FALLBACK = {"GoldCoinomy": "🪙", "tuivang": "👛", "check_nk": "✅",
                  "no_nk": "❌", "loadingbc": "⏳"}
_EMOJI_DIR = Path(__file__).parent / "assets" / "emoji"


class Emoji:
    """Tra emoji theo tên: env ID > application emoji > emoji server > unicode."""

    def __init__(self, bot):
        self.bot = bot
        self.app: dict[str, str] = {}

    async def load(self):
        try:
            for e in await self.bot.fetch_application_emojis():
                self.app[e.name] = str(e)
        except Exception as exc:
            print(f"[inky] Không đọc được application emoji: {exc}")
        # Gắn file PNG có sẵn trong assets/emoji/ thành application emoji.
        if _EMOJI_DIR.is_dir():
            for path in _EMOJI_DIR.glob("*.png"):
                if path.stem in EMOJI_FALLBACK and path.stem not in self.app:
                    try:
                        e = await self.bot.create_application_emoji(
                            name=path.stem, image=path.read_bytes())
                        self.app[e.name] = str(e)
                        print(f"[inky] Đã gắn application emoji {e.name}.")
                    except Exception as exc:
                        print(f"[inky] Gắn emoji {path.stem} lỗi: {exc}")

    def get(self, name: str, guild=None) -> str:
        env_id = os.environ.get(f"EMOJI_{name.upper()}_ID", "").strip()
        if env_id.isdigit():
            return f"<:{name}:{env_id}>"
        if name in self.app:
            return self.app[name]
        if guild:
            e = discord.utils.get(guild.emojis, name=name)
            if e:
                return str(e)
        return EMOJI_FALLBACK[name]


class TaiXiuView(discord.ui.View):
    """Nút Tài/Xỉu/Lịch sử — persistent, cược lưu store qua restart."""

    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    async def _bet(self, interaction, choice):
        await self.cog.settle_taixiu(interaction, choice)

    @discord.ui.button(label="Tài (11–17)", emoji="🔺",
                       style=discord.ButtonStyle.danger,
                       custom_id="inky_taixiu:tai")
    async def tai(self, interaction, _b):
        await self._bet(interaction, "tai")

    @discord.ui.button(label="Xỉu (4–10)", emoji="🔻",
                       style=discord.ButtonStyle.primary,
                       custom_id="inky_taixiu:xiu")
    async def xiu(self, interaction, _b):
        await self._bet(interaction, "xiu")

    @discord.ui.button(label="Lịch sử", emoji="📜",
                       style=discord.ButtonStyle.secondary,
                       custom_id="inky_taixiu:history")
    async def history(self, interaction, _b):
        await interaction.response.send_message(
            embed=self.cog.taixiu_history_embed(interaction.user),
            ephemeral=True)


class Neko(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self.emoji = Emoji(bot)
        self._vua: dict[int, dict] = {}  # channel_id -> ván Vua Tiếng Việt

    # -- tiện ích ---------------------------------------------------------
    def _gold(self, guild=None):
        return self.emoji.get("GoldCoinomy", guild)

    def _user(self, user_id: int) -> dict:
        return self.store.user(user_id)

    def _save(self, user: dict):
        self.store.save_user(user)

    @commands.Cog.listener()
    async def on_ready(self):
        await self.emoji.load()
        # Kênh nối từ luôn có ván đang chạy như Neko.
        guild = self.bot.get_guild(config.GUILD_ID)
        channel = find_channel(guild, "noitu") if guild else None
        if channel and not self.store.get("games", str(channel.id)):
            await self._open_vn(channel)

    # -- Gold: Ndaily / Nbal / Ngold ---------------------------------------
    @commands.hybrid_command(name="daily", description="Điểm danh nhận Gold")
    async def daily(self, ctx):
        user = self._user(ctx.author.id)
        result = nk.claim_daily(user, datetime.now(util.TZ).date())
        if result is None:
            return await ctx.send(
                f"{ctx.author.mention} hôm nay điểm danh rồi, mai quay lại nhé.")
        reward, streak = result
        self._save(user)
        await ctx.send(embed=embed(
            "📅 Điểm danh", f"{ctx.author.mention} nhận "
            f"**{reward:,}** {self._gold(ctx.guild)} GoldCoinomy\n"
            f"Chuỗi điểm danh: **{streak} ngày** • Số dư: "
            f"**{nk.gold_of(user):,}** {self._gold(ctx.guild)}"))

    @commands.hybrid_command(name="bal", description="Xem số dư Gold",
                             aliases=["gold", "balance", "sodu"])
    async def bal(self, ctx, member: discord.Member = None):
        member = member or ctx.author
        user = self._user(member.id)
        await ctx.send(f"{self.emoji.get('tuivang', ctx.guild)} "
                       f"{member.mention} có **{nk.gold_of(user):,}** "
                       f"{self._gold(ctx.guild)} GoldCoinomy.")

    @commands.hybrid_command(name="goldtop", description="Bảng xếp hạng Gold")
    async def goldtop(self, ctx):
        rows = sorted((u for u in self.store.list_all("users")
                       if nk.gold_of(u) > 0),
                      key=nk.gold_of, reverse=True)[:10]
        lines = []
        for i, u in enumerate(rows, 1):
            member = ctx.guild.get_member(int(u["_id"]))
            name = member.display_name if member else u["_id"]
            lines.append(f"**{i}.** {name} — {nk.gold_of(u):,} "
                         f"{self._gold(ctx.guild)}")
        await ctx.send(embed=embed("🏆 Đại gia GoldCoinomy",
                                   "\n".join(lines) or "Chưa ai có Gold."))

    # -- Tài xỉu ------------------------------------------------------------
    @commands.hybrid_command(name="taixiu", description="Cược tài xỉu bằng Gold")
    async def taixiu(self, ctx, amount: int = 100):
        if amount <= 0:
            return await ctx.send("Cược phải lớn hơn 0 Gold.")
        user = self._user(ctx.author.id)
        if nk.gold_of(user) < amount:
            return await ctx.send(
                f"Không đủ Gold: cậu có {nk.gold_of(user):,}, cược {amount:,}. "
                "Gõ `Ndaily` điểm danh nhận Gold nhé.")
        bet_id = uuid.uuid4().hex[:10]
        self.store.put("taixiu_bets", bet_id, {
            "user_id": ctx.author.id, "amount": amount,
            "channel_id": ctx.channel.id, "done": False})
        msg = await ctx.send(embed=embed(
            "🎲 Tài xỉu", f"{ctx.author.mention} cược **{amount:,}** "
            f"{self._gold(ctx.guild)} GoldCoinomy\n"
            "Chọn **Tài** (11–17) hay **Xỉu** (4–10). Bộ ba là bão, nhà ăn cả hai.",
            fields=[("💰 Số dư", f"{nk.gold_of(user):,} Gold", True),
                    ("🏆 Thắng", f"nhận {amount * 2:,} Gold", True)]),
            view=TaiXiuView(self))
        doc = self.store.get("taixiu_bets", bet_id)
        doc["message_id"] = msg.id
        self.store.put("taixiu_bets", bet_id, doc)

    def taixiu_history_embed(self, author) -> discord.Embed:
        user = self._user(author.id)
        stats = user.get("taixiu") or {}
        lines = []
        for h in stats.get("history", []):
            dice = " ".join(str(d) for d in h["dice"])
            lines.append(f"{'✅' if h['won'] else '❌'} {dice} = {h['side']} • "
                         f"cược {h['bet']:,} • chọn {h['choice']}")
        return embed("📜 Lịch sử tài xỉu",
                     "\n".join(lines) or "Chưa chơi ván nào.",
                     fields=[("🎲 Đã chơi", str(stats.get("plays", 0)), True),
                             ("🏆 Thắng", str(stats.get("wins", 0)), True),
                             ("💰 Lãi/lỗ", f"{stats.get('net', 0):,} Gold", True),
                             ("👛 Số dư", f"{nk.gold_of(user):,} Gold", True)])

    @commands.hybrid_command(name="taixiustats",
                             description="Lịch sử + thống kê tài xỉu")
    async def taixiustats(self, ctx):
        await ctx.send(embed=self.taixiu_history_embed(ctx.author))

    async def settle_taixiu(self, interaction: discord.Interaction, choice):
        # Tìm cược đang chờ của chính người bấm trong kênh này.
        bets = [b for b in self.store.list_all("taixiu_bets")
                if not b.get("done") and b["user_id"] == interaction.user.id
                and b.get("message_id") == interaction.message.id]
        if not bets:
            return await interaction.response.send_message(
                "Ván này không phải của cậu hoặc đã kết thúc.", ephemeral=True)
        bet = bets[0]
        bet["done"] = True
        self.store.put("taixiu_bets", bet["_id"], bet)
        user = self._user(interaction.user.id)
        if nk.gold_of(user) < bet["amount"]:
            return await interaction.response.send_message(
                "Số dư không còn đủ cho cược này.", ephemeral=True)
        nk.add_gold(user, -bet["amount"])
        self._save(user)
        await interaction.response.edit_message(
            embed=embed("🎲 Tài xỉu",
                        f"{self.emoji.get('loadingbc', interaction.guild)} "
                        f"{interaction.user.mention} chọn "
                        f"**{'Tài' if choice == 'tai' else 'Xỉu'}**, đang lắc…"),
            view=None)
        await asyncio.sleep(1.5)
        dice = [random.randint(1, 6) for _ in range(3)]
        result = nk.settle_taixiu(user, bet["amount"], choice, dice)
        self._save(user)
        faces = " ".join("⚀⚁⚂⚃⚄⚅"[d - 1] for d in dice)
        side = {"tai": "Tài", "xiu": "Xỉu", "bao": "Bão (bộ ba)"}[result["side"]]
        text = (f"{faces} = **{sum(dice)} ({side})**\n"
                + (f"🎉 {interaction.user.mention} thắng, nhận "
                   f"**{result['payout']:,}** {self._gold(interaction.guild)}!"
                   if result["won"] else
                   f"💸 {interaction.user.mention} thua **{bet['amount']:,}** "
                   f"{self._gold(interaction.guild)}."))
        text += f"\nSố dư: **{nk.gold_of(user):,}** {self._gold(interaction.guild)}"
        await interaction.edit_original_response(
            embed=embed("🎲 Tài xỉu — kết quả", text), view=TaiXiuView(self))

    # -- Nối từ VN / EN ------------------------------------------------------
    @commands.hybrid_group(name="noitu", description="Chơi nối từ",
                           invoke_without_command=True)
    async def noitu(self, ctx):
        await ctx.send("`/noitu start` nối từ tiếng Việt, `/noitu english` "
                       "nối từ tiếng Anh, `/noitu stop` dừng, `/goiy <âm>` gợi ý.")

    @noitu.command(name="start", description="Bắt đầu ván nối từ tiếng Việt")
    async def noitu_start(self, ctx):
        await self._open_vn(ctx.channel)

    @noitu.command(name="english", description="Bắt đầu ván nối từ tiếng Anh")
    async def noitu_english(self, ctx):
        opening = nk.en_opening()
        self.store.put("games", str(ctx.channel.id), {
            "mode": "en", "waiting": opening[-1], "used": [opening],
            "last": None, "chain": 0})
        await ctx.send(f"🔤 English word chain starts: **{opening}**\n"
                       f"Next word must start with **{opening[-1]}**.")

    @noitu.command(name="stop", description="Dừng ván nối từ")
    async def noitu_stop(self, ctx):
        self.store.delete("games", str(ctx.channel.id))
        await ctx.send("Đã dừng ván nối từ.")

    @commands.hybrid_command(name="goiy", description="Gợi ý từ nối từ")
    async def goiy(self, ctx, syllable: str):
        word = noi_tu.suggest(syllable)
        await ctx.send(f"💡 Âm **{syllable}**: **{word}**" if word
                       else f"Âm **{syllable}** cụt đường rồi.")

    async def _open_vn(self, channel):
        opening = nk.vn_opening()
        self.store.put("games", str(channel.id), {
            "mode": "vn", "waiting": opening.split()[1], "used": [opening],
            "last": None, "chain": 0})
        await channel.send(
            f"🔤 Ván nối từ bắt đầu: **{opening}**\n"
            f"Nối tiếp âm **{opening.split()[1]}** đi nào. "
            f"Thắng ván nhận {nk.WIN_GOLD:,} {self._gold(channel.guild)}!")

    async def _win(self, message, word, mode):
        user = self._user(message.author.id)
        nk.add_gold(user, nk.WIN_GOLD)
        user["noitu_wins"] = int(user.get("noitu_wins", 0)) + 1
        self._save(user)
        await message.channel.send(
            f"🏆 {message.author.mention} thắng ván nối từ với **{word}**! "
            f"Nhận **{nk.WIN_GOLD:,}** {self._gold(message.guild)} "
            f"GoldCoinomy (số dư {nk.gold_of(user):,}).")
        # Tự mở ván mới ngay như Neko.
        if mode == "en":
            opening = nk.en_opening()
            self.store.put("games", str(message.channel.id), {
                "mode": "en", "waiting": opening[-1], "used": [opening],
                "last": None, "chain": 0})
            await message.channel.send(
                f"🔤 New game: **{opening}** — next starts with "
                f"**{opening[-1]}**.")
        else:
            await self._open_vn(message.channel)

    # -- Vua Tiếng Việt ------------------------------------------------------
    @commands.hybrid_command(name="vuatiengviet",
                             description="Chơi Vua Tiếng Việt 5 hiệp",
                             aliases=["vua"])
    async def vua_cmd(self, ctx):
        await self._start_vua(ctx.channel)

    async def _start_vua(self, channel):
        if channel.id in self._vua:
            return await channel.send("Ván Vua Tiếng Việt đang chạy rồi.")
        self._vua[channel.id] = {"round": 0, "scores": {}}
        await channel.send(embed=embed(
            "👑 Vua Tiếng Việt",
            f"{nk.VUA_ROUNDS} hiệp, mỗi hiệp 1 ảnh chữ xáo trộn. "
            "Gõ đáp án đúng nhanh nhất để ghi điểm. "
            f"Thắng hiệp +{nk.VUA_ROUND_GOLD:,} Gold, thắng chung cuộc "
            f"+{nk.VUA_WIN_GOLD:,} Gold!"))
        await self._vua_round(channel)

    async def _vua_round(self, channel):
        game = self._vua.get(channel.id)
        if not game:
            return
        game["round"] += 1
        if game["round"] > nk.VUA_ROUNDS:
            return await self._vua_finish(channel)
        answer = nk.vua_word()
        game["answer"] = answer
        game["deadline"] = asyncio.get_event_loop().time() + 60
        png = cards.render_vua_card(nk.scramble(answer), game["round"],
                                    nk.VUA_ROUNDS)
        await channel.send(
            file=discord.File(io.BytesIO(png), "vua.png"),
            embed=embed(f"👑 Hiệp {game['round']}/{nk.VUA_ROUNDS}",
                        "Chữ cái trên ảnh sắp xếp thành từ gì? "
                        "60 giây, gõ đáp án vào kênh!",
                        image="attachment://vua.png"))
        asyncio.create_task(self._vua_timeout(channel, game["round"]))

    async def _vua_timeout(self, channel, round_no):
        await asyncio.sleep(60)
        game = self._vua.get(channel.id)
        if game and game["round"] == round_no and game.get("answer"):
            await channel.send(f"⏰ Hết giờ! Đáp án là **{game['answer']}**.")
            game["answer"] = None
            await self._vua_round(channel)

    async def _vua_finish(self, channel):
        game = self._vua.pop(channel.id, {"scores": {}})
        scores = sorted(game["scores"].items(), key=lambda kv: kv[1],
                        reverse=True)
        lines, winner = [], None
        for uid, score in scores:
            member = channel.guild.get_member(uid)
            lines.append(f"{member.display_name if member else uid} — "
                         f"{score} điểm")
        if scores and (len(scores) == 1 or scores[0][1] > scores[1][1]):
            winner = scores[0][0]
            user = self._user(winner)
            nk.add_gold(user, nk.VUA_WIN_GOLD)
            user["vua_wins"] = int(user.get("vua_wins", 0)) + 1
            self._save(user)
            lines.append(f"\n🏆 <@{winner}> là Vua Tiếng Việt, nhận "
                         f"**{nk.VUA_WIN_GOLD:,}** {self._gold(channel.guild)}!")
        await channel.send(embed=embed("👑 Vua Tiếng Việt — kết quả",
                                       "\n".join(lines) or "Không ai ghi điểm."))

    # -- Chấm nước đi trong kênh ---------------------------------------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild:
            return
        content = message.content.strip()
        if content.lower() == "start!":
            return await self._start_vua(message.channel)
        # Vua Tiếng Việt: đáp án đúng 2 âm tiết.
        vua = self._vua.get(message.channel.id)
        if vua and vua.get("answer") \
                and noi_tu.normalize(content) == vua["answer"]:
            vua["answer"] = None
            uid = message.author.id
            vua["scores"][uid] = vua["scores"].get(uid, 0) + 1
            user = self._user(uid)
            nk.add_gold(user, nk.VUA_ROUND_GOLD)
            self._save(user)
            await message.add_reaction(
                self.emoji.get("check_nk", message.guild))
            await message.channel.send(
                f"🎉 {message.author.mention} đúng rồi! "
                f"+{nk.VUA_ROUND_GOLD:,} {self._gold(message.guild)} "
                f"(điểm: {vua['scores'][uid]})")
            return await self._vua_round(message.channel)
        # Nối từ VN/EN.
        doc = self.store.get("games", str(message.channel.id))
        if not doc:
            return
        game = {"waiting": doc["waiting"], "used": set(doc["used"]),
                "last": doc.get("last"), "chain": doc.get("chain", 0)}
        if doc["mode"] == "en":
            result = nk.en_move(game, content, message.author.id)
            word = content.strip().lower()
        else:
            result = nk.vn_move(game, content, message.author.id)
            word = noi_tu.normalize(content)
        if result == "ignore":
            return
        if result == "wrong":
            await message.add_reaction(self.emoji.get("no_nk", message.guild))
            return
        await message.add_reaction(self.emoji.get("check_nk", message.guild))
        if result == "win":
            return await self._win(message, word, doc["mode"])
        self.store.put("games", str(message.channel.id), {
            "mode": doc["mode"], "waiting": game["waiting"],
            "used": sorted(game["used"]), "last": game["last"],
            "chain": game["chain"]})
