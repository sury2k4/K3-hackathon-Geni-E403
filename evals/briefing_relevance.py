"""Live eval for Smart Catch-up relevance using the reported card conversation."""

import asyncio
from datetime import datetime, timezone

from app.config import load_settings
from app.models import MessageRecord
from app.services.briefing_service import BriefingService
from app.services.llm.openai_provider import OpenAIProvider


class EvalRepository:
    def __init__(self):
        self.recorded = []

    def latest_items(self, guild_id, limit=30):
        return []

    def get_cache(self, key):
        return None

    def save_cache(self, key, guild_id, channel_id, response):
        return None

    def record_item(self, *args):
        self.recorded.append(args)

    def sources_by_message_ids(self, guild_id, message_ids):
        return []


class EvalDeadlineRepository:
    def active_for_llm(self, guild_id):
        return []


async def main() -> None:
    settings = load_settings()
    provider = OpenAIProvider(
        settings.openai_api_key,
        settings.llm_model,
        settings.timezone,
        settings.embedding_model,
        settings.embedding_dimensions,
    )
    fixture = (
        ("khoihoang", "ô vãi tôi làm rơi thẻ học viên rồi"),
        ("khoihoang", "có ai nhặt được thẻ ko"),
        ("Rectangle", "ccó cái thẻ cx rơi"),
        ("Hoàng Quang Minh", "tôi nhặt được thẻ của ai này"),
        ("khoihoang", "sao lại pass"),
        ("khoihoang", "của tôi mà 🙂"),
        ("Rectangle", "điêu"),
        ("Rectangle", "của t mà"),
    )
    now = datetime.now(timezone.utc)
    messages = [
        MessageRecord(
            message_id=index,
            guild_id=1,
            channel_id=2,
            author_id=100 + index,
            author_name=author,
            content=content,
            created_at=now,
            jump_url=f"https://discord.com/channels/1/2/{index}",
        )
        for index, (author, content) in enumerate(fixture, start=1)
    ]
    result = await BriefingService(
        provider,
        EvalRepository(),
        EvalDeadlineRepository(),
    ).create(1, 2, messages)
    kept_ids = [item.source_id for item in result.items]
    if set(kept_ids) != {1, 4} or len(kept_ids) != 2:
        raise AssertionError(
            f"Relevance gate giữ sai message: expected=[1, 4], actual={kept_ids}"
        )
    print("cases=8")
    print("expected_kept=2")
    print(f"actual_kept={len(kept_ids)}")
    print("kept_source_ids=1,4")
    print("noise_filtered=6")
    print("passed=True")


if __name__ == "__main__":
    asyncio.run(main())
