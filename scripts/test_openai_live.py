"""One paid live call that validates the real OpenAI key and structured output."""

import asyncio
import re
from datetime import datetime, timezone

from app.config import load_settings
from app.models import MessageRecord
from app.services.llm.openai_provider import OpenAIProvider


async def main() -> None:
    settings = load_settings(validate=False)
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY chưa có trong .env")
    provider = OpenAIProvider(
        settings.openai_api_key,
        settings.llm_model,
        settings.timezone,
        settings.embedding_model,
        settings.embedding_dimensions,
    )
    messages = [
        MessageRecord(
            message_id=1001,
            guild_id=1,
            channel_id=2,
            author_id=3,
            author_name="Rectangle",
            content="Mình nhặt được một chiếc ví màu đỏ ở gần phòng C401.",
            created_at=datetime(2026, 8, 1, 8, tzinfo=timezone.utc),
            jump_url="https://discord.com/channels/1/2/1001",
        ),
        MessageRecord(
            message_id=1002,
            guild_id=1,
            channel_id=2,
            author_id=4,
            author_name="Lê Minh",
            content="Phiếu ăn của Lê Minh bị rơi ở hành lang C4.",
            created_at=datetime(2026, 8, 1, 9, tzinfo=timezone.utc),
            jump_url="https://discord.com/channels/1/2/1002",
        ),
    ]
    recent_items = [
        {
            "source_message_id": 900,
            "item_type": "lost_item",
            "title": "Mất ví màu đỏ",
            "summary": (
                "Nguyễn Tiến Dũng làm mất ví màu đỏ gần phòng C401."
            ),
            "author_id": 8,
            "author_name": "Nguyễn Tiến Dũng",
            "source_url": "https://discord.com/channels/1/2/900",
        }
    ]
    briefing = await provider.analyze_messages(
        messages,
        [],
        recent_items,
        focus_user_id=4,
    )
    embedding = await provider.embed_texts(["Cách xem lại slide bài giảng?"])
    combined_text = " ".join(
        [briefing.digest]
        + [f"{item.title} {item.summary}" for item in briefing.items]
    )
    print("live_digest=" + briefing.digest)
    for item in briefing.items:
        print(
            "live_item="
            f"{item.item_type}|{item.title}|{item.summary}|"
            f"related={list(item.related_source_ids)}"
        )
    if re.search(r"\bbạn\b", combined_text, flags=re.IGNORECASE):
        raise AssertionError("Kết quả vẫn dùng đại từ 'bạn'")
    for expected_name in ("Rectangle", "Lê Minh", "Nguyễn Tiến Dũng"):
        if expected_name not in combined_text:
            raise AssertionError(f"Kết quả thiếu tên {expected_name}")
    if not any(900 in item.related_source_ids for item in briefing.items):
        raise AssertionError("Không đối chiếu nguồn mất ví với nguồn nhặt ví")
    if len(embedding[0]) != settings.embedding_dimensions:
        raise AssertionError("Embedding trả sai số chiều")
    print(f"model={settings.llm_model}")
    print(f"embedding_model={settings.embedding_model}")
    print(f"embedding_dimensions={len(embedding[0])}")
    print("fair_names=True")
    print("cross_batch_match=True")
    print(f"digest_present={bool(briefing.digest)}")
    print(f"item_count={len(briefing.items)}")
    print("types=" + ",".join(item.item_type for item in briefing.items))
    print(
        "source_ids="
        + ",".join(str(item.source_id) for item in briefing.items)
    )


if __name__ == "__main__":
    asyncio.run(main())
