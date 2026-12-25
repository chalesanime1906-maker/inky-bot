"""Bot hỗ trợ quản lý Động Yan của Inky — slash `/`, prefix `iy`/`ly` dự phòng."""
import asyncio
import re
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

import discord
from discord.ext import commands

from . import config
from .cogs_admin import ADMIN_DYNAMIC_ITEMS, Admin
from .cogs_banker import BANKER_DYNAMIC_ITEMS, Banker
from .cogs_bingo import BINGO_DYNAMIC_ITEMS, Bingo
from .cogs_gacha import GACHA_DYNAMIC_ITEMS, Gacha
from .cogs_profile import PROFILE_DYNAMIC_ITEMS, Profile
from .cogs_earn import EARN_DYNAMIC_ITEMS, Earn
from .cogs_fishing import FISHING_DYNAMIC_ITEMS, Fishing
from .cogs_hunt import HUNT_DYNAMIC_ITEMS, Hunt
from .cogs_community import Community, PickRolesView, TicketPanelView, CloseTicketView
from .cogs_copygames import COPY_DYNAMIC_ITEMS, CopyGames
from .cogs_pet import PET_DYNAMIC_ITEMS, PetLife
from .cogs_moderation import Moderation
from .cogs_extra import Extra
from .cogs_games import (AnxinView, BauCuaView, BlackjackView, DYNAMIC_ITEMS,
                         EkSurrenderView, EkView, FarmPlantView,
                         FarmShopView, FarmUprootView, FarmView, Games,
                         LixiView, LobbyView, MinesView,
                         SpyView, XuxiView)
from .cogs_minigames import MINI_DYNAMIC_ITEMS, Minigames, XocDiaView
from .cogs_neko import NEKO_DYNAMIC_ITEMS, Neko, RankView, TaiXiuView
from .cogs_stats import Stats
from .common import (CASINO_DYNAMIC_ITEMS, BoardView, InkyContext,
                     claim_response, resolve_prefix_command)
from .store import make_store

# Bảng help copy kiểu Neko: embed viền đỏ + select 9 mục (không emoji),
# chọn mục sửa embed tại chỗ. Lệnh ghi cả slash `/`, `iy <lệnh>` và
# viết liền `iy<lệnh>` (vd `iydaily`, `iytaixiu`).
INVITE_URL = config.INVITE_URL
HELP_RED = discord.Color.red()

# Heading chính từng mục help kiểu Neko: chọn mục nào đổi heading mục đó,
# không giữ heading trang đầu cho mọi mục.
# (icon application emoji, tiêu đề) — icon chỉ hiện khi đã gắn
# custom thật (<:tên:id>), chưa gắn thì bỏ icon, không lọt unicode.
HELP_HEADINGS = {
    "minigame": ("yan18_chip", "Các Game Minigame & Casino"),
    "gacha": ("yan24_cage", "Gacha Động Vật"),
    "cauca": ("yan35_rod_tre", "Câu Cá 320 Loài"),
    "santhu": ("yan29_ui_forest", "Săn Thú 180 Loài"),
    "noitu": ("yan31_sparkles", "Hướng dẫn chơi nối từ"),
    "vua": ("yan21_crown", "Vua Tiếng Việt"),
    "wordchain": ("yan31_artist",
                  "Hướng dẫn chơi Nối từ tiếng Anh (Word Chain)"),
    "gold": ("yan12_bag", "Hướng dẫn kiếm Đô"),
    "baucua": ("yan16_bc", "Game Bầu Cua"),
    "xuxi": ("yan18_cards", "Game Xù xi"),
    "khac": ("yan31_star", "Tính năng khác"),
    "pet": ("yan24_cage", "Pet, Kết Hôn & Shop"),
    "copygame": ("yan18_cards", "Bài, Wordle, Boss & Casino Mới"),
    "bot": ("yan31_briefcase", "Thông tin BOT"),
}


def _help_heading(icon, title, emoji=None):
    """'# <emoji custom> Tiêu đề'; emoji chưa gắn custom thì
    '# Tiêu đề' — không bao giờ unicode mặc định."""
    mark = emoji(icon) if emoji else ""
    if mark and mark.startswith("<"):
        return f"# {mark} {title}"
    return f"# {title}"

