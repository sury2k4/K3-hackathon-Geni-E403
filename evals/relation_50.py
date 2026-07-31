"""Live 50-case benchmark for Smart Catch-up source relationships.

The fixture deliberately mixes strong matches with hard negatives: the same
object in a different place, the same place with a different object, quoted
claims, and competing found reports.  It measures whether the runtime links a
current item to the correct historical source without creating speculative
links.
"""

import asyncio
import json
from datetime import datetime, timedelta, timezone

from app.config import load_settings
from app.models import MessageRecord
from app.services.briefing_service import BriefingService
from app.services.llm.openai_provider import OpenAIProvider


OBJECTS = (
    ("ví da màu đỏ", "ví da màu đỏ"),
    ("thẻ sinh viên màu xanh", "thẻ sinh viên màu xanh"),
    ("áo khoác jean", "áo khoác jean"),
    ("tai nghe không dây", "tai nghe không dây"),
    ("chìa khóa có móc mèo", "chìa khóa có móc mèo"),
)
LOCATIONS = (
    ("phòng C401", "phòng C401"),
    ("sảnh thư viện", "sảnh thư viện"),
    ("căng tin tầng 2", "căng tin tầng 2"),
    ("bãi xe phía Tây", "bãi xe phía Tây"),
    ("phòng lab B203", "phòng lab B203"),
)
NAMES = ("An", "Bình", "Chi", "Dũng", "Hà")


def build_cases() -> list[dict]:
    cases = []
    case_id = 1
    for object_index, (object_name, _) in enumerate(OBJECTS):
        for variant in range(10):
            base = case_id * 10_000
            current_id = base + 1
            matching_id = base + 900
            distractor_id = base + 901
            location = LOCATIONS[(object_index + variant) % len(LOCATIONS)]
            author = NAMES[(object_index + variant) % len(NAMES)]
            positive = variant < 6
            if positive:
                current = (
                    f"{author} vừa nhặt được {object_name} ở {location[0]}, "
                    "đang tìm người bị mất để trả lại."
                )
                recent_match = {
                    "source_message_id": str(matching_id),
                    "item_type": "lost_item",
                    "title": f"Mất {object_name}",
                    "summary": (
                        f"{NAMES[(object_index + 1) % len(NAMES)]} làm rơi "
                        f"{object_name} tại {location[1]}."
                    ),
                    "author_name": NAMES[(object_index + 1) % len(NAMES)],
                }
                expected_related = [str(matching_id)]
            else:
                other_location = LOCATIONS[(object_index + variant + 1) % len(LOCATIONS)]
                current = (
                    f"{author} vừa nhặt được {object_name} ở {location[0]}, "
                    "chưa biết của ai."
                )
                recent_match = {
                    "source_message_id": str(matching_id),
                    "item_type": "lost_item",
                    "title": f"Mất {object_name}",
                    "summary": (
                        f"{NAMES[(object_index + 1) % len(NAMES)]} làm rơi "
                        f"{object_name} tại {other_location[1]}."
                    ),
                    "author_name": NAMES[(object_index + 1) % len(NAMES)],
                }
                expected_related = []
            cases.append(
                {
                    "case_id": f"relation_{case_id:02d}",
                    "messages": [
                        {
                            "message_id": str(current_id),
                            "author_name": author,
                            "content": current,
                        },
                        {
                            "message_id": str(base + 2),
                            "author_name": "Minh",
                            "content": (
                                "Mọi người đừng đoán bừa, chỉ xác nhận khi "
                                "khớp đúng đồ vật và địa điểm."
                            ),
                        },
                        {
                            "message_id": str(base + 3),
                            "author_name": "Lan",
                            "content": "Ai biết thì gửi thông tin rõ ràng nhé.",
                        },
                    ],
                    "recent_items": [
                        recent_match,
                        {
                            "source_message_id": str(distractor_id),
                            "item_type": "lost_item",
                            "title": "Mất đồ khác",
                            "summary": "Một món đồ khác được báo mất ở nơi khác.",
                            "author_name": "Người khác",
                        },
                    ],
                    "expected_items": [
                        {
                            "source_id": str(current_id),
                            "item_type": "lost_item",
                            "related_source_ids": expected_related,
                        }
                    ],
                }
            )
            case_id += 1
    return cases


class EvalRepository:
    def __init__(self, recent_items):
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
    def active_for_llm(self, guild_id):
        return []


async def evaluate_case(provider, case):
    now = datetime.now(timezone.utc)
    messages = [
        MessageRecord(
            message_id=int(message["message_id"]),
            guild_id=1,
            channel_id=2,
            author_id=index + 100,
            author_name=message["author_name"],
            content=message["content"],
            created_at=now + timedelta(seconds=index),
            jump_url=f"https://discord.com/channels/1/2/{message['message_id']}",
        )
        for index, message in enumerate(case["messages"])
    ]
    result = await BriefingService(
        provider,
        EvalRepository(case["recent_items"]),
        EvalDeadlineRepository(),
    ).create(1, 2, messages)
    predicted = {
        (item.source_id, related_id)
        for item in result.items
        for related_id in item.related_source_ids
    }
    expected = {
        (int(item["source_id"]), int(related_id))
        for item in case["expected_items"]
        for related_id in item["related_source_ids"]
    }
    return {
        "case_id": case["case_id"],
        "expected": sorted(expected),
        "predicted": sorted(predicted),
        "item_count": len(result.items),
    }


def metric(results):
    expected = {
        (r["case_id"], *pair)
        for r in results
        for pair in r["expected"]
    }
    predicted = {
        (r["case_id"], *pair)
        for r in results
        for pair in r["predicted"]
    }
    tp = len(expected & predicted)
    precision = tp / len(predicted) if predicted else 1.0
    recall = tp / len(expected) if expected else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    exact = sum(r["expected"] == r["predicted"] for r in results) / len(results)
    return {
        "cases": len(results),
        "positive_relation_cases": sum(bool(r["expected"]) for r in results),
        "true_positive": tp,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "exact_relation_match": exact,
        "failures": [r for r in results if r["expected"] != r["predicted"]],
    }


async def main():
    settings = load_settings()
    provider = OpenAIProvider(
        settings.openai_api_key,
        settings.llm_model,
        settings.timezone,
        settings.embedding_model,
        settings.embedding_dimensions,
    )
    results = []
    for case in build_cases():
        results.append(await evaluate_case(provider, case))
        print(f"evaluated={len(results)}/50", flush=True)
    report = metric(results)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
