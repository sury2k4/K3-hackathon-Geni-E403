import os
from datetime import datetime, timedelta, timezone
import unittest
from uuid import uuid4

from database import Database


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Cần TEST_DATABASE_URL trỏ đến PostgreSQL test riêng")
class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.database = Database(os.environ["TEST_DATABASE_URL"])

    def test_deadline_update_requires_new_confirmation(self):
        key = f"lab-2-test-{uuid4()}"
        now = datetime(2026, 8, 1, tzinfo=timezone.utc)
        first, changed = self.database.upsert_deadline(key, "assignment", "Lab 2", datetime(2026, 8, 3, 23, 59, tzinfo=timezone.utc), "new", "https://source/1", now)
        self.assertTrue(changed)
        self.database.confirm_deadline(first["id"], now)

        updated, changed = self.database.upsert_deadline(key, "assignment", "Lab 2", datetime(2026, 8, 4, 5, tzinfo=timezone.utc), "update", "https://source/2", now + timedelta(hours=1))
        self.assertTrue(changed)
        self.assertEqual(updated["status"], "pending_confirmation")
        self.assertEqual(updated["revision"], 2)

    def test_reminder_only_after_confirmation(self):
        key = f"exam-1-test-{uuid4()}"
        now = datetime(2026, 8, 1, 12, tzinfo=timezone.utc)
        deadline, _ = self.database.upsert_deadline(key, "exam", "Exam", now + timedelta(hours=1), "new", "https://source", now)
        self.assertEqual(self.database.due_reminders(now, {"1h": 3600}), [])

        self.database.confirm_deadline(deadline["id"], now)
        reminders = self.database.due_reminders(now, {"1h": 3600})
        self.assertEqual([(row["id"], kind) for row, kind in reminders], [(deadline["id"], "1h")])
