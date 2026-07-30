# Discord AI Copilot

Discord AI Copilot giúp học viên bắt kịp nội dung khóa học mà không phải đọc lại
hàng trăm tin nhắn. Toàn bộ hệ thống chạy local bằng Docker Compose, gồm:

- một container Python chạy Discord bot;
- một container PostgreSQL 17 + pgvector lưu cấu hình, hybrid search index,
  deadline và task;
- một Docker volume để dữ liệu không mất khi restart hoặc nâng cấp container.

Không cần Render, VPS hay chạy `python bot.py` thủ công.

---

## 1. Ba tính năng chính

### 1.1 Smart Catch-up

Bot quét channel nguồn mỗi hai giờ và ưu tiên:

- quyết định;
- deadline hoặc task;
- mention người đang gọi `/catchup`;
- câu hỏi cần phản hồi;
- đổi phòng hoặc hủy buổi;
- thông báo mất đồ;
- link Zoom, recording và tài liệu mới.

Mỗi mục đều có link về tin nhắn Discord gốc. Người dùng cũng có thể chủ động
gọi:

```text
/catchup hours:4
```

Kết quả của cùng một batch được cache trong PostgreSQL để không gọi OpenAI lại.
Nếu OpenAI tạm lỗi, bot fallback bằng bộ lọc từ khóa và không tự bật reminder cho
deadline không chắc chắn.

Bot luôn hiển thị `author_name` cho mọi nguồn, kể cả người gọi `/catchup`; không
đổi riêng người đó thành “bạn”. Các thông báo mất/nhặt đồ mới được so sánh với
30 information item gần nhất. Khi loại đồ, màu sắc, địa điểm hoặc thời gian có
khả năng trùng, bản tin nêu tên cả hai phía, ghi mức chắc chắn và đính kèm link
nguồn liên quan.

### 1.2 Ask Before You Ask

Channel hỏi đáp hiện được cấu hình mặc định là Discord Forum:

```text
1532247311059648517
```

Bot tự động index khi khởi động và tiếp tục index câu hỏi mới trong:

- thread đang hoạt động;
- thread đã archive;
- các câu hỏi mới được đăng sau khi bot chạy.

Mỗi Forum post được lưu dưới `forum_id`, không phải `thread_id`. Tiêu đề post và
starter message được ghép thành tài liệu tìm kiếm; link kết quả vẫn trỏ thẳng về
starter message gốc.

Tìm kiếm hybrid gồm:

1. **BM25:** khớp từ khóa tiếng Việt đã chuẩn hóa, dựa trên term frequency,
   document frequency và độ dài câu hỏi.
2. **pgvector:** embedding `text-embedding-3-small` tìm câu tương đồng về ngữ
   nghĩa.
3. **RRF:** Reciprocal Rank Fusion hợp nhất thứ hạng BM25 và vector, không cộng
   trực tiếp hai thang điểm khác đơn vị.

Bot trả tối đa ba kết quả cùng link nguồn. Embedding chỉ được tạo cho câu hỏi
mới hoặc câu hỏi có nội dung thay đổi, nên restart không gọi API lại cho toàn bộ
index.

Người dùng có thể chủ động kiểm tra:

```text
/ask_before question:Cách nộp Lab 2 ở đâu?
```

### 1.3 Action & Deadline Assistant

GPT-4o mini trả structured JSON để phân biệt:

- deadline bài tập/lab;
- hackathon;
- kỳ thi;
- sự kiện;
- deadline khác.

Vòng đời:

```text
new / update / cancel
        ↓
validate thời gian + confidence
        ↓
lưu deadline và revision vào PostgreSQL
        ↓
Discord card “Deadline của tôi”
        ↓
người dùng xác nhận
        ↓
tạo user_deadline + task cá nhân
        ↓
DM trước 24h / 3h / 1h
```

Khi deadline đổi:

- revision cũ vẫn được lưu;
- task chưa hoàn thành được cập nhật hạn mới;
- reminder cũ bị xóa;
- người theo dõi chuyển sang `needs_reconfirmation`;
- bot yêu cầu xác nhận lại.

Khi deadline bị hủy, task liên quan đang ở trạng thái `todo` cũng chuyển thành
`cancelled`.

---

## 2. Yêu cầu hệ thống

Bạn cần:

- Docker Desktop hoặc Docker Engine có Docker Compose V2;
- một Discord Bot application;
- một OpenAI API key có quyền gọi `gpt-4o-mini`;
- máy phải hoạt động và có Internet trong thời gian muốn bot online.

