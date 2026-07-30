"""Generate and run a 50-scenario live Smart Catch-up stress evaluation."""

import argparse
import asyncio
from collections import Counter
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import load_settings
from app.models import MessageRecord
from app.services.briefing_service import BriefingService
from app.services.llm.openai_provider import OpenAIProvider


CASE_COUNT = 50
BATCH_SIZE = 10
DATASET_PATH = Path("evals/generated/briefing_extreme_50.json")
ADJUDICATED_PATH = Path(
    "evals/generated/briefing_extreme_50_adjudicated.json"
)
CURATED_PATH = Path("evals/generated/briefing_extreme_50_curated.json")
REPORT_PATH = Path("evals/results/briefing_extreme_latest.json")
ITEM_TYPES = (
    "deadline",
    "decision",
    "question_needs_reply",
    "lost_item",
    "room_change",
    "session_cancel",
    "zoom_recording",
    "new_material",
    "announcement",
)
THEMES = (
    "mất/nhặt đồ với nhiều người tranh nhận, phủ định và nói đùa",
    "deadline mới/cập nhật/hủy bị chen bởi thời gian giả định và quote cũ",
    "đổi phòng/hủy buổi với địa điểm được nhắc nhưng không phải phòng học",
    "Zoom/recording/tài liệu giữa nhiều link quảng cáo và link ví dụ",
    "câu hỏi khóa học cần trả lời xen với tám chuyện và câu hỏi tu từ",
)
JUDGE_COUNT = 3


class EvalRepository:
    def __init__(self, recent_items: list[dict]):
        self.recent_items = recent_items

    def latest_items(self, guild_id, limit=30):
        return self.recent_items[:limit]

    def get_cache(self, key):
        return None

    def save_cache(self, key, guild_id, channel_id, response):
        return None

    def record_item(self, *args):
        return None

    def sources_by_message_ids(self, guild_id, message_ids):
        return []


class EvalDeadlineRepository:
    def __init__(self, active_deadlines: list[dict]):
        self.active_deadlines = active_deadlines

    def active_for_llm(self, guild_id):
        return self.active_deadlines


def dataset_schema(case_count: int) -> dict:
    item_type = {"type": "string", "enum": list(ITEM_TYPES)}
    return {
        "type": "object",
        "properties": {
            "cases": {
                "type": "array",
                "minItems": case_count,
                "maxItems": case_count,
                "items": {
                    "type": "object",
                    "properties": {
                        "case_id": {"type": "string"},
                        "difficulty_reason": {"type": "string"},
                        "messages": {
                            "type": "array",
                            "minItems": 6,
                            "maxItems": 12,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "message_id": {"type": "string"},
                                    "author_name": {"type": "string"},
                                    "content": {"type": "string"},
                                },
                                "required": [
                                    "message_id",
                                    "author_name",
                                    "content",
                                ],
                                "additionalProperties": False,
                            },
                        },
                        "recent_items": {
                            "type": "array",
                            "maxItems": 3,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "source_message_id": {"type": "string"},
                                    "item_type": item_type,
                                    "title": {"type": "string"},
                                    "summary": {"type": "string"},
                                    "author_name": {"type": "string"},
                                },
                                "required": [
                                    "source_message_id",
                                    "item_type",
                                    "title",
                                    "summary",
                                    "author_name",
                                ],
                                "additionalProperties": False,
                            },
                        },
                        "active_deadlines": {
                            "type": "array",
                            "maxItems": 3,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "deadline_key": {"type": "string"},
                                    "category": {"type": "string"},
                                    "title": {"type": "string"},
                                    "due_at": {"type": "string"},
                                    "status": {"type": "string"},
                                },
                                "required": [
                                    "deadline_key",
                                    "category",
                                    "title",
                                    "due_at",
                                    "status",
                                ],
                                "additionalProperties": False,
                            },
                        },
                        "expected_items": {
                            "type": "array",
                            "maxItems": 4,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "source_id": {"type": "string"},
                                    "item_type": item_type,
                                    "related_source_ids": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                },
                                "required": [
                                    "source_id",
                                    "item_type",
                                    "related_source_ids",
                                ],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": [
                        "case_id",
                        "difficulty_reason",
                        "messages",
                        "recent_items",
                        "active_deadlines",
                        "expected_items",
                    ],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["cases"],
        "additionalProperties": False,
    }


