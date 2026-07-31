# Discord AI Copilot

Bộ công cụ AI giúp học viên theo kịp khóa học trên Discord: đọc nhanh phần đã
bỏ lỡ, tìm câu hỏi tương tự, theo dõi deadline và biến deadline thành công việc
có thể hành động.

Bot chạy local bằng Docker Compose với:

- Discord bot viết bằng Python;
- GPT-4o mini cho phân tích nội dung và lập kế hoạch;
- `text-embedding-3-small` cho semantic search;
- PostgreSQL 17 + pgvector cho dữ liệu và hybrid retrieval.

## Bộ công cụ

| Tool | Người dùng nhận được gì | Cách dùng chính |
| --- | --- | --- |
| Smart Catch-up | Bản tin ngắn, ưu tiên thông tin quan trọng và link nguồn | `/catchup`, `/scan_now` |
| Ask Before You Ask | Tối đa 3 câu hỏi tương tự từ Forum | `/ask_before`, tự động khi đăng bài |
| Action & Deadline Assistant | Deadline mới/cập nhật/hủy, xác nhận và DM nhắc hạn | Nút xác nhận, `/deadlines` |
| Task & Risk Planner | Task hôm nay, cảnh báo trễ, chia task thành bước nhỏ | `/today`, `/plan`, `/task_done` |
| Server Setup | Chọn channel trực tiếp trong Discord, không phải sửa ID thủ công | `/setup`, `/setup_show` |
| Evals | Benchmark 50 ca cho BM25, pgvector và RRF | `python -m evals.qa_retrieval` |

---

## Tool 1 — Smart Catch-up

### Vấn đề

Học viên quay lại Discord sau nhiều giờ và gặp hàng trăm tin nhắn. Tool lọc phần
cần hành động, tóm tắt và luôn dẫn về tin nhắn gốc.

### Cách dùng

Tóm tắt nội dung trong khoảng thời gian tùy chọn:

```text
/catchup hours:4
```

Admin yêu cầu quét ngay:

```text
/scan_now
```

Alias tương thích bot cũ:

```text
.scan_now
```

Bot cũng tự quét channel nguồn mỗi 2 giờ và gửi kết quả sang channel bản tin.

Mỗi batch chạy hai tầng AI:

```text
GPT-4o mini extractor → policy gates → GPT-4o mini verifier → PostgreSQL
```

Verifier đọc lại message gốc để loại tin đồn, quote cũ, câu hỏi tu từ và source
sai. Có thể tắt lượt kiểm chứng bằng `BRIEFING_VERIFY=false` khi cần giảm chi
phí, nhưng precision sẽ thấp hơn đáng kể.

### Tool ưu tiên nội dung nào?

1. Quyết định và thông tin cần hành động.
2. Deadline mới, thay đổi hoặc bị hủy.
3. Câu hỏi cần phản hồi và mention.
4. Đổi phòng hoặc hủy buổi.
5. Mất đồ và nhặt được đồ.
6. Link Zoom, recording và tài liệu mới.

Nếu không có nội dung quan trọng:

```text
Không có thông tin quan trọng từ lần cuối quét
```

### Đối chiếu thông tin thay vì tóm tắt rời rạc

Tool so sánh message mới với 30 information item gần nhất. Ví dụ:

```text
Nguyễn Tiến Dũng: mất ví màu đỏ gần C401
Rectangle: nhặt được ví màu đỏ gần C401
```

Kết quả sẽ ghi:

```text
Có thể trùng khớp — cần Nguyễn Tiến Dũng và Rectangle xác minh.
```

Kết quả kèm link của thông báo mới và các nguồn liên quan.

### Quy tắc tên người

- Luôn hiển thị Discord display name của người gửi.
- Người gọi `/catchup` cũng được gọi bằng tên như mọi người khác.
- Không đổi riêng người gọi thành “bạn”.
- Nếu AI vẫn tạo summary thiếu tên, formatter sẽ gắn tên nguồn bằng code.
- Nếu AI bỏ sót thông báo mất/nhặt đồ, rule-based fallback sẽ bổ sung item.

### Kiểm soát lỗi

- Chỉ dùng dữ liệu từ message nguồn và lịch sử đã lưu.
- Không biến information item cũ thành thông báo mới.
- Deadline mơ hồ được ghi “cần xác minh TA”.
- Deadline không chắc chắn không tự bật reminder.
- Nếu OpenAI lỗi, bot fallback bằng rule-based extraction.
- Mỗi item đều có Discord jump URL.

