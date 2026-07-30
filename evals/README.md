# Evals

Folder này chứa benchmark chất lượng sản phẩm, tách biệt với unit/integration
tests trong `tests/`.

## QA retrieval — 50 ca

Chạy:

```bash
python -m evals.qa_retrieval
```

Runner lấy 50 Forum starter đã index trong PostgreSQL, dùng GPT-4o mini tạo một
paraphrase mới cho từng câu, sau đó đo khả năng tìm lại đúng nguồn bằng:

- BM25;
- pgvector cosine similarity;
- Reciprocal Rank Fusion (RRF).

Metric:

- `recall_at_1`: nguồn đúng đứng đầu;
- `recall_at_3`: nguồn đúng nằm trong ba kết quả;
- `mrr_at_3`: thưởng thứ hạng cao hơn trong top 3;
- `valid_link_rate`: mọi kết quả RRF có Discord jump URL hợp lệ.

Đây là live eval có gọi OpenAI và phát sinh chi phí. Kết quả có thể dao động nhẹ
vì paraphrase được tạo lại mỗi lần. Các failure mẫu được in ra để dùng làm dữ
liệu cải thiện tokenizer, embedding threshold và RRF.

## Baseline 2026-07-30

Benchmark trên 50 paraphrase từ Forum `1532247311059648517`:

| Retriever | Recall@1 | Recall@3 | MRR@3 |
| --- | ---: | ---: | ---: |
| BM25 | 92% | 98% | 94,33% |
| pgvector | 92% | 100% | 95,33% |
| RRF | 94% | 98% | 95,67% |

Discord jump URL hợp lệ: **100%**. Baseline này dùng 82 Forum starter đã index;
RRF trượt top 3 ở 1/50 ca.

## Smart Catch-up relevance

Chạy live eval từ scenario mất thẻ:

```bash
python -m evals.briefing_relevance
```

Fixture gồm 8 message: hai thông báo thật và sáu câu hỏi tiếp/đùa/tranh cãi.
Kết quả đạt khi chỉ giữ message `1` và `4`, đồng thời lọc sáu message nhiễu.

## Smart Catch-up extreme — 50 kịch bản

Sinh dataset, chấm nhãn bằng 3 lượt giám khảo và chạy 50 live evaluation calls:

```bash
python -m evals.briefing_extreme
```

Chỉ sinh dataset:

```bash
python -m evals.briefing_extreme --generate-only
```

Áp dụng bộ nhãn policy đã review:

```bash
python -m evals.curate_briefing_extreme
```

Chạy lại trên dataset đã lưu (mặc định dùng nhãn policy):

```bash
python -m evals.briefing_extreme --evaluate-only
```

Chỉ chấm lại nhãn bằng đồng thuận 2/3:

```bash
python -m evals.briefing_extreme --adjudicate-only
```

Thêm `--adjudicated-labels` để đo với đồng thuận AI 2/3 hoặc `--raw-labels` để
kiểm tra nhãn thô do lượt sinh đầu tiên tạo ra. Nhãn policy là thước đo sản phẩm
chính vì loại các deadline tin đồn và sự kiện chỉ lặp lại lịch sử.

Artifact:

- `evals/generated/briefing_extreme_50.json`;
- `evals/generated/briefing_extreme_50_adjudicated.json`;
- `evals/generated/briefing_extreme_50_curated.json`;
- `evals/results/briefing_extreme_latest.json`.

Metric gồm item precision/recall/F1, relation precision/recall/F1, exact match,
độ chính xác trên case hoàn toàn không quan trọng, độ đồng thuận giám khảo và số
lỗi API. Artifact report giữ kết quả của cả 50 case để audit từng false
positive/false negative.

## Smart Catch-up baseline sau tối ưu

Pipeline GPT-4o mini extractor + verifier, đo ngày 2026-07-30 trên 50 case với
nhãn policy:

| Metric | Kết quả |
| --- | ---: |
| Item precision | 93,33% |
| Item recall | 93,33% |
| Item F1 | 93,33% |
| Exact match | 96% |
| Empty-case accuracy | 97,22% |
| API errors | 0 |

Hai failure còn lại được giữ trong report: một câu hỏi đổi phòng đã có thông tin
trong lịch sử và một câu xin link chỉ hiểu được khi nối với message trước.
