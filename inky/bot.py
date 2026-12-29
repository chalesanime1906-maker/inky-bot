"""Bot hỗ trợ quản lý Động Yan của Inky — slash `/`, prefix `iy`/`ly` dự phòng."""
import asyncio
import re
import time
from pathlib import Path

import discord
from discord.ext import commands
from discord.http import Route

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
from .cogs_moderation import HISTORY_DYNAMIC_ITEMS, Moderation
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

# Display Name Style giống tên Kou trong hồ sơ: font Neo-Castel/
# Medieval (7), effect Toon (4, gradient nhẹ + viền), xanh băng
# #8ED8FF. Style tính theo từng guild, set qua PATCH members/@me;
# không đổi nickname text/role/invite perms.
NAME_STYLE_PAYLOAD = {
    "display_name_font_id": 7,
    "display_name_effect_id": 4,
    "display_name_colors": [9361663],  # #8ED8FF
}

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
     "**`iyhilo <cược>`** · `/hilo` — Đoán lá sau cao/thấp hơn, bộ bài 52 lá không ra lại lá cũ, bằng hạng là thua\n"
     "**`iyplinko <cược>`** · `/plinko` — Thả bóng qua 8 hàng đinh, ô cuối tới x5.6\n"
     "**`iyroulette <cược> <đỏ/đen/xanh/số>`** · `/roulette` — Đỏ/đen x2, xanh x14, số x36\n"
     "**`iyduathu [cược/con] [1-6...]`** · `/duathu` — Trường đua chung cả kênh: `iyduathu` mở trường 30 giây, mọi người vào vé nhiều con vd `iyduathu 1000 3 5` (1.000 $/con) hoặc bấm thú trên board, vé thắng x4.5 {em:yan18_horse}{em:yan19_rabbit}{em:yan25_rua}{em:yan25_cao}{em:yan29_gau_truc}{em:yan25_ech}\n"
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
     "Câu thỉnh thoảng vớt rương kho báu lấy **vảy ngọc** (tiền riêng câu cá) để nâng cấp túi/bùa ở nút **Thêm: nâng cấp, giải tuần**; thả cá trong Túi cá cũng được vảy\n"
     "**Giải tuần** theo server: câu là có điểm, hạng 1/2/3 nhận 25.000/15.000/10.000 $ • nút **Câu chờ cắn**: thả câu canh phao, cá cắn bấm Giật cần trong 4 giây, bật Câu liên tục bot tự thả tiếp • **`iyfish album <tên>`** tìm cá • **`iyfish bag`** túi cá • **`iycraft`** shop cần/mồi"),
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
     "**`/rank`** · `iyrank` — Bảng xếp hạng riêng server này: nối từ / Word Chain / Vua / Đổi Chữ"),
    ("vua", "Vua Tiếng Việt", "Sắp xếp chữ cái thành từ đúng",
     "**`start!`** — Bắt đầu Vua Tiếng Việt, nhìn hình sắp xếp chữ thành từ có nghĩa\n"
     "Đoán đúng mỗi vòng **+500 $**, 60 giây/vòng\n"
     "**`stop!`** — Dừng ván Vua\n"
     "Dự phòng: **`/vua`** · `iyvua` · **`/rank`** · `iyrank` xem xếp hạng"),
    ("wordchain", "Nối từ tiếng anh", "Word Chain nối theo chữ cái cuối",
     "**`/noitu english`** · `iynoitu english` — Mở ván Word Chain\n"
     "Gõ từ tiếng Anh bắt đầu bằng chữ cái cuối của từ trước.\n"
     "**Đua ai nối đúng 10 từ trong ván trước thì thắng**, bot thả tick kèm emoji số điểm cạnh từ đúng.\n"
     "**Từ đúng +150 $** · **từ thứ 10 thắng tổng +800 $**\n"
     "Từ đã dùng bị khóa 20 ván, không tự nối 2 lượt liên tiếp.\n"
     "**`stop!`** — Đổi sang ván mới ngay"),
    ("gold", "Kiếm Đô", "Daily, số dư, tặng $, hồ sơ",
     "**`/daily`** · `iydaily` — Điểm danh nhận $ mỗi ngày, giữ chuỗi ngày\n"
     "**`/bal`** · `iybal` — Xem số dư $ và vé\n"
     "**`iydoiticket`** · `/doiticket` — Đổi $ lấy ticket "
     "(1.000.000 $/ticket, không đổi ngược ticket lấy $)\n"
     "**`/me`** · `iyme` — Hồ sơ: $, vé, thắng nối từ/Vua, chuỗi daily\n"
     "**`/give @user <số>`** · `iygive @user <số>` — Tặng $ (vd `2k`; người nhận trần 100.000/ngày)\n"
     "**`/goldtop`** · `iygoldtop` — Bảng xếp hạng Đô\n"
     "**`iywork`** · `/work` — Chọn 1 trong 8 việc, cấp nghề tăng lương nhẹ, sự kiện tăng ca/nghỉ ngơi (hồi 1 giờ)\n"
     "**`iyhunt`** · `/hunt` — Săn thú 180 loài, album/bẫy/nhiệm vụ (hồi 30 phút, mục Săn thú riêng)\n"
     "**`iydig`** · `/dig` — Đào đất tìm xu/đá quý/rương 200-6.000 (hồi 45 phút)\n"
     "**`iywheel`** · `/wheel` — Vòng quay miễn phí trúng tới 10.000 (hồi 12 giờ)\n"
     "**`iycrime`** · `/crime` — Phi vụ 65% ăn 1.500-5.000, bị bắt phạt (hồi 2 giờ)\n"
     "**`iyrob @user`** · `/rob` — Cướp 5-15% $ người khác, thua đền 1.000 (hồi 4 giờ)\n"
     "Kiếm thêm: nối từ Việt +300, nối từ Anh +150/từ đúng, Vua Tiếng Việt +500/vòng, farm/câu cá bán lấy $."),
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
     "**Lịch sử chat** (quản trị, riêng tư): tin xóa/sửa tự báo vào kênh riêng `#lịch-sử-chat` · `/lichsu` · `iylichsu #kênh @người từ-khóa` — tin hiện/đã xóa/đã sửa, lọc + xuất .txt\n"
     "**Cộng đồng**: `/confess` ẩn danh (media/kênh khác +100k) · `/birthday` `/birthdays` · `/pickroles`\n"
     "**Từ điển**: `/report <từ>` báo cáo từ · `/them-tu <từ>` thêm từ nối từ dùng ngay\n"
     "**Ảnh**: `/check-var @user` xem avatar tự xóa (20s 50k/1p 20k) · `/rmbg` xóa nền 200 $\n"
     "**Ticket & giveaway**: `/ticketpanel` · `/close` · `/giveaway` · `/reroll`\n"
     "**Chào người mới** (quản trị): `/testchao` gửi mẫu tin chào vào kênh hiện tại để test\n"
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
     "**`iydoichu [từ]`** · `/wordladder` — Đổi Chữ: nối từ Anh 4 chữ, mỗi bước đổi 1 chữ cái tới đích, bước +350 $, về đích +1.500 $; kênh riêng `iydoichu votan` vô tận, gõ thẳng từ 4 chữ, về đích tự sang ván mới\n"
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
# Bản upload tối ưu từ thẻ gốc 900x1180/181.777 byte: resize
# 640x839 + palette PNG 128 màu còn 60.563 byte, decode QR payload
# giống hệt cả khi thu 320px. Luôn attachment upload: đường này
# đã hiện đúng thật; external URL Discord CDN/proxy học được làm
# ảnh hỏng, raw GitHub chưa chứng minh render MediaGallery thật
# nên không đánh đổi độ chắc chắn lấy tốc độ.
DONATE_CARD_UPLOAD = (Path(__file__).parent / "assets"
                      / "donate_card_640.png")


