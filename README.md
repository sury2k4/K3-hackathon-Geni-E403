# Discord course briefing bot

Bot quét kênh nguồn mỗi 2 giờ bằng GPT-4o mini, gửi bản tổng hợp sang kênh nhận và lưu toàn bộ trạng thái trong PostgreSQL.

## Cài đặt

1. Sao chép `.env.example` thành `.env`, rồi điền `DISCORD_TOKEN`, `OPENAI_API_KEY` và `OWNER_USER_ID`.
2. Bật **Message Content Intent** cho bot ở Discord Developer Portal.
3. Bot cần quyền Read Message History, View Channel, Send Messages, Embed Links và Add Reactions ở hai kênh.
4. Với local development, đặt `DATABASE_URL` trỏ đến PostgreSQL rồi chạy `python bot.py`.

`OWNER_USER_ID` là User ID Discord của người sẽ xác nhận deadline và nhận DM. Hãy bật Direct Messages từ server đó.

## Luồng deadline

- GPT chỉ đề xuất deadline có thời gian rõ ràng; deadline mới hoặc đổi hạn luôn có nút xác nhận.
- Nút **Đây là deadline của tôi** bật nhắc DM tại 24 giờ, 3 giờ và 1 giờ trước hạn.
- Nút **Không liên quan** loại deadline khỏi dashboard.
- Khi hạn bị thay đổi, mốc cũ được lưu phiên bản, deadline chuyển về chờ xác nhận lại.

## Slash commands

- `/scan_now`: quản trị viên chạy quét ngay.
- `/deadlines`: dashboard deadline cá nhân; có nút Đã nộp và Snooze 1 giờ.
- `/digest`: xem các thông tin quan trọng gần đây.
- `/settings`: bật/tắt DM theo loại thông tin.

## Các loại thông tin

| Loại | Ưu tiên | Hành động |
| --- | --- | --- |
| Deadline | High | Xác nhận bằng nút, sau đó DM 24h/3h/1h |
| Đổi phòng / hủy buổi | Critical | Gửi vào bản tin và DM ngay khi quét |
| Mất đồ | High | Gửi vào bản tin và DM ngay khi quét |
| Zoom / recording / thông báo | Medium | Đưa vào bản tin |
| Tài liệu mới | Low | Đưa vào bản tin |

## Deploy trên Render

Repository đã có `render.yaml`: nó tạo một **Background Worker** và một Render Postgres, rồi tự gán `DATABASE_URL` bằng private connection string. Render Worker không có gói Free, nên Blueprint dùng gói `starter`; database dùng gói `free`.

1. Push các thay đổi lên GitHub.
2. Trong Render, chọn **New > Blueprint**, chọn repository này và deploy.
3. Nhập giá trị secret cho `DISCORD_TOKEN`, `OPENAI_API_KEY`, và `OWNER_USER_ID` khi Render hỏi.
4. Sau deploy, xem Logs có dòng `Đã đăng nhập`. Bot sẽ chạy liên tục; dùng `/scan_now` để kiểm tra ngay.

Không nhập secret vào `render.yaml` hay commit `.env`.