# (value, nhãn select, mô tả select, nội dung embed mục)
HELP_CATEGORIES = [
    ("minigame", "Minigame & Casino", "Tài xỉu, blackjack, slot, lật xu...",
     "**`/taixiu`** · `iytaixiu` — Tài xỉu 45 giây, cược tối đa 250.000 $\n"
     "**`iynhacai <quỹ> [max cược]`** · `/nhacai` — Làm nhà cái tài xỉu ôm quỹ 1.000-1.000.000, cả kênh cược chống bạn, quỹ bảo chứng mọi cửa\n"
     "**`/bj cuoc:<số>`** · `iybj <cược>` — Blackjack Hit/Stand, thắng x2, blackjack x2.5\n"
     "**`/xu-xi cuoc:<số>`** · `iyxuxi <cược>` — Xù xì kéo búa bao với bot, thắng x2\n"
     "**`iycf <số/all> [ngua/up]`** · `/cf` — Lật xu kiểu OwO, xu quay 10 giây\n"
     "**`iyslot <cược>`** · `/slot` — Quay slot\n"
     "**`iytxx <mặt 1-6> <cược>`** · `/txx` — Đoán mặt 1 xúc xắc, trúng x6\n"
     "**`/lixi <số>`** · `iylixi <số>` — Tung bao lì xì 1 phút, đến sớm nhận nhiều\n"
     "**`iymonopoly <cược>`** · `iymnpl` — Monopoly quay 6 số (tối thiểu 100)\n"
     "**`iyanxin @user gold/ticket <số>`** — Xin $/ticket, chờ người kia đồng ý\n"
     "**`iymines <cược> [bom]`** · `/mines` — Dò mìn 3x3, mở ô tránh bom, rút tiền bất cứ lúc nào\n"
     "**`iycrash <cược>`** · `/crash` — Hệ số tăng dần, rút tiền trước khi nổ {em:yan18_boom}\n"
     "**`iyhilo <cược>`** · `/hilo` — Đoán lá sau cao/thấp hơn, chuỗi càng dài hệ số càng cao\n"
     "**`iyplinko <cược>`** · `/plinko` — Thả bóng qua 8 hàng đinh, ô cuối tới x5.6\n"
     "**`iyroulette <cược> <đỏ/đen/xanh/số>`** · `/roulette` — Đỏ/đen x2, xanh x14, số x36\n"
     "**`iyduathu <cược> <1-6>`** · `/duathu` — Đua 6 thú {em:yan18_horse}{em:yan19_rabbit}{em:yan25_rua}{em:yan25_cao}{em:yan29_gau_truc}{em:yan25_ech}, thắng x5.4\n"
     "**`iyxocdia`** · `/xocdia` — Phòng xóc đĩa 30 giây: Chẵn/Lẻ 1:1, 3-1 x3, 4-0 x15\n"
     "**`iybingo [vé]`** · `/bingo` — Bingo 75 số, vé mặc định 1.000, thắng nhận 90% quỹ\n"
     "**`iycaro @user [cược]`** · `/caro` · `iycaro bot [cược]` — Caro 5x5, 4 quân liên tiếp thắng, cược 0 hoặc 30-250.000, thắng nhận x1.9, hòa hoàn cược\n"
     "**`/meono`** · `iymeono` — Mèo Nổ 2-10 người: Favor/Nope/combo mèo\n"
     "**`/spyfall`** · `iyspyfall` — Spyfall 3 chế độ\n"
     "**`/masoi`** · `iymasoi` — Ma sói 8-35 người\n"
     "**`iyfarm`** · `iyfarmhelp` — Nông trại + hướng dẫn 9 trang farm/cá/boss/PvP\n"
     "**`iyfish`** · `iycraft` — Câu cá, chế cần câu\n"
     "**`iyarmy`** · `iyboss fight` · `iypvp @user` — Đội cá, boss tuần, đấu PvP"),
    ("gacha", "Gacha động vật", "Quay thú 200 con, SSS thần thú",
     "**`iygacha`** · `/gacha` — Board quay thú: x1 500 $, x10 4.500 $\n"
     "**`iygacha 1`** · **`iygacha 10`** — Quay ngay 1/10 lượt\n"
     "200 con 6 bậc N65 R55 SR38 SSR22 UR12 SSS8 — tỉ lệ N55% R28% SR11% SSR4,5% UR1,2% SSS0,3%\n"
     "Animation trứng rung/nứt phát sáng theo bậc, nút Bỏ qua hiện ngay kết quả\n"
     "Pity: 30 lượt không SSR+ thì lượt 31 chắc SSR+, 90 lượt không SSS thì lượt 91 chắc SSS\n"
     "Thẻ trùng đổi mảnh N5 R15 SR40 SSR120 UR350 SSS1000 • **`iygacha doi`** 300 mảnh = 1 lượt miễn phí\n"
     "**`iyzoo [tên]`** · `/zoo` · `iygacha zoo` — Bộ sưu tập 200 con phân trang/lọc/tìm, chọn thú trưng bày hiện trong `iyme`"),
    ("cauca", "Câu cá 320 loài", "5 khu câu, album, nhiệm vụ ngày",
     "**`iyfish`** · `/fish` — Board câu cá: Câu ngay/Đổi khu/Túi cá/Album/Shop/Nhiệm vụ\n"
     "Người mới tặng cần tre + 20 mồi, 5 lần đầu chắc chắn có cá, mồi miễn phí 10 cái/giờ\n"
     "320 loài 5 khu: Ao Làng → Sông Quê → Bờ Biển → Biển Sâu → Đảo Thần Thoại, mở theo cấp câu cá\n"
     "Cá SHINY giá x5 • pity 25 lần chắc Siêu hiếm+ • giờ vàng 18-20h cá hiếm dễ cắn\n"
     "**`iyfish album <tên>`** tìm cá • **`iyfish bag`** túi cá • **`iycraft`** shop cần/mồi"),
    ("santhu", "Săn thú 180 loài", "6 khu rừng, album, bẫy/mồi nhử",
     "**`iyhunt`** · `/hunt` — Board săn thú: Đi săn/Đổi khu/Album/Shop bẫy/Nhiệm vụ\n"
     "Người mới tặng bẫy gỗ + mồi nhử, lần đầu chắc chắn bắt được thú\n"
     "180 loài 6 khu: Rừng Xanh → Đồng Cỏ → Núi Đá → Tuyết Trắng → Sa Mạc → Rừng Thần Thoại\n"
     "Thú SHINY giá x5 • pity 20 lượt chắc Siêu hiếm+ • bắt xong chọn Bán ngay/Giữ trưng bày\n"
     "**`iyhunt album <tên>`** tìm thú"),
    ("noitu", "Chơi nối từ", "Nối từ tiếng Việt kiếm $",
     "Vào kênh nối từ rồi gõ từ 2 tiếng nối tiếp tiếng cuối của từ trước.\n"
     "**Từ đúng +300 $** · **từ thắng** (không ai nối lại được) **tổng +1.600 $**\n"
     "Từ đã dùng bị khóa 20 ván, không tự nối 2 lượt liên tiếp.\n"
     "**`/noitu start`** · `iynoitu start` — Mở ván nối từ tiếng Việt\n"
     "**`stop!`** — Đổi sang ván mới ngay\n"
     "**`/goiy <âm>`** · `iygoiy <âm>` · `lygoiy <âm>` — Gợi ý từ nối (tối đa 5 lần/ngày, reset 00:00 giờ VN)\n"
     "**`/rank`** · `iyrank` — Bảng xếp hạng riêng server này: nối từ / Word Chain / Vua"),
    ("vua", "Vua Tiếng Việt", "Sắp xếp chữ cái thành từ đúng",
     "**`start!`** — Bắt đầu Vua Tiếng Việt, nhìn hình sắp xếp chữ thành từ có nghĩa\n"
     "Đoán đúng mỗi vòng **+500 $**, 60 giây/vòng\n"
     "**`stop!`** — Dừng ván Vua\n"
     "Dự phòng: **`/vua`** · `iyvua` · **`/rank`** · `iyrank` xem xếp hạng"),
    ("wordchain", "Nối từ tiếng anh", "Word Chain nối theo chữ cái cuối",
     "**`/noitu english`** · `iynoitu english` — Mở ván Word Chain\n"
     "Gõ từ tiếng Anh bắt đầu bằng chữ cái cuối của từ trước.\n"
     "**Từ đúng +300 $** · **từ thắng tổng +1.600 $**\n"
     "**`stop!`** — Đổi sang ván mới ngay"),
    ("gold", "Kiếm Đô", "Daily, số dư, tặng $, hồ sơ",
     "**`/daily`** · `iydaily` — Điểm danh nhận $ mỗi ngày, giữ chuỗi ngày\n"
     "**`/bal`** · `iybal` — Xem số dư $ và vé\n"
     "**`/me`** · `iyme` — Hồ sơ: $, vé, thắng nối từ/Vua, chuỗi daily\n"
     "**`/give @user <số>`** · `iygive @user <số>` — Tặng $ (vd `2k`; người nhận trần 100.000/ngày)\n"
     "**`/goldtop`** · `iygoldtop` — Bảng xếp hạng Đô\n"
     "**`iywork`** · `/work` — Chọn 1 trong 8 việc, cấp nghề tăng lương nhẹ, sự kiện tăng ca/nghỉ ngơi (hồi 1 giờ)\n"
     "**`iyhunt`** · `/hunt` — Săn thú 180 loài, album/bẫy/nhiệm vụ (hồi 30 phút, mục Săn thú riêng)\n"
     "**`iydig`** · `/dig` — Đào đất tìm xu/đá quý/rương 200-6.000 (hồi 45 phút)\n"
     "**`iywheel`** · `/wheel` — Vòng quay miễn phí trúng tới 10.000 (hồi 12 giờ)\n"
     "**`iycrime`** · `/crime` — Phi vụ 65% ăn 1.500-5.000, bị bắt phạt (hồi 2 giờ)\n"
     "**`iyrob @user`** · `/rob` — Cướp 5-15% $ người khác, thua đền 1.000 (hồi 4 giờ)\n"
     "Kiếm thêm: nối từ +300/từ đúng, Vua Tiếng Việt +500/vòng, farm/câu cá bán lấy $."),
    ("baucua", "Game Bầu Cua", "Cược Nai Bầu Gà Cá Cua Tôm",
     "**`/baucua`** · `iybaucua` — Mở phòng Bầu Cua 30 giây\n"
     "Bấm con muốn cược rồi nhập số $, tối đa 250.000/người.\n"
     "10 giây cuối đếm từng số, icon chạy rồi mở từng con 1-2-3.\n"
     "Trúng 1/2/3 con nhận lại tiền cược + 1/2/3 lần tiền cược."),
    ("xuxi", "Game Xù xi", "Kéo búa bao cược $ với bot",
     "**`/xu-xi cuoc:<số>`** · `iyxuxi <cược>` — Xù xì 1vs1 với bot\n"
     "Cược 30-250.000 $, chọn Búa/Kéo/Bao trong 30 giây.\n"
     "Thắng nhận **x2**, hòa hoàn tiền, thua mất cược.\n"
     "Không nhập cược thì đấu với người khác cho vui."),
    ("khac", "Tính năng khác", "Quản lý, cộng đồng, thông báo",
     "**Quản lý** (Ban kỷ luật): `/mute` `/unmute` `/clear` `/lock` `/unlock` · `/trigger add`\n"
     "**Cộng đồng**: `/confess` ẩn danh (media/kênh khác +100k) · `/birthday` `/birthdays` · `/pickroles`\n"
     "**Từ điển**: `/report <từ>` báo cáo từ · `/them-tu <từ>` thêm từ nối từ dùng ngay\n"
     "**Ảnh**: `/check-var @user` xem avatar tự xóa (20s 50k/1p 20k) · `/rmbg` xóa nền 200 $\n"
     "**Ticket & giveaway**: `/ticketpanel` · `/close` · `/giveaway` · `/reroll`\n"
     "**Thông báo**: `/announce` · `/schedule` hẹn giờ · `/schedules` · `/unschedule`\n"
     "**Khác**: `/snipe` tin vừa xóa · `/tag` · `/stats` thống kê kênh · `/yt` kênh YouTube · `/ping`"),
    ("pet", "Pet, kết hôn, shop", "Nuôi pet gacha, cưới, danh hiệu/khung",
     "**`iypet`** · `/pet` — Chọn thú gacha làm pet: cho ăn, chơi, lên cấp, tiến hóa Lv10/25/40, đặt tên `iypet ten Mochi`\n"
     "**`iypetbattle @người [cược]`** — Đấu pet PvP, thắng 95% quỹ, thua không mất thú; nút Đấu bot 100 $ trong board pet\n"
     "**`iypettop`** — Top pet mạnh nhất\n"
     "**`iymarry @người [nhan_bac/nhan_vang/nhan_kimcuong]`** — Cầu hôn, đồng ý mới trừ tiền nhẫn\n"
     "**`iycouple`** · **`iygift hoa/socola/gauteddy`** · **`iydivorce`** — Cặp đôi, tặng quà thân mật, ly hôn; kỷ niệm 7/30/100/365 ngày nhận $\n"
     "**`iyshop`** · **`iyinv`** · **`iyuse <món>`** — Shop danh hiệu/khung/vật phẩm (thức ăn pet, vé gacha, mồi cá, lá thơm, khiên cướp, bùa may mắn, tù và boss, quà/nhẫn), kho đồ trang bị/dùng\n"
     "**`iyavatar`** · **`iybanner`** · **`iyuserinfo`** · **`iyserverinfo`** · **`iyafk`** · **`iynhac 10m việc`** · **`iytruth`** · **`iydare`** · **`iyship @a @b`** · **`iychoose trà, cà phê`**"),
    ("copygame", "Bài, Wordle, Boss, Casino mới", "Bài cào, tiến lên, quiz, boss, baccarat",
     "**`iybaicao [cược]`** — Phòng Bài Cào 2-6 người, xem bài riêng, bù 3 lá hình\n"
     "**`iytienlen [cược]`** — Tiến Lên miền Nam 2-4 người 13 lá, chặt heo bằng đôi thông/tứ quý, 60 giây/lượt\n"
     "**`iywordle [từ]`** — Wordle 5 chữ không dấu 6 lượt, thắng 1.000 $+\n"
     "**`iyhangman [chữ]`** — Đoán chữ/cụm, sai 6 lần thua, thắng 800 $\n"
     "**`iyquiz`** — Quiz tranh nút, đúng nhanh nhất 500 $\n"
     "**`iyworldboss`** — Boss thế giới cả kênh đánh, pet mạnh đánh đau, thưởng chia theo sát thương\n"
     "**`iybaccarat [cược] [player/banker/tie]`** — Player x2, Banker x1.95, Tie x9\n"
     "**`iylo <00-99> [cược]`** — Lô 2 số quay 27 lô, mỗi nháy x3.2\n"
     "**`iykeno [cược] <số,số,...>`** — Chọn 1-10 số 1-80, quay 20 số"),
    ("bot", "Thông tin BOT", "Giới thiệu Inky và cách dùng lệnh",
     "**Inky** — bot hỗ trợ quản lý Động Yan của Inky, kèm minigame và nối từ kiếm $.\n"
     "Mọi lệnh dùng được: slash **`/lệnh`**, prefix **`iy lệnh`**/**`ly lệnh`** và viết liền **`iylệnh`**/**`lylệnh`** (vd `iydaily`, `lybal`, `lytaixiu`).\n"
     "Lệnh prefix bot reply thẳng vào tin lệnh cho dễ theo dõi.\n"
     "**`iydonate`** · `lydonate` · `/donate` — Thẻ QR ủng hộ Inky (VietQR/Napas 247).\n"
     "**`iyquanly`** · `/quanly` — Quản lý bot (chỉ owner)."),
]