async def generate_dataset(provider: OpenAIProvider) -> list[dict]:
    all_cases = []
    for batch_index in range(CASE_COUNT // BATCH_SIZE):
        first_case = batch_index * BATCH_SIZE + 1
        theme = THEMES[batch_index]
        batch_cases = []
        for polarity in ("positive", "negative"):
            normalized_cases = None
            for attempt in range(1, 4):
                is_positive = polarity == "positive"
                response = await provider.client.responses.create(
                    model=provider.model,
                    input=[
                        {
                            "role": "developer",
                            "content": (
                                "Bạn là chuyên gia tạo eval adversarial cho "
                                "Discord Smart Catch-up. Sinh đúng 5 kịch bản "
                                "tiếng Việt cực khó, tự nhiên và có ground truth "
                                "chính xác. Mỗi kịch bản có 6-12 message dài, "
                                "slang, typo, quote, phủ định, giả định, sửa lời, "
                                "đùa, tranh cãi và chi tiết gây nhiễu. "
                                + (
                                    "TẤT CẢ 5 case là POSITIVE: mỗi case có 1-2 "
                                    "current message chứa sự kiện mới, rõ, có thể "
                                    "hành động. expected_items BẮT BUỘC không rỗng "
                                    "và source_id phải đúng một current message."
                                    if is_positive
                                    else
                                    "TẤT CẢ 5 case là NEGATIVE: không có sự kiện "
                                    "mới đáng đưa vào bản tin. expected_items BẮT "
                                    "BUỘC là mảng rỗng; chỉ dùng giả định, quote "
                                    "cũ, tin bị phủ định, reaction, chửi, tranh "
                                    "sở hữu thiếu bằng chứng hoặc câu hỏi tu từ."
                                )
                                + " related_source_ids chỉ dùng khi quan hệ có "
                                "bằng chứng. ID phải nhất quán."
                            ),
                        },
                        {
                            "role": "user",
                            "content": (
                                f"Nhóm case bắt đầu tại {first_case}; polarity="
                                f"{polarity}. Chủ đề trọng tâm: {theme}."
                            ),
                        },
                    ],
                    text={
                        "format": {
                            "type": "json_schema",
                            "name": (
                                f"briefing_extreme_{batch_index + 1}_{polarity}"
                                f"_{attempt}"
                            ),
                            "strict": True,
                            "schema": dataset_schema(5),
                        }
                    },
                    max_output_tokens=12000,
                )
                cases = json.loads(response.output_text)["cases"]
                if len(cases) != 5:
                    continue
                start_index = len(all_cases) + len(batch_cases)
                candidate = [
                    normalize_case_ids(case, start_index + index)
                    for index, case in enumerate(cases)
                ]
                valid = (
                    all(case["expected_items"] for case in candidate)
                    if is_positive
                    else all(not case["expected_items"] for case in candidate)
                )
                if valid:
                    normalized_cases = candidate
                    break
                print(
                    f"regenerate_batch={batch_index + 1} "
                    f"polarity={polarity} attempt={attempt}",
                    flush=True,
                )
            if normalized_cases is None:
                raise AssertionError(
                    f"Batch {batch_index + 1}/{polarity} sai phân bố"
                )
            batch_cases.extend(normalized_cases)
        all_cases.extend(batch_cases)
        print(
            f"generated={len(all_cases)}/{CASE_COUNT}",
            flush=True,
        )
    validate_dataset(all_cases)
    DATASET_PATH.parent.mkdir(parents=True, exist_ok=True)
    DATASET_PATH.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "model": provider.model,
                "cases": all_cases,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return all_cases


def normalize_case_ids(case: dict, case_index: int) -> dict:
    """Replace model-chosen IDs with deterministic numeric IDs."""
    base = (case_index + 1) * 100_000
    current_map = {
        str(message["message_id"]): str(base + index)
        for index, message in enumerate(case["messages"], start=1)
    }
    recent_map = {
        str(item["source_message_id"]): str(base + 50_000 + index)
        for index, item in enumerate(case["recent_items"], start=1)
    }
    id_map = {**recent_map, **current_map}
    messages = [
        {**message, "message_id": current_map[str(message["message_id"])]}
        for message in case["messages"]
    ]
    recent_items = [
        {
            **item,
            "source_message_id": recent_map[str(item["source_message_id"])],
        }
        for item in case["recent_items"]
    ]
    expected_items = []
    for item in case["expected_items"]:
        source_id = current_map.get(str(item["source_id"]))
        if source_id is None:
            continue
        expected_items.append(
            {
                **item,
                "source_id": source_id,
                "related_source_ids": [
                    id_map[str(value)]
                    for value in item["related_source_ids"]
                    if str(value) in id_map
                ],
            }
        )
    return {
        **case,
        "case_id": f"case_{case_index + 1:02d}",
        "messages": messages,
        "recent_items": recent_items,
        "expected_items": expected_items,
    }


def validate_dataset(cases: list[dict], require_balance: bool = True) -> None:
    if len(cases) != CASE_COUNT:
        raise AssertionError(f"Dataset phải có {CASE_COUNT} case")
    all_message_ids = set()
    for case in cases:
        current_ids = {
            int(message["message_id"]) for message in case["messages"]
        }
        if len(current_ids) != len(case["messages"]):
            raise AssertionError(f"{case['case_id']}: message ID bị trùng")
        if all_message_ids & current_ids:
            raise AssertionError("Message ID bị trùng giữa các case")
        all_message_ids |= current_ids
        recent_ids = {
            int(item["source_message_id"]) for item in case["recent_items"]
        }
        for expected in case["expected_items"]:
            if int(expected["source_id"]) not in current_ids:
                raise AssertionError(
                    f"{case['case_id']}: expected source không thuộc current messages"
                )
            if not {
                int(value) for value in expected["related_source_ids"]
            }.issubset(current_ids | recent_ids):
                raise AssertionError(
                    f"{case['case_id']}: related source không tồn tại"
                )
    positive = sum(bool(case["expected_items"]) for case in cases)
    empty = sum(not case["expected_items"] for case in cases)
    if require_balance and (positive != 25 or empty != 25):
        raise AssertionError(
            f"Dataset phải có 25 positive/25 negative, actual={positive}/{empty}"
        )


def load_dataset(path: Path = DATASET_PATH) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    cases = payload["cases"]
    validate_dataset(cases, require_balance=path == DATASET_PATH)
    return cases


def judge_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "maxItems": 4,
                "items": {
                    "type": "object",
                    "properties": {
                        "source_id": {"type": "string"},
                        "item_type": {
                            "type": "string",
                            "enum": list(ITEM_TYPES),
                        },
                        "related_source_ids": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    "required": [
                        "source_id",
                        "item_type",
                        "related_source_ids",
                    ],
                    "additionalProperties": False,
                },
            },
            "rationale": {"type": "string"},
        },
        "required": ["items", "rationale"],
        "additionalProperties": False,
    }


