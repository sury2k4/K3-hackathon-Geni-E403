import unittest
from datetime import datetime, timezone

from app.models import ImportantItem
from app.services.deadline_service import DeadlineService


class FakeRepository:
    def __init__(self):
        self.changes = []
        self.pending = {}

    def apply_change(self, guild_id, change, now):
        self.changes.append((guild_id, change, now))
        return {"id": 1, "title": change.title}, True

    def save_pending(self, guild_id, item, source_url, now):
        self.pending[(guild_id, item.deadline_key)] = {
            "deadline_key": item.deadline_key,
            "category": item.category,
            "title": item.title,
            "due_at": item.due_at,
        }

    def get_pending(self, guild_id, deadline_key):
        return self.pending.get((guild_id, deadline_key))

    def mark_pending_verified(self, guild_id, deadline_key, source_url, now):
        return self.pending[(guild_id, deadline_key)]

    def close_pending(self, guild_id, deadline_key, now):
        pass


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
        self.assertIn((10, "lab"), repository.pending)

    def test_ta_confirmation_links_pending_deadline(self):
        repository = FakeRepository()
        service = DeadlineService(repository)
        due = datetime(2026, 8, 8, 14, tzinfo=timezone.utc)
        pending = ImportantItem(
            source_id=1, item_type="deadline", priority="high", title="Lab 1",
            summary="Hạn chưa chắc", action="new", deadline_key="lab_1",
            category="assignment", due_at=due, confidence="low",
        )
        service.process(10, pending, "https://pending", datetime(2026, 8, 1, tzinfo=timezone.utc))
        confirmation = ImportantItem(
            source_id=2, item_type="deadline_confirmation", priority="high",
            title="Xác minh deadline Lab 1", summary="TA đã xác minh",
            deadline_key="lab_1",
        )
        deadline, verified = service.verify_pending(
            10, confirmation, "https://ta", datetime(2026, 8, 1, tzinfo=timezone.utc)
        )
        self.assertEqual(deadline["title"], "Lab 1")
        self.assertEqual(verified["deadline_key"], "lab_1")
        self.assertEqual(repository.changes[0][1].action, "new")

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
