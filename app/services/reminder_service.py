from datetime import datetime


class ReminderService:
    OFFSETS = {"24h": 86400, "3h": 10800, "1h": 3600}

    def __init__(self, deadline_repository):
        self.repository = deadline_repository

    def due(self, now: datetime):
        return self.repository.due_reminders(now, self.OFFSETS)

    def sent(
        self, user_id: int, deadline_id: int, kind: str, now: datetime
    ) -> None:
        self.repository.mark_reminder(user_id, deadline_id, kind, now)