def normalize_judgment(case: dict, judgment: dict) -> dict:
    current_ids = {
        str(message["message_id"]) for message in case["messages"]
    }
    valid_related_ids = current_ids | {
        str(item["source_message_id"]) for item in case["recent_items"]
    }
    by_source = {}
    for item in judgment.get("items", []):
        source_id = str(item["source_id"])
        if source_id not in current_ids:
            continue
        by_source[source_id] = {
            "source_id": source_id,
            "item_type": item["item_type"],
            "related_source_ids": sorted(
                {
                    str(value)
                    for value in item.get("related_source_ids", [])
                    if str(value) in valid_related_ids
                    and str(value) != source_id
                }
            ),
        }
    return {
        "items": sorted(
            by_source.values(),
            key=lambda item: (item["source_id"], item["item_type"]),
        ),
        "rationale": judgment.get("rationale", ""),
    }


async def judge_case(
    provider: OpenAIProvider,
    case: dict,
    judge_index: int,
    semaphore: asyncio.Semaphore,
    progress: dict,
) -> dict:
    async with semaphore:
        response = await provider.client.responses.create(
            model=provider.model,
            input=[
                {
                    "role": "developer",
                    "content": (
                        "Bạn là giám khảo độc lập cho Discord Smart Catch-up. "
                        "Chỉ chọn CURRENT message chứa thông tin MỚI, rõ ràng, "
                        "có thể hành động: deadline chính thức; quyết định; câu "
                        "hỏi khóa học thực sự cần người trả lời; báo mất/nhặt đồ "
                        "ở ngôi thứ nhất và không phải hỏi lại; đổi phòng/hủy "
                        "buổi rõ ràng; link Zoom/recording/tài liệu thực; thông "
                        "báo vận hành quan trọng. Không chọn câu đùa, chửi, "
                        "reaction, tranh nhận đồ, câu hỏi tu từ, suy đoán, tin "
                        "đồn, giả định, quote cũ, phủ định, cảm ơn, lời hứa sẽ "
                        "hỏi người khác, hoặc câu chỉ nhắc lại sự kiện đã có "
                        "trong RECENT ITEMS mà không cập nhật gì. source_id "
                        "phải là ID của current message trực tiếp chứa tín hiệu. "
                        "related_source_ids chỉ gồm nguồn có bằng chứng mạnh là "
                        "cùng đúng sự kiện/đồ vật/deadline; khi chưa chắc để "
                        "rỗng. Thà bỏ sót còn hơn tạo cảnh báo sai."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "messages": case["messages"],
                            "recent_items": case["recent_items"],
                            "active_deadlines": case["active_deadlines"],
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": (
                        f"briefing_ground_truth_{case['case_id']}_"
                        f"{judge_index}"
                    ),
                    "strict": True,
                    "schema": judge_schema(),
                }
            },
            max_output_tokens=2500,
        )
        result = normalize_judgment(
            case, json.loads(response.output_text)
        )
        progress["done"] += 1
        print(
            f"judged={progress['done']}/{CASE_COUNT * JUDGE_COUNT}",
            flush=True,
        )
        return result


