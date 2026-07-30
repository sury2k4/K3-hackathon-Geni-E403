from datetime import datetime, timedelta

from app.models import DeadlineChange


class DeadlineRepository:
    def __init__(self, connection):
        self.connection = connection

    def active_for_llm(self, guild_id: int) -> list[dict]:
        return self.connection.execute(
            """SELECT deadline_key,category,title,due_at,status,revision
               FROM deadlines WHERE guild_id=%s AND status='active'
               ORDER BY due_at LIMIT 50""",
            (guild_id,),
        ).fetchall()

    def all_active(self) -> list[dict]:
        return self.connection.execute(
            "SELECT * FROM deadlines WHERE status='active'"
        ).fetchall()

    def apply_change(
        self, guild_id: int, change: DeadlineChange, now: datetime
    ) -> tuple[dict | None, bool]:
        old = self.connection.execute(
            "SELECT * FROM deadlines WHERE guild_id=%s AND deadline_key=%s",
            (guild_id, change.deadline_key),
        ).fetchone()
        if change.action == "cancel":
            if not old:
                return None, False
            revision = old["revision"] + 1
            self.connection.execute(
                """UPDATE deadlines SET status='cancelled',revision=%s,
                   source_url=%s,updated_at=%s WHERE id=%s""",
                (revision, change.source_url, now, old["id"]),
            )
            self.connection.execute(
                """UPDATE user_deadlines SET status='cancelled'
                   WHERE deadline_id=%s""",
                (old["id"],),
            )
            self.connection.execute(
                """UPDATE tasks SET status='cancelled'
                   WHERE deadline_id=%s AND status='todo'""",
                (old["id"],),
            )
            self._version(old["id"], revision, change, now)
            self.connection.commit()
            return self.get(old["id"]), True
        if not change.due_at:
            return old, False
        changed = (
            old is None
            or old["due_at"] != change.due_at
            or old["status"] != "active"
        )
        if not changed:
            return old, False
        if old:
            deadline_id = old["id"]
            revision = old["revision"] + 1
            self.connection.execute(
                """UPDATE deadlines SET category=%s,title=%s,due_at=%s,status='active',
                   source_url=%s,revision=%s,updated_at=%s WHERE id=%s""",
                (
                    change.category,
                    change.title,
                    change.due_at,
                    change.source_url,
                    revision,
                    now,
                    deadline_id,
                ),
            )
            self.connection.execute(
                """UPDATE user_deadlines SET status='needs_reconfirmation'
                   WHERE deadline_id=%s AND status='confirmed'""",
                (deadline_id,),
            )
            self.connection.execute(
                "DELETE FROM reminders WHERE deadline_id=%s", (deadline_id,)
            )
            self.connection.execute(
                """UPDATE tasks SET due_at=%s
                   WHERE deadline_id=%s AND status='todo'""",
                (change.due_at, deadline_id),
            )
        else:
            revision = 1
            deadline_id = self.connection.execute(
                """INSERT INTO deadlines
                   (guild_id,deadline_key,category,title,due_at,status,source_url,
                    revision,updated_at)
                   VALUES (%s,%s,%s,%s,%s,'active',%s,%s,%s) RETURNING id""",
                (
                    guild_id,
                    change.deadline_key,
                    change.category,
                    change.title,
                    change.due_at,
                    change.source_url,
                    revision,
                    now,
                ),
            ).fetchone()["id"]
        self._version(deadline_id, revision, change, now)
        self.connection.commit()
        return self.get(deadline_id), True

    def save_pending(self, guild_id, item, source_url, now) -> dict:
        row = self.connection.execute(
            """INSERT INTO pending_deadlines
               (guild_id,deadline_key,category,title,due_at,source_url,confidence,updated_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(guild_id,deadline_key) DO UPDATE SET
                 category=EXCLUDED.category, title=EXCLUDED.title,
                 due_at=COALESCE(EXCLUDED.due_at,pending_deadlines.due_at),
                 source_url=EXCLUDED.source_url, confidence=EXCLUDED.confidence,
                 status='pending', updated_at=EXCLUDED.updated_at
               RETURNING *""",
            (guild_id, item.deadline_key, item.category, item.title, item.due_at,
             source_url, item.confidence, now),
        ).fetchone()
        self.connection.commit()
        return row

    def get_pending(self, guild_id: int, deadline_key: str) -> dict | None:
        row = self.connection.execute(
            """SELECT * FROM pending_deadlines
               WHERE guild_id=%s AND deadline_key=%s AND status IN ('pending','verified')""",
            (guild_id, deadline_key),
        ).fetchone()
        self.connection.commit()
        return row

    def mark_pending_verified(self, guild_id, deadline_key, source_url, now) -> dict:
        row = self.connection.execute(
            """UPDATE pending_deadlines SET status='verified', verified_source_url=%s,
               updated_at=%s WHERE guild_id=%s AND deadline_key=%s
               RETURNING *""",
            (source_url, now, guild_id, deadline_key),
        ).fetchone()
        self.connection.commit()
        return row

    def close_pending(self, guild_id: int, deadline_key: str, now) -> None:
        self.connection.execute(
            """UPDATE pending_deadlines SET status='closed', updated_at=%s
               WHERE guild_id=%s AND deadline_key=%s""",
            (now, guild_id, deadline_key),
        )
        self.connection.commit()

    def _version(
        self, deadline_id: int, revision: int, change: DeadlineChange, now: datetime
    ) -> None:
        self.connection.execute(
            """INSERT INTO deadline_versions
               (deadline_id,revision,action,due_at,source_url,changed_at)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (
                deadline_id,
                revision,
                change.action,
                change.due_at,
                change.source_url,
                now,
            ),
        )

    def get(self, deadline_id: int) -> dict | None:
        return self.connection.execute(
            "SELECT * FROM deadlines WHERE id=%s", (deadline_id,)
        ).fetchone()

    def confirm_for_user(
        self, user_id: int, deadline_id: int, now: datetime
    ) -> dict | None:
        deadline = self.get(deadline_id)
        if not deadline or deadline["status"] != "active":
            return None
        self.connection.execute(
            """INSERT INTO user_deadlines(user_id,deadline_id,status,confirmed_at)
               VALUES (%s,%s,'confirmed',%s)
               ON CONFLICT(user_id,deadline_id) DO UPDATE SET
                 status='confirmed',confirmed_at=EXCLUDED.confirmed_at,
                 snoozed_until=NULL""",
            (user_id, deadline_id, now),
        )
        self.connection.execute(
            """INSERT INTO tasks(guild_id,user_id,deadline_id,title,due_at)
               SELECT %s,%s,%s,%s,%s
               WHERE NOT EXISTS (
                 SELECT 1 FROM tasks
                 WHERE user_id=%s AND deadline_id=%s AND status='todo'
               )""",
            (
                deadline["guild_id"],
                user_id,
                deadline_id,
                deadline["title"],
                deadline["due_at"],
                user_id,
                deadline_id,
            ),
        )
        self.connection.commit()
        return deadline

    def ignore_for_user(self, user_id: int, deadline_id: int, now: datetime) -> None:
        self.connection.execute(
            """INSERT INTO user_deadlines(user_id,deadline_id,status,confirmed_at)
               VALUES (%s,%s,'ignored',%s)
               ON CONFLICT(user_id,deadline_id) DO UPDATE SET status='ignored'""",
            (user_id, deadline_id, now),
        )
        self.connection.commit()

    def user_active(self, user_id: int, guild_id: int) -> list[dict]:
        return self.connection.execute(
            """SELECT d.*,ud.status AS user_status,ud.snoozed_until
               FROM user_deadlines ud JOIN deadlines d ON d.id=ud.deadline_id
               WHERE ud.user_id=%s AND d.guild_id=%s
                 AND ud.status IN ('confirmed','needs_reconfirmation')
               ORDER BY d.due_at""",
            (user_id, guild_id),
        ).fetchall()

    def snooze(
        self, user_id: int, deadline_id: int, until: datetime
    ) -> None:
        self.connection.execute(
            """UPDATE user_deadlines SET snoozed_until=%s
               WHERE user_id=%s AND deadline_id=%s AND status='confirmed'""",
            (until, user_id, deadline_id),
        )
        self.connection.commit()

    def due_reminders(
        self, now: datetime, offsets: dict[str, int]
    ) -> list[tuple[dict, str]]:
        rows = self.connection.execute(
            """SELECT d.*,ud.user_id,ud.snoozed_until
               FROM user_deadlines ud JOIN deadlines d ON d.id=ud.deadline_id
               WHERE ud.status='confirmed' AND d.status='active' AND d.due_at>%s""",
            (now,),
        ).fetchall()
        result = []
        for row in rows:
            if row["snoozed_until"] and row["snoozed_until"] > now:
                continue
            sent_rows = self.connection.execute(
                """SELECT reminder_kind FROM reminders
                   WHERE user_id=%s AND deadline_id=%s""",
                (row["user_id"], row["id"]),
            ).fetchall()
            sent_kinds = {item["reminder_kind"] for item in sent_rows}
            # Pick the nearest qualifying milestone. Older milestones are
            # suppressed once a nearer one was sent, preventing late-confirmed
            # deadlines from producing a burst of stale reminders.
            for kind, seconds in sorted(offsets.items(), key=lambda pair: pair[1]):
                if now < row["due_at"] - timedelta(seconds=seconds):
                    continue
                if kind in sent_kinds:
                    continue
                smaller_sent = any(
                    sent_kind in sent_kinds
                    and offsets.get(sent_kind, seconds + 1) < seconds
                    for sent_kind in sent_kinds
                )
                if smaller_sent:
                    continue
                result.append((row, kind))
                break
        return result

    def mark_reminder(
        self, user_id: int, deadline_id: int, kind: str, now: datetime
    ) -> None:
        self.connection.execute(
            """INSERT INTO reminders(user_id,deadline_id,reminder_kind,sent_at)
               VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (user_id, deadline_id, kind, now),
        )
        self.connection.commit()