Kiểm tra Docker:

```bash
docker --version
docker compose version
```

Nếu dùng Windows + WSL2, hãy bật Docker Desktop và cho phép tích hợp với distro
WSL đang chứa project.

---

## 3. Tạo và cấu hình Discord Bot

### 3.1 Tạo application

1. Mở Discord Developer Portal.
2. Chọn **New Application**.
3. Vào **Bot** → **Add Bot**.
4. Reset/copy bot token và lưu vào `.env`.

Không gửi token qua chat và không commit token lên Git.

### 3.2 Bật intent

Trong **Bot → Privileged Gateway Intents**, bật:

- **Message Content Intent**.

Bot cần intent này để đọc nội dung channel nguồn và các thread trong Forum.

### 3.3 OAuth scopes và permissions

Trong **OAuth2 → URL Generator**, chọn:

- `bot`;
- `applications.commands`.

Các quyền bot nên có:

- View Channels;
- Send Messages;
- Send Messages in Threads;
- Read Message History;
- Embed Links;
- Add Reactions;
- Use Application Commands.

Mời bot vào server test bằng URL do Discord tạo.

---

## 4. Chuẩn bị biến môi trường

Sao chép file mẫu:

```bash
cp .env.example .env
```

Các biến quan trọng:

| Biến | Bắt buộc | Ý nghĩa |
| --- | --- | --- |
| `DISCORD_TOKEN` | Có | Token Discord bot |
| `OPENAI_API_KEY` | Có | OpenAI API key |
| `OPENAI_MODEL` | Có | Mặc định `gpt-4o-mini` |
| `OPENAI_EMBEDDING_MODEL` | Có | Mặc định `text-embedding-3-small` |
| `OPENAI_EMBEDDING_DIMENSIONS` | Có | Phải là `1536` theo schema pgvector |
| `SOURCE_CHANNEL_ID` | Bootstrap | Channel bot đọc nội dung |
| `DESTINATION_CHANNEL_ID` | Bootstrap | Channel nhận bản tổng hợp |
| `QA_CHANNEL_ID` | Bootstrap | Text Channel hoặc Forum hỏi đáp |
| `BOT_TIMEZONE` | Có | Mặc định `Asia/Ho_Chi_Minh` |
| `SCAN_INTERVAL_HOURS` | Có | Chu kỳ quét, mặc định 2 giờ |
| `QA_VECTOR_MIN_SIMILARITY` | Có | Ngưỡng cosine của nhánh vector |
| `QA_RRF_K` | Có | Hằng số làm mượt RRF, mặc định `60` |
| `QA_CANDIDATE_LIMIT` | Có | Số ứng viên mỗi nhánh BM25/vector |
| `FEATURE_QA_SEARCH` | Không | Bật/tắt Ask Before You Ask |
| `FEATURE_TASK_PLANNING` | Không | Bật/tắt `/plan` |
| `POSTGRES_DB` | Có | Tên database local |
| `POSTGRES_USER` | Có | PostgreSQL user local |
| `POSTGRES_PASSWORD` | Có | PostgreSQL password local |
| `POSTGRES_PORT` | Không | Cổng host, mặc định `5433` |

Ba Channel ID mặc định của server demo:

```env
SOURCE_CHANNEL_ID=1532216876380196864
DESTINATION_CHANNEL_ID=1532239311125086318
QA_CHANNEL_ID=1532247311059648517
```

Các ID này chỉ dùng để bootstrap đúng server sở hữu channel ở lần chạy đầu. Sau
đó cấu hình được lưu trong PostgreSQL. Những server khác không thể vô tình dùng
channel của server demo.

Ví dụ cấu hình PostgreSQL local:

```env
DATABASE_URL=postgresql://discord_copilot:change_me_local_only@localhost:5433/discord_copilot
POSTGRES_DB=discord_copilot
POSTGRES_USER=discord_copilot
POSTGRES_PASSWORD=change_me_local_only
POSTGRES_PORT=5433
```

Trong container bot, Docker Compose tự ghi đè `DATABASE_URL` để hostname trở
thành `postgres`. Không đổi URL đó thành `localhost` bên trong Compose.

Nên thay `change_me_local_only` bằng password khác nếu máy có nhiều người dùng.

---

## 5. Khởi chạy bằng Docker

### 5.1 Build và chạy lần đầu

Tại thư mục project:

```bash
docker compose up -d --build
```

Compose sẽ:

