import unittest
from datetime import datetime, timezone

from app.models import ImportantItem
from app.services.deadline_service import DeadlineService


class FakeRepository:
    def __init__(self):
        self.changes = []

    def apply_change(self, guild_id, change, now):
        self.changes.append((guild_id, change, now))
        return {"id": 1, "title": change.title}, True


class DeadlineServiceTests(unittest.TestCase):
    def test_rejects_uncertain_deadline(self):
        repository = FakeRepository()
        service = DeadlineService(repository)
        item = ImportantItem(
            source_id=1,
            item_type="deadline",
            priority="high",
            title="Lab",
            summary="Có thể tuần sau",
            action="new",
            deadline_key="lab",
            confidence="low",
        )
        result = service.process(
            10, item, "https://source", datetime.now(timezone.utc)
        )
        self.assertEqual(result, (None, False))
        self.assertEqual(repository.changes, [])

    def test_accepts_high_confidence_update(self):
        repository = FakeRepository()
        service = DeadlineService(repository)
        due = datetime(2026, 8, 5, 17, tzinfo=timezone.utc)
        item = ImportantItem(
            source_id=1,
            item_type="deadline",
            priority="critical",
            title="Hackathon",
            summary="Đổi hạn sang 17h",
            action="update",
            deadline_key="hackathon",
            category="hackathon",
            due_at=due,
            confidence="high",
        )
        deadline, changed = service.process(
            10, item, "https://source", datetime.now(timezone.utc)
        )
        self.assertTrue(changed)
        self.assertEqual(deadline["title"], "Hackathon")
        self.assertEqual(repository.changes[0][1].due_at, due)
