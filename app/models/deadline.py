from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class DeadlineChange:
    deadline_key: str
    category: str
    title: str
    action: str
    due_at: datetime | None
    source_url: str
    confidence: str
