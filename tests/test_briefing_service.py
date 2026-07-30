import unittest
from datetime import datetime, timezone

from app.models import Briefing, ImportantItem, MessageRecord
from app.services.briefing_service import BriefingService


class FakeProvider:
    calls = 0

    async def analyze_messages(
        self, messages, deadlines, recent_items, focus_user_id=None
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

    def latest_items(self, guild_id, limit=30):
        return []

    def sources_by_message_ids(self, guild_id, message_ids):
        return []


class FakeDeadlineRepository:
    def active_for_llm(self, guild_id):
        return []


class HistoricalProvider:
    async def analyze_messages(
        self, messages, deadlines, recent_items, focus_user_id=None
    ):
        return Briefing(
            digest="Có thông tin mất đồ.",
            items=[
                ImportantItem(
                    source_id=900,
                    item_type="lost_item",
                    priority="high",
                    title="Item lịch sử không hợp lệ",
                    summary="Nguồn cũ.",
                    related_source_ids=(messages[0].message_id,),
                )
            ],
        )


class HistoricalRepository(FakeBriefingRepository):
    def latest_items(self, guild_id, limit=30):
        return [
            {
                "source_message_id": 900,
                "author_name": "Người mất",
                "title": "Mất ví",
                "summary": "Người mất làm rơi ví đỏ.",
            }
        ]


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

    async def test_rejects_historical_primary_item_and_restores_omitted_loss(self):
        repository = HistoricalRepository()
        service = BriefingService(
            HistoricalProvider(),
            repository,
            FakeDeadlineRepository(),
        )
        message = MessageRecord(
            message_id=1001,
            guild_id=10,
            channel_id=20,
            author_id=30,
            author_name="Rectangle",
            content="Mình nhặt được một chiếc ví màu đỏ ở C401.",
            created_at=datetime.now(timezone.utc),
            jump_url="https://discord/message/1001",
        )
        result = await service.create(10, 20, [message])
        self.assertEqual([item.source_id for item in result.items], [1001])
        self.assertEqual(result.items[0].item_type, "lost_item")
        self.assertEqual(repository.items[0][1], 1001)
