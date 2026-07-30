from datetime import datetime, timedelta

from app.models import DeadlineChange, ImportantItem


class DeadlineService:
    def __init__(self, repository):
        self.repository = repository

    def process(
        self,
        guild_id: int,
        item: ImportantItem,
        source_url: str,
        now: datetime,
    ) -> tuple[dict | None, bool]:
        if item.item_type != "deadline" or item.action == "none":
            return None, False
        if not item.deadline_key.strip():
            return None, False
        if item.action != "cancel" and (
            item.confidence != "high" or item.due_at is None
        ):
            return None, False
        if (
            item.action != "cancel"
            and item.due_at
            and item.due_at <= now - timedelta(hours=1)
        ):
            return None, False
        change = DeadlineChange(
            deadline_key=item.deadline_key,
            category=item.category,
            title=item.title,
            action=item.action,
            due_at=item.due_at,
            source_url=source_url,
            confidence=item.confidence,
        )
        return self.repository.apply_change(guild_id, change, now)

    def confirm(self, user_id: int, deadline_id: int, now: datetime):
        return self.repository.confirm_for_user(user_id, deadline_id, now)

    def ignore(self, user_id: int, deadline_id: int, now: datetime) -> None:
        self.repository.ignore_for_user(user_id, deadline_id, now)
