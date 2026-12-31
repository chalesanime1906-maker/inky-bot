"""Đợt copy Neko phần game: Bài cào PvP + Tiến lên miền Nam
(bộ bài thật assets/cards), Wordle tiếng Việt, Hangman, Quiz
tranh nút, Boss thế giới, Baccarat/Lô 2 số/Keno.

Phòng/boss lưu store (copy_rooms/copy_boss) nên restart vẫn
chơi tiếp; tiền cược giữ ngay lúc vào phòng, chốt ván xóa
phòng trước khi trả thưởng chống trả đôi; nút DynamicItem
persistent. Board gọn 3-4 dòng + nút icon, tiền $.
"""
import asyncio
import io
import random
import re
import time
from pathlib import Path

import discord
from discord.ext import commands
from PIL import Image, ImageDraw

from . import copy_logic as cl, neko_logic as nk
from .cogs_gacha import ANIMAL, _animal_image, _gfont, _gradient, _pill
from .common import (BoardView, _btn_emoji, ack_interaction,
                     board_kwargs, extend_restart_deadline,
                     resolve_prefix_command, restart_notice_text)

PINK = discord.Color.from_rgb(244, 114, 182)
GOLD = discord.Color.from_rgb(250, 204, 21)
TEAL = discord.Color.from_rgb(45, 212, 191)
PURPLE = discord.Color.from_rgb(167, 139, 250)
GREY = discord.Color.from_rgb(148, 163, 184)
RED = discord.Color.from_rgb(244, 63, 94)
BLUE = discord.Color.from_rgb(56, 189, 248)
_CARDS = Path(__file__).parent / "assets" / "cards"
BET_MIN, BET_MAX = 10, 250_000


class CopyButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r"inky_cg:(?P<uid>[0-9]+):(?P<action>[a-z][a-z0-9]*)"
                          r":(?P<arg>[a-z0-9_-]*)"):
    def __init__(self, uid, action, label, style=None, emoji=None,
                 arg="", disabled=False):
        super().__init__(discord.ui.Button(
            label=label, emoji=_btn_emoji(emoji),
            style=style or discord.ButtonStyle.secondary,
            custom_id=f"inky_cg:{uid}:{action}:{arg}",
            disabled=disabled))
        self.uid, self.action, self.arg = int(uid), action, arg

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]), match["action"], item.label,
                   item.style, arg=match["arg"])

    async def callback(self, interaction):
        cog = interaction.client.get_cog("CopyGames")
        if cog:
            await cog.handle(interaction, self.uid, self.action,
                             self.arg)


class CopySelect(discord.ui.DynamicItem[discord.ui.Select],
                 template=r"inky_cgsel:(?P<uid>[0-9]+):(?P<kind>[a-z]+)"
                          r":(?P<arg>[a-z0-9_-]*)"):
    def __init__(self, uid, kind, placeholder, options, arg="",
                 max_values=1):
        super().__init__(discord.ui.Select(
            placeholder=placeholder, options=options,
            custom_id=f"inky_cgsel:{uid}:{kind}:{arg}",
            min_values=1, max_values=max_values))
        self.uid, self.kind, self.arg = int(uid), kind, arg

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["uid"]), match["kind"], item.placeholder,
                   item.options, arg=match["arg"],
                   max_values=item.max_values)

    async def callback(self, interaction):
        cog = interaction.client.get_cog("CopyGames")
        if cog:
            await cog.handle_select(interaction, self.uid, self.kind,
                                    self.arg, self.item.values)


COPY_DYNAMIC_ITEMS = (CopyButton, CopySelect)