def donate_file() -> discord.File:
    """Thẻ QR donate bản upload nén, attachment một request."""
    return discord.File(DONATE_CARD_UPLOAD,
                        filename="donate_card_640.png")


def donate_image_with_reason(store=None):
    """(image MediaGallery, files, nguồn).

    Luôn attachment ``donate_card_640.png`` + file upload, không
    external URL, không cache/learn/fetch URL Discord. ``store``
    chỉ giữ tương thích chữ ký cũ.
    """
    return ("donate_card_640.png", [donate_file()],
            "upload-attachment")


def donate_image(store=None):
    """(image cho MediaGallery, files đính kèm)."""
    image, files, _source = donate_image_with_reason(store)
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

    Trang chính gắn thẳng thẻ QR donate (MediaGallery attachment
    PNG nén 640px, bấm phóng to quét được); chọn mục khác bỏ
    gallery, chọn lại "Trang chính • Donate" upload attachment
    trong cùng một request edit, không external/cache/learn URL.
    custom_id cố định + đăng ký setup_hook để select tin cũ sống
    qua restart; ai cũng bấm được.

    Callback dùng đúng MỘT request Discord: claim chống dispatch
    đôi rồi ``response.edit_message`` (ack + edit cùng lúc).
    """

    def __init__(self, author_id: int | None = None, board=None,
                 emoji=None, initial="home", store=None):
        super().__init__(timeout=None)
        self.author_id = author_id  # giữ tương thích, không khóa người bấm
        self._emoji = emoji  # callable tên -> markup emoji custom
        self._store = store  # giữ tương thích, QR không dùng store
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
        self.donate_source = "board"
        self.donate_cache_reason = self.donate_source
        if board is not None:
            self.set_board(board, rows=[[select]])
        elif initial == "donate":
            image, self.donate_files, self.donate_source = \
                donate_image_with_reason(store)
            self.donate_cache_reason = self.donate_source
            self.set_board(donate_embed(self._emoji),
                           image=image, rows=[[select]])
        else:
            image, self.donate_files, self.donate_source = \
                donate_image_with_reason(store)
            self.donate_cache_reason = self.donate_source
            self.set_board(help_home_embed(self._emoji),
                           image=image, rows=[[select]])

    async def _on_select(self, interaction: discord.Interaction):
        started = time.perf_counter()
        async with claim_response(interaction) as claimed:
            if not claimed:
                return  # dispatch đôi/đã ack: không edit lần hai
            value = interaction.data["values"][0]
            message = getattr(interaction, "message", None)
            source = "category"
            files = []
            render_ms = api_ms = 0.0
            try:
                render_started = time.perf_counter()
                if value in ("home", "donate"):
                    image, files, source = \
                        donate_image_with_reason(self._store)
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
                    # Sang mục khác bỏ gallery + gỡ attachment QR.
                    # Về home files có thẻ nén nên attachments được
                    # thay trong cùng request. Tin
                    # cũ chưa V2 bắt buộc attachments tường minh
                    # khi chuyển sang LayoutView.
                    kwargs["attachments"] = []
                render_ms = (time.perf_counter()
                             - render_started) * 1000
                api_started = time.perf_counter()
                await interaction.response.edit_message(**kwargs)
                api_ms = (time.perf_counter() - api_started) * 1000
            except discord.InteractionResponded:
                return  # dispatch trùng object khác đã trả lời
            except Exception as exc:
                print(f"[inky] Help select {value} lỗi sau "
                      f"{time.perf_counter() - started:.2f}s "
                      f"nguồn={source} "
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
            elapsed = time.perf_counter() - started
            # Log gọn mọi select trong giai đoạn debug QR attachment:
            # nguồn + render/api tách rõ, không log URL.
            print(f"[inky] Help select {value} "
                  f"nguồn={source} render={render_ms:.0f}ms "
                  f"api={api_ms:.0f}ms total={elapsed * 1000:.0f}ms")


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
        # Guild đã thử áp name style trong process này: on_ready bắn
        # lại khi reconnect không gọi PATCH trùng; restart áp lại.
        self._name_style_done: set[int] = set()
        self._name_style_task = None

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
                               *ADMIN_DYNAMIC_ITEMS,
                               *HISTORY_DYNAMIC_ITEMS)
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

    async def _apply_name_style(self, guild) -> str:
        """Áp Display Name Style cho bot ở một guild.

        Trả "ok" / "noperm" / "error" / "skip" (đã thử trong process
        này). Thiếu Change Nickname (và không Administrator) thì bỏ
        qua, không gọi API; lỗi API cũng không sập ready/join.
        """
        if guild.id in self._name_style_done:
            return "skip"
        self._name_style_done.add(guild.id)
        perms = getattr(getattr(guild, "me", None),
                        "guild_permissions", None)
        if perms is None or not (getattr(perms, "change_nickname", False)
                                 or getattr(perms, "administrator", False)):
            return "noperm"
        try:
            await self.http.request(
                Route("PATCH", "/guilds/{guild_id}/members/@me",
                      guild_id=guild.id),
                json=dict(NAME_STYLE_PAYLOAD))
        except Exception:
            return "error"
        return "ok"

    async def _apply_name_styles(self, guilds):
        counts = {"ok": 0, "noperm": 0, "error": 0}
        for guild in guilds:
            result = await self._apply_name_style(guild)
            if result in counts:
                counts[result] += 1
        if sum(counts.values()):
            print("[inky] Name style Medieval xanh băng: "
                  f"{counts['ok']} server ok, "
                  f"{counts['noperm']} thiếu quyền Change Nickname, "
                  f"{counts['error']} lỗi.")

    async def on_ready(self):
        print(f"[inky] Đã đăng nhập {self.user} — Động Yan sẵn sàng")
        await self.change_presence(activity=discord.Activity(
            type=discord.ActivityType.watching, name="Động Yan của Inky"))
        # Áp nền không chặn ready; marker theo guild chống trùng
        # khi reconnect bắn on_ready lại.
        if self._name_style_task is None or self._name_style_task.done():
            self._name_style_task = asyncio.create_task(
                self._apply_name_styles(list(self.guilds)))

    async def on_guild_join(self, guild):
        # Server blacklist Admin cog sẽ tự rời ngay: khỏi áp style.
        try:
            doc = self.store.get("admin_meta", "blacklist") or {}
            if guild.id in {int(i) for i in doc.get("ids") or []}:
                return
        except Exception:
            pass
        await self._apply_name_styles([guild])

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

    @bot.hybrid_command(name="help", aliases=["trogiup"], description="Xem lệnh của Inky")
    async def help_cmd(ctx):
        neko = bot.get_cog("Neko")
        view = HelpView(emoji=neko.emoji.get if neko else None,
                        store=bot.store)
        await ctx.send(view=view, files=view.donate_files)
        print(f"[inky] Help gửi nguồn={view.donate_source}")

    @bot.hybrid_command(name="donate", aliases=["ungho"],
                        description="Thẻ QR ủng hộ Inky (VietQR/Napas 247)")
    async def donate_cmd(ctx):
        neko = bot.get_cog("Neko")
        view = HelpView(emoji=neko.emoji.get if neko else None,
                        initial="donate", store=bot.store)
        await ctx.send(view=view, files=view.donate_files)
        print(f"[inky] Donate gửi nguồn={view.donate_source}")

    @bot.hybrid_command(name="ping", description="Kiểm tra bot")
    async def ping(ctx):
        await ctx.send(f"Pong! {round(bot.latency * 1000)}ms")

    return bot


def main():
    build_bot().run(config.require_env("DISCORD_TOKEN"))


if __name__ == "__main__":
    main()
