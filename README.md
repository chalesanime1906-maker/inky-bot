# Bot riêng Động Yan của Inky 🖤

Bot độc quyền cho server **Động Yan của Inky**, kiểu bot nhà riêng của Nhà trẻ:
một con hỗ trợ quản lý lo ticket, giveaway, thông báo, kiểm duyệt…
thay vì chục bot rời, cộng game nối từ/Gold/tài xỉu. Lệnh **slash `/`** (gõ `/help`), prefix `iy` dự phòng cho mọi lệnh (gõ `iy daily` hay viết liền `iydaily` đều được), `/help` bảng đỏ select 9 mục kiểu Neko, `/rank`/`iyrank` xếp hạng nối từ/Word Chain/Vua,
tiếng Việt tông Yan, embed thẻ gọn viền đỏ thẫm đồng bộ. Không cấp độ/XP. Dữ liệu lưu MongoDB,
token qua biến môi trường — không hard-code secret.

## Chức năng

| Nhóm | Chi tiết |
|---|---|
| Trigger/tag | `/trigger add`, tag bot được đáp kiểu Yan, `/tag @ai lời nhắn` |
| Kiểm duyệt | `/snipe`, `/mute @ai 10m lý do`, `/unmute`, `/clear N`, `/lock` `/unlock` |
| Thống kê | `/stats` kênh sôi nổi hôm nay + kênh tuần; `/yt` stats kênh YouTube của Inky (có `YOUTUBE_API_KEY` thì hiện sub/view, không thì RSS video mới nhất), `/ytset UC…` đổi kênh |
| Thông báo/lịch | `/announce #kênh nội dung`, `/schedule 2026-12-25 20:00 #kênh nội dung`, `/schedules`, `/unschedule <id>` |
| Welcome | Card chào mừng + nút bật/tắt role Ping Video/Event/Gaming/Giveaway ngay trên tin (sống qua restart); `/pickroles` đăng lại bảng nút |
| Nối từ VN | `/noitu start` bot mở ván (từ mở có nhiều đường nối), người nối người, bot chấm check_nk/no_nk, không tự nối 2 lượt, mỗi từ đúng +300 Gold, thưởng thắng +1.300 Gold (từ thắng tổng +1.600), tin thắng gọn kiểu Neko (🏆 @user thắng ván nối từ! / **từ thắng** · +1.600 xu · số dư) rồi tự mở ván mới, cảnh báo sai âm/tự nối/từ khóa tự xóa sau 10 giây; kênh nối・từ luôn có ván khi bot khởi động; `/goiy <âm>` gợi ý từ bẫy (kho 154.986 từ / 6.547 âm đầu) |
| Nối từ EN | `/noitu english` nối theo chữ cái cuối (kho ~315k từ tiếng Anh), mỗi từ đúng +300 Gold, thưởng thắng +1.300 Gold (từ thắng tổng +1.600), tự mở ván mới |
| Vua Tiếng Việt | Gõ `start!` (hoặc `/vua`/`iy vua`): 5 hiệp embed hồng ảnh tile chữ xáo trộn, 60 giây/hiệp, đúng +500 Gold, sai im lặng |
| Gold | `/daily` (hoặc `iy daily`) điểm danh text thường túi vàng + chuỗi ngày + lần nhận tiếp theo, `/bal` 1 dòng số dư, `/me` profile embed xanh (nối từ/Vua/Gold/ticket/streak), `/goldtop` bảng đại gia |
| Tài xỉu | `/taixiu` (hoặc `iy taixiu`, không tham số) mở phòng embed xanh dương 20 nút Xỉu/Tài/Chẵn/Lẻ/Số 3–18, đếm ngược 45 giây (edit mỗi 5 giây), bấm nút mở modal nhập Gold tối đa 250.000, khóa cược thì disabled nút + 3 emoji xúc xắc động, kết quả text mặt xúc xắc = tổng, Tài/Xỉu Chẵn/Lẻ, tổng kết từng người toạch/thắng; tỉ lệ 1:1, đúng số tổng 1:10; `/taixiustats` lịch sử |
| Bầu cua + casino | `/baucua` phòng 30s 6 nút Nai Bầu Gà Cá Cua Tôm (emoji gốc Neko) + modal Gold; `/xu-xi cuoc:<số>`/`iy xuxi <số>` kéo búa bao cược 30-250.000 thắng x2 hòa hoàn, không cược thì đấu người; `iy slot <cược>`, `iy cf up/ngua <cược>` xu quay 10 giây kiểu OwO rồi sửa tin ra kết quả, `iy txx <số 3-18> <cược>`, `iy mine <cược> <số mìn>` lưới 5x5 nút + rút tiền; `/bj cuoc:<số>`/`iy bj <cược>` Blackjack embed Dealer 1 lá úp, nút Hit/Stand, dealer rút tới >=17, thắng x2/blackjack x2.5/hòa hoàn vốn, kết quả ghi rõ tiền nhận/mất |
| Farm/cá/boss/pvp | `iy farm` embed + nút Trồng cây/Trồng tùy chọn (select hạt)/Thu hoạch/Nhổ cây/Mua đất 1 ticket (tối đa 10 ô); `iy farm shop` 4 món đổi mỗi giờ theo người, nút Mua [1]-[4] modal số lượng + Refresh 10.000 Gold, `iy farm buy <1-4> <số>`; `iy craft` cần câu, `iy fish` câu cá túi/autosell, `iy army` đội cá, `iy boss fight` boss tuần, `iy pvp @user` elo + `/pvptop` `/pvpinfo` |
| Party | `/masoi` lobby 8-35 nút Tham gia/Rời/Bắt đầu/Tự chọn role/Hiện role/Cửa Hàng, timeout 5 phút, vai DM (tự chọn role DM 3 lựa chọn 60s), đêm sói cắn/tiên tri soi/bảo vệ, ngày vote treo cổ; `/spyfall` lobby tự đóng 2 phút, 3 chế độ: Cổ Điển tối đa 12, 1 gián điệp không biết địa điểm, hỏi 5p rồi vote 1p, gián điệp đoán địa điểm; CSBĐ1 từ khóa gần giống (gián điệp cầm từ lệch), thảo luận 5p vote 1 vòng; CSBĐ2 tối đa 10, gián điệp 4-5 người:1/6-7:2/8-10:3, 7-8 vòng mỗi vòng 1p thảo luận+1p vote loại 1, DM địa điểm/từ khóa; `/meono` Mèo Nổ lobby 2-10 tự đóng 2 phút, bàn 1 embed sửa mỗi lượt (bộ bài/hướng vòng/chồng bỏ/số bài+Defuse/log), nút Xem bài/Đánh bài ephemeral chọn lá/Rút bài/Bỏ cuộc, đủ Gỡ Bom/Tấn Công cộng lượt rút 2/4/Skip/Shuffle/See the Future/Favor chọn mục tiêu/Nope cửa sổ chờ 10s/combo 2 mèo giống cướp lá, lượt 60s hết giờ tự rút AFK, `nmn stop`/`iy meono stop` dừng khẩn, bỏ cuộc phạt 2.000 Gold + cấm 5 phút, kết thúc thống kê rút/lượt/thời gian, 1v1 đầu hàng/AFK không thưởng |
| Ticket | `/ticketpanel` menu chọn loại (hỗ trợ/báo cáo/hỏi Inky/giveaway/góp ý) → kênh riêng Ban kỷ luật xem được, nút đóng + lưu transcript vào kênh log |
| Giveaway | `/giveaway 2h 1 <quà>` thả 🎉 tham gia, không điều kiện, tự quay khi hết giờ, `/reroll <id tin>` |
| Confession | `/confess <nội dung>` đăng ẩn danh đánh số, bản log riêng chỉ kênh log (Ban kỷ luật) thấy người gửi để chống lạm dụng |
| Sinh nhật | `/birthday 09/02`, `/birthdays`, 8h sáng chúc + gắn role Sinh nhật trong ngày (nếu server có role đó) |
| Log | Xóa/sửa tin, vào/rời server, ban, tạo/xóa kênh → kênh nhật・ký |

