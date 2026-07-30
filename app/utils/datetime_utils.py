from datetime import datetime


def risk_level(due_at: datetime | None, total_minutes: int, now: datetime) -> str:
    if due_at is None:
        return "unknown"
    available_minutes = max(0, int((due_at - now).total_seconds() / 60))
    if available_minutes < total_minutes:
        return "late"
    if available_minutes < total_minutes * 1.5:
        return "at_risk"
    return "on_track"
