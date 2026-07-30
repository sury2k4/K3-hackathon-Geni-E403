from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class QaResult:
    message_id: int
    content: str
    author_name: str
    created_at: datetime
    jump_url: str
    similarity: float