DONATE_CARD = Path(__file__).parent / "assets" / "donate_card.png"


def donate_file() -> discord.File:
    """Thẻ QR donate (QR nguyên pixel từ ảnh Kou cấp, payload đã
    verify decode giống hệt; không ghi thông tin tài khoản text)."""
    return discord.File(DONATE_CARD, filename="donate_card.png")


# URL CDN attachment thẻ QR đã upload: quay lại Trang chính/help mới
# dùng thẳng URL, khỏi upload lại 182KB mỗi lần edit (1.77s). URL
# CDN Discord ký hạn (ex=<hex epoch>): chỉ dùng khi còn >10 phút,
# hết hạn/gần hết thì upload lại file và học URL mới từ tin đã gửi.
_DONATE_CDN = {"url": None, "expires": 0.0}
# Chẩn đoán cache QR cho log real-test: chỉ ghi lý do/tên file/thời
# hạn còn lại, không bao giờ log URL CDN ký hạn đầy đủ.
_DONATE_DIAG = {"miss": "empty", "learn": "never"}
_DONATE_LEARN_TASKS = set()


def _donate_cache_fresh() -> bool:
    return bool(_DONATE_CDN["url"]) and \
        _DONATE_CDN["expires"] > time.time() + 600


def _url_basename(url: str) -> str:
    try:
        parsed = urlparse(url)
        # attachment://donate_card.png: tên nằm ở netloc, path rỗng.
        raw = parsed.path.rsplit("/", 1)[-1] or parsed.netloc
        return unquote(raw)
    except Exception:
        return ""