Kênh chức năng: bot tự tìm theo tên (welcome, nhật, confession, ticket,
pick, thông…) hoặc đặt ID trong env (xem `.env.example`).
Slash đồng bộ **toàn cục** mỗi lần khởi động: mọi server bot có mặt đều dùng
được lệnh `/` (prefix `iy` vẫn dự phòng). Bot tự xoá bản lệnh riêng guild
Động Yan cũ để không hiện trùng hai bộ lệnh. Lưu ý: server nào mời bot
thiếu scope `applications.commands` thì slash không hiện — mời lại bằng link
OAuth2 đủ scope `bot` + `applications.commands` (không cần kick bot ra).

## 1. Tạo Discord app (bằng Gmail mới)

1. Đăng nhập https://discord.com/developers/applications bằng tài khoản
   Discord gắn Gmail mới → **New Application** → đặt tên bot (vd `Inky`).
2. Tab **Bot** → **Reset Token** → copy token (chỉ hiện một lần).
   ⚠️ Token là mật khẩu của bot: không gửi qua chat thường, chỉ dán vào
   biến môi trường trên Render / hộp bảo mật.
3. Cùng tab Bot, bật 3 **Privileged Gateway Intents**:
   **Presence** (không bắt buộc), **Server Members Intent**,
   **Message Content Intent** (bắt buộc, thiếu là bot không đọc được lệnh).