def consensus_judgment(judgments: list[dict]) -> tuple[list[dict], dict]:
    item_sets = [
        tuple(
            sorted(
                (item["source_id"], item["item_type"])
                for item in judgment["items"]
            )
        )
        for judgment in judgments
    ]
    set_votes = Counter(item_sets)
    winning_set, winning_votes = set_votes.most_common(1)[0]
    if winning_votes < 2:
        pair_votes = Counter(pair for pairs in item_sets for pair in pairs)
        winning_set = tuple(
            sorted(pair for pair, votes in pair_votes.items() if votes >= 2)
        )

    relation_votes = Counter()
    for judgment in judgments:
        for item in judgment["items"]:
            for related_id in item["related_source_ids"]:
                relation_votes[
                    (
                        item["source_id"],
                        item["item_type"],
                        related_id,
                    )
                ] += 1

    expected_items = []
    for source_id, item_type in winning_set:
        expected_items.append(
            {
                "source_id": source_id,
                "item_type": item_type,
                "related_source_ids": sorted(
                    related_id
                    for (
                        relation_source,
                        relation_type,
                        related_id,
                    ), votes in relation_votes.items()
                    if relation_source == source_id
                    and relation_type == item_type
                    and votes >= 2
                ),
            }
        )
    metadata = {
        "unanimous": len(set(item_sets)) == 1,
        "exact_majority": winning_votes >= 2,
        "winning_votes": winning_votes,
        "judge_item_sets": [
            [list(pair) for pair in item_set] for item_set in item_sets
        ],
        "rationales": [
            judgment["rationale"] for judgment in judgments
        ],
    }
    return expected_items, metadata