def _load_donate_cache(store) -> str:
    """Nạp cache URL QR bền từ store; trả lý do hit/miss cho log.

    Miss phải nói rõ store trống, URL hết hạn còn bao lâu, hay
    store lỗi — trước đây mọi miss đều im lặng thành upload-qr
    nên không truy được vì sao lần hai vẫn upload.
    """
    if _donate_cache_fresh():
        _DONATE_DIAG["miss"] = "memory-fresh"
        return _DONATE_DIAG["miss"]
    memory_left = int(_DONATE_CDN["expires"] - time.time()) \
        if _DONATE_CDN["url"] else None
    if store is None:
        _DONATE_DIAG["miss"] = (
            f"memory-expired:left={memory_left}s"
            if memory_left is not None else "memory-empty")
        return _DONATE_DIAG["miss"]
    try:
        doc = store.get("meta", "donate_cdn") or {}
    except Exception as exc:
        _DONATE_DIAG["miss"] = f"store-error:{type(exc).__name__}"
        return _DONATE_DIAG["miss"]
    url = doc.get("url") if isinstance(doc, dict) else None
    if not url:
        _DONATE_DIAG["miss"] = (
            f"store-empty,memory-expired:left={memory_left}s"
            if memory_left is not None else "store-empty")
        return _DONATE_DIAG["miss"]
    try:
        expires = float(doc.get("expires", 0) or 0)
    except (TypeError, ValueError):
        expires = 0.0
    left = int(expires - time.time())
    if expires <= time.time() + 600:
        _DONATE_DIAG["miss"] = f"store-expired:left={left}s"
        return _DONATE_DIAG["miss"]
    _DONATE_CDN["url"] = url
    _DONATE_CDN["expires"] = expires
    _DONATE_DIAG["miss"] = f"store-fresh:left={left}s"
    return _DONATE_DIAG["miss"]