4. Tab **OAuth2 → URL Generator**: scope `bot` + `applications.commands`, quyền: Manage Roles,
   Manage Channels, Kick Members, Moderate Members, Manage Messages,
   Send Messages, Embed Links, Attach Files, Read Message History,
   Add Reactions, Connect. Mở link sinh ra, mời bot vào server bất kỳ
   (Động Yan của Inky hoặc server khác) — thiếu scope
   `applications.commands` là lệnh `/` không hiện ở server đó.
5. Trong server: kéo role của bot lên trên role ping/sinh nhật để gắn
   được role. Cho bot xem kênh nhật・ký/confession/ticket.

## 2. Lưu dữ liệu (ticket, giveaway, lịch…)

Mặc định bot lưu bền vào file JSON `data/inky_store.json` cạnh thư mục code
(trên Pika là `dong-yan/data/inky_store.json`), ghi atomic sau mỗi thay đổi
nên restart không mất. Đổi vị trí bằng env `DATA_DIR` hoặc `STORE_PATH`.
Thư mục `data/` đã nằm trong `.gitignore`, không đẩy dữ liệu lên GitHub.

Muốn dùng MongoDB thay file: đặt `MONGODB_URI` (MongoDB Atlas gói free:
tạo cluster → Database Access tạo user → Network Access cho phép
`0.0.0.0/0` → copy chuỗi `mongodb+srv://…`). Có `MONGODB_URI` thì bot
dùng Mongo, không thì dùng file JSON trên đĩa host.

## 3. Host Render (free)

1. Đẩy thư mục này lên GitHub (repo riêng), Render → **New Web Service**
   → chọn repo (có sẵn `render.yaml`).
2. Environment: đặt `DISCORD_TOKEN`, `MONGODB_URI` (+ tùy chọn trong
   `.env.example`). Start command `python main.py`.
3. Render free ngủ khi không có traffic: tạo monitor UptimeRobot ping
   URL service mỗi 5 phút (main.py có sẵn web giữ sống, trả lời cả HEAD).
   Lưu ý: mỗi tài khoản Render free chỉ nên 1 service chạy thường trực —
   Himari đang dùng một suất, bot này cần tài khoản Render riêng hoặc
   nâng cấp, cân nhắc trước khi deploy.

## 4. Chạy thử ở máy

```bash
pip install -r requirements.txt
DISCORD_TOKEN=... MONGODB_URI=... python main.py
python -m pytest tests/ -q   # test logic + wiring, không cần token
```

Vào server gõ `/help`, `/stats`, `/noitu start` để kiểm tra.

Emoji trong `inky/assets/emoji/` (`yan8_gold` GIF tiền pixel có cánh động Kou gửi,
`yan11_ticket` vé hồng Fluent 3D cho `iy bal`,
`yan5_bag`, `yan5_check`, `yan5_no`, `yan5_spin`, `yan5_dice`,
`inky_trophy`, `inky_calendar`, `inky_heart`): bot tự tạo application
emoji khi khởi động và in đúng cú pháp `<:tên:id>` / `<a:tên:id>`, không
hiện tên chữ. Ưu tiên ID trong env `EMOJI_<TÊN>_ID`, rồi application
emoji, rồi emoji cùng tên trong server, cuối cùng unicode. Dữ liệu Gold/game lưu cùng store bền trên đĩa host
(Pika `dong-yan/data/inky_store.json`) hoặc Mongo như phần quản lý.