async def adjudicate_dataset(
    provider: OpenAIProvider,
    cases: list[dict],
    concurrency: int,
) -> list[dict]:
    semaphore = asyncio.Semaphore(concurrency)
    progress = {"done": 0}
    tasks = [
        judge_case(
            provider,
            case,
            judge_index,
            semaphore,
            progress,
        )
        for case in cases
        for judge_index in range(1, JUDGE_COUNT + 1)
    ]
    flat_judgments = await asyncio.gather(*tasks)
    adjudicated = []
    for index, case in enumerate(cases):
        start = index * JUDGE_COUNT
        judgments = flat_judgments[start : start + JUDGE_COUNT]
        expected_items, metadata = consensus_judgment(judgments)
        adjudicated.append(
            {
                **case,
                "expected_items": expected_items,
                "adjudication": metadata,
            }
        )
    validate_dataset(adjudicated, require_balance=False)
    ADJUDICATED_PATH.parent.mkdir(parents=True, exist_ok=True)
    ADJUDICATED_PATH.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "model": provider.model,
                "judge_count": JUDGE_COUNT,
                "source_dataset": str(DATASET_PATH),
                "cases": adjudicated,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return adjudicated


def convert_recent_items(case: dict) -> list[dict]:
    return [
        {
            **item,
            "source_message_id": int(item["source_message_id"]),
            "author_id": 900_000 + index,
            "source_url": (
                "https://discord.com/channels/1/2/"
                f"{item['source_message_id']}"
            ),
            "priority": "high",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        for index, item in enumerate(case["recent_items"])
    ]


async def evaluate_case(
    provider: OpenAIProvider,
    case: dict,
    semaphore: asyncio.Semaphore,
    progress: dict,
) -> dict:
    async with semaphore:
        now = datetime.now(timezone.utc)
        messages = [
            MessageRecord(
                message_id=int(message["message_id"]),
                guild_id=1,
                channel_id=2,
                author_id=100_000 + index,
                author_name=message["author_name"],
                content=message["content"],
                created_at=now + timedelta(seconds=index),
                jump_url=(
                    "https://discord.com/channels/1/2/"
                    f"{message['message_id']}"
                ),
            )
            for index, message in enumerate(case["messages"])
        ]
        service = BriefingService(
            provider,
            EvalRepository(convert_recent_items(case)),
            EvalDeadlineRepository(case["active_deadlines"]),
        )
        try:
            result = await service.create(1, 2, messages)
            predicted = {
                (item.source_id, item.item_type) for item in result.items
            }
            predicted_relations = {
                (item.source_id, related_id)
                for item in result.items
                for related_id in item.related_source_ids
            }
            error = None
        except Exception as exc:
            predicted = set()
            predicted_relations = set()
            error = f"{type(exc).__name__}: {exc}"
        expected = {
            (int(item["source_id"]), item["item_type"])
            for item in case["expected_items"]
        }
        expected_relations = {
            (int(item["source_id"]), int(related_id))
            for item in case["expected_items"]
            for related_id in item["related_source_ids"]
        }
        progress["done"] += 1
        print(
            f"evaluated={progress['done']}/{CASE_COUNT}",
            flush=True,
        )
        return {
            "case_id": case["case_id"],
            "difficulty_reason": case["difficulty_reason"],
            "expected": sorted(expected),
            "predicted": sorted(predicted),
            "expected_relations": sorted(expected_relations),
            "predicted_relations": sorted(predicted_relations),
            "error": error,
        }


def prf(expected: set, predicted: set) -> dict[str, float]:
    true_positive = len(expected & predicted)
    precision = true_positive / len(predicted) if predicted else float(not expected)
    recall = true_positive / len(expected) if expected else float(not predicted)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {"precision": precision, "recall": recall, "f1": f1}


def build_report(
    results: list[dict],
    model: str,
    cases: list[dict],
) -> dict:
    expected_items = {
        (result["case_id"], source_id, item_type)
        for result in results
        for source_id, item_type in result["expected"]
    }
    predicted_items = {
        (result["case_id"], source_id, item_type)
        for result in results
        for source_id, item_type in result["predicted"]
    }
    expected_relations = {
        (result["case_id"], source_id, related_id)
        for result in results
        for source_id, related_id in result["expected_relations"]
    }
    predicted_relations = {
        (result["case_id"], source_id, related_id)
        for result in results
        for source_id, related_id in result["predicted_relations"]
    }
    exact = sum(
        result["expected"] == result["predicted"]
        and result["expected_relations"] == result["predicted_relations"]
        for result in results
    )
    empty_cases = [
        result for result in results if not result["expected"]
    ]
    clean_empty = sum(not result["predicted"] for result in empty_cases)
    failures = [
        result
        for result in results
        if result["expected"] != result["predicted"]
        or result["expected_relations"] != result["predicted_relations"]
        or result["error"]
    ]
    adjudications = [
        case["adjudication"]
        for case in cases
        if "adjudication" in case
    ]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "label_authority": (
            "documented-product-policy-review"
            if any("curation" in case for case in cases)
            else "llm-consensus-or-generator"
        ),
        "cases": len(results),
        "item_metrics": prf(expected_items, predicted_items),
        "relation_metrics": prf(expected_relations, predicted_relations),
        "exact_match": exact / len(results),
        "empty_case_accuracy": (
            clean_empty / len(empty_cases) if empty_cases else 1.0
        ),
        "api_errors": sum(bool(result["error"]) for result in results),
        "failure_count": len(failures),
        "adjudication": {
            "judge_count": JUDGE_COUNT,
            "cases_adjudicated": len(adjudications),
            "unanimous_rate": (
                sum(item["unanimous"] for item in adjudications)
                / len(adjudications)
                if adjudications
                else None
            ),
            "exact_majority_rate": (
                sum(item["exact_majority"] for item in adjudications)
                / len(adjudications)
                if adjudications
                else None
            ),
        },
        "failure_samples": failures[:15],
        "results": results,
    }