1. tải PostgreSQL 17 Alpine;
2. build Python image;
3. tạo volume `discord_ai_copilot_postgres_data`;
4. chờ PostgreSQL healthcheck thành công;
5. chạy migration SQL;
6. đăng nhập Discord;
7. sync slash commands.

### 5.2 Kiểm tra trạng thái

```bash
docker compose ps
```

Kỳ vọng:

```text
postgres   running (healthy)
bot        running
```

Xem log bot:

```bash
docker compose logs -f bot
```

Khi thành công sẽ có:

```text
Đã đăng nhập: ... | Discord AI Copilot sẵn sàng
```

Nhấn `Ctrl+C` chỉ thoát màn hình log, không dừng container.

### 5.3 Dừng và chạy lại

Dừng container nhưng giữ dữ liệu:

```bash
docker compose down
```

Chạy lại:

```bash
docker compose up -d
```

Restart riêng bot:

```bash
docker compose restart bot
```

---

## 6. Thiết lập trong Discord

Sau khi bot online, admin server chạy:

```text
/setup
```

Discord sẽ hiển thị channel picker:

```text
source       → channel chung cần quét
destination  → channel nhận Smart Catch-up
qa           → Forum hoặc Text Channel hỏi đáp
timezone     → Asia/Ho_Chi_Minh
```

Kiểm tra:

```text
/setup_show
```

Sau khi `/setup`, không cần sửa Channel ID trong `.env` hoặc restart Docker khi
đổi channel.

Bot sẽ tự quét lịch sử Forum khi khởi động. Admin vẫn có thể ép kiểm tra lại:

```text
/qa_reindex limit:2000
```

Bot sẽ fetch trực tiếp cả thread đang hoạt động và thread đã archive, không phụ
thuộc Discord cache. Lệnh chỉ tạo embedding cho post chưa có hoặc đã thay đổi.

---

## 7. Danh sách commands

### Cấu hình

| Command | Ai dùng | Chức năng |
| --- | --- | --- |
| `/setup` | Admin | Chọn source, destination, QA channel |
| `/setup_show` | Mọi người | Xem cấu hình server |

### Smart Catch-up

| Command | Ai dùng | Chức năng |
| --- | --- | --- |
| `/catchup hours` | Mọi người | Tóm tắt 1–48 giờ gần nhất |
| `/scan_now` | Admin | Chạy batch scan ngay |
| `.scan_now` | Admin | Alias tương thích bot cũ |

### Ask Before You Ask

| Command | Ai dùng | Chức năng |
| --- | --- | --- |
| `/ask_before question` | Mọi người | Tìm ba câu hỏi tương tự |
| `/qa_reindex limit` | Admin | Index lịch sử Text Channel/Forum |

### Deadline và task

| Command | Ai dùng | Chức năng |
| --- | --- | --- |
| `/deadlines` | Mọi người | Xem deadline cá nhân đã xác nhận |
| `/today` | Mọi người | Xem task 24 giờ tới và risk |
| `/task_done task_id` | Chủ task | Đánh dấu hoàn thành |
| `/plan task_id` | Chủ task | GPT chia task thành 2–6 bước |

`/catchup` và `/plan` có cooldown để tránh gọi API liên tục.

---

## 8. Mức ưu tiên thông tin

| Loại | Priority | Cách xử lý |
| --- | --- | --- |
| Hủy buổi/đổi phòng gấp | Critical | Bản tin + cảnh báo riêng ở channel đích |
| Deadline/decision cần hành động | High | Bản tin; deadline có confirmation card |
| Mất đồ | High | Đưa lên đầu bản tổng hợp |
| Câu hỏi cần phản hồi | Medium | Smart Catch-up và link nguồn |
| Zoom/recording/thông báo | Medium | Smart Catch-up |
| Tài liệu mới | Low | Smart Catch-up, không DM |

Deadline không rõ ngày giờ sẽ hiển thị “cần xác minh TA” và không bật reminder.

---

## 9. Cấu trúc source code

