"""Run a paid 50-case retrieval benchmark against the configured Discord Forum."""

import asyncio
import json

from app.config import load_settings
from app.repositories.database import Database
from app.repositories.qa_repository import QaRepository
from app.services.llm.openai_provider import OpenAIProvider
from app.utils.text_cleaning import search_tokens


CASE_COUNT = 50


def rank_of(rows, target_id: int, limit: int = 3) -> int | None:
    for rank, row in enumerate(rows[:limit], start=1):
        message_id = (
            row.message_id if hasattr(row, "message_id") else row["message_id"]
        )
        if message_id == target_id:
            return rank
    return None


def summarize(ranks: list[int | None]) -> dict[str, float]:
    return {
        "recall_at_1": sum(rank == 1 for rank in ranks) / len(ranks),
        "recall_at_3": sum(rank is not None for rank in ranks) / len(ranks),
        "mrr_at_3": sum(1 / rank if rank else 0 for rank in ranks) / len(ranks),
    }


async def make_paraphrases(provider: OpenAIProvider, rows: list[dict]) -> list[dict]:
    payload = [
        {
            "source_id": str(row["message_id"]),
            "question": row["content"][:700],
        }
        for row in rows
    ]
    response = await provider.client.responses.create(
        model=provider.model,
        input=[
            {
                "role": "developer",
                "content": (
                    "Bạn tạo benchmark retrieval tiếng Việt. Với mỗi câu hỏi "
                    "Discord, viết đúng một câu hỏi paraphrase tự nhiên, giữ "
                    "nguyên ý định nhưng thay cách diễn đạt. Không sao chép "
                    "nguyên văn và không thêm đáp án. Giữ nguyên source_id."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(payload, ensure_ascii=False),
            },
        ],
        text={
            "format": {
                "type": "json_schema",
                "name": "qa_retrieval_eval",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "cases": {
                            "type": "array",
                            "minItems": CASE_COUNT,
                            "maxItems": CASE_COUNT,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "source_id": {"type": "string"},
                                    "query": {"type": "string"},
                                },
                                "required": ["source_id", "query"],
                                "additionalProperties": False,
                            },
                        }
                    },
                    "required": ["cases"],
                    "additionalProperties": False,
                },
            }
        },
    )
    cases = json.loads(response.output_text)["cases"]
    expected_ids = {str(row["message_id"]) for row in rows}
    actual_ids = {case["source_id"] for case in cases}
    if len(cases) != CASE_COUNT or actual_ids != expected_ids:
        raise AssertionError("Model không trả đúng 50 source_id duy nhất")
    return cases


async def main() -> None:
    settings = load_settings()
    if not settings.default_qa_channel_id:
        raise RuntimeError("QA_CHANNEL_ID chưa được cấu hình")

    database = Database(settings.database_url)
    try:
        database.migrate()
        rows = database.connection.execute(
            """SELECT message_id,guild_id,channel_id,content,jump_url
               FROM message_index
               WHERE channel_id=%s AND is_question=TRUE
                 AND embedding IS NOT NULL
               ORDER BY created_at DESC
               LIMIT %s""",
            (settings.default_qa_channel_id, CASE_COUNT),
        ).fetchall()
        if len(rows) < CASE_COUNT:
            raise RuntimeError(
                f"Cần ít nhất {CASE_COUNT} câu đã index, hiện có {len(rows)}"
            )

        provider = OpenAIProvider(
            settings.openai_api_key,
            settings.llm_model,
            settings.timezone,
            settings.embedding_model,
            settings.embedding_dimensions,
        )
        cases = await make_paraphrases(provider, rows)
        queries = [case["query"] for case in cases]
        embeddings = await provider.embed_texts(queries)
        repository = QaRepository(database.connection)
        source_by_id = {row["message_id"]: row for row in rows}

        vector_ranks: list[int | None] = []
        bm25_ranks: list[int | None] = []
        rrf_ranks: list[int | None] = []
        valid_links = 0
        failures = []

        for case, embedding in zip(cases, embeddings, strict=True):
            target_id = int(case["source_id"])
            source = source_by_id[target_id]
            vector_rows = repository._vector_search(
                source["guild_id"],
                source["channel_id"],
                embedding,
                settings.qa_vector_min_similarity,
                settings.qa_candidate_limit,
            )
            bm25_rows = repository._bm25_search(
                source["guild_id"],
                source["channel_id"],
                search_tokens(case["query"]),
                settings.qa_candidate_limit,
            )
            fused = repository._rrf(
                vector_rows,
                bm25_rows,
                settings.qa_rrf_k,
                3,
            )
            vector_rank = rank_of(vector_rows, target_id)
            bm25_rank = rank_of(bm25_rows, target_id)
            rrf_rank = rank_of(fused, target_id)
            vector_ranks.append(vector_rank)
            bm25_ranks.append(bm25_rank)
            rrf_ranks.append(rrf_rank)
            valid_links += int(
                bool(fused)
                and all(
                    result.jump_url.startswith("https://discord.com/channels/")
                    for result in fused
                )
            )
            if rrf_rank is None and len(failures) < 10:
                failures.append(
                    {
                        "source_id": target_id,
                        "query": case["query"],
                        "expected": source["content"][:120],
                        "returned_ids": [
                            result.message_id for result in fused
                        ],
                    }
                )

        report = {
            "cases": CASE_COUNT,
            "bm25": summarize(bm25_ranks),
            "pgvector": summarize(vector_ranks),
            "rrf": summarize(rrf_ranks),
            "valid_link_rate": valid_links / CASE_COUNT,
            "rrf_failures_sample": failures,
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        database.connection.close()


if __name__ == "__main__":
    asyncio.run(main())
