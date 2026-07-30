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
            save_pending = getattr(self.repository, "save_pending", None)
            if save_pending:
                save_pending(guild_id, item, source_url, now)
            return None, False
        if (
            item.action != "cancel"
            and item.due_at
            and item.due_at <= now - timedelta(hours=1)
        ):
            save_pending = getattr(self.repository, "save_pending", None)
            if save_pending:
                save_pending(guild_id, item, source_url, now)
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

    def verify_pending(
        self,
        guild_id: int,
        item: ImportantItem,
        source_url: str,
        now: datetime,
    ) -> tuple[dict | None, dict | None]:
        """Resolve a TA confirmation without bypassing user confirmation."""
        if item.item_type != "deadline_confirmation" or not item.deadline_key.strip():
            return None, None
        pending = self.repository.get_pending(guild_id, item.deadline_key)
        if not pending:
            return None, None
        verified = self.repository.mark_pending_verified(
            guild_id, item.deadline_key, source_url, now
        )
        if not verified.get("due_at"):
            return None, verified
        if verified["due_at"] <= now - timedelta(hours=1):
            return None, verified
        change = DeadlineChange(
            deadline_key=verified["deadline_key"],
            category=verified["category"],
            title=verified["title"],
            action="new",
            due_at=verified["due_at"],
            source_url=source_url,
            confidence="high",
        )
        deadline, changed = self.repository.apply_change(guild_id, change, now)
        self.repository.close_pending(guild_id, item.deadline_key, now)
        return deadline, verified

    def confirm(self, user_id: int, deadline_id: int, now: datetime):
        return self.repository.confirm_for_user(user_id, deadline_id, now)

    def ignore(self, user_id: int, deadline_id: int, now: datetime) -> None:
        self.repository.ignore_for_user(user_id, deadline_id, now)
