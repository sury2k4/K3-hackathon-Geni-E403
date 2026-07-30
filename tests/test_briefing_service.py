import unittest
from datetime import datetime, timezone

from app.models import Briefing, ImportantItem, MessageRecord
from app.services.briefing_service import BriefingService


class FakeProvider:
    calls = 0

    async def analyze_messages(
        self, messages, deadlines, focus_user_id=None
    ):
        self.calls += 1
        return Briefing(
            digest="Có một deadline.",
            items=[
                ImportantItem(
                    source_id=messages[0].message_id,
                    item_type="deadline",
                    priority="high",
                    title="Lab 2",
                    summary="Nộp Lab 2.",
                )
            ],
        )


class FakeBriefingRepository:
    def __init__(self):
        self.cache = {}
        self.items = []

    def get_cache(self, key):
        return self.cache.get(key)

    def save_cache(self, key, guild_id, channel_id, response):
        self.cache[key] = response

    def record_item(self, *args):
        self.items.append(args)


class FakeDeadlineRepository:
    def active_for_llm(self, guild_id):
        return []


class BriefingServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_caches_same_message_batch(self):
        provider = FakeProvider()
        repository = FakeBriefingRepository()
        service = BriefingService(
            provider, repository, FakeDeadlineRepository()
        )
        message = MessageRecord(
            message_id=1,
            guild_id=10,
            channel_id=20,
            author_id=30,
            author_name="TA",
            content="Deadline Lab 2 là 23:59 ngày 03/08/2026",
            created_at=datetime.now(timezone.utc),
            jump_url="https://discord/message/1",
        )
        first = await service.create(10, 20, [message])
        second = await service.create(10, 20, [message])
        self.assertFalse(first.cached)
        self.assertTrue(second.cached)
        self.assertEqual(provider.calls, 1)
        self.assertEqual(second.items[0].title, "Lab 2")
