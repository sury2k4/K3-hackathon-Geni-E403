import os
import unittest
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.models import DeadlineChange, MessageRecord
from app.repositories.deadline_repository import DeadlineRepository
from app.repositories.database import Database
from app.repositories.guild_settings_repository import GuildSettingsRepository
from app.repositories.qa_repository import QaRepository


@unittest.skipUnless(
    os.getenv("TEST_DATABASE_URL"),
    "Cần TEST_DATABASE_URL trỏ đến PostgreSQL test riêng",
)
class DatabaseIntegrationTests(unittest.TestCase):
    def test_migrations_create_core_tables(self):
        database = Database(os.environ["TEST_DATABASE_URL"])
        try:
            database.migrate()
            rows = database.connection.execute(
                """SELECT table_name FROM information_schema.tables
                   WHERE table_schema='public'"""
            ).fetchall()
            tables = {row["table_name"] for row in rows}
            self.assertTrue(
                {
                    "guild_settings",
                    "message_index",
                    "deadlines",
                    "user_deadlines",
                    "tasks",
                }.issubset(tables)
            )
        finally:
            database.connection.close()

    def test_setup_qa_and_deadline_lifecycle(self):
        database = Database(os.environ["TEST_DATABASE_URL"])
        try:
            database.migrate()
            now = datetime.now(timezone.utc)
            unique = uuid4().int % 1_000_000
            guild_id = 8_000_000 + unique
            user_id = 9_000_000 + unique
            forum_id = 7_000_000 + unique

            settings = GuildSettingsRepository(database.connection).upsert(
                guild_id,
                source_channel_id=forum_id + 1,
                destination_channel_id=forum_id + 2,
                qa_channel_id=forum_id,
                timezone="Asia/Ho_Chi_Minh",
                configured_by=user_id,
                now=now,
            )
            self.assertEqual(settings.qa_channel_id, forum_id)

            qa = QaRepository(database.connection)
            qa.index(
                MessageRecord(
                    message_id=6_000_000 + unique,
                    guild_id=guild_id,
                    channel_id=forum_id,
                    author_id=user_id,
                    author_name="Minh",
                    content="Cho mình hỏi nộp bài Lab 2 ở đâu?",
                    created_at=now,
                    jump_url="https://discord/question",
                ),
                "cho mình hỏi nộp bài lab 2 ở đâu?",
                ["nop", "bai", "lab"],
                True,
                [1.0] + [0.0] * 1535,
            )
            matches = qa.search(
                guild_id,
                forum_id,
                ["nop", "bai", "lab"],
                [1.0] + [0.0] * 1535,
                vector_min_similarity=0.1,
                rrf_k=60,
                candidate_limit=20,
            )
            self.assertEqual(matches[0].jump_url, "https://discord/question")

            deadlines = DeadlineRepository(database.connection)
            key = f"lab-2-{unique}"
            created, changed = deadlines.apply_change(
                guild_id,
                DeadlineChange(
                    deadline_key=key,
                    category="assignment",
                    title="Lab 2",
                    action="new",
                    due_at=now + timedelta(days=2),
                    source_url="https://discord/deadline",
                    confidence="high",
                ),
                now,
            )
            self.assertTrue(changed)
            deadlines.confirm_for_user(user_id, created["id"], now)
            task_rows = database.connection.execute(
                """SELECT * FROM tasks
                   WHERE user_id=%s AND deadline_id=%s AND status='todo'""",
                (user_id, created["id"]),
            ).fetchall()
            self.assertEqual(len(task_rows), 1)

            updated, changed = deadlines.apply_change(
                guild_id,
                DeadlineChange(
                    deadline_key=key,
                    category="assignment",
                    title="Lab 2",
                    action="update",
                    due_at=now + timedelta(days=3),
                    source_url="https://discord/update",
                    confidence="high",
                ),
                now + timedelta(hours=1),
            )
            self.assertTrue(changed)
            self.assertEqual(
                deadlines.user_active(user_id, guild_id)[0]["user_status"],
                "needs_reconfirmation",
            )
            task_due = database.connection.execute(
                """SELECT due_at FROM tasks
                   WHERE user_id=%s AND deadline_id=%s AND status='todo'""",
                (user_id, updated["id"]),
            ).fetchone()["due_at"]
            self.assertEqual(task_due, updated["due_at"])
            deadlines.confirm_for_user(
                user_id, updated["id"], now + timedelta(hours=1)
            )
            self.assertEqual(
                deadlines.user_active(user_id, guild_id)[0]["user_status"],
                "confirmed",
            )
            task_count = database.connection.execute(
                """SELECT COUNT(*) AS count FROM tasks
                   WHERE user_id=%s AND deadline_id=%s AND status='todo'""",
                (user_id, updated["id"]),
            ).fetchone()["count"]
            self.assertEqual(task_count, 1)
        finally:
            database.connection.close()

    def test_qa_bulk_index_is_committed_for_other_connections(self):
        database = Database(os.environ["TEST_DATABASE_URL"])
        observer = Database(os.environ["TEST_DATABASE_URL"])
        try:
            database.migrate()
            unique = uuid4().int % 1_000_000
            message_id = 5_000_000 + unique
            record = MessageRecord(
                message_id=message_id,
                guild_id=4_000_000 + unique,
                channel_id=3_000_000 + unique,
                author_id=2_000_000 + unique,
                author_name="Minh",
                content="Cách xem lại slide bài giảng?",
                created_at=datetime.now(timezone.utc),
                jump_url="https://discord/bulk-index",
                is_question_hint=True,
            )
            indexed = QaRepository(database.connection).bulk_index(
                [
                    (
                        record,
                        "cách xem lại slide bài giảng?",
                        ["cach", "xem", "slide", "bai", "giang"],
                        True,
                        [1.0] + [0.0] * 1535,
                    )
                ]
            )
            visible = observer.connection.execute(
                "SELECT COUNT(*) AS count FROM message_index WHERE message_id=%s",
                (message_id,),
            ).fetchone()["count"]
            self.assertEqual(indexed, 1)
            self.assertEqual(visible, 1)
        finally:
            database.connection.close()
            observer.connection.close()