async def run(args) -> None:
    settings = load_settings()
    provider = OpenAIProvider(
        settings.openai_api_key,
        settings.llm_model,
        settings.timezone,
        settings.embedding_model,
        settings.embedding_dimensions,
    )
    if args.evaluate_only:
        if args.raw_labels:
            dataset_path = DATASET_PATH
        elif args.adjudicated_labels:
            dataset_path = ADJUDICATED_PATH
        else:
            dataset_path = CURATED_PATH
        cases = load_dataset(dataset_path)
    elif args.adjudicate_only:
        await adjudicate_dataset(
            provider,
            load_dataset(DATASET_PATH),
            args.concurrency,
        )
        print(f"adjudicated_dataset={ADJUDICATED_PATH}")
        return
    else:
        cases = await generate_dataset(provider)
    if args.generate_only:
        print(f"dataset={DATASET_PATH}")
        return
    if not args.raw_labels and not args.evaluate_only:
        cases = await adjudicate_dataset(
            provider,
            cases,
            args.concurrency,
        )
    semaphore = asyncio.Semaphore(args.concurrency)
    progress = {"done": 0}
    results = await asyncio.gather(
        *[
            evaluate_case(provider, case, semaphore, progress)
            for case in cases
        ]
    )
    report = build_report(results, provider.model, cases)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(
        "dataset="
        f"{dataset_path if args.evaluate_only else ADJUDICATED_PATH}"
    )
    print(f"report={REPORT_PATH}")


def parse_args():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--generate-only", action="store_true")
    mode.add_argument("--adjudicate-only", action="store_true")
    mode.add_argument("--evaluate-only", action="store_true")
    parser.add_argument(
        "--raw-labels",
        action="store_true",
        help="Evaluate generator labels instead of 2/3 judge consensus.",
    )
    parser.add_argument(
        "--adjudicated-labels",
        action="store_true",
        help="Evaluate 2/3 LLM consensus instead of curated product labels.",
    )
    parser.add_argument("--concurrency", type=int, default=5)
    return parser.parse_args()


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