def cards_image(hands, labels=None, w_card=104) -> bytes:
    """Dải lá bài thật: mỗi hand một hàng, nhãn trái tùy chọn."""
    h_card = int(w_card * 1.5)
    rows = max(1, len(hands))
    width = max(360, 130 + w_card * max((len(h) for h in hands),
                                        default=1) + 20)
    img = Image.new("RGB", (width, rows * (h_card + 16) + 16),
                    (76, 29, 149))
    d = ImageDraw.Draw(img)
    for r, hand in enumerate(hands):
        y = 16 + r * (h_card + 16)
        if labels and r < len(labels):
            d.text((14, y + h_card // 2 - 14), str(labels[r])[:10],
                   font=_gfont(26), fill=(255, 255, 255))
        for i, card in enumerate(hand):
            path = _CARDS / ("back.png" if card is None
                             else cl.card_asset(card))
            try:
                face = Image.open(path).convert("RGBA").resize(
                    (w_card, h_card))
            except Exception:
                face = Image.new("RGBA", (w_card, h_card),
                                 (255, 255, 255, 255))
            img.paste(face, (130 + i * (w_card + 6), y), face)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def wordle_image(guesses, answer) -> bytes:
    """Lưới ô Wordle PIL: 6 hàng x 5 ô, xanh đúng chỗ, vàng có
    trong từ, xám không có; hàng chưa đoán ô tối trống."""
    cell, gap, pad = 76, 10, 24
    w = pad * 2 + cell * 5 + gap * 4
    h = pad * 2 + cell * 6 + gap * 5
    img = _gradient(w, h, (49, 46, 129), (15, 23, 42))
    d = ImageDraw.Draw(img)
    colors = {"dung": (34, 197, 94), "co": (234, 179, 8),
              "sai": (100, 116, 139)}
    for row in range(6):
        guess = guesses[row] if row < len(guesses) else ""
        fb = cl.wordle_feedback(guess, answer) if guess else []
        for col in range(5):
            x = pad + col * (cell + gap)
            y = pad + row * (cell + gap)
            fill = colors[fb[col]] if guess else (30, 41, 59)
            d.rounded_rectangle([x, y, x + cell, y + cell], 14,
                                fill=fill,
                                outline=(148, 163, 184), width=2)
            if guess:
                ch = guess[col].upper()
                font = _gfont(44)
                box = d.textbbox((0, 0), ch, font=font)
                d.text((x + cell / 2 - (box[2] - box[0]) / 2 - box[0],
                        y + cell / 2 - (box[3] - box[1]) / 2 - box[1]),
                       ch, font=font, fill=(255, 255, 255))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def hangman_image(wrong: int, answer: str = "",
                  guessed=()) -> bytes:
    """Giá treo Hangman PIL theo số lần sai 0-6 + ô chữ LỚN dưới
    chân giá (chữ đã mở hiện rõ, chưa mở gạch chân), pill Sai x/6
    duy nhất trong ảnh — board text không lặp ô trống/Sai nữa."""
    wrong = max(0, min(6, int(wrong)))
    img = _gradient(760, 540, (76, 29, 149), (15, 23, 42))
    d = ImageDraw.Draw(img)
    wood, rope, body = (217, 164, 65), (226, 232, 240), (244, 114, 182)
    ox = 130  # giá treo lệch trái, chừa chỗ pill bên phải
    d.line([(70 + ox, 370), (250 + ox, 370)], fill=wood, width=14)
    d.line([(110 + ox, 370), (110 + ox, 50)], fill=wood, width=14)
    d.line([(110 + ox, 50), (330 + ox, 50)], fill=wood, width=14)
    d.line([(110 + ox, 110), (170 + ox, 50)], fill=wood, width=10)
    if wrong >= 1:  # dây
        d.line([(330 + ox, 50), (330 + ox, 105)], fill=rope, width=6)
    if wrong >= 2:  # đầu
        d.ellipse([295 + ox, 105, 365 + ox, 175],
                  outline=body, width=9)
        d.ellipse([318 + ox, 132, 326 + ox, 140], fill=body)
        d.ellipse([336 + ox, 132, 344 + ox, 140], fill=body)
        d.arc([315 + ox, 138, 347 + ox, 162], 20, 160,
              fill=body, width=5)
    if wrong >= 3:  # thân
        d.line([(330 + ox, 175), (330 + ox, 260)], fill=body,
               width=10)
    if wrong >= 4:  # tay trái
        d.line([(330 + ox, 205), (282 + ox, 245)], fill=body,
               width=9)
    if wrong >= 5:  # tay phải
        d.line([(330 + ox, 205), (378 + ox, 245)], fill=body,
               width=9)
    if wrong >= 6:  # hai chân
        d.line([(330 + ox, 260), (292 + ox, 322)], fill=body,
               width=9)
        d.line([(330 + ox, 260), (368 + ox, 322)], fill=body,
               width=9)
    _pill(d, 640, 90, f"Sai {wrong}/6", (255, 255, 255), size=34)
    if answer:
        guessed = set(guessed)
        slot, gap = 46, 10
        total = len(answer) * slot + (len(answer) - 1) * gap
        x = (760 - total) / 2
        y = 448
        for ch in answer:
            if ch == " ":
                x += slot + gap
                continue
            d.rounded_rectangle([x, y, x + slot, y + 58], 10,
                                fill=(30, 41, 59),
                                outline=(148, 163, 184), width=2)
            if ch in guessed:
                d.text((x + slot / 2, y + 29), ch.upper(),
                       font=_gfont(38), anchor="mm",
                       fill=(255, 255, 255))
            else:
                d.line([(x + 10, y + 44), (x + slot - 10, y + 44)],
                       fill=(244, 114, 182), width=5)
            x += slot + gap
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def ladder_image(chain, target, par=None) -> bytes:
    """Chuỗi ô Word Ladder kiểu video: mỗi hàng một từ, chữ vừa
    đổi tô vàng, hàng hiện tại viền hồng, đích ở cuối (xám chờ,
    xanh khi đã tới). Chuỗi dài rút gọn giữa bằng hàng ba chấm."""
    chain = [str(w).lower() for w in chain] or ["????"]
    target = str(target).lower()
    reached = chain[-1] == target
    rows = list(enumerate(chain))
    if len(rows) > 10:
        rows = rows[:3] + [None] + rows[-6:]
    cell, gap, row_h, pad = 92, 12, 106, 28
    tiles_w = cell * 4 + gap * 3
    width = 760
    height = pad * 2 + 76 + row_h * (len(rows) + (0 if reached else 1))
    img = _gradient(width, height, (49, 46, 129), (15, 23, 42))
    d = ImageDraw.Draw(img)
    head = f"{chain[0].upper()} → {target.upper()}"
    if par:
        head += f"  •  ngắn nhất {par} bước"
    _pill(d, width // 2, pad + 30, head, (255, 255, 255), size=36,
          max_w=width - 40)
    x0 = (width - tiles_w) // 2

    def draw_row(y, word, prev=None, state="done"):
        for col, ch in enumerate(word):
            x = x0 + col * (cell + gap)
            changed = prev is not None and prev[col] != ch
            if state == "target":
                fill, fg = (34, 197, 94), (255, 255, 255)
                outline, width_o = (187, 247, 208), 3
            elif state == "waiting":
                fill, fg = (30, 41, 59), (148, 163, 184)
                outline, width_o = (100, 116, 139), 3
            elif changed:
                fill, fg = (250, 204, 21), (15, 23, 42)
                outline, width_o = (254, 240, 138), 3
            else:
                fill, fg = (248, 250, 252), (15, 23, 42)
                outline, width_o = (203, 213, 225), 2
            if state == "current":
                outline, width_o = (244, 114, 182), 6
            d.rounded_rectangle([x, y, x + cell, y + cell], 16,
                                fill=fill, outline=outline,
                                width=width_o)
            d.text((x + cell / 2, y + cell / 2 + 2), ch.upper(),
                   font=_gfont(52), anchor="mm", fill=fg)

    y = pad + 76
    for item in rows:
        if item is None:
            d.text((width / 2, y + cell / 2), "• • •",
                   font=_gfont(44), anchor="mm",
                   fill=(203, 213, 225))
        else:
            idx, word = item
            prev = chain[idx - 1] if idx else None
            state = ("target" if reached and idx == len(chain) - 1
                     else "current" if idx == len(chain) - 1
                     else "done")
            draw_row(y, word, prev, state)
            if idx == 0:
                d.text((x0 - 18, y + cell / 2), "ĐẦU",
                       font=_gfont(26), anchor="rm",
                       fill=(203, 213, 225))
            if state == "current":
                d.text((x0 + tiles_w + 18, y + cell / 2),
                       "HIỆN TẠI", font=_gfont(26), anchor="lm",
                       fill=(244, 114, 182))
        y += row_h
    if not reached:
        draw_row(y, target, state="waiting")
        d.text((x0 - 18, y + cell / 2), "ĐÍCH", font=_gfont(26),
               anchor="rm", fill=(74, 222, 128))
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


class CopyGames(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.store = bot.store
        self.rng = random.Random()
        self._locks: dict[str, asyncio.Lock] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._boss_edit_at: dict[str, float] = {}

    async def cog_load(self):
        # Restart: nối lại timer phòng/boss đang dở từ store.
        # Lobby bài vắt restart còn tối thiểu 30s chờ người;
        # ván đang chơi (play) không gia hạn deadline lượt.
        for room in self.store.list_all("copy_rooms"):
            if room.get("phase") == "lobby" and \
                    extend_restart_deadline(
                        self.store, "copy_rooms", room,
                        round_seconds=300):
                fresh = self.store.get("copy_rooms", room["_id"]) \
                    or room
                view, _f = self.room_view(fresh)
                asyncio.create_task(
                    self._edit_room_msg(fresh, view))
            self._ensure_task(room["_id"])
        for boss in self.store.list_all("copy_boss"):
            self._ensure_task("boss:" + boss["_id"])
        # Kênh Đổi Chữ vô tận: restart xong kênh chưa có ván thì
        # tự mở ván mới, ván đang dở còn đường thì chơi tiếp,
        # ván đã cụt (kẹt từ trước khi có luật này) thì thay ván
        # mới luôn trong _ladder_reopen.
        for chan in self._ladder_endless_channels():
            asyncio.create_task(self._ladder_reopen(chan))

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
        return CopyButton(uid, action, label, style,
                          self.em(icon, guild) if icon else None,
                          arg, disabled)

    def _lock(self, key):
        return self._locks.setdefault(str(key), asyncio.Lock())

    def _ensure_task(self, key):
        task = self._tasks.get(key)
        if task is None or task.done():
            self._tasks[key] = asyncio.create_task(self._watch(key))

    async def _watch(self, key):
        """Timer phòng: hết hạn lobby hoàn cược, bài cào tự lật,
        tiến lên tự bỏ lượt/đánh lá thấp nhất, quiz tự chốt."""
        try:
            while True:
                await asyncio.sleep(4)
                if key.startswith("boss:"):
                    boss = self.store.get("copy_boss", key[5:])
                    if not boss:
                        return
                    if time.time() > float(boss.get("expires", 0)):
                        await self._boss_expire(key[5:])
                        return
                    continue
                room = self.store.get("copy_rooms", key)
                if not room:
                    return
                if room["kind"] == "wordladder" and \
                        room.get("endless"):
                    return  # ván vô tận không hết giờ
                now = time.time()
                if room.get("phase") == "lobby" \
                        and now > float(room.get("deadline", 0)):
                    await self._room_refund(key, "Phòng hết hạn chờ, "
                                            "đã hoàn cược.")
                    return
                if room["kind"] == "baicao" \
                        and room.get("phase") == "play" \
                        and now > float(room.get("deadline", 0)):
                    await self._baicao_settle(key)
                    return
                if room["kind"] == "tienlen" \
                        and room.get("phase") == "play" \
                        and now > float(room.get("deadline", 0)):
                    await self._tienlen_timeout(key)
                    continue
                if room["kind"] in ("wordle", "hangman", "quiz",
                                    "wordladder") \
                        and now > float(room.get("deadline", 0)):
                    await self._word_room_expire(key)
                    return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[inky] Timer copy room {key} lỗi: "
                  f"{type(exc).__name__}: {exc}")

    async def _edit_room_msg(self, room, view, file=None):
        channel = self.bot.get_channel(int(room["channel_id"]))
        if channel is None or not room.get("msg_id"):
            return
        try:
            msg = await channel.fetch_message(int(room["msg_id"]))
            await msg.edit(**board_kwargs(
                view, [file] if file else []))
        except Exception:
            pass

    def _pay(self, uid, amount):
        if amount:
            user = self.store.user(int(uid))
            nk.add_gold(user, int(amount))
            self.store.save_user(user)

    # -- Phòng bài chung -----------------------------------------------------
    def _room_key(self, channel_id):
        return f"cards:{channel_id}"

    def room_view(self, room, guild=None, note=""):
        kind = room["kind"]
        title = "Bài Cào" if kind == "baicao" else "Tiến Lên"
        players = room["players"]
        pot = room["bet"] * len(players)
        chan = room["channel_id"]
        if room["phase"] == "lobby":
            names = " • ".join(f"<@{p}>" for p in players)
            text = (f"# {self.em('yan18_cards', guild)} Phòng "
                    f"{title} • cược **{room['bet']:,} $**/người\n"
                    f"Người chơi ({len(players)}/"
                    f"{6 if kind == 'baicao' else 4}): {names}\n"
                    f"Quỹ **{pot:,} $** {self.gold(guild)} • "
                    + ("chờ thêm 1 người nữa mới bắt đầu được "
                       "(chờ tối đa 5 phút)."
                       if len(players) < 2 else
                       "chủ phòng bấm Bắt đầu nhé (chờ 5 phút).")
                    + (f"\n{restart_notice_text(room)}"
                       if restart_notice_text(room) else ""))
            rows = [[
                self._btn(0, "join", "Vào phòng", guild,
                          "yan18_cards", arg=chan,
                          style=discord.ButtonStyle.success),
                self._btn(room["host"], "start",
                          "Bắt đầu" if len(players) >= 2
                          else "Chờ thêm 1 người", guild,
                          "yan31_fire", arg=chan,
                          style=discord.ButtonStyle.primary,
                          disabled=len(players) < 2),
                self._btn(0, "leave", "Rời phòng", guild,
                          "yan22_flag", arg=chan),
            ]]
            return BoardView(timeout=None).set_board(
                text=text, accent=PURPLE, rows=rows), None
        if kind == "baicao":
            ready = room.get("ready", [])
            lines = [
                f"# {self.em('yan18_cards', guild)} Bài Cào • quỹ "
                f"**{pot:,} $** {self.gold(guild)}",
                " • ".join(
                    f"<@{p}>" + (" sẵn sàng" if p in ready else "")
                    for p in players),
                "Bấm Xem bài (chỉ mình thấy), đủ sẵn sàng tự lật; "
                "chủ phòng lật sớm được. Bù = 3 lá hình.",
            ]
            if note:
                lines.append(note)
            rows = [[
                self._btn(0, "seecards", "Xem bài", guild,
                          "yan27_hit", arg=chan,
                          style=discord.ButtonStyle.primary),
                self._btn(0, "ready", "Sẵn sàng", guild,
                          "yan10_tick", arg=chan,
                          style=discord.ButtonStyle.success),
                self._btn(room["host"], "reveal", "Lật bài", guild,
                          "yan31_fire", arg=chan),
            ]]
            return BoardView(timeout=None).set_board(
                text="\n".join(lines), accent=PURPLE, rows=rows), None
        # Tiến lên đang chơi
        turn_uid = players[room["turn"]] \
            if room.get("turn") is not None else None
        table = [tuple(c) for c in room.get("table", [])]
        counts = " • ".join(
            f"<@{p}> còn {len(room['hands'].get(str(p), []))} lá"
            + (" (về đích)" if p in room.get("finished", []) else "")
            for p in players)
        lines = [
            f"# {self.em('yan18_cards', guild)} Tiến Lên • quỹ "
            f"**{pot:,} $** {self.gold(guild)}",
            counts,
            (f"Lượt <@{turn_uid}> • bàn: "
             + (" ".join(cl.card_label(c) for c in table)
                if table else "trống, đánh bộ bất kỳ")
             + " • 60 giây/lượt"),
        ]
        if note:
            lines.append(note)
        rows = [[
            self._btn(0, "tlhand", "Bài của tôi + đánh", guild,
                      "yan27_hit", arg=chan,
                      style=discord.ButtonStyle.primary),
            self._btn(0, "tlpass", "Bỏ lượt", guild, "yan26_hand",
                      arg=chan),
            self._btn(0, "tlleave", "Bỏ ván", guild, "yan22_flag",
                      arg=chan, style=discord.ButtonStyle.danger),
        ]]
        file = discord.File(io.BytesIO(cards_image(
            [table] if table else [[None]], ["Bàn"])), "table.png")
        view = BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=PURPLE, rows=rows,
            image="table.png")
        return view, file

    async def _create_room(self, ctx, kind, bet):
        if bet < BET_MIN or bet > BET_MAX:
            return await ctx.send(
                f"Cược từ {BET_MIN:,} tới {BET_MAX:,} $ nhé.")
        key = self._room_key(ctx.channel.id)
        async with self._lock(key):
            if self.store.get("copy_rooms", key):
                return await ctx.send(
                    "Kênh này đang có phòng bài rồi, vào phòng đó "
                    "hoặc chờ ván xong nhé.")
            user = self.store.user(ctx.author.id)
            if nk.gold_of(user) < bet:
                return await ctx.send(
                    f"Không đủ $: cược **{bet:,} $**, cậu có "
                    f"**{nk.gold_of(user):,} $**.")
            nk.add_gold(user, -bet)
            self.store.save_user(user)
            room = {"kind": kind, "host": ctx.author.id,
                    "bet": bet, "players": [ctx.author.id],
                    "phase": "lobby", "opened_at": time.time(),
                    "channel_id": str(ctx.channel.id),
                    "deadline": time.time() + 300, "hands": {},
                    "ready": [], "table": [], "passed": [],
                    "finished": [], "turn": None, "msg_id": None}
            self.store.put("copy_rooms", key, room)
        view, _file = self.room_view(room, ctx.guild)
        msg = await ctx.send(view=view)
        room["msg_id"] = str(msg.id)
        self.store.put("copy_rooms", key, room)
        self._ensure_task(key)

    @commands.hybrid_command(
        name="baicao", description="Phòng Bài Cào PvP 2-6 người cược $")
    @discord.app_commands.describe(cuoc="Cược $ mỗi người")
    async def baicao_cmd(self, ctx, cuoc: int = 100):
        await self._create_room(ctx, "baicao", cuoc)

    @commands.hybrid_command(
        name="tienlen",
        description="Phòng Tiến Lên miền Nam 2-4 người cược $")
    @discord.app_commands.describe(cuoc="Cược $ mỗi người")
    async def tienlen_cmd(self, ctx, cuoc: int = 100):
        await self._create_room(ctx, "tienlen", cuoc)

    async def _room_refund(self, key, note):
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if not room:
                return
            self.store.delete("copy_rooms", key)
            for uid in room["players"]:
                self._pay(uid, room["bet"])
        view = BoardView(timeout=None).set_board(
            text=f"# {self.em('yan18_cards')} Phòng bài\n{note}",
            accent=GREY)
        await self._edit_room_msg(room, view)

    def _deal(self, room):
        deck = cl.new_deck(self.rng)
        per = 3 if room["kind"] == "baicao" else 13
        room["hands"] = {}
        for uid in room["players"]:
            hand = sorted(deck[:per])
            deck = deck[per:]
            room["hands"][str(uid)] = [list(c) for c in hand]
        room["phase"] = "play"
        room["ready"] = []
        room["table"] = []
        room["passed"] = []
        room["finished"] = []
        if room["kind"] == "baicao":
            room["deadline"] = time.time() + 90
            room["turn"] = None
        else:
            # Người có 3 bích đi trước; không ai có thì chủ phòng.
            room["turn"] = 0
            for i, uid in enumerate(room["players"]):
                if [3, 0] in room["hands"][str(uid)]:
                    room["turn"] = i
                    break
            room["deadline"] = time.time() + 60
            room["table_owner"] = None

    async def _baicao_settle(self, key):
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if not room or room.get("phase") != "play":
                return
            self.store.delete("copy_rooms", key)
        players = room["players"]
        pot = room["bet"] * len(players)
        scores = {uid: cl.baicao_points(
            [tuple(c) for c in room["hands"][str(uid)]])
            for uid in players}
        best = max(scores.values())
        winners = [u for u in players if scores[u] == best]
        prize_each = int(pot * 0.95) // len(winners)
        for uid in winners:
            self._pay(uid, prize_each)
        hands = [[tuple(c) for c in room["hands"][str(u)]]
                 for u in players]
        labels = [f"{scores[u]:g}đ" for u in players]
        lines = [
            f"# {self.em('yan21_trophy')} Bài Cào kết quả • quỹ "
            f"**{pot:,} $**",
            " • ".join(f"<@{u}> {scores[u]:g} điểm"
                       + (" BÙ" if scores[u] == 10.5 else "")
                       for u in players),
            "Thắng: " + " • ".join(f"<@{u}>" for u in winners)
            + f" nhận **{prize_each:,} $**/người.",
        ]
        view = BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD, image="table.png")
        file = discord.File(io.BytesIO(cards_image(hands, labels)),
                            "table.png")
        await self._edit_room_msg(room, view, file)

    def _tienlen_next(self, room, start):
        """Chỉ số người chơi tiếp theo còn bài + chưa bỏ vòng này."""
        players = room["players"]
        for step in range(1, len(players) + 1):
            idx = (start + step) % len(players)
            uid = players[idx]
            if uid in room["finished"]:
                continue
            if not room["hands"].get(str(uid)):
                continue
            if uid in room["passed"] and room.get("table"):
                continue
            return idx
        return None

    async def _tienlen_finish_check(self, key, room):
        """Còn <=1 người có bài thì chốt. Trả True nếu đã chốt."""
        active = [u for u in room["players"]
                  if room["hands"].get(str(u))]
        if len(active) > 1:
            return False
        self.store.delete("copy_rooms", key)
        pot = room["bet"] * len(room["players"])
        order = room.get("finished", []) + active
        winner = order[0] if order else room["host"]
        prize = int(pot * 0.95)
        self._pay(winner, prize)
        lines = [
            f"# {self.em('yan21_trophy')} Tiến Lên kết quả",
            "Thứ tự về đích: " + " → ".join(f"<@{u}>" for u in order),
            f"<@{winner}> thắng nhận **{prize:,} $** "
            f"(quỹ {pot:,} $).",
        ]
        view = BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=GOLD)
        await self._edit_room_msg(room, view)
        return True

    async def _tienlen_after_move(self, key, room, note=""):
        if await self._tienlen_finish_check(key, room):
            return
        players = room["players"]
        # Mọi người khác đã bỏ lượt -> chủ bàn đánh vòng mới.
        owner = room.get("table_owner")
        others = [u for u in players
                  if u != owner and u not in room["finished"]
                  and room["hands"].get(str(u))]
        if room.get("table") and others and all(
                u in room["passed"] for u in others):
            room["table"] = []
            room["passed"] = []
            if owner in players and room["hands"].get(str(owner)):
                room["turn"] = players.index(owner)
            else:
                room["turn"] = self._tienlen_next(
                    room, players.index(owner) if owner in players
                    else 0)
            room["table_owner"] = None
            note = (note + " Vòng mới, đánh bộ bất kỳ.").strip()
        room["deadline"] = time.time() + 60
        self.store.put("copy_rooms", key, room)
        view, file = self.room_view(room, None, note)
        await self._edit_room_msg(room, view, file)

    async def _tienlen_timeout(self, key):
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if not room or room.get("phase") != "play":
                return
            players = room["players"]
            uid = players[room["turn"]]
            hand = [tuple(c) for c in room["hands"][str(uid)]]
            if room.get("table"):
                if uid not in room["passed"]:
                    room["passed"].append(uid)
                room["turn"] = self._tienlen_next(room, room["turn"])
                note = f"<@{uid}> hết giờ, tự bỏ lượt."
            else:
                card = min(hand)
                hand.remove(card)
                room["hands"][str(uid)] = [list(c) for c in hand]
                room["table"] = [list(card)]
                room["table_owner"] = uid
                room["passed"] = []
                if not hand and uid not in room["finished"]:
                    room["finished"].append(uid)
                room["turn"] = self._tienlen_next(room, room["turn"])
                note = (f"<@{uid}> hết giờ, tự đánh "
                        f"{cl.card_label(card)}.")
            await self._tienlen_after_move(key, room, note)

    # -- Wordle / Hangman / Quiz ---------------------------------------------
    def _word_key(self, kind, channel_id):
        return f"{kind}:{channel_id}"

    def ladder_view(self, room, guild=None, note="",
                    finished=False):
        chain = room.get("chain") or [room["start"]]
        lines = [
            f"# {self.em('yan31_sparkles', guild)} Đổi Chữ • "
            f"**{room['start'].upper()} → "
            f"{room['target'].upper()}**",
        ]
        # Board chỉ giữ tiêu đề + note sự kiện + ảnh (Kou xoá
        # dòng bước/par/vô tận/hết giờ, luật nằm trong Chi tiết).
        if note:
            lines.append(note)
        rows = [] if finished else [[
            self._btn(0, "wlhelp", "Chi tiết", guild,
                      "yan36_open_book", arg=room["channel_id"]),
        ]]
        png = ladder_image(chain, room["target"], room["par"])
        view = BoardView(timeout=None).set_board(
            text="\n".join(lines),
            accent=GOLD if finished else BLUE, rows=rows,
            image="wordladder.png")
        return view, discord.File(io.BytesIO(png),
                                  "wordladder.png")

    def word_view(self, room, guild=None, note=""):
        kind = room["kind"]
        chan = room["channel_id"]
        if kind == "wordladder":
            return self.ladder_view(room, guild, note)
        if kind == "wordle":
            lines = [f"# {self.em('yan31_sparkles', guild)} Wordle "
                     "Tiếng Việt • từ 5 chữ không dấu"]
            lines.append(
                f"Còn {6 - len(room.get('guesses', []))}/6 lượt • "
                "đoán: `iywordle <từ 5 chữ>`\n"
                f"{self.em('yan10_tick', guild)} ô xanh đúng chỗ • "
                f"{self.em('yan31_sparkles', guild)} ô vàng có "
                f"trong từ • {self.em('yan10_cross', guild)} "
                "ô xám không có. "
                "Thắng nhận 1,000 $ + thưởng ít lượt.")
        elif kind == "hangman":
            guessed = set(room.get("letters", []))
            lines = [
                f"# {self.em('yan31_sparkles', guild)} Hangman",
                f"Đã đoán: "
                f"{', '.join(sorted(guessed)) or 'chưa'} • đoán "
                "chữ/cả cụm: `iyhangman <chữ>`. Thắng nhận 800 $.",
            ]
        else:  # quiz
            q = cl.QUIZ_QUESTIONS[room["qidx"]]
            lines = [
                f"# {self.em('yan31_sparkles', guild)} Quiz "
                f"{q[3]} • thưởng 500 $",
                f"**{q[0]}**",
                "Bấm đáp án nhanh nhất đúng nhận thưởng; sai bị "
                "khóa câu này. 30 giây.",
            ]
            rows = [[
                self._btn(0, "quizans", f"{chr(65 + i)}. {opt}"[:40],
                          guild, "yan31_star",
                          arg=f"{chan}_{i}",
                          style=discord.ButtonStyle.primary)
                for i, opt in enumerate(q[1][:2])],
                [self._btn(0, "quizans", f"{chr(65 + i)}. {opt}"[:40],
                           guild, "yan31_star",
                           arg=f"{chan}_{i}",
                           style=discord.ButtonStyle.primary)
                 for i, opt in enumerate(q[1][2:], start=2)]]
            if note:
                lines.append(note)
            return BoardView(timeout=None).set_board(
                text="\n".join(lines), accent=BLUE, rows=rows), None
        if note:
            lines.append(note)
        if kind == "wordle":
            png = wordle_image(room.get("guesses", []),
                               room["answer"])
            fname = "wordle.png"
        else:
            png = hangman_image(room.get("wrong", 0),
                                room["answer"],
                                room.get("letters", []))
            fname = "hangman.png"
        view = BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=BLUE, image=fname)
        return view, discord.File(io.BytesIO(png), fname)

    async def _start_word_room(self, ctx, kind):
        key = self._word_key(kind, ctx.channel.id)
        async with self._lock(key):
            existing = self.store.get("copy_rooms", key)
            if existing and kind != "wordladder":
                return await ctx.send(
                    f"Kênh đang có ván {kind} rồi, chơi tiếp ván đó "
                    "nhé.")
            if existing:  # Đổi Chữ: gõ lại lệnh là xem ván đang chạy
                room = existing
                view, file = self.word_view(room, ctx.guild)
                msg = await ctx.send(view=view, file=file)
                room["msg_id"] = str(msg.id)
                self.store.put("copy_rooms", key, room)
                self._ensure_task(key)
                return
            room = {"kind": kind, "channel_id": str(ctx.channel.id),
                    "host": ctx.author.id, "phase": "play",
                    "guesses": [], "letters": [], "wrong": 0,
                    "locked": [], "msg_id": None}
            if kind == "wordle":
                room["answer"] = self.rng.choice(cl.WORDLE_WORDS)
                room["deadline"] = time.time() + 600
            elif kind == "wordladder":
                start, target, par = cl.ladder_new_puzzle(self.rng)
                endless = self._ladder_is_endless(ctx.channel.id)
                room.update(start=start, target=target, par=par,
                            chain=[start],
                            last_author=None, last_at=0,
                            endless=endless,
                            deadline=None if endless
                            else time.time() + 600)
            elif kind == "hangman":
                room["answer"] = self.rng.choice(cl.HANGMAN_WORDS)
                room["deadline"] = time.time() + 600
            else:
                room["qidx"] = self.rng.randrange(
                    len(cl.QUIZ_QUESTIONS))
                room["deadline"] = time.time() + 30
            self.store.put("copy_rooms", key, room)
        view, file = self.word_view(room, ctx.guild)
        msg = await ctx.send(view=view, file=file) if file else \
            await ctx.send(view=view)
        room["msg_id"] = str(msg.id)
        self.store.put("copy_rooms", key, room)
        self._ensure_task(key)

    @commands.hybrid_command(
        name="wordle", description="Wordle tiếng Việt 5 chữ không dấu",
        aliases=["doanchu5"])
    @discord.app_commands.describe(
        tu="Từ đoán 5 chữ không dấu (bỏ trống mở ván)")
    async def wordle_cmd(self, ctx, tu: str = ""):
        key = self._word_key("wordle", ctx.channel.id)
        if not tu:
            return await self._start_word_room(ctx, "wordle")
        guess = cl.strip_diacritics(tu.strip())
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if not room:
                return await ctx.send(
                    "Chưa có ván Wordle. Gõ `iywordle` mở ván nhé.")
            if len(guess) != 5 or not guess.isalpha():
                return await ctx.send(
                    "Đoán từ đúng 5 chữ cái không dấu, vd "
                    "`iywordle thanh`.")
            if guess in room["guesses"]:
                return await ctx.send("Từ này đoán rồi, đổi từ khác.")
            room["guesses"].append(guess)
            if guess == room["answer"]:
                self.store.delete("copy_rooms", key)
                reward = 1000 + (6 - len(room["guesses"])) * 100
                self._pay(ctx.author.id, reward)
                view = BoardView(timeout=None).set_board(
                    text=(f"# {self.em('yan21_trophy', ctx.guild)} "
                          f"Wordle thắng!\n{ctx.author.mention} "
                          f"đoán đúng **{guess.upper()}** sau "
                          f"{len(room['guesses'])} lượt, nhận "
                          f"**{reward:,} $**."),
                    accent=GOLD, image="wordle.png")
                await self._edit_room_msg(room, view, discord.File(
                    io.BytesIO(wordle_image(room["guesses"],
                                            room["answer"])),
                    "wordle.png"))
                return await ctx.send(
                    f"Đúng rồi! Nhận **{reward:,} $**.")
            if len(room["guesses"]) >= 6:
                self.store.delete("copy_rooms", key)
                view = BoardView(timeout=None).set_board(
                    text=(f"# {self.em('yan10_cross', ctx.guild)} "
                          f"Wordle thua\nHết 6 lượt, đáp án là "
                          f"**{room['answer'].upper()}**."),
                    accent=GREY, image="wordle.png")
                await self._edit_room_msg(room, view, discord.File(
                    io.BytesIO(wordle_image(room["guesses"],
                                            room["answer"])),
                    "wordle.png"))
                return await ctx.send(
                    f"Hết lượt, đáp án **{room['answer'].upper()}**.")
            self.store.put("copy_rooms", key, room)
            view, file = self.word_view(room, ctx.guild)
        await self._edit_room_msg(room, view, file)

    @commands.hybrid_command(
        name="hangman", description="Hangman đoán chữ tiếng Việt",
        aliases=["treoco"])
    @discord.app_commands.describe(
        chu="Chữ cái hoặc cả cụm đoán (bỏ trống mở ván)")
    async def hangman_cmd(self, ctx, *, chu: str = ""):
        key = self._word_key("hangman", ctx.channel.id)
        if not chu:
            return await self._start_word_room(ctx, "hangman")
        guess = cl.strip_diacritics(chu.strip())
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if not room:
                return await ctx.send(
                    "Chưa có ván Hangman. Gõ `iyhangman` mở ván nhé.")
            answer = room["answer"]
            if len(guess) > 1:
                if guess == answer:
                    self.store.delete("copy_rooms", key)
                    self._pay(ctx.author.id, 800)
                    view = BoardView(timeout=None).set_board(
                        text=(f"# {self.em('yan21_trophy', ctx.guild)} "
                              f"Hangman thắng!\n{ctx.author.mention} "
                              f"đoán đúng **{answer.upper()}**, "
                              "nhận **800 $**."), accent=GOLD,
                        image="hangman.png")
                    await self._edit_room_msg(room, view, discord.File(
                        io.BytesIO(hangman_image(
                            room.get("wrong", 0), answer,
                            set(answer))), "hangman.png"))
                    return await ctx.send("Đúng cả cụm! Nhận **800 $**.")
                room["wrong"] = int(room.get("wrong", 0)) + 1
                note = f"Đoán cả cụm sai (+1 lỗi)."
            else:
                if guess in room["letters"]:
                    return await ctx.send("Chữ này đoán rồi.")
                room["letters"].append(guess)
                if guess in answer:
                    note = f"Có chữ **{guess.upper()}**!"
                else:
                    room["wrong"] = int(room.get("wrong", 0)) + 1
                    note = f"Không có chữ **{guess.upper()}**."
            revealed = all(ch == " " or ch in room["letters"]
                           for ch in answer)
            if revealed:
                self.store.delete("copy_rooms", key)
                self._pay(ctx.author.id, 800)
                view = BoardView(timeout=None).set_board(
                    text=(f"# {self.em('yan21_trophy', ctx.guild)} "
                          f"Hangman thắng!\n{ctx.author.mention} "
                          f"mở hết **{answer.upper()}**, nhận "
                          "**800 $**."), accent=GOLD,
                    image="hangman.png")
                await self._edit_room_msg(room, view, discord.File(
                    io.BytesIO(hangman_image(
                        room.get("wrong", 0), answer,
                        set(answer))), "hangman.png"))
                return await ctx.send("Mở hết chữ! Nhận **800 $**.")
            if int(room["wrong"]) >= 6:
                self.store.delete("copy_rooms", key)
                view = BoardView(timeout=None).set_board(
                    text=(f"# {self.em('yan10_cross', ctx.guild)} "
                          f"Hangman thua\nSai 6 lần, đáp án là "
                          f"**{answer.upper()}**."), accent=GREY,
                    image="hangman.png")
                await self._edit_room_msg(room, view, discord.File(
                    io.BytesIO(hangman_image(
                        6, answer, room.get("letters", []))),
                    "hangman.png"))
                return await ctx.send(
                    f"Sai 6 lần, đáp án **{answer.upper()}**.")
            self.store.put("copy_rooms", key, room)
            view, file = self.word_view(room, ctx.guild, note)
        await self._edit_room_msg(room, view, file)

    @commands.hybrid_command(
        name="quiz", description="Quiz tranh nút, đúng nhanh nhất 500 $",
        aliases=["dovui"])
    async def quiz_cmd(self, ctx):
        await self._start_word_room(ctx, "quiz")

    # -- Đổi Chữ vô tận (kênh riêng) --------------------------------------
    def _ladder_endless_channels(self):
        meta = self.store.get("copy_meta", "ladder_endless") or {}
        return [str(c) for c in meta.get("channels", [])]

    def _ladder_is_endless(self, channel_id):
        return str(channel_id) in self._ladder_endless_channels()

    def _ladder_set_endless(self, channel_id, on):
        channels = set(self._ladder_endless_channels())
        if on:
            channels.add(str(channel_id))
        else:
            channels.discard(str(channel_id))
        self.store.put("copy_meta", "ladder_endless",
                       {"channels": sorted(channels)})

    @staticmethod
    def _ladder_can_toggle(author):
        perms = getattr(author, "guild_permissions", None)
        return author.id == nk.BOT_OWNER_ID or bool(
            perms and perms.manage_messages)

    def ladder_owns_bare(self, channel_id, content):
        """Kênh vô tận đang có ván: từ trần 4 chữ thuộc Đổi Chữ,
        nối từ không chấm trùng."""
        return bool(re.fullmatch(r"[a-z]{4}",
                                 (content or "").strip().lower())) \
            and self._ladder_is_endless(channel_id) \
            and bool(self.store.get(
                "copy_rooms",
                self._word_key("wordladder", channel_id)))

    async def _open_ladder_round(self, channel, guild, host_id,
                                 endless=True):
        """Mở ván Đổi Chữ mới trong kênh; đã có ván thì thôi."""
        key = self._word_key("wordladder", channel.id)
        async with self._lock(key):
            if self.store.get("copy_rooms", key):
                return None
            start, target, par = cl.ladder_new_puzzle(self.rng)
            room = {"kind": "wordladder",
                    "channel_id": str(channel.id),
                    "host": host_id, "phase": "play",
                    "guesses": [], "letters": [], "wrong": 0,
                    "locked": [], "msg_id": None,
                    "start": start, "target": target, "par": par,
                    "chain": [start],
                    "last_author": None, "last_at": 0,
                    "endless": endless,
                    "deadline": None if endless
                    else time.time() + 600}
            self.store.put("copy_rooms", key, room)
        view, file = self.ladder_view(room, guild)
        msg = await channel.send(view=view, file=file)
        async with self._lock(key):
            fresh = self.store.get("copy_rooms", key)
            if fresh and fresh.get("start") == room["start"] \
                    and fresh.get("target") == room["target"]:
                fresh["msg_id"] = str(msg.id)
                self.store.put("copy_rooms", key, fresh)
                room = fresh
        if not endless:
            self._ensure_task(key)
        return room

    async def _ladder_dead_close(self, channel, guild, room,
                                 respond=None, mover=None,
                                 reward=0):
        """Chốt ván cụt đường (phòng đã xóa khỏi store trước khi
        gọi): sửa board cũ thành board kết thúc, báo một câu,
        kênh vô tận thì sang ván mới ngay."""
        chain = room["chain"]
        last, target = chain[-1].upper(), room["target"].upper()
        chain_text = " → ".join(w.upper() for w in chain)
        if mover is not None:
            note = (f"{mover.mention} đi **{last}**"
                    + (f" (+{reward:,} $)" if reward else "")
                    + f" nhưng cụt đường, không còn lối tới "
                      f"**{target}** mà không dùng lại từ cũ.\n"
                      f"{chain_text}")
            text = (self.rng.choice(cl.LADDER_DEAD_LINES).format(
                        mention=mover.mention)
                    + f" **{last}** cụt đường rồi, không còn lối "
                    f"tới **{target}** mà không dùng lại từ cũ "
                    "nên ván này chốt tại đây.")
        else:
            note = (f"Cụt đường ở **{last}**, không còn lối tới "
                    f"**{target}** mà không dùng lại từ cũ.\n"
                    f"{chain_text}")
            text = (f"Ván cũ cụt đường ở **{last}**, không còn "
                    f"lối tới **{target}** mà không dùng lại từ "
                    "cũ nên chốt ván này.")
        view, file = self.ladder_view(room, guild, note,
                                      finished=True)
        await self._edit_room_msg(room, view, file)
        text += (" Ván mới lên luôn đây." if room.get("endless")
                 else " Gõ `iydoichu` mở ván mới nhé.")
        if respond is not None:
            await respond(text)
        elif channel is not None:
            await channel.send(text)
        if room.get("endless"):
            await self._ladder_next(channel, guild)

    async def _ladder_reopen(self, channel_id):
        """Restart: kênh vô tận chưa có ván thì tự mở lại, ván
        đang dở đã cụt đường thì chốt và thay ván mới, ván còn
        đường thì để chơi tiếp."""
        try:
            channel = self.bot.get_channel(int(channel_id))
            if channel is None:
                channel = await self.bot.fetch_channel(
                    int(channel_id))
        except Exception:
            return  # kênh đã xóa/không vào được: bỏ qua
        guild = getattr(channel, "guild", None)
        key = self._word_key("wordladder", channel_id)
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if room and not cl.ladder_dead_end(
                    room["chain"], room["target"]):
                return  # ván còn đường, chơi tiếp
            if room:
                self.store.delete("copy_rooms", key)
            else:
                room = None
        if room:
            await self._ladder_dead_close(channel, guild, room)
            return
        host = self.bot.user.id if getattr(self.bot, "user",
                                           None) else 0
        await self._open_ladder_round(channel, guild, host, True)

    async def _ladder_next(self, channel, guild):
        """Ván vô tận vừa chốt: tự sang ván mới ngay."""
        if channel is None or not self._ladder_is_endless(
                channel.id):
            return None
        host = self.bot.user.id if getattr(self.bot, "user",
                                           None) else 0
        return await self._open_ladder_round(channel, guild, host,
                                             True)

    async def _ladder_toggle(self, ctx):
        if not ctx.guild or not self._ladder_can_toggle(ctx.author):
            return await ctx.send(
                "Chỉ quản trị (quyền quản lý tin nhắn) mới bật/tắt "
                "Đổi Chữ vô tận cho kênh được.")
        chan = str(ctx.channel.id)
        on = not self._ladder_is_endless(chan)
        self._ladder_set_endless(chan, on)
        key = self._word_key("wordladder", chan)
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if room:
                room["endless"] = on
                room["deadline"] = None if on \
                    else time.time() + 600
                self.store.put("copy_rooms", key, room)
        if on:
            await ctx.send(
                "Đã bật Đổi Chữ **vô tận** cho kênh này: gõ thẳng "
                "từ 4 chữ để đi, không hết giờ, có người về đích "
                "là tự sang ván mới. Tắt bằng `iydoichu votan`.")
            if room:
                view, file = self.ladder_view(room, ctx.guild)
                await self._edit_room_msg(room, view, file)
            else:
                await self._open_ladder_round(
                    ctx.channel, ctx.guild, ctx.author.id, True)
        else:
            await ctx.send(
                "Đã tắt Đổi Chữ vô tận cho kênh này. Ván hiện tại "
                "(nếu có) chơi nốt theo luật thường, hết giờ sau "
                "10 phút và về đích không tự sang ván mới.")
            if room:
                view, file = self.ladder_view(room, ctx.guild)
                await self._edit_room_msg(room, view, file)
                self._ensure_task(key)

    async def _ladder_move(self, channel, guild, author, word,
                           respond, bare=False, on_correct=None,
                           on_invalid=None):
        """Một nước Đổi Chữ, dùng chung lệnh và từ trần kênh
        vô tận. respond(text, delete_after=None) trả lời người
        chơi; on_correct() chạy khi đi đúng chưa về đích ở chế
        độ từ trần (thả tick thay vì nhắn); on_invalid() chạy
        khi từ trần sai (thả dấu X như nối từ, không nhắn)."""
        key = self._word_key("wordladder", channel.id)
        # Ván kẹt cụt từ trước (chưa qua restart để thay): người
        # đi tiếp kích hoạt chốt ván + sang ván mới thay vì ăn X.
        async with self._lock(key):
            stale = self.store.get("copy_rooms", key)
            if stale and cl.ladder_dead_end(
                    stale["chain"], stale["target"]):
                self.store.delete("copy_rooms", key)
            else:
                stale = None
        if stale:
            await self._ladder_dead_close(
                channel, guild, stale, respond=respond)
            return
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if not room:
                if not bare:
                    await respond(
                        "Chưa có ván Đổi Chữ. Gõ `iydoichu` mở "
                        "ván nhé.")
                return
            chain = room["chain"]
            code = cl.ladder_validate(
                chain[-1], word, chain, author.id,
                room.get("last_author"), room.get("last_at", 0))
            if code != "ok":
                reasons = {
                    "format": "Đi bằng từ đúng 4 chữ cái tiếng "
                              "Anh, vd `iydoichu line`.",
                    "used": f"**{word.upper()}** đã dùng trong "
                            "ván này rồi, đổi từ khác nhé.",
                    "change": f"Chỉ đổi đúng 1 chữ cái so với "
                              f"**{chain[-1].upper()}** thôi, "
                              f"**{word.upper()}** đổi hơn 1 chữ.",
                    "unknown": f"Không có từ **{word.upper()}** "
                               "trong kho từ của bot.",
                }
                if code == "self":
                    # Đếm ngược trực tiếp bằng timestamp tương
                    # đối của Discord; tin tự xóa khi hết chờ
                    # (kênh riêng) cho đỡ rối kênh.
                    ready = float(room.get("last_at", 0)) \
                        + cl.LADDER_SELF_WAIT
                    remaining = max(1, int(ready - time.time())
                                    + 1)
                    await respond(
                        "Cậu vừa đi bước trước rồi, đợi người "
                        "khác đi đã — vắng người thì đi tiếp "
                        f"được <t:{int(ready)}:R>.",
                        delete_after=remaining if bare else None)
                elif bare and on_invalid:
                    # Kênh riêng: sai chỉ thả dấu X như nối từ,
                    # không nhắn lý do cho đỡ rối kênh.
                    await on_invalid()
                else:
                    await respond(reasons[code])
                return
            chain.append(word)
            room["last_author"] = author.id
            room["last_at"] = time.time()
            steps = len(chain) - 1
            reward = cl.ladder_step_reward(room["par"], steps)
            finished = word == room["target"]
            # Đi vào ngõ cụt (không còn đường tới đích mà không
            # dùng lại từ cũ) thì chốt ván luôn, khỏi kẹt kênh.
            dead = not finished and cl.ladder_dead_end(
                chain, room["target"])
            total = reward
            if finished or dead:
                # Xóa phòng trước khi trả thưởng chống trả đôi.
                self.store.delete("copy_rooms", key)
                if finished:
                    total = reward + cl.ladder_finish_bonus(
                        room["par"], steps)
            else:
                self.store.put("copy_rooms", key, room)
            # Trả thưởng + ghi rank Đổi Chữ trong một lần lưu user;
            # DM/không guild thì record tự bỏ qua, không lỗi.
            user = self.store.user(int(author.id))
            if total:
                nk.add_gold(user, int(total))
            nk.record_ladder_move(
                user, guild_id=getattr(guild, "id", None),
                won=finished)
            self.store.save_user(user)
        if finished:
            chain_text = " → ".join(w.upper() for w in chain)
            view, file = self.ladder_view(
                room, guild,
                note=(f"{self.em('yan21_trophy', guild)} "
                      f"{author.mention} chốt đích "
                      f"**{word.upper()}** sau **{steps} bước** "
                      f"(ngắn nhất {room['par']}), ẵm trọn "
                      f"**{total:,} $**!\n{chain_text}"),
                finished=True)
            await self._edit_room_msg(room, view, file)
            await respond(
                f"Chốt đích **{word.upper()}**! "
                f"{author.mention} khép ván sau {steps} bước, "
                f"nhận **{total:,} $**."
                + (" Ván mới lên luôn đây."
                   if room.get("endless") else ""))
            if room.get("endless"):
                await self._ladder_next(channel, guild)
            return
        if dead:
            await self._ladder_dead_close(
                channel, guild, room, respond=respond,
                mover=author, reward=reward)
            return
        note = (f"{author.mention} đi **{word.upper()}**"
                + (f" (+{reward:,} $)" if reward else
                   " (hết trần thưởng bước)"))
        view, file = self.ladder_view(room, guild, note)
        await self._edit_room_msg(room, view, file)
        if bare:
            if on_correct:
                await on_correct()
        else:
            await respond(
                f"{self.em('yan10_tick', guild)} "
                f"**{word.upper()}**"
                + (f" +{reward:,} $" if reward else ""))

    @commands.Cog.listener()
    async def on_message(self, message):
        # Kênh riêng vô tận: gõ thẳng từ 4 chữ là một nước đi.
        if message.author.bot or not message.guild:
            return
        word = message.content.strip().lower()
        if not re.fullmatch(r"[a-z]{4}", word):
            return
        if resolve_prefix_command(
                word, getattr(self.bot, "all_commands", None)):
            return  # lệnh dính kiểu iyme, không phải nước đi
        if not self._ladder_is_endless(message.channel.id):
            return
        if not self.store.get(
                "copy_rooms",
                self._word_key("wordladder", message.channel.id)):
            # Kênh vô tận mà ván trống (vd vừa restart): tự mở
            # ván, từ này chưa tính là nước đi.
            await self._ladder_next(message.channel,
                                    message.guild)
            return

        async def respond(text, delete_after=None):
            await message.reply(text, mention_author=False,
                                delete_after=delete_after)

        async def react(name):
            mark = self.em(name, message.guild)
            if mark.startswith("<"):
                try:
                    await message.add_reaction(
                        discord.PartialEmoji.from_str(mark))
                except Exception:
                    pass

        async def on_correct():
            await react("yan10_tick")

        async def on_invalid():
            # Sai ở kênh riêng: dấu X như nối từ, không nhắn.
            await react("yan10_cross")

        await self._ladder_move(
            message.channel, message.guild, message.author, word,
            respond, bare=True, on_correct=on_correct,
            on_invalid=on_invalid)

    @commands.hybrid_command(
        name="wordladder",
        description="Đổi Chữ: nối từ tiếng Anh 4 chữ, mỗi bước "
                    "đổi đúng 1 chữ cái tới từ đích",
        aliases=["doichu", "noichu"])
    @discord.app_commands.describe(
        tu="Từ 4 chữ cái cho bước tiếp theo (bỏ trống mở/xem "
           "ván, votan bật/tắt vô tận cho kênh)")
    async def wordladder_cmd(self, ctx, tu: str = ""):
        word = tu.strip().lower()
        if word in ("votan", "endless"):
            return await self._ladder_toggle(ctx)
        if not word:
            return await self._start_word_room(ctx, "wordladder")

        async def respond(text, delete_after=None):
            await ctx.send(text, delete_after=delete_after)

        await self._ladder_move(ctx.channel, ctx.guild,
                                ctx.author, word, respond)

    async def _word_room_expire(self, key):
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if not room or room.get("endless"):
                return  # ván vô tận không hết giờ
            self.store.delete("copy_rooms", key)
        if room["kind"] == "quiz":
            q = cl.QUIZ_QUESTIONS[room["qidx"]]
            text = (f"# {self.em('yan31_clock')} Quiz hết giờ\n"
                    f"Đáp án: **{chr(65 + q[2])}. {q[1][q[2]]}**")
            await self._edit_room_msg(
                room, BoardView(timeout=None).set_board(
                    text=text, accent=GREY))
        elif room["kind"] == "wordladder":
            path = cl.ladder_path(room["start"], room["target"]) \
                or [room["start"], room["target"]]
            view, file = self.ladder_view(
                room, note=(
                    f"{self.em('yan31_clock')} Hết giờ! Đường "
                    "ngắn nhất: " + " → ".join(
                        w.upper() for w in path)),
                finished=True)
            await self._edit_room_msg(room, view, file)
        else:
            text = (f"# {self.em('yan31_clock')} "
                    f"{room['kind'].title()} hết giờ\nĐáp án là "
                    f"**{room['answer'].upper()}**.")
            await self._edit_room_msg(
                room, BoardView(timeout=None).set_board(
                    text=text, accent=GREY))

    # -- Boss thế giới ---------------------------------------------------------
    def boss_view(self, boss, guild=None, note=""):
        slug, name, hp_max, pool, tier = cl.BOSSES[boss["idx"]]
        hp = max(0, int(boss["hp"]))
        pct = round(hp * 100 / hp_max)
        damage = boss.get("damage", {})
        top = sorted(damage.items(), key=lambda kv: -kv[1])[:5]
        top_text = " • ".join(f"<@{u}> {dmg:,}" for u, dmg in top) \
            or "chưa ai đánh"
        lines = [
            f"# {self.em('yan31_fire', guild)} Boss {name} [{tier}]",
            f"HP `{_hp_bar(hp, hp_max)}` **{hp:,}/{hp_max:,}** "
            f"({pct}%) • quỹ **{pool:,} $** {self.gold(guild)}",
            f"Sát thương: {top_text}",
            "Bấm Tấn công (hồi 5 giây), pet càng mạnh đánh càng "
            "đau. Thưởng chia theo đóng góp.",
        ]
        if note:
            lines.append(note)
        rows = [[self._btn(0, "bossatk", "Tấn công", guild,
                           "yan22_vs", arg=boss["channel_id"],
                           style=discord.ButtonStyle.danger),
                 self._btn(0, "petboard2", "Pet của tôi", guild,
                           "yan24_cage")]]
        img = _gradient(760, 460, (127, 29, 29), (15, 23, 42))
        d = ImageDraw.Draw(img, "RGBA")
        animal = _animal_image(slug, 320)
        if animal is not None:
            img.paste(animal, (380 - animal.width // 2, 30), animal)
        _pill(d, 380, 408, f"{name} • HP {hp:,}", (255, 255, 255),
              size=34)
        out = io.BytesIO()
        img.save(out, "PNG")
        file = discord.File(io.BytesIO(out.getvalue()), "boss.png")
        view = BoardView(timeout=None).set_board(
            text="\n".join(lines), accent=RED, rows=rows,
            image="boss.png")
        return view, file

    async def spawn_boss(self, channel, force=False):
        """Gọi boss vào kênh. Trả (ok, msg). force = dùng tù và."""
        key = str(channel.id)
        async with self._lock("boss:" + key):
            if self.store.get("copy_boss", key):
                return False, "Kênh đang có boss rồi, đánh boss hiện tại trước nhé."
            meta = self.store.get("copy_meta", "boss_cd") or {}
            last = float(meta.get(key, 0))
            if not force and time.time() - last < 6 * 3600:
                left = int(6 * 3600 - (time.time() - last))
                return False, (f"Boss vừa qua kênh này, gọi lại sau "
                               f"{left // 3600} giờ {left % 3600 // 60} "
                               "phút hoặc dùng tù và gọi boss "
                               "(`iyshop`).")
            idx = self.rng.randrange(len(cl.BOSSES))
            slug, name, hp, pool, tier = cl.BOSSES[idx]
            boss = {"idx": idx, "hp": hp, "damage": {},
                    "channel_id": key, "msg_id": None,
                    "expires": time.time() + 3600, "last_atk": {}}
            self.store.put("copy_boss", key, boss)
            meta[key] = time.time()
            self.store.put("copy_meta", "boss_cd", meta)
        view, file = self.boss_view(boss, getattr(channel, "guild",
                                                  None))
        msg = await channel.send(view=view, file=file)
        boss["msg_id"] = str(msg.id)
        self.store.put("copy_boss", key, boss)
        self._ensure_task("boss:" + key)
        return True, f"Boss **{name}** xuất hiện! Cả kênh bấm Tấn công nhé."

    @commands.hybrid_command(
        name="worldboss", description="Boss thế giới: cả kênh đánh chia thưởng",
        aliases=["bossthegioi", "wboss"])
    async def boss_cmd(self, ctx):
        boss = self.store.get("copy_boss", str(ctx.channel.id))
        if boss:
            view, file = self.boss_view(boss, ctx.guild)
            return await ctx.send(view=view, file=file)
        ok, msg = await self.spawn_boss(ctx.channel)
        if not ok:
            await ctx.send(msg)

    async def _boss_expire(self, key):
        async with self._lock("boss:" + key):
            boss = self.store.get("copy_boss", key)
            if not boss:
                return
            self.store.delete("copy_boss", key)
        name = cl.BOSSES[boss["idx"]][1]
        view = BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan31_clock')} Boss rút lui\n"
                  f"**{name}** hết 1 giờ chưa bị hạ, còn "
                  f"{max(0, int(boss['hp'])):,} HP. Không ai nhận "
                  "thưởng."), accent=GREY)
        await self._edit_room_msg(boss, view)

    # -- Casino bổ sung ---------------------------------------------------------
    async def _casino_bet(self, ctx, bet):
        if bet < BET_MIN or bet > BET_MAX:
            await ctx.send(f"Cược từ {BET_MIN:,} tới {BET_MAX:,} $ nhé.")
            return None
        user = self.store.user(ctx.author.id)
        if nk.gold_of(user) < bet:
            await ctx.send(
                f"Không đủ $: cược **{bet:,} $**, cậu có "
                f"**{nk.gold_of(user):,} $**.")
            return None
        nk.add_gold(user, -bet)
        self.store.save_user(user)
        return user

    @commands.hybrid_command(
        name="baccarat",
        description="Baccarat: cược Player x2 / Banker x1.95 / Tie x9")
    @discord.app_commands.describe(
        cuoc="Cược $", cua="player / banker / tie")
    async def baccarat_cmd(self, ctx, cuoc: int = 100,
                           cua: str = "player"):
        cua = cua.lower()
        if cua not in cl.BACCARAT_PAYOUT:
            return await ctx.send(
                "Cửa cược: `player` x2 • `banker` x1.95 • `tie` x9. "
                "Vd `iybaccarat 500 banker`.")
        async with self._lock(f"casino:{ctx.author.id}"):
            user = await self._casino_bet(ctx, cuoc)
            if user is None:
                return
            player, banker, winner = cl.baccarat_deal(self.rng)
            payout = int(cuoc * cl.BACCARAT_PAYOUT[cua]) \
                if winner == cua else 0
            if payout:
                nk.add_gold(user, payout)
                self.store.save_user(user)
            balance = nk.gold_of(user)
        guild = ctx.guild
        hidden = cards_image([[None, None], [None, None]],
                             ["Player", "Banker"])
        view = BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan18_cards', guild)} Baccarat • "
                  f"cược **{cuoc:,} $** cửa {cua}\nĐang chia bài..."),
            accent=PURPLE, image="table.png")
        msg = await ctx.send(view=view, file=discord.File(
            io.BytesIO(hidden), "table.png"))
        await asyncio.sleep(1.2)
        p_val, b_val = cl.baccarat_value(player), \
            cl.baccarat_value(banker)
        result = (f"Thắng nhận **{payout:,} $**!" if payout
                  else f"Thua mất **{cuoc:,} $**.")
        view = BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan18_cards', guild)} Baccarat • "
                  f"{winner.upper()} thắng\n"
                  f"Player {p_val} điểm • Banker {b_val} điểm • "
                  f"cửa {cua}: {result}\n"
                  f"Số dư **{balance:,} $** {self.gold(guild)} • "
                  "Player x2, Banker x1.95, Tie x9."),
            accent=GOLD if payout else GREY, image="table.png")
        file = discord.File(io.BytesIO(cards_image(
            [player, banker], ["Player", "Banker"])), "table.png")
        try:
            await msg.edit(**board_kwargs(view, [file]))
        except Exception:
            await ctx.send(view=view, file=file)

    @commands.hybrid_command(
        name="lo", description="Lô 2 số: quay 27 lô, mỗi nháy trúng x3.2",
        aliases=["lo2so"])
    @discord.app_commands.describe(
        so="Số 00-99", cuoc="Cược $")
    async def lo_cmd(self, ctx, so: str = "79", cuoc: int = 100):
        so = so.strip().zfill(2)
        if not so.isdigit() or len(so) != 2:
            return await ctx.send("Số lô 00-99, vd `iylo 79 500`.")
        async with self._lock(f"casino:{ctx.author.id}"):
            user = await self._casino_bet(ctx, cuoc)
            if user is None:
                return
            draws = [f"{self.rng.randrange(100):02d}"
                     for _ in range(cl.LO_DRAWS)]
            hits = draws.count(so)
            payout = int(cuoc * cl.LO_HIT_PAYOUT * hits)
            if payout:
                nk.add_gold(user, payout)
                self.store.save_user(user)
            balance = nk.gold_of(user)
        guild = ctx.guild
        view = BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan18_ball', guild)} Lô 2 số • "
                  f"số **{so}** cược **{cuoc:,} $**\nĐang quay "
                  "27 lô..."), accent=BLUE)
        msg = await ctx.send(view=view)
        await asyncio.sleep(1.2)
        shown = " ".join(f"**{d}**" if d == so else d for d in draws)
        result = (f"Trúng {hits} nháy, nhận **{payout:,} $**!"
                  if hits else f"Không trúng, mất **{cuoc:,} $**.")
        view = BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan18_ball', guild)} Lô 2 số • "
                  f"số **{so}**\n{shown}\n{result} Số dư "
                  f"**{balance:,} $** {self.gold(guild)} • mỗi "
                  "nháy x3.2."), accent=GOLD if hits else GREY)
        try:
            await msg.edit(**board_kwargs(view))
        except Exception:
            await ctx.send(view=view)

    @commands.hybrid_command(
        name="keno", description="Keno: chọn 1-10 số 1-80, quay 20 số")
    @discord.app_commands.describe(
        cuoc="Cược $", so="Các số cách nhau dấu phẩy, vd 3,7,21,45")
    async def keno_cmd(self, ctx, cuoc: int = 100,
                       so: str = "7,21,45"):
        try:
            picks = sorted({int(x) for x in so.replace(" ", ",")
                            .split(",") if x.strip()})
        except ValueError:
            picks = []
        if not (1 <= len(picks) <= 10) \
                or any(p < 1 or p > 80 for p in picks):
            return await ctx.send(
                "Chọn 1-10 số từ 1-80: `iykeno 500 3,7,21,45`.")
        async with self._lock(f"casino:{ctx.author.id}"):
            user = await self._casino_bet(ctx, cuoc)
            if user is None:
                return
            drawn = sorted(self.rng.sample(range(1, 81), 20))
            hits = [p for p in picks if p in drawn]
            payout = cl.keno_payout(len(picks), len(hits), cuoc)
            if payout:
                nk.add_gold(user, payout)
                self.store.save_user(user)
            balance = nk.gold_of(user)
        guild = ctx.guild
        view = BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan18_ball', guild)} Keno • chọn "
                  f"{', '.join(map(str, picks))} cược "
                  f"**{cuoc:,} $**\nĐang quay 20/80 số..."),
            accent=BLUE)
        msg = await ctx.send(view=view)
        await asyncio.sleep(1.2)
        shown = " ".join(f"**{d}**" if d in picks else str(d)
                         for d in drawn)
        result = (f"Trúng {len(hits)}/{len(picks)} số, nhận "
                  f"**{payout:,} $**!" if payout else
                  f"Trúng {len(hits)}/{len(picks)} số, mất "
                  f"**{cuoc:,} $**.")
        view = BoardView(timeout=None).set_board(
            text=(f"# {self.em('yan18_ball', guild)} Keno\n"
                  f"{shown}\n{result} Số dư **{balance:,} $** "
                  f"{self.gold(guild)}."), accent=GOLD if payout
            else GREY)
        try:
            await msg.edit(**board_kwargs(view))
        except Exception:
            await ctx.send(view=view)

    # -- nút/select -------------------------------------------------------------
    async def handle_select(self, interaction, uid, kind, arg, values):
        if kind != "tlplay":
            return
        if interaction.user.id != uid:
            return await interaction.response.send_message(
                "Bài của người khác.", ephemeral=True)
        await ack_interaction(interaction, ephemeral=True)
        key = self._room_key(arg)
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if not room or room.get("phase") != "play":
                return await interaction.followup.send(
                    "Ván đã kết thúc.", ephemeral=True)
            players = room["players"]
            if players[room["turn"]] != uid:
                return await interaction.followup.send(
                    "Chưa tới lượt cậu.", ephemeral=True)
            hand = [tuple(c) for c in room["hands"][str(uid)]]
            chosen = []
            for value in values:
                rank, suit = value.split("-")
                card = (int(rank), int(suit))
                if card not in hand or card in chosen:
                    return await interaction.followup.send(
                        "Lá chọn không còn trong bài.", ephemeral=True)
                chosen.append(card)
            table = [tuple(c) for c in room.get("table", [])]
            if cl.combo_type(chosen) is None:
                return await interaction.followup.send(
                    "Bộ này không hợp lệ (đơn/đôi/ba/tứ quý/sảnh/"
                    "đôi thông).", ephemeral=True)
            if table and not cl.combo_beats(chosen, table):
                return await interaction.followup.send(
                    "Bộ này không đè được bàn: "
                    + " ".join(cl.card_label(c) for c in table),
                    ephemeral=True)
            if not table and room.get("first_move") \
                    and (3, 0) in hand and (3, 0) not in chosen:
                return await interaction.followup.send(
                    "Lượt đầu phải đánh bộ chứa 3 bích.",
                    ephemeral=True)
            room["first_move"] = False
            for card in chosen:
                hand.remove(card)
            room["hands"][str(uid)] = [list(c) for c in hand]
            room["table"] = [list(c) for c in sorted(chosen)]
            room["table_owner"] = uid
            room["passed"] = [p for p in room["passed"] if p == uid]
            if not hand and uid not in room["finished"]:
                room["finished"].append(uid)
            room["turn"] = self._tienlen_next(room, room["turn"])
            note = (f"<@{uid}> đánh "
                    + " ".join(cl.card_label(c) for c in sorted(chosen))
                    + (f" • về đích hạng {len(room['finished'])}!"
                       if not hand else ""))
            await interaction.followup.send(
                f"Đã đánh {' '.join(cl.card_label(c) for c in sorted(chosen))}.",
                ephemeral=True)
            await self._tienlen_after_move(key, room, note)

    async def handle(self, interaction, uid, action, arg):
        guild = interaction.guild
        if action in ("wlhint", "wlhelp", "wlquit"):
            return await self._ladder_button(interaction, action,
                                             arg)
        if action == "quizans":
            return await self._quiz_answer(interaction, arg)
        if action == "bossatk":
            return await self._boss_attack(interaction, arg)
        if action == "petboard2":
            pet_cog = self.bot.get_cog("PetLife")
            await ack_interaction(interaction, ephemeral=True)
            view, file = pet_cog.pet_view(interaction.user, guild)
            return await interaction.followup.send(
                view=view, file=file, ephemeral=True) if file else \
                await interaction.followup.send(view=view,
                                                ephemeral=True)
        # Phòng bài: arg = channel_id
        key = self._room_key(arg)
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if not room:
                return await interaction.response.send_message(
                    "Phòng đã kết thúc.", ephemeral=True)
            me = interaction.user.id
            if action == "join":
                await ack_interaction(interaction)
                max_players = 6 if room["kind"] == "baicao" else 4
                if room["phase"] != "lobby":
                    note = "Ván đã bắt đầu, chờ ván sau nhé."
                elif me in room["players"]:
                    note = "Cậu đã trong phòng rồi."
                elif len(room["players"]) >= max_players:
                    note = "Phòng đầy rồi."
                else:
                    user = self.store.user(me)
                    if nk.gold_of(user) < room["bet"]:
                        note = (f"Không đủ $: cược "
                                f"**{room['bet']:,} $**, cậu có "
                                f"**{nk.gold_of(user):,} $**.")
                    else:
                        nk.add_gold(user, -room["bet"])
                        self.store.save_user(user)
                        room["players"].append(me)
                        self.store.put("copy_rooms", key, room)
                        note = f"<@{me}> đã vào phòng."
                view, file = self.room_view(room, guild, note)
                return await interaction.edit_original_response(
                    **board_kwargs(view, [file] if file else []))
            if action == "leave":
                await ack_interaction(interaction)
                if room["phase"] != "lobby" or me not in room["players"]:
                    return await interaction.followup.send(
                        "Ván đã bắt đầu thì dùng nút Bỏ ván (mất cược).",
                        ephemeral=True)
                room["players"].remove(me)
                self._pay(me, room["bet"])
                if not room["players"]:
                    self.store.delete("copy_rooms", key)
                    view = BoardView(timeout=None).set_board(
                        text=f"# {self.em('yan18_cards', guild)} "
                             "Phòng bài\nPhòng đã đóng, hoàn cược.",
                        accent=GREY)
                    return await interaction.edit_original_response(
                        **board_kwargs(view))
                if room["host"] == me:
                    room["host"] = room["players"][0]
                self.store.put("copy_rooms", key, room)
                view, file = self.room_view(
                    room, guild, f"<@{me}> rời phòng, hoàn cược.")
                return await interaction.edit_original_response(
                    **board_kwargs(view, [file] if file else []))
            if action == "start":
                await ack_interaction(interaction)
                if me != room["host"]:
                    return await interaction.followup.send(
                        "Chỉ chủ phòng bắt đầu được.", ephemeral=True)
                if len(room["players"]) < 2:
                    return await interaction.followup.send(
                        "Cần ít nhất 2 người. Rủ thêm bạn vào phòng "
                        "nhé.", ephemeral=True)
                self._deal(room)
                if room["kind"] == "tienlen":
                    room["first_move"] = True
                    for uid2 in room["players"]:
                        hand = [tuple(c) for c in
                                room["hands"][str(uid2)]]
                        white = cl.tienlen_white_win(hand)
                        if white:
                            room["finished"] = [uid2]
                            room["hands"][str(uid2)] = []
                            self.store.put("copy_rooms", key, room)
                            await self._tienlen_finish_check(key, room)
                            return
                self.store.put("copy_rooms", key, room)
                view, file = self.room_view(room, guild,
                                            "Đã chia bài!")
                return await interaction.edit_original_response(
                    **board_kwargs(view, [file] if file else []))
            if action == "seecards":
                await ack_interaction(interaction, ephemeral=True)
                if me not in room["players"]:
                    return await interaction.followup.send(
                        "Cậu không trong ván này.", ephemeral=True)
                hand = [tuple(c) for c in room["hands"][str(me)]]
                points = cl.baicao_points(hand)
                file = discord.File(io.BytesIO(cards_image(
                    [hand], [f"{points:g}đ"])), "hand.png")
                view = BoardView(timeout=None).set_board(
                    text=(f"# {self.em('yan18_cards', guild)} Bài "
                          f"của cậu: **{points:g} điểm**"
                          + (" BÙ!" if points == 10.5 else "")),
                    accent=PURPLE, image="hand.png")
                return await interaction.followup.send(
                    view=view, file=file, ephemeral=True)
            if action == "ready":
                await ack_interaction(interaction)
                if me in room["players"] \
                        and me not in room["ready"]:
                    room["ready"].append(me)
                    self.store.put("copy_rooms", key, room)
                if len(room["ready"]) >= len(room["players"]):
                    # Lật ngoài lock hiện tại: settle tự lấy lock.
                    asyncio.create_task(self._baicao_settle(key))
                    return
                view, file = self.room_view(room, guild)
                return await interaction.edit_original_response(
                    **board_kwargs(view, [file] if file else []))
            if action == "reveal":
                await ack_interaction(interaction)
                if me != room["host"]:
                    return await interaction.followup.send(
                        "Chỉ chủ phòng lật sớm được.", ephemeral=True)
                asyncio.create_task(self._baicao_settle(key))
                return
            if action == "tlhand":
                await ack_interaction(interaction, ephemeral=True)
                if me not in room["players"]:
                    return await interaction.followup.send(
                        "Cậu không trong ván này.", ephemeral=True)
                hand = sorted(tuple(c) for c in
                              room["hands"][str(me)])
                if not hand:
                    return await interaction.followup.send(
                        "Cậu đã về đích rồi.", ephemeral=True)
                table = [tuple(c) for c in room.get("table", [])]
                turn_uid = room["players"][room["turn"]]
                options = [discord.SelectOption(
                    label=cl.card_label(card),
                    value=f"{card[0]}-{card[1]}") for card in hand]
                rows = [[CopySelect(
                    me, "tlplay",
                    "Chọn lá muốn đánh rồi bấm gửi" if turn_uid == me
                    else "Chưa tới lượt, xem bài thôi",
                    options, arg=arg, max_values=len(options))]]
                file = discord.File(io.BytesIO(cards_image(
                    [hand], ["Bài"])), "hand.png")
                view = BoardView(timeout=None).set_board(
                    text=(f"# {self.em('yan18_cards', guild)} Bài "
                          f"của cậu ({len(hand)} lá)\nBàn: "
                          + (" ".join(cl.card_label(c) for c in table)
                             if table else "trống")
                          + f" • lượt <@{turn_uid}>"),
                    accent=PURPLE, rows=rows, image="hand.png")
                return await interaction.followup.send(
                    view=view, file=file, ephemeral=True)
            if action == "tlpass":
                await ack_interaction(interaction)
                players = room["players"]
                if players[room["turn"]] != me:
                    return await interaction.followup.send(
                        "Chưa tới lượt cậu.", ephemeral=True)
                if not room.get("table"):
                    return await interaction.followup.send(
                        "Bàn trống, cậu phải đánh một bộ (bấm Bài "
                        "của tôi + đánh).", ephemeral=True)
                if me not in room["passed"]:
                    room["passed"].append(me)
                room["turn"] = self._tienlen_next(room, room["turn"])
                await self._tienlen_after_move(
                    key, room, f"<@{me}> bỏ lượt.")
                return
            if action == "tlleave":
                await ack_interaction(interaction)
                if me not in room["players"]:
                    return await interaction.followup.send(
                        "Cậu không trong ván này.", ephemeral=True)
                room["hands"][str(me)] = []
                if me in room["finished"]:
                    room["finished"].remove(me)
                players = room["players"]
                if players[room["turn"]] == me:
                    room["turn"] = self._tienlen_next(
                        room, room["turn"]) or 0
                if room.get("table_owner") == me:
                    room["table"] = []
                    room["passed"] = []
                    room["table_owner"] = None
                await self._tienlen_after_move(
                    key, room,
                    f"<@{me}> bỏ ván, mất cược {room['bet']:,} $.")
                return

    async def _ladder_button(self, interaction, action, chan):
        guild = interaction.guild
        if action == "wlhelp":
            await ack_interaction(interaction, ephemeral=True)
            return await interaction.followup.send(
                "**Đổi Chữ** — cả kênh cùng nối từ tiếng Anh 4 "
                "chữ cái từ từ đầu tới từ đích, mỗi bước đổi đúng "
                "1 chữ cái thành từ có thật (FINE → LINE → LIVE "
                "→ LOVE). Gõ `iydoichu <từ>` để đi; từ đã dùng "
                "không dùng lại, một người không đi 2 bước liên "
                "tiếp (vắng người thì sau 20 giây đi tiếp được). "
                "Bước đúng +350 $ cho par+4 bước đầu, về đích "
                "+1.500 $. Ván thường kéo dài 10 phút; kênh riêng "
                "bật `iydoichu votan` (quản trị) thì vô tận: "
                "không hết giờ, gõ thẳng từ 4 chữ hoặc "
                "`iydoichu <từ>`, về đích tự sang ván mới. "
                "Đi vào ngõ cụt không còn đường tới đích thì "
                "ván chốt luôn và sang ván mới.",
                ephemeral=True)
        # Bảng cũ còn nút Gợi ý/Bỏ ván: hai nút đã bỏ theo
        # yêu cầu, bấm vào chỉ báo nhẹ, không lỗi.
        return await interaction.response.send_message(
            "Nút này đã bỏ rồi.", ephemeral=True)

    async def _quiz_answer(self, interaction, arg):
        chan, _, idx = arg.rpartition("_")
        key = self._word_key("quiz", chan)
        async with self._lock(key):
            room = self.store.get("copy_rooms", key)
            if not room:
                return await interaction.response.send_message(
                    "Câu quiz đã kết thúc.", ephemeral=True)
            me = str(interaction.user.id)
            if me in room.get("locked", []):
                return await interaction.response.send_message(
                    "Cậu trả lời sai câu này rồi, chờ câu sau nhé.",
                    ephemeral=True)
            q = cl.QUIZ_QUESTIONS[room["qidx"]]
            if int(idx) != q[2]:
                room.setdefault("locked", []).append(me)
                self.store.put("copy_rooms", key, room)
                return await interaction.response.send_message(
                    "Sai rồi, cậu bị khóa câu này.", ephemeral=True)
            self.store.delete("copy_rooms", key)
            self._pay(interaction.user.id, 500)
            await ack_interaction(interaction)
            view = BoardView(timeout=None).set_board(
                text=(f"# {self.em('yan21_trophy', interaction.guild)} "
                      f"Quiz thắng!\n{interaction.user.mention} "
                      f"đúng **{chr(65 + q[2])}. {q[1][q[2]]}**, "
                      "nhận **500 $**."), accent=GOLD)
            await interaction.edit_original_response(
                **board_kwargs(view))

    async def _boss_attack(self, interaction, chan):
        key = str(chan)
        async with self._lock("boss:" + key):
            boss = self.store.get("copy_boss", key)
            if not boss:
                return await interaction.response.send_message(
                    "Boss đã bị hạ/rút lui rồi.", ephemeral=True)
            me = str(interaction.user.id)
            now = time.time()
            last = float(boss.get("last_atk", {}).get(me, 0))
            if now - last < 5:
                return await interaction.response.send_message(
                    f"Hồi chiêu {5 - int(now - last)} giây nữa đánh "
                    "tiếp nhé.", ephemeral=True)
            boss.setdefault("last_atk", {})[me] = now
            user = self.store.user(interaction.user.id)
            pet = cl.pet_state(user)
            power = 0
            if pet and pet.get("slug") in ANIMAL:
                cl.pet_decay(pet, now)
                power = cl.pet_power(pet, ANIMAL[pet["slug"]][1])
                pet["xp"] = int(pet.get("xp", 0)) + 2
                self.store.save_user(user)
            luck = float(user.get("luck_until", 0)) > now
            dmg, crit = cl.boss_damage(power, self.rng, luck)
            boss["hp"] = int(boss["hp"]) - dmg
            boss.setdefault("damage", {})[me] = int(
                boss["damage"].get(me, 0)) + dmg
            name = cl.BOSSES[boss["idx"]][1]
            if boss["hp"] <= 0:
                pool = cl.BOSSES[boss["idx"]][3]
                shares = cl.boss_split(pool, boss["damage"])
                self.store.delete("copy_boss", key)
                for uid, amount in shares.items():
                    self._pay(uid, amount)
                top = sorted(shares.items(), key=lambda kv: -kv[1])
                lines = [
                    f"# {self.em('yan21_trophy', interaction.guild)} "
                    f"Boss {name} đã bị hạ!",
                    f"{interaction.user.mention} tung đòn cuối "
                    f"**{dmg:,}** sát thương"
                    + (" CHÍ MẠNG!" if crit else "."),
                    "Chia thưởng: " + " • ".join(
                        f"<@{u}> {amount:,} $" for u, amount
                        in top[:8]),
                ]
                await ack_interaction(interaction)
                return await interaction.edit_original_response(
                    **board_kwargs(BoardView(
                        timeout=None).set_board(
                            text="\n".join(lines), accent=GOLD), []))
            self.store.put("copy_boss", key, boss)
            note = (f"{interaction.user.mention} gây **{dmg:,}** "
                    "sát thương" + (" CHÍ MẠNG!" if crit else "")
                    + (f" (pet +{power})" if power else
                       " (chưa có pet, `iypet` để đánh đau hơn)"))
            view, file = self.boss_view(boss, interaction.guild,
                                        note)
            await ack_interaction(interaction)
            # Sửa board mỗi đòn nhưng tối đa 1 lần/giây tránh rate limit.
            if now - self._boss_edit_at.get(key, 0) >= 1:
                self._boss_edit_at[key] = now
                await interaction.edit_original_response(
                    **board_kwargs(view, [file]))
            else:
                await interaction.followup.send(
                    note, ephemeral=True)


def _hp_bar(hp, hp_max, width=16):
    filled = max(0, min(width, round(hp * width / max(1, hp_max))))
    return "▓" * filled + "░" * (width - filled)
