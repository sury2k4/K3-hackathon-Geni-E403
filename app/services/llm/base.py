from typing import Protocol

from app.models import Briefing, MessageRecord, TaskPlan


class LLMProvider(Protocol):
    async def embed_texts(self, texts: list[str]) -> list[list[float]]: ...

    async def analyze_messages(
        self,
        messages: list[MessageRecord],
        active_deadlines: list[dict],
        recent_items: list[dict],
        focus_user_id: int | None = None,
    ) -> Briefing: ...

    async def verify_briefing(
        self,
        messages: list[MessageRecord],
        candidate: Briefing,
        active_deadlines: list[dict],
        recent_items: list[dict],
        focus_user_id: int | None = None,
    ) -> Briefing: ...

    async def plan_task(
        self, title: str, estimated_minutes: int, context: str = ""
    ) -> TaskPlan: ...