```text
app/
├─ main.py                         # composition root
├─ config.py                       # đọc và validate env
├─ bot/
│  ├─ client.py                    # Discord lifecycle
│  ├─ checks.py
│  ├─ views.py                     # buttons
│  └─ cogs/
│     ├─ setup.py
│     ├─ briefing.py
│     ├─ qa_search.py
│     ├─ deadlines.py
│     ├─ tasks.py
│     └─ reminders.py
├─ services/
│  ├─ briefing_service.py
│  ├─ deadline_service.py
│  ├─ qa_search_service.py
│  ├─ task_service.py
│  ├─ reminder_service.py
│  └─ llm/
│     ├─ base.py
│     ├─ openai_provider.py
│     └─ local_provider.py
├─ repositories/
│  ├─ database.py
│  ├─ guild_settings_repository.py
│  ├─ scan_repository.py
│  ├─ briefing_repository.py
│  ├─ qa_repository.py
│  ├─ deadline_repository.py
│  └─ task_repository.py
├─ migrations/
├─ models/
├─ prompts/
└─ utils/
```

Quy tắc:

- Cog chỉ nhận/gửi Discord interaction.
- Service chứa business logic.
- Repository là nơi duy nhất chạy SQL.
- LLM provider là nơi duy nhất gọi OpenAI.
- Reminder, QA similarity và risk calculation không gọi AI.

`bot.py` chỉ là compatibility entrypoint. Docker dùng:

```bash
python -m app.main
```

---

## 10. Database và migration

Migration tự chạy mỗi lần bot khởi động:

```text
app/migrations/001_initial.sql
app/migrations/002_upgrade_legacy.sql
app/migrations/003_hybrid_qa_search.sql
app/migrations/004_information_item_authors.sql
```

Bảng chính:

- `guild_settings`;
- `scan_state`;
- `briefing_cache`;
- `message_index`;
- `information_items`;
- `deadlines`;
- `deadline_versions`;
- `user_deadlines`;
- `tasks`;
- `reminders`.

Không sửa migration đã chạy trên database thật. Khi cần thay đổi schema, tạo file
mới như `004_feature_name.sql`.

`message_index` có hai index phục vụ hybrid retrieval:

- GIN trên `search_tokens` cho BM25;
- HNSW `vector_cosine_ops` trên embedding `vector(1536)`.

Mở PostgreSQL shell:

```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB"'
```

Thoát bằng:

```text
\q
```

---

## 11. Chạy test

### 11.1 Toàn bộ unit + PostgreSQL integration test trong Docker

```bash
docker compose --profile test run --rm test
```

Profile test dùng PostgreSQL riêng, không chạm dữ liệu bot thật.

Dọn container test:

```bash
docker compose --profile test stop postgres-test
docker compose --profile test rm -f postgres-test
```

Không dùng `docker compose down` để dọn test nếu bot chính đang chạy, vì lệnh đó
cũng dừng service `bot` và `postgres` của project.

### 11.2 Test OpenAI key thật

Lệnh sau tạo một API request có tính phí nhỏ. Fixture chỉ chứa dữ liệu giả:

```bash
docker compose run --rm --no-deps bot \
  python -m scripts.test_openai_live
```

Kết quả kỳ vọng:

```text
model=gpt-4o-mini
embedding_model=text-embedding-3-small
embedding_dimensions=1536
fair_names=True
cross_batch_match=True
```

Script không in key. Test sẽ fail nếu AI dùng đại từ “bạn”, bỏ tên một trong
các bên, không liên kết thông báo mất ví với nhặt ví, hoặc embedding sai số chiều.

### 11.3 Test trực tiếp trên host

Nếu đã cài dependencies và PostgreSQL đang chạy:

```bash
python -m unittest discover -s tests -v
python -m scripts.test_openai_live
```

### 11.4 Benchmark retrieval 50 ca

```bash
python -m evals.qa_retrieval
```

Eval lấy 50 câu hỏi thật từ Forum, dùng GPT-4o mini tạo paraphrase rồi đo BM25,
pgvector và RRF. Đây là live eval có tính phí và không chạy tự động trong CI.

Baseline ngày 30/07/2026:

| Retriever | Recall@1 | Recall@3 | MRR@3 |
| --- | ---: | ---: | ---: |
| BM25 | 92% | 98% | 94,33% |
| pgvector | 92% | 100% | 95,33% |
| RRF | 94% | 98% | 95,67% |

Tỷ lệ Discord jump URL hợp lệ là **100%**. Chi tiết phương pháp nằm tại
`evals/README.md`.

---

## 12. Backup và restore PostgreSQL

### 12.1 Backup

Tạo thư mục:

```bash
mkdir -p backups
```

Xuất database:

```bash
docker compose exec -T postgres \
  sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  | gzip > backups/discord_copilot.sql.gz
```

### 12.2 Restore

Dừng bot để tránh ghi dữ liệu trong lúc restore:

```bash
docker compose stop bot
```

Restore:

