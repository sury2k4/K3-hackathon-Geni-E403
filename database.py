from datetime import datetime, timedelta

import psycopg
from psycopg.rows import dict_row


class Database:
    """PostgreSQL repository. Render supplies DATABASE_URL via its private network."""

    def __init__(self, database_url: str):
        self.connection = psycopg.connect(database_url, row_factory=dict_row)
        self._migrate()

    def _migrate(self) -> None:
        self.connection.execute("""
            CREATE TABLE IF NOT EXISTS scan_state (
                source_channel_id BIGINT PRIMARY KEY,
                last_message_id TEXT,
                scanned_at TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS information_items (
                id BIGSERIAL PRIMARY KEY,
                source_message_id TEXT NOT NULL,
                item_type TEXT NOT NULL,
                priority TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                source_url TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL,
                UNIQUE(source_message_id, item_type)
            );
            CREATE TABLE IF NOT EXISTS deadlines (
                id BIGSERIAL PRIMARY KEY,
                deadline_key TEXT NOT NULL UNIQUE,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                due_at TIMESTAMPTZ NOT NULL,
                status TEXT NOT NULL,
                source_url TEXT NOT NULL,
                revision INTEGER NOT NULL DEFAULT 1,
                confirmed_at TIMESTAMPTZ,
                snoozed_until TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS deadline_versions (
                id BIGSERIAL PRIMARY KEY,
                deadline_id BIGINT NOT NULL REFERENCES deadlines(id),
                revision INTEGER NOT NULL,
                due_at TIMESTAMPTZ,
                action TEXT NOT NULL,
                source_url TEXT NOT NULL,
                changed_at TIMESTAMPTZ NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reminders (
                deadline_id BIGINT NOT NULL REFERENCES deadlines(id),
                reminder_kind TEXT NOT NULL,
                sent_at TIMESTAMPTZ NOT NULL,
                PRIMARY KEY(deadline_id, reminder_kind)
            );
            CREATE TABLE IF NOT EXISTS user_preferences (
                user_id BIGINT NOT NULL,
                item_type TEXT NOT NULL,
                muted BOOLEAN NOT NULL DEFAULT FALSE,
                PRIMARY KEY(user_id, item_type)
            );
        """)
        self.connection.commit()

    def last_message_id(self, source_channel_id: int) -> str | None:
        row = self.connection.execute("SELECT last_message_id FROM scan_state WHERE source_channel_id = %s", (source_channel_id,)).fetchone()
        return row["last_message_id"] if row else None

    def complete_scan(self, source_channel_id: int, last_message_id: str, now: datetime) -> None:
        self.connection.execute("""INSERT INTO scan_state(source_channel_id, last_message_id, scanned_at) VALUES (%s, %s, %s)
            ON CONFLICT(source_channel_id) DO UPDATE SET last_message_id=EXCLUDED.last_message_id, scanned_at=EXCLUDED.scanned_at""", (source_channel_id, last_message_id, now))
        self.connection.commit()

    def record_item(self, source_message_id: str, item_type: str, priority: str, title: str, summary: str, source_url: str, now: datetime) -> None:
        self.connection.execute("""INSERT INTO information_items(source_message_id, item_type, priority, title, summary, source_url, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT(source_message_id, item_type) DO NOTHING""", (source_message_id, item_type, priority, title, summary, source_url, now))
        self.connection.commit()

    def latest_items(self, limit: int = 15) -> list[dict]:
        return self.connection.execute("SELECT * FROM information_items ORDER BY id DESC LIMIT %s", (limit,)).fetchall()

    def active_deadlines(self) -> list[dict]:
        return self.connection.execute("SELECT * FROM deadlines WHERE status NOT IN ('cancelled', 'ignored', 'submitted') ORDER BY due_at").fetchall()

    def pending_deadlines(self) -> list[dict]:
        return self.connection.execute("SELECT * FROM deadlines WHERE status='pending_confirmation'").fetchall()

    def get_deadline(self, deadline_id: int) -> dict | None:
        return self.connection.execute("SELECT * FROM deadlines WHERE id = %s", (deadline_id,)).fetchone()

    def upsert_deadline(self, key: str, category: str, title: str, due_at: datetime, action: str, source_url: str, now: datetime) -> tuple[dict, bool]:
        old = self.connection.execute("SELECT * FROM deadlines WHERE deadline_key = %s", (key,)).fetchone()
        changed = old is None or old["due_at"] != due_at or old["status"] in ("cancelled", "ignored")
        if old is None:
            deadline_id, revision = self.connection.execute("""INSERT INTO deadlines(deadline_key, category, title, due_at, status, source_url)
                VALUES (%s, %s, %s, %s, 'pending_confirmation', %s) RETURNING id""", (key, category, title, due_at, source_url)).fetchone()["id"], 1
        elif changed:
            deadline_id, revision = old["id"], old["revision"] + 1
            self.connection.execute("""UPDATE deadlines SET category=%s, title=%s, due_at=%s, status='pending_confirmation', source_url=%s,
                revision=%s, confirmed_at=NULL, snoozed_until=NULL WHERE id=%s""", (category, title, due_at, source_url, revision, deadline_id))
        else:
            return old, False
        self.connection.execute("INSERT INTO deadline_versions(deadline_id, revision, due_at, action, source_url, changed_at) VALUES (%s, %s, %s, %s, %s, %s)", (deadline_id, revision, due_at, action, source_url, now))
        self.connection.commit()
        return self.get_deadline(deadline_id), True

    def cancel_deadline(self, key: str, source_url: str, now: datetime) -> dict | None:
        row = self.connection.execute("SELECT * FROM deadlines WHERE deadline_key = %s", (key,)).fetchone()
        if not row:
            return None
        revision = row["revision"] + 1
        self.connection.execute("UPDATE deadlines SET status='cancelled', revision=%s, source_url=%s WHERE id=%s", (revision, source_url, row["id"]))
        self.connection.execute("INSERT INTO deadline_versions(deadline_id, revision, due_at, action, source_url, changed_at) VALUES (%s, %s, %s, 'cancel', %s, %s)", (row["id"], revision, row["due_at"], source_url, now))
        self.connection.commit()
        return self.get_deadline(row["id"])

    def confirm_deadline(self, deadline_id: int, now: datetime) -> dict | None:
        self.connection.execute("UPDATE deadlines SET status='confirmed', confirmed_at=%s WHERE id=%s AND status='pending_confirmation'", (now, deadline_id))
        self.connection.commit()
        return self.get_deadline(deadline_id)

    def ignore_deadline(self, deadline_id: int) -> None:
        self.connection.execute("UPDATE deadlines SET status='ignored' WHERE id=%s", (deadline_id,))
        self.connection.commit()

    def submit_deadline(self, deadline_id: int) -> None:
        self.connection.execute("UPDATE deadlines SET status='submitted' WHERE id=%s", (deadline_id,))
        self.connection.commit()

    def snooze_deadline(self, deadline_id: int, until: datetime) -> None:
        self.connection.execute("UPDATE deadlines SET snoozed_until=%s WHERE id=%s AND status='confirmed'", (until, deadline_id))
        self.connection.commit()

    def due_reminders(self, now: datetime, offsets: dict[str, int]) -> list[tuple[dict, str]]:
        rows = self.connection.execute("SELECT * FROM deadlines WHERE status='confirmed' AND due_at > %s", (now,)).fetchall()
        result = []
        for row in rows:
            if row["snoozed_until"] and row["snoozed_until"] > now:
                continue
            for kind, seconds in offsets.items():
                already = self.connection.execute("SELECT 1 FROM reminders WHERE deadline_id=%s AND reminder_kind=%s", (row["id"], kind)).fetchone()
                if not already and now >= row["due_at"] - timedelta(seconds=seconds):
                    result.append((row, kind))
        return result

    def mark_reminder_sent(self, deadline_id: int, kind: str, now: datetime) -> None:
        self.connection.execute("INSERT INTO reminders(deadline_id, reminder_kind, sent_at) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (deadline_id, kind, now))
        self.connection.commit()

    def is_muted(self, user_id: int, item_type: str) -> bool:
        row = self.connection.execute("SELECT muted FROM user_preferences WHERE user_id=%s AND item_type=%s", (user_id, item_type)).fetchone()
        return bool(row and row["muted"])

    def set_muted(self, user_id: int, item_type: str, muted: bool) -> None:
        self.connection.execute("""INSERT INTO user_preferences(user_id, item_type, muted) VALUES (%s, %s, %s)
            ON CONFLICT(user_id, item_type) DO UPDATE SET muted=EXCLUDED.muted""", (user_id, item_type, muted))
        self.connection.commit()
