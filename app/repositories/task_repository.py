from datetime import datetime


class TaskRepository:
    def __init__(self, connection):
        self.connection = connection

    def create(
        self,
        guild_id: int,
        user_id: int,
        title: str,
        estimated_minutes: int,
        due_at: datetime | None,
        deadline_id: int | None = None,
    ) -> dict:
        row = self.connection.execute(
            """INSERT INTO tasks
               (guild_id,user_id,deadline_id,title,estimated_minutes,due_at)
               VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                guild_id,
                user_id,
                deadline_id,
                title,
                estimated_minutes,
                due_at,
            ),
        ).fetchone()
        self.connection.commit()
        return row

    def today(self, guild_id: int, user_id: int, now: datetime) -> list[dict]:
        return self.connection.execute(
            """SELECT * FROM tasks
               WHERE guild_id=%s AND user_id=%s AND status='todo'
                 AND (due_at IS NULL OR due_at < %s + INTERVAL '24 hours')
               ORDER BY due_at NULLS LAST,id""",
            (guild_id, user_id, now),
        ).fetchall()

    def mark_done(self, task_id: int, user_id: int) -> bool:
        cursor = self.connection.execute(
            "UPDATE tasks SET status='done' WHERE id=%s AND user_id=%s",
            (task_id, user_id),
        )
        self.connection.commit()
        return cursor.rowcount > 0

    def replace_plan(
        self,
        guild_id: int,
        user_id: int,
        parent_task: dict,
        steps: list[tuple[str, int]],
    ) -> list[dict]:
        rows = [
            self.create(
                guild_id,
                user_id,
                title,
                minutes,
                parent_task["due_at"],
                parent_task["deadline_id"],
            )
            for title, minutes in steps
        ]
        self.mark_done(parent_task["id"], user_id)
        return rows

    def get(self, task_id: int, user_id: int) -> dict | None:
        return self.connection.execute(
            "SELECT * FROM tasks WHERE id=%s AND user_id=%s",
            (task_id, user_id),
        ).fetchone()