```bash
gzip -dc backups/discord_copilot.sql.gz \
  | docker compose exec -T postgres \
    sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB"'
```

Chạy bot lại:

```bash
docker compose start bot
```

### 12.3 Xóa toàn bộ dữ liệu

Lệnh dưới đây xóa vĩnh viễn PostgreSQL volume:

```bash
docker compose down -v
```

Chỉ chạy khi chắc chắn muốn reset toàn bộ cấu hình, index, deadline và task.

---

## 13. Cập nhật source code

Sau khi pull code mới:

```bash
git pull
docker compose build --pull bot
docker compose up -d
docker compose logs -f bot
```

PostgreSQL volume được giữ nguyên. Migration mới sẽ tự chạy khi container bot
khởi động.

---

## 14. Troubleshooting

### Bot container restart liên tục

```bash
docker compose ps
docker compose logs --tail=200 bot
```

Kiểm tra:

- `DISCORD_TOKEN` có đúng không;
- `OPENAI_API_KEY` có khoảng trắng cuối dòng không;
- PostgreSQL đã healthy chưa;
- `.env` có tồn tại không.

### PostgreSQL không healthy

```bash
docker compose logs --tail=200 postgres
```

Nếu đã đổi `POSTGRES_PASSWORD` sau khi volume được tạo, PostgreSQL vẫn giữ
password cũ trong volume. Hoặc đổi lại password cũ, hoặc backup rồi reset volume.

### Cổng 5433 đã được dùng

Đổi trong `.env`:

```env
POSTGRES_PORT=5434
DATABASE_URL=postgresql://discord_copilot:password@localhost:5434/discord_copilot
```

Sau đó:

```bash
docker compose up -d
```

Container bot không bị ảnh hưởng vì nó kết nối qua hostname `postgres:5432`.

### Slash command chưa xuất hiện

- xác nhận invite có scope `applications.commands`;
- chờ Discord đồng bộ vài phút;
- kiểm tra log bot có lỗi sync không;
- restart bot:

```bash
docker compose restart bot
```

### Forum không tìm thấy câu hỏi cũ

1. Kiểm tra `/setup_show` có đúng Forum ID.
2. Bot cần View Channel, Read Message History và Send Messages in Threads.
3. Kiểm tra log auto-index:

```bash
docker compose logs bot | grep "QA auto-index"
```

4. Chạy:

```text
/qa_reindex limit:2000
```

5. Kiểm tra số câu đã index:

```bash
docker compose exec -T postgres sh -c \
  'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -c \
  "SELECT channel_id, COUNT(*) FROM message_index GROUP BY channel_id;"'
```

6. Giảm `QA_VECTOR_MIN_SIMILARITY` nhẹ, ví dụ `0.30`, nếu câu viết rất khác
   nhau. BM25 vẫn hoạt động độc lập và RRF sẽ hợp nhất hai nhánh.

### Bot không DM deadline

- bật **Allow direct messages from server members**;
- xác nhận deadline bằng nút **Deadline của tôi**;
- kiểm tra `/deadlines`;
- deadline mơ hồ sẽ không được nhắc tự động.

### OpenAI trả 401

Key sai, bị thu hồi hoặc có khoảng trắng. Tạo key mới và cập nhật `.env`, sau đó:

```bash
docker compose up -d --force-recreate bot
```

### OpenAI trả 429

Tài khoản hết quota hoặc chạm rate limit. Bot sẽ fallback rule-based cho
Smart Catch-up. `/plan` cũng có fallback hai bước cơ bản.

---

## 15. Bảo mật

- `.env` đã nằm trong `.gitignore` và `.dockerignore`.
- Docker build context không chứa `.env`.
- Không hardcode Discord/OpenAI token trong Python hoặc Compose.
- Không đưa database port ra toàn mạng; Compose bind vào `127.0.0.1`.
- Không paste token vào issue, log hoặc ảnh chụp màn hình.
- Nếu token từng xuất hiện trong source hoặc chat công khai, rotate ngay.
- Nên backup database định kỳ trước khi thay đổi migration.

Kiểm tra `.env` không bị Git track:

```bash
git check-ignore -v .env
git ls-files .env
```

Lệnh thứ hai phải không trả kết quả.

---

## 16. Quick start

```bash
cp .env.example .env
# Điền DISCORD_TOKEN và OPENAI_API_KEY
docker compose up -d --build
docker compose logs -f bot
```

Sau khi bot online:

```text
/setup
/qa_reindex limit:2000
/scan_now
/catchup hours:4
```