def _iter_donate_candidates(message):
    """(nguồn, tên file, URL) từ MediaGallery component,
    attachments và embed của một tin help/donate.

    Điểm mù bản cũ: chỉ quét ``message.attachments``. Thẻ QR đi
    qua Components V2 MediaGallery nên URL CDN đã resolve nằm ở
    ``components[].children[].items[].media.url``; object tin trả
    về có thể không liệt kê file đó trong attachments, làm learn
    hụt mọi lần và quay Trang chính lại upload. Quét cả hai.
    """
    if message is None:
        return
    # MediaGallery component trước: URL đã resolve của chính thẻ QR.
    stack = list(getattr(message, "components", None) or [])
    seen = set()
    while stack:
        comp = stack.pop()
        if id(comp) in seen:
            continue
        seen.add(id(comp))
        media = getattr(comp, "media", None)
        if media is not None:
            for url in (getattr(media, "url", None),
                        getattr(media, "proxy_url", None)):
                if url:
                    yield "component", _url_basename(url), url
        for attr in ("children", "items", "components"):
            child = getattr(comp, attr, None)
            if child:
                stack.extend(child)
    for att in getattr(message, "attachments", None) or []:
        url = getattr(att, "url", "") or ""
        name = getattr(att, "filename", "") or _url_basename(url)
        if url:
            yield "attachment", name, url
        proxy = getattr(att, "proxy_url", "") or ""
        if proxy and proxy != url:
            yield "attachment-proxy", name, proxy
    for emb in getattr(message, "embeds", None) or []:
        for part in (getattr(emb, "image", None),
                     getattr(emb, "thumbnail", None)):
            url = getattr(part, "url", "") or ""
            if url:
                yield "embed", _url_basename(url), url


def _persist_donate_cache(store) -> None:
    if store is None or not _DONATE_CDN["url"]:
        return
    store.put("meta", "donate_cdn",
              {"url": _DONATE_CDN["url"],
               "expires": _DONATE_CDN["expires"],
               "learned_at": time.time(),
               "source": _DONATE_DIAG.get("learn", "")})


def _remember_donate_url(message, store=None, persist=True) -> bool:
    """Học URL CDN thẻ QR từ component/attachment/embed một tin.

    True nếu học được URL còn hạn >10 phút. Mọi đường hụt ghi
    ``_DONATE_DIAG['learn']``: không candidate (kèm tên file đã
    thấy), filename không khớp, URL attachment:// chưa resolve,
    hay expiry còn bao lâu.
    """
    seen = []
    for source, name, url in _iter_donate_candidates(message):
        seen.append(f"{source}:{name or '?'}")
        if not str(url).startswith(("http://", "https://")):
            _DONATE_DIAG["learn"] = \
                f"unresolved:{source}:{name or '?'}"
            continue
        # Attachment lạ không nhận; media trong board help/donate
        # chỉ có thẻ QR nên nhận cả khi Discord đổi tên file.
        if source.startswith("attachment") and \
                "donate_card" not in (name or "") and \
                "donate_card" not in _url_basename(url):
            _DONATE_DIAG["learn"] = f"filename-mismatch:{name or '?'}"
            continue
        m = re.search(r"[?&]ex=([0-9a-fA-F]+)", url)
        # Không có ex (URL không ký hạn): coi còn hạn 1 giờ thay
        # vì expires=0 làm upload lại mọi lần quay Trang chính.
        expires = int(m.group(1), 16) if m else time.time() + 3600
        left = int(expires - time.time())
        if expires <= time.time() + 600:
            _DONATE_DIAG["learn"] = (
                f"expired:{source}:{name or '?'}:left={left}s")
            continue
        _DONATE_CDN["url"] = url
        _DONATE_CDN["expires"] = expires
        _DONATE_DIAG["learn"] = \
            f"learned:{source}:{name or '?'}:left={left}s"
        if persist and store is not None:
            try:
                _persist_donate_cache(store)
            except Exception as exc:
                _DONATE_DIAG["learn"] += \
                    f",store-error:{type(exc).__name__}"
        return True
    if not seen:
        _DONATE_DIAG["learn"] = "no-candidate:attachments=0,media=0"
    elif not _DONATE_DIAG["learn"].startswith(
            ("unresolved", "filename-mismatch", "expired")):
        _DONATE_DIAG["learn"] = "no-candidate:" + ",".join(seen[:4])
    return False


async def _persist_donate_cache_async(store) -> None:
    """Ghi cache bền ngoài event loop: JsonFileStore.put fsync cả
    file, chạy thẳng trong callback từng chặn edit/help."""
    if store is None:
        return
    try:
        await asyncio.to_thread(_persist_donate_cache, store)
    except Exception as exc:
        print(f"[inky] Donate QR cache store lỗi: "
              f"{type(exc).__name__}: {exc} "
              f"learn={_DONATE_DIAG['learn']}")


async def _learn_donate_url(interaction=None, message=None,
                            store=None, channel=None,
                            message_id=None) -> bool:
    """Học URL QR sau send/edit, chạy nền ngoài callback.

    Thứ tự rẻ trước: object tin đã có (component/attachment) ->
    interaction.message -> original_response (token interaction,
    không cần quyền đọc lịch sử kênh) -> channel.fetch_message.
    Mọi fetch hụt log loại lỗi/mã HTTP để phân biệt thiếu quyền
    đọc lịch sử với attachments/media rỗng thật.
    """
    if _remember_donate_url(message, store, persist=False) or \
            _remember_donate_url(
                getattr(interaction, "message", None), store,
                persist=False):
        await _persist_donate_cache_async(store)
        print(f"[inky] Donate QR cache {_DONATE_DIAG['learn']}")
        return True
    errors = []
    candidates = []
    if interaction is not None:
        try:
            candidates.append(
                ("original_response",
                 await interaction.original_response()))
        except Exception as exc:
            errors.append(
                f"original_response:{type(exc).__name__}"
                f":{getattr(exc, 'code', getattr(exc, 'status', ''))}")
    msg = getattr(interaction, "message", None)
    channel = channel or getattr(interaction, "channel", None)
    message_id = message_id or getattr(msg, "id", None)
    if channel is not None and message_id:
        try:
            candidates.append(
                ("fetch_message",
                 await channel.fetch_message(message_id)))
        except Exception as exc:
            errors.append(
                f"fetch_message:{type(exc).__name__}"
                f":{getattr(exc, 'code', getattr(exc, 'status', ''))}")
    for _how, cand in candidates:
        if _remember_donate_url(cand, store, persist=False):
            await _persist_donate_cache_async(store)
            print(f"[inky] Donate QR cache {_DONATE_DIAG['learn']} "
                  f"qua={_how}")
            return True
    print(f"[inky] Donate QR cache learn hụt: "
          f"{_DONATE_DIAG['learn']} fetch="
          f"{','.join(errors) if errors else 'không-có-kênh'}")
    return False