---

## Tool 2 — Ask Before You Ask

### Vấn đề

Trước khi đăng câu hỏi mới, học viên có thể kiểm tra xem câu tương tự đã xuất
hiện trong Forum hay chưa.

Forum mặc định:

```text
hoi-dap — 1532247311059648517
```

### Cách dùng

Tìm chủ động:

```text
/ask_before question:Em muốn xem lại slide bài giảng ở đâu?
```

Hoặc đăng câu hỏi trực tiếp vào Forum. Bot sẽ tìm trước và phản hồi nếu có kết
quả tương tự.

Admin ép quét lại Forum:

```text
/qa_reindex limit:2000
```

### Bot đọc Discord Forum như thế nào?

Mỗi Forum post là một Discord thread:

```text
Forum
└─ Post/thread
   ├─ thread name
   ├─ starter message
   └─ replies
```

Bot:

- fetch trực tiếp active threads, không phụ thuộc Discord cache;
- đọc cả archived public threads;
- coi mọi Forum starter là câu hỏi, kể cả không có dấu `?`;
- ghép thread name và starter content thành tài liệu tìm kiếm;
- lưu tất cả post dưới `forum_id`, không lưu nhầm theo `thread_id`;
- dùng jump URL của starter message để mở đúng câu hỏi gốc;
- chỉ tạo lại embedding khi post mới hoặc nội dung thay đổi.

Hiện database local đã index bền vững 82 Forum starter.

### Hybrid search

Tool sử dụng ba tầng:

```text
Query
 ├─ BM25: khớp từ khóa
 ├─ pgvector: khớp ngữ nghĩa
 └─ RRF: hợp nhất hai thứ hạng
      ↓
 Top 3 câu hỏi + Discord jump URL
```

#### BM25

- Chuẩn hóa Unicode và chữ thường.
- Bỏ dấu tiếng Việt để tăng khả năng khớp từ.
- Loại stop words.
- Tính term frequency, document frequency và document length trong PostgreSQL.
- Dùng GIN index trên `search_tokens`.

#### pgvector

- Model: `text-embedding-3-small`.
- Kích thước vector: 1536.
- Cosine similarity.
- HNSW index với `vector_cosine_ops`.

#### Reciprocal Rank Fusion

BM25 và cosine similarity có thang điểm khác nhau. RRF hợp nhất theo thứ hạng:

```text
RRF score = Σ 1 / (k + rank)
```

Mặc định:

```env
QA_RRF_K=60
QA_CANDIDATE_LIMIT=20
QA_VECTOR_MIN_SIMILARITY=0.35
```

### Kết quả benchmark 50 ca

50 câu hỏi thật trong Forum được GPT-4o mini paraphrase rồi dùng làm query:

| Retriever | Recall@1 | Recall@3 | MRR@3 |
| --- | ---: | ---: | ---: |
| BM25 | 92% | 98% | 94,33% |
| pgvector | 92% | 100% | 95,33% |
| RRF | **94%** | 98% | **95,67%** |

Discord jump URL hợp lệ: **100%**.

---

## Tool 3 — Action & Deadline Assistant

### Tool nhận diện gì?

- Deadline bài tập hoặc lab.
- Deadline hackathon.
- Kỳ thi.
- Sự kiện.
- Deadline khác.

Mỗi deadline có `deadline_key` ổn định để bot phân biệt các sự kiện khác nhau.

### Vòng đời deadline

```text
new
 ↓
confirmation card
 ↓
user xác nhận
 ↓
task + reminder

update
 ↓
lưu revision mới
 ↓
cập nhật task
 ↓
xóa reminder cũ
 ↓
needs_reconfirmation

cancel
 ↓
deadline cancelled
 ↓
task todo liên quan cancelled
```

Bot không chỉ so sánh chuỗi ngày giờ. GPT nhận diện loại deadline và đối chiếu
với danh sách deadline đang hoạt động để quyết định `new`, `update` hoặc
`cancel`.

### Human confirmation

Khi tìm thấy deadline rõ ràng, bot gửi card xác nhận. Chỉ sau khi người dùng xác
nhận deadline thuộc về mình:

- `user_deadline` được tạo;
- task cá nhân được tạo;
- reminder được bật;
- bot mới gửi DM.

Deadline không rõ ngày giờ không được bật reminder.

### Reminder

Bot kiểm tra mỗi phút và DM một lần tại:

- trước 24 giờ;
- trước 3 giờ;
- trước 1 giờ.

Xem deadline đã xác nhận:

```text
/deadlines
```

---

## Tool 4 — Task & Risk Planner

### Danh sách hôm nay

```text
/today
```

Mỗi task hiển thị:

- task ID;
- tên;
- thời lượng ước tính;
- thời hạn;
- mức rủi ro.

Mức rủi ro:

| Trạng thái | Ý nghĩa |
| --- | --- |
| 🔴 `late` | Không đủ thời gian ước tính |
| 🟠 `at_risk` | Có nguy cơ trễ |
| 🟢 `on_track` | Đúng tiến độ |
| ⚪ `unknown` | Chưa có hạn |

### Chia nhỏ task bằng AI

```text
/plan task_id:12
```

GPT-4o mini chia task thành 2–6 bước và phân bổ thời gian. Đây là thao tác AI
chủ động; reminder và risk calculation không gọi AI.

### Hoàn thành task

```text
/task_done task_id:12
```

Người dùng chỉ có thể thao tác task thuộc về mình.

---

## Tool 5 — Server Setup

Admin chọn channel bằng Discord picker:

```text
/setup
  source:       channel bot quét
  destination:  channel nhận bản tin
  qa:           Forum hoặc Text Channel hỏi đáp
  timezone:     Asia/Ho_Chi_Minh
```

Kiểm tra cấu hình:

```text
/setup_show
```

Sau `/setup`, cấu hình được lưu theo `guild_id` trong PostgreSQL. Không cần sửa
Channel ID hoặc restart Docker khi đổi channel.

Các ID trong `.env` chỉ dùng bootstrap lần đầu:

```env
SOURCE_CHANNEL_ID=1532216876380196864
DESTINATION_CHANNEL_ID=1532239311125086318
QA_CHANNEL_ID=1532247311059648517
```

---

## Tool 6 — Evals và kiểm thử

### Automated tests

Chạy unit test và PostgreSQL integration test trong Docker:

```bash
docker compose --profile test run --rm --build test
```

Trạng thái hiện tại:

```text
24/24 tests passed
```

Test bao gồm:

- deadline create/update/cancel;
- briefing cache;
- extractor/verifier hai lượt và fallback khi verifier lỗi;
- chống lặp lại báo mất đồ đã có trong lịch sử;
- phân biệt khẳng định mất/nhặt với suy đoán và câu hỏi;
- Smart Catch-up name fairness;
- lọc item lịch sử sai;
- Forum starter không có dấu hỏi;
- BM25/RRF arguments;
- pgvector migration;
- bulk index commit nhìn thấy từ kết nối PostgreSQL khác;
- task planning.

Dọn test container mà không dừng bot chính:

```bash
docker compose --profile test stop postgres-test
docker compose --profile test rm -f postgres-test
```

### Live Smart Catch-up eval

Fixture kiểm tra:

- không dùng đại từ “bạn”;
- đủ tên người;
- đối chiếu mất ví và nhặt ví giữa hai batch;
- related source đúng;
- embedding đủ 1536 chiều.

```bash
python -m scripts.test_openai_live
```

Kết quả kỳ vọng:

```text
fair_names=True
cross_batch_match=True
embedding_dimensions=1536
```

### 50-case retrieval eval

```bash
python -m evals.qa_retrieval
```

Runner và phương pháp đo nằm trong [`evals/`](evals/README.md). Đây là live eval
có gọi OpenAI và phát sinh chi phí.

### Relation benchmark — 50 ca khó

Chạy bộ kiểm tra riêng cho quan hệ giữa tin hiện tại và nguồn lịch sử:

```bash
python -m evals.relation_50
```

Bộ này gồm 30 quan hệ đúng và 20 hard-negative (cùng đồ nhưng khác địa điểm,
cùng địa điểm nhưng khác đồ, hoặc nguồn gây nhiễu). Runner đo precision, recall,
F1 và exact relation match. Kết quả live gần nhất: precision **100%**, recall
**80%**, F1 **88,89%**, exact match **88%**.

---

## Quick start

### 1. Yêu cầu

- Docker Engine hoặc Docker Desktop;
- Docker Compose V2;
- Discord bot token;
- OpenAI API key;
- máy local có Internet và phải bật khi muốn bot online.

### 2. Tạo `.env`

```bash
cp .env.example .env
```

Điền tối thiểu:

```env
DISCORD_TOKEN=...
OPENAI_API_KEY=...

SOURCE_CHANNEL_ID=1532216876380196864
DESTINATION_CHANNEL_ID=1532239311125086318
QA_CHANNEL_ID=1532247311059648517

BOT_TIMEZONE=Asia/Ho_Chi_Minh
OPENAI_MODEL=gpt-4o-mini
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
OPENAI_EMBEDDING_DIMENSIONS=1536
BRIEFING_VERIFY=true

SCAN_INTERVAL_HOURS=2
QA_VECTOR_MIN_SIMILARITY=0.35
QA_RRF_K=60
QA_CANDIDATE_LIMIT=20

POSTGRES_DB=discord_copilot
POSTGRES_USER=discord_copilot
POSTGRES_PASSWORD=change_me_local_only
POSTGRES_PORT=5433
```

Docker Compose tự ghi đè `DATABASE_URL` của bot để kết nối hostname `postgres`.

### 3. Chạy

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f bot
```

Kỳ vọng:

```text
bot        Up
postgres   Up (healthy)
```

### 4. Setup trong Discord

```text
/setup
/qa_reindex limit:2000
/setup_show
```

Bot cũng tự index Forum khi khởi động. `/qa_reindex` chỉ cần dùng khi muốn ép
kiểm tra lại.

---

## Discord permissions

OAuth scopes:

- `bot`;
- `applications.commands`.

Permissions:

- View Channels;
- Send Messages;
- Send Messages in Threads;
- Read Message History;
- Embed Links;
- Add Reactions;
- Use Application Commands.

Trong Discord Developer Portal, bật:

- Message Content Intent.

---

## Tool vận hành Docker

| Việc cần làm | Command |
| --- | --- |
| Xem container | `docker compose ps` |
| Theo dõi bot | `docker compose logs -f bot` |
| Restart bot | `docker compose restart bot` |
| Build lại bot | `docker compose up -d --build --force-recreate bot` |
| Dừng và giữ dữ liệu | `docker compose down` |
| Chạy lại | `docker compose up -d` |

PostgreSQL được lưu trong volume:

```text
discord_ai_copilot_postgres_data
```

Không chạy lệnh sau trừ khi muốn xóa toàn bộ dữ liệu:

```bash
docker compose down -v
```

### Kiểm tra số Forum post đã index

```bash
docker compose exec -T postgres sh -c \
  'psql -U "$POSTGRES_USER" "$POSTGRES_DB" -c \
  "SELECT channel_id, COUNT(*) FROM message_index GROUP BY channel_id;"'
```

### Backup

```bash
mkdir -p backups
docker compose exec -T postgres \
  sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  | gzip > backups/discord_copilot.sql.gz
```

---

## Tool map trong source code

```text
app/
├─ bot/cogs/
│  ├─ briefing.py          # Smart Catch-up
│  ├─ qa_search.py         # Ask Before You Ask
│  ├─ deadlines.py         # Deadline UI
│  ├─ reminders.py         # DM reminder
│  ├─ tasks.py             # Today/plan/done
│  └─ setup.py             # Server configuration
├─ services/
│  ├─ briefing_service.py
│  ├─ qa_search_service.py
│  ├─ deadline_service.py
│  ├─ reminder_service.py
│  ├─ task_service.py
│  └─ llm/
│     └─ openai_provider.py
├─ repositories/
│  ├─ qa_repository.py     # BM25 + pgvector + RRF
│  ├─ briefing_repository.py
│  ├─ deadline_repository.py
│  └─ task_repository.py
├─ migrations/
└─ prompts/

evals/
├─ README.md
└─ qa_retrieval.py
```

Quy tắc kiến trúc:

- Cog nhận interaction và format Discord response.
- Service chứa business logic.
- Repository đọc/ghi PostgreSQL.
- LLM provider là nơi duy nhất gọi OpenAI.
- Prompt được tách khỏi Python.
- Reminder, BM25, RRF và risk calculation chạy bằng code thường.

---

## Bảo mật

- Không commit `.env`.
- `.env` bị loại khỏi Git và Docker build context.
- Không hardcode Discord token hoặc OpenAI key.
- PostgreSQL chỉ bind vào `127.0.0.1`.
- Live eval không in API key.
- Nếu token từng xuất hiện công khai, rotate ngay.

Kiểm tra:

```bash
git check-ignore -v .env
git ls-files .env
```

Lệnh thứ hai phải không trả kết quả.
