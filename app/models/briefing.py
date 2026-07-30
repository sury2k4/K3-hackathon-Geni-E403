from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class MessageRecord:
    message_id: int
    guild_id: int
    channel_id: int
    author_id: int
    author_name: str
    content: str
    created_at: datetime
    jump_url: str
    mentions: tuple[int, ...] = ()
    is_question_hint: bool = False


@dataclass(frozen=True)
class ImportantItem:
    source_id: int
    item_type: str
    priority: str
    title: str
    summary: str
    action: str = "none"
    deadline_key: str = ""
    category: str = "other"
    due_at: datetime | None = None
    confidence: str = "low"
    related_source_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class Briefing:
    digest: str
    items: list[ImportantItem] = field(default_factory=list)
    cached: bool = False