def _schedule_donate_learn(coro):
    """Chạy learn/persist QR nền, giữ reference task khỏi bị GC;
    callback help không chờ fetch/store nữa."""
    try:
        task = asyncio.get_running_loop().create_task(coro)
    except RuntimeError:
        coro.close()
        return None
    _DONATE_LEARN_TASKS.add(task)
    task.add_done_callback(_DONATE_LEARN_TASKS.discard)
    return task


def donate_image_with_reason(store=None):
    """(image MediaGallery, files, lý do cache hit/miss)."""
    reason = _load_donate_cache(store)
    if _donate_cache_fresh():
        return _DONATE_CDN["url"], [], reason
    return "donate_card.png", [donate_file()], reason


def donate_image(store=None):
    """(image cho MediaGallery, files đính kèm): URL CDN còn hạn
    (bộ nhớ hoặc cache bền store) thì không file; chưa có/hết hạn
    thì attachment + file upload."""
    image, files, _reason = donate_image_with_reason(store)
    return image, files


def _resolve_help_icons(body: str, emoji=None) -> str:
    """Token {em:tên} trong thân mục help -> emoji custom; chưa
    gắn custom thì bỏ token, không bao giờ lọt unicode mặc định
    (💥🐎🐇... của mục Minigame)."""
    def sub(m):
        mark = emoji(m.group(1)) if emoji else ""
        return mark if mark and mark.startswith("<") else ""
    return re.sub(r"\{em:([a-z0-9_]+)\}", sub, body)


_HELP_EMBED_CACHE: dict = {}


def _help_cache_key(kind, emoji, names):
    marks = tuple(
        (emoji(n) if emoji else "") or "" for n in names)
    return (kind, marks)


def help_home_embed(emoji=None) -> discord.Embed:
    """Trang đầu help đúng layout Kou chỉ: heading, dòng chọn mục,
    Invite / Hỗ trợ / Donate; thẻ QR MediaGallery hiện NGAY dưới
    mục Donate (thay dòng 'Chưa mở donate'), select ở cuối."""
    key = _help_cache_key("home", emoji, ("yan31_sparkles",))
    if key in _HELP_EMBED_CACHE:
        return _HELP_EMBED_CACHE[key]
    e = discord.Embed(
        description=_help_heading("yan31_sparkles",
                                  "Hướng dẫn sử dụng BOT", emoji)
        + "\nChọn một mục trợ giúp bên dưới để xem lệnh của Inky.",
        color=HELP_RED)
    e.add_field(name="Invite",
                value=f"[Mời Inky vào server]({INVITE_URL})",
                inline=False)
    e.add_field(name="Hỗ trợ", value="Động Yan của Inky",
                inline=False)
    e.add_field(name="Donate",
                value="Ủng hộ Inky • Quét VietQR/Napas 247",
                inline=False)
    _HELP_EMBED_CACHE[key] = e
    return e


def donate_embed(emoji=None) -> discord.Embed:
    """Board donate riêng (iydonate): 2 dòng + thẻ QR lớn."""
    key = _help_cache_key("donate", emoji, ("yan5_heart",))
    if key not in _HELP_EMBED_CACHE:
        _HELP_EMBED_CACHE[key] = discord.Embed(
            description=_help_heading("yan5_heart", "Ủng hộ Inky",
                                      emoji)
            + "\nQuét VietQR/Napas 247 • Động Yan cảm ơn cậu "
              "rất nhiều",
            color=HELP_RED)
    return _HELP_EMBED_CACHE[key]


def help_category_embed(value: str, emoji=None) -> discord.Embed:
    """Embed một mục help: viền đỏ, heading icon custom theo mục."""
    for key, label, _desc, body in HELP_CATEGORIES:
        if key == value:
            icon, title = HELP_HEADINGS.get(
                key, ("yan31_sparkles", label))
            names = (icon,) + tuple(
                re.findall(r"\{em:([a-z0-9_]+)\}", body))
            ckey = _help_cache_key(key, emoji, names)
            if ckey not in _HELP_EMBED_CACHE:
                heading = _help_heading(icon, title, emoji)
                _HELP_EMBED_CACHE[ckey] = discord.Embed(
                    description=f"{heading}\n"
                                f"{_resolve_help_icons(body, emoji)}",
                    color=HELP_RED)
            return _HELP_EMBED_CACHE[ckey]
    return help_home_embed(emoji)


