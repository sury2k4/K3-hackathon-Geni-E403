"""One paid live call that validates the real OpenAI key and structured output."""

import asyncio
from datetime import datetime, timezone

from app.config import load_settings
from app.models import MessageRecord
from app.services.llm.openai_provider import OpenAIProvider


async def main() -> None:
    settings = load_settings(validate=False)
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY chưa có trong .env")
    provider = OpenAIProvider(
        settings.openai_api_key, settings.llm_model, settings.timezone
    )
    messages = [
        MessageRecord(
            message_id=1001,
            guild_id=1,
            channel_id=2,
            author_id=3,
            author_name="TA",
            content=(
                "Deadline Hackathon K3 đổi sang 17:00 ngày 05/08/2026. "
                "Nộp tại https://example.com/submit"
            ),
            created_at=datetime(2026, 8, 1, 8, tzinfo=timezone.utc),
            jump_url="https://discord.com/channels/1/2/1001",
        ),
        MessageRecord(
            message_id=1002,
            guild_id=1,
            channel_id=2,
            author_id=4,
            author_name="Minh",
            content="Mình nhặt được một tai nghe màu đen ở phòng B3.",
            created_at=datetime(2026, 8, 1, 9, tzinfo=timezone.utc),
            jump_url="https://discord.com/channels/1/2/1002",
        ),
    ]
    briefing = await provider.analyze_messages(messages, [], focus_user_id=99)
    print(f"model={settings.llm_model}")
    print(f"digest_present={bool(briefing.digest)}")
    print(f"item_count={len(briefing.items)}")
    print("types=" + ",".join(item.item_type for item in briefing.items))
    print(
        "source_ids="
        + ",".join(str(item.source_id) for item in briefing.items)
    )


if __name__ == "__main__":
    asyncio.run(main())
