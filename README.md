# Bot riêng Động Yan của Inky 🖤

Bot độc quyền cho server **Động Yan của Inky**, kiểu bot nhà riêng của Nhà trẻ:
một con lo hết cấp độ, nhiệm vụ, ticket, giveaway… thay vì chục bot rời.
Prefix **`iy`** (gõ `iy help`), tiếng Việt tông Yan. Dữ liệu lưu MongoDB,
token qua biến môi trường — không hard-code secret.

## Chức năng

| Nhóm | Chi tiết |
|---|---|
| Cấp độ | XP chat (15–25, cooldown 60s) + XP voice (10/phút, không tính tự tắt nghe); lên cấp báo ở kênh cấp・độ, tự gắn role mốc 1 Người lạ / 5 Khách quen / 10 Người nhà / 20 Tri kỷ / 30 Không thể rời đi |
| Rank/top | `iy rank` card ảnh tông Yan tối, `iy top [chat\|voice]`, `iy topweek` top XP tuần + kênh tuần |
| Daily quest | `iy quest`: 20 tin chat + 30 phút voice mỗi ngày → **x2 XP** đến hết ngày |
| Trigger/tag | `iy trigger add từ -> câu đáp`, tag bot được đáp kiểu Yan, `iy tag @ai lời nhắn` |
| Kiểm duyệt | `iy snipe`, `iy mute @ai 10m lý do`, `iy unmute`, `iy clear N`, `iy lock/unlock` |
| Thống kê | `iy stats` kênh sôi nổi hôm nay + tổng chat/voice; `iy yt` stats kênh YouTube của Inky (có `YOUTUBE_API_KEY` thì hiện sub/view, không thì RSS video mới nhất), `iy ytset UC…` đổi kênh |
| Thông báo/lịch | `iy announce #kênh nội dung`, `iy schedule 2026-12-25 20:00 #kênh nội dung`, `iy schedules`, `iy unschedule <id>` |
| Welcome | Card chào mừng + nút bật/tắt role Ping Video/Event/Gaming/Giveaway ngay trên tin (sống qua restart); `iy pickroles` đăng lại bảng nút |
| Nối từ | `iy noitu start/stop` bot mở ván, chấm ✅/❌, nối lại bằng từ bẫy; `iy goiy <âm>` (từ điển tái dùng từ Himari) |
| Ticket | `iy ticketpanel` menu chọn loại (hỗ trợ/báo cáo/hỏi Inky/giveaway/góp ý) → kênh riêng Ban kỷ luật xem được, nút đóng + lưu transcript vào kênh log |
| Giveaway | `iy giveaway 2h 1 5 <quà>` thả 🎉 tham gia, lọc level tối thiểu, tự quay khi hết giờ, `iy reroll <id tin>` |
| Confession | `iy confess <nội dung>` đăng ẩn danh đánh số, bản log riêng chỉ kênh log (Ban kỷ luật) thấy người gửi để chống lạm dụng |
| Sinh nhật | `iy birthday 09/02`, `iy birthdays`, 8h sáng chúc + gắn role Sinh nhật trong ngày (nếu server có role đó) |
| Log | Xóa/sửa tin, vào/rời server, ban, tạo/xóa kênh → kênh nhật・ký |

Kênh chức năng: bot tự tìm theo tên (welcome, cấp, nhật, confession, ticket,
pick, thông…) hoặc đặt ID trong env (xem `.env.example`). Role mốc đổi qua
`LEVEL_ROLES_JSON` nếu muốn.

## 1. Tạo Discord app (bằng Gmail mới)

1. Đăng nhập https://discord.com/developers/applications bằng tài khoản
   Discord gắn Gmail mới → **New Application** → đặt tên bot (vd `Inky`).
2. Tab **Bot** → **Reset Token** → copy token (chỉ hiện một lần).
   ⚠️ Token là mật khẩu của bot: không gửi qua chat thường, chỉ dán vào
   biến môi trường trên Render / hộp bảo mật.
3. Cùng tab Bot, bật 3 **Privileged Gateway Intents**:
   **Presence** (không bắt buộc), **Server Members Intent**,
   **Message Content Intent** (bắt buộc, thiếu là bot không đọc được lệnh).
4. Tab **OAuth2 → URL Generator**: scope `bot`, quyền: Manage Roles,
   Manage Channels, Kick Members, Moderate Members, Manage Messages,
   Send Messages, Embed Links, Attach Files, Read Message History,
   Add Reactions, Connect. Mở link sinh ra, mời bot vào **Động Yan của Inky**.
5. Trong server: kéo role của bot lên **trên** các role mốc level
   (Người lạ… Không thể rời đi) và role ping, nếu không bot không gắn
   được role. Cho bot xem kênh nhật・ký/confession/ticket.

## 2. Lưu dữ liệu (XP, quest, ticket…)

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

Vào server gõ `iy help`, `iy rank`, `iy quest`, `iy noitu start` để kiểm tra.