class HelpView(BoardView):
    """Select mục help TRONG Container viền đỏ, persistent.

    Trang chính gắn thẳng thẻ QR donate (MediaGallery, bấm phóng
    to quét được); chọn mục khác gỡ attachment QR, chọn lại
    "Trang chính • Donate" dùng URL CDN cache nếu còn hạn.
    custom_id cố định + đăng ký setup_hook để select tin cũ sống
    qua restart; ai cũng bấm được.

    Callback dùng đúng MỘT request Discord: claim chống dispatch
    đôi rồi ``response.edit_message`` (ack + edit cùng lúc), thay
    defer -> edit_original_response -> fetch học URL (3-4 round
    trip, minigame 1.24s/home upload 2.52s trên Pika). Học URL
    đồng bộ từ resource/component của chính response edit; hụt
    mới fetch nền, callback không chờ fetch/store.
    """

    def __init__(self, author_id: int | None = None, board=None,
                 emoji=None, initial="home", store=None):
        super().__init__(timeout=None)
        self.author_id = author_id  # giữ tương thích, không khóa người bấm
        self._emoji = emoji  # callable tên -> markup emoji custom
        self._store = store  # cache URL QR bền qua restart
        options = [discord.SelectOption(
            label="Trang chính • Donate",
            description="QR ủng hộ Inky, invite và hỗ trợ",
            value="home")]
        options += [discord.SelectOption(label=label, description=desc,
                                         value=key)
                    for key, label, desc, _body in HELP_CATEGORIES]
        select = discord.ui.Select(
            custom_id="inky_help_category",
            placeholder="Chọn mục trợ giúp", options=options)
        select.callback = self._on_select
        self.donate_files = []
        self.donate_cache_reason = "board"
        if board is not None:
            self.set_board(board, rows=[[select]])
        elif initial == "donate":
            image, self.donate_files, self.donate_cache_reason = \
                donate_image_with_reason(store)
            self.set_board(donate_embed(self._emoji),
                           image=image, rows=[[select]])
        else:
            image, self.donate_files, self.donate_cache_reason = \
                donate_image_with_reason(store)
            self.set_board(help_home_embed(self._emoji),
                           image=image, rows=[[select]])

    async def _on_select(self, interaction: discord.Interaction):
        started = time.perf_counter()
        async with claim_response(interaction) as claimed:
            if not claimed:
                return  # dispatch đôi/đã ack: không edit lần hai
            value = interaction.data["values"][0]
            message = getattr(interaction, "message", None)
            # Học URL CDN từ tin hiện tại (component MediaGallery
            # trước cả attachment) trước khi edit gỡ QR, không
            # ghi store đồng bộ trong callback.
            _remember_donate_url(message, self._store,
                                 persist=False)
            source = value
            cache_reason = "-"
            files = []
            render_ms = api_ms = learn_ms = 0.0
            try:
                render_started = time.perf_counter()
                if value in ("home", "donate"):
                    image, files, cache_reason = \
                        donate_image_with_reason(self._store)
                    source = "upload-qr" if files else "cdn-cache"
                    self.set_board(help_home_embed(self._emoji),
                                   image=image)
                else:
                    self.set_board(
                        help_category_embed(value, self._emoji))
                # Payload tối thiểu: tin đã Components V2 thì chỉ
                # view (+ attachments khi thật sự đổi file); tin cũ
                # chưa V2 mới kèm content/embed=None để chuyển hẳn.
                kwargs = {"view": self}
                flags = getattr(message, "flags", None)
                is_v2 = bool(flags and callable(
                    getattr(flags, "is_components_v2", None))
                    and flags.is_components_v2())
                if not is_v2:
                    kwargs.update(content=None, embed=None)
                current_atts = getattr(message, "attachments",
                                       None) or []
                if files:
                    kwargs["attachments"] = files
                elif current_atts or not is_v2:
                    # Sang mục khác gỡ QR; về home bằng CDN cũng gỡ
                    # file cũ để không hiện đính kèm trùng dưới
                    # board. Tin cũ chưa V2 bắt buộc attachments
                    # tường minh khi chuyển sang LayoutView.
                    kwargs["attachments"] = []
                render_ms = (time.perf_counter()
                             - render_started) * 1000
                api_started = time.perf_counter()
                edited = await interaction.response.edit_message(
                    **kwargs)
                api_ms = (time.perf_counter() - api_started) * 1000
            except discord.InteractionResponded:
                return  # dispatch trùng object khác đã trả lời
            except Exception as exc:
                print(f"[inky] Help select {value} lỗi sau "
                      f"{time.perf_counter() - started:.2f}s "
                      f"nguồn={source} cache={cache_reason} "
                      f"render={render_ms:.0f}ms api={api_ms:.0f}ms: "
                      f"{type(exc).__name__}: {exc}")
                try:
                    if interaction.response.is_done():
                        await interaction.followup.send(
                            "Mở mục trợ giúp lỗi rồi, chọn lại "
                            "giúp tôi nhé.", ephemeral=True)
                    else:
                        await interaction.response.send_message(
                            "Mở mục trợ giúp lỗi rồi, chọn lại "
                            "giúp tôi nhé.", ephemeral=True)
                except Exception:
                    pass
                return
            if value in ("home", "donate") and files:
                # Học đồng bộ từ resource/component của response
                # edit (không thêm API); hụt mới fetch nền, lần
                # quay home sau vẫn kịp cdn-cache.
                learn_started = time.perf_counter()
                learned = _remember_donate_url(
                    getattr(edited, "resource", None) or edited,
                    self._store, persist=False)
                learn_ms = (time.perf_counter()
                            - learn_started) * 1000
                if learned:
                    _schedule_donate_learn(
                        _persist_donate_cache_async(self._store))
                else:
                    _schedule_donate_learn(_learn_donate_url(
                        interaction, edited, self._store))
            elapsed = time.perf_counter() - started
            if elapsed > 1 or source == "upload-qr":
                print(f"[inky] Help select {value} "
                      f"{elapsed:.2f}s nguồn={source} "
                      f"cache={cache_reason} "
                      f"learn={_DONATE_DIAG['learn']} "
                      f"render={render_ms:.0f}ms "
                      f"api={api_ms:.0f}ms learn={learn_ms:.0f}ms")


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

    def _joined_command(self, token: str):
        """Giữ tương thích: token dính -> lệnh đã đăng ký/None."""
        from .common import _joined_command_name
        return _joined_command_name(token.lower(), self.all_commands)

    async def get_context(self, origin, *, cls=InkyContext):
        # Prefix iy/ly, cách hoặc dính, mọi hoa thường:
        # ly fish / lyfish / LY FISH đều chạy như iy fish, chỉ khi
        # khớp lệnh thật (ly hôn/lý do/lyric không bị nuốt, lệnh
        # ẩn không nhận ly). Chuẩn hóa tạm content rồi khôi phục.
        content = getattr(origin, "content", "") or ""
        canonical = resolve_prefix_command(
            content, self.all_commands, prefixes=config.PREFIXES,
            canonical=config.PREFIX)
        if canonical is not None and canonical != content:
            origin.content = canonical
            try:
                return await super().get_context(origin, cls=cls)
            finally:
                origin.content = content
        return await super().get_context(origin, cls=cls)

    async def setup_hook(self):
        community = Community(self)
        neko = Neko(self)
        games = Games(self)
        mini = Minigames(self)
        await self.add_cog(Moderation(self))
        await self.add_cog(neko)
        await self.add_cog(community)
        await self.add_cog(games)
        await self.add_cog(mini)
        await self.add_cog(Earn(self))
        await self.add_cog(Fishing(self))
        await self.add_cog(Hunt(self))
        await self.add_cog(Banker(self))
        await self.add_cog(Bingo(self))
        await self.add_cog(Gacha(self))
        await self.add_cog(Profile(self))
        await self.add_cog(Stats(self))
        await self.add_cog(Extra(self))
        await self.add_cog(PetLife(self))
        await self.add_cog(CopyGames(self))
        await self.add_cog(Admin(self))
        # View persistent để nút/select sống qua restart.
        self.add_view(PickRolesView())
        self.add_view(TicketPanelView(community))
        self.add_view(CloseTicketView(community))
        self.add_view(HelpView(emoji=neko.emoji.get, store=self.store))
        self.add_view(RankView(neko))
        self.add_view(TaiXiuView(neko))
        self.add_view(BauCuaView(games))
        self.add_view(XocDiaView(mini))
        self.add_view(LobbyView(games, "ww"))
        self.add_view(LobbyView(games, "spy"))
        self.add_view(LobbyView(games, "ek"))
        # Bàn game/phòng cược cũ sống qua restart: custom_id cố định,
        # trạng thái + deadline đọc từ store theo kênh/message_id.
        self.add_view(EkView(games, 0))
        self.add_view(EkSurrenderView(games, 0, 0))
        self.add_view(SpyView(games, 0, [], show_guess=True))
        self.add_view(XuxiView(games, 0, 0))
        self.add_view(BlackjackView(games, 0))
        # Mines: nút dispatch qua DynamicItem MineCellButton/
        # MineCashButton (custom_id chứa game_id), không add_view
        # MinesView để tránh dispatch đôi defer trùng.
        # Farm: nút/select là DynamicItem (owner trong custom_id),
        # không add_view FarmView/Shop/Select để tránh dispatch đôi.
        self.add_view(LixiView(games))
        self.add_view(AnxinView(games))
        # FarmHelp nút là DynamicItem (add_dynamic_items dưới): đăng
        # ký thêm FarmHelpView persistent từng dispatch đôi, defer
        # trùng HTTP 40060 khi lật trang.
        # Nút/select custom_id chứa uid/kênh/game_id (kể cả bảng cũ
        # tạo trước bản persistent) khớp mẫu DynamicItem.
        self.add_dynamic_items(*DYNAMIC_ITEMS,
                               *MINI_DYNAMIC_ITEMS,
                               *EARN_DYNAMIC_ITEMS,
                               *CASINO_DYNAMIC_ITEMS,
                               *BANKER_DYNAMIC_ITEMS,
                               *BINGO_DYNAMIC_ITEMS,
                               *GACHA_DYNAMIC_ITEMS,
                               *PROFILE_DYNAMIC_ITEMS,
                               *FISHING_DYNAMIC_ITEMS,
                               *NEKO_DYNAMIC_ITEMS,
                               *HUNT_DYNAMIC_ITEMS,
                               *PET_DYNAMIC_ITEMS,
                               *COPY_DYNAMIC_ITEMS,
                               *ADMIN_DYNAMIC_ITEMS)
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
        if isinstance(error, (commands.BadArgument,
                              commands.MissingRequiredArgument)):
            return await ctx.send(
                "Sai cú pháp rồi. Gõ `/help`, `iyhelp` hoặc "
                "`lyhelp` xem lại nhé.")
        print(f"[inky] Lỗi lệnh {ctx.command}: {type(error).__name__}: {error}")
        await ctx.send("Có lỗi xảy ra, Inky xử lý chưa được. Thử lại sau nhé.")


def build_bot() -> InkyBot:
    bot = InkyBot()

    async def _after_donate_send(ctx, view, msg):
        """Upload QR xong học URL cache: đồng bộ từ component/
        attachment tin vừa gửi, hụt mới fetch nền (không chặn
        lệnh, không nuốt lỗi fetch im lặng như bản cũ)."""
        if not view.donate_files:
            return
        print(f"[inky] Donate QR upload cache-miss="
              f"{view.donate_cache_reason}")
        if _remember_donate_url(msg, bot.store, persist=False):
            print(f"[inky] Donate QR cache "
                  f"{_DONATE_DIAG['learn']}")
            _schedule_donate_learn(
                _persist_donate_cache_async(bot.store))
        else:
            _schedule_donate_learn(_learn_donate_url(
                message=msg, store=bot.store,
                channel=getattr(ctx, "channel", None),
                message_id=getattr(msg, "id", None)))

    @bot.hybrid_command(name="help", aliases=["trogiup"], description="Xem lệnh của Inky")
    async def help_cmd(ctx):
        neko = bot.get_cog("Neko")
        view = HelpView(emoji=neko.emoji.get if neko else None,
                        store=bot.store)
        msg = await ctx.send(view=view, files=view.donate_files)
        await _after_donate_send(ctx, view, msg)

    @bot.hybrid_command(name="donate", aliases=["ungho"],
                        description="Thẻ QR ủng hộ Inky (VietQR/Napas 247)")
    async def donate_cmd(ctx):
        neko = bot.get_cog("Neko")
        view = HelpView(emoji=neko.emoji.get if neko else None,
                        initial="donate", store=bot.store)
        msg = await ctx.send(view=view, files=view.donate_files)
        await _after_donate_send(ctx, view, msg)

    @bot.hybrid_command(name="ping", description="Kiểm tra bot")
    async def ping(ctx):
        await ctx.send(f"Pong! {round(bot.latency * 1000)}ms")

    return bot


def main():
    build_bot().run(config.require_env("DISCORD_TOKEN"))


if __name__ == "__main__":
    main()
