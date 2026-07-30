import json
import logging
from datetime import datetime
from pathlib import Path

from openai import AsyncOpenAI

from app.models import Briefing, ImportantItem, MessageRecord, TaskPlan, TaskStep


log = logging.getLogger(__name__)


class OpenAIProvider:
    def __init__(
        self,
        api_key: str,
        model: str,
        timezone,
        embedding_model: str = "text-embedding-3-small",
        embedding_dimensions: int = 1536,
    ):
        self.client = AsyncOpenAI(api_key=api_key)
        self.model = model
        self.timezone = timezone
        self.embedding_model = embedding_model
        self.embedding_dimensions = embedding_dimensions
        self.prompts_dir = Path(__file__).resolve().parents[2] / "prompts"

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        response = await self.client.embeddings.create(
            model=self.embedding_model,
            input=[text[:8000] for text in texts],
            dimensions=self.embedding_dimensions,
            encoding_format="float",
        )
        log.info(
            "openai operation=embedding model=%s items=%s tokens=%s",
            self.embedding_model,
            len(texts),
            getattr(response.usage, "prompt_tokens", None),
        )
        return [item.embedding for item in sorted(response.data, key=lambda item: item.index)]

    async def analyze_messages(
        self,
        messages: list[MessageRecord],
        active_deadlines: list[dict],
        recent_items: list[dict],
        focus_user_id: int | None = None,
    ) -> Briefing:
        prompt = (self.prompts_dir / "briefing.txt").read_text(encoding="utf-8")
        prompt = prompt.format(
            current_time=datetime.now(self.timezone).isoformat(),
            active_deadlines=json.dumps(active_deadlines, ensure_ascii=False, default=str),
            recent_items=json.dumps(recent_items, ensure_ascii=False, default=str),
            focus_user_id=(
                str(focus_user_id) if focus_user_id is not None else "không có"
            ),
        )
        payload = [
            {
                "id": str(message.message_id),
                "author": message.author_name,
                "sent_at": message.created_at.astimezone(self.timezone).isoformat(),
                "content": message.content[:1200],
                "mentions": list(message.mentions),
            }
            for message in messages
        ]
        response = await self.client.responses.create(
            model=self.model,
            input=[
                {"role": "developer", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": "discord_copilot_briefing",
                    "strict": True,
                    "schema": self._briefing_schema(),
                }
            },
        )
        self._log_usage("briefing", response)
        return self._parse_briefing(response.output_text)

    async def verify_briefing(
        self,
        messages: list[MessageRecord],
        candidate: Briefing,
        active_deadlines: list[dict],
        recent_items: list[dict],
        focus_user_id: int | None = None,
    ) -> Briefing:
        prompt = (
            self.prompts_dir / "briefing_verification.txt"
        ).read_text(encoding="utf-8")
        prompt = prompt.format(
            current_time=datetime.now(self.timezone).isoformat(),
            active_deadlines=json.dumps(
                active_deadlines, ensure_ascii=False, default=str
            ),
            recent_items=json.dumps(
                recent_items, ensure_ascii=False, default=str
            ),
            focus_user_id=(
                str(focus_user_id) if focus_user_id is not None else "không có"
            ),
        )
        payload = {
            "messages": [
                {
                    "id": str(message.message_id),
                    "author": message.author_name,
                    "sent_at": message.created_at.astimezone(
                        self.timezone
                    ).isoformat(),
                    "content": message.content[:1200],
                    "mentions": list(message.mentions),
                }
                for message in messages
            ],
            "candidate": {
                "digest": candidate.digest,
                "items": [
                    {
                        **{
                            key: value
                            for key, value in item.__dict__.items()
                            if key != "due_at"
                        },
                        "source_id": str(item.source_id),
                        "due_at": (
                            item.due_at.isoformat()
                            if item.due_at
                            else None
                        ),
                        "related_source_ids": [
                            str(source_id)
                            for source_id in item.related_source_ids
                        ],
                    }
                    for item in candidate.items
                ],
            },
        }
        response = await self.client.responses.create(
            model=self.model,
            input=[
                {"role": "developer", "content": prompt},
                {
                    "role": "user",
                    "content": json.dumps(payload, ensure_ascii=False),
                },
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": "discord_copilot_verified_briefing",
                    "strict": True,
                    "schema": self._briefing_schema(),
                }
            },
        )
        self._log_usage("briefing_verification", response)
        return self._parse_briefing(response.output_text)

    @staticmethod
    def _parse_briefing(output_text: str) -> Briefing:
        raw = json.loads(output_text)
        items = []
        for item in raw["items"]:
            due_at = (
                datetime.fromisoformat(item["due_at"])
                if item["due_at"]
                else None
            )
            items.append(
                ImportantItem(
                    source_id=int(item["source_id"]),
                    item_type=item["item_type"],
                    priority=item["priority"],
                    title=item["title"],
                    summary=item["summary"],
                    action=item["action"],
                    deadline_key=item["deadline_key"],
                    category=item["category"],
                    due_at=due_at,
                    confidence=item["confidence"],
                    related_source_ids=tuple(
                        int(source_id)
                        for source_id in item["related_source_ids"]
                    ),
                )
            )
        return Briefing(digest=raw["digest"], items=items)

    async def plan_task(
        self, title: str, estimated_minutes: int, context: str = ""
    ) -> TaskPlan:
        prompt = (self.prompts_dir / "task_planning.txt").read_text(encoding="utf-8")
        response = await self.client.responses.create(
            model=self.model,
            input=[
                {"role": "developer", "content": prompt},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "title": title,
                            "estimated_minutes": estimated_minutes,
                            "context": context,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            text={
                "format": {
                    "type": "json_schema",
                    "name": "task_plan",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "steps": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "title": {"type": "string"},
                                        "estimated_minutes": {
                                            "type": "integer",
                                            "minimum": 5,
                                        },
                                    },
                                    "required": ["title", "estimated_minutes"],
                                    "additionalProperties": False,
                                },
                            },
                        },
                        "required": ["title", "steps"],
                        "additionalProperties": False,
                    },
                }
            },
        )
        self._log_usage("task_plan", response)
        raw = json.loads(response.output_text)
        return TaskPlan(
            title=raw["title"],
            steps=[
                TaskStep(step["title"], step["estimated_minutes"])
                for step in raw["steps"]
            ],
        )

    @staticmethod
    def _briefing_schema() -> dict:
        return {
            "type": "object",
            "properties": {
                "digest": {"type": "string"},
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "source_id": {"type": "string"},
                            "item_type": {
                                "type": "string",
                                "enum": [
                                    "deadline",
                                    "deadline_confirmation",
                                    "decision",
                                    "question_needs_reply",
                                    "lost_item",
                                    "room_change",
                                    "session_cancel",
                                    "zoom_recording",
                                    "new_material",
                                    "announcement",
                                    "other",
                                ],
                            },
                            "priority": {
                                "type": "string",
                                "enum": ["critical", "high", "medium", "low"],
                            },
                            "title": {"type": "string"},
                            "summary": {"type": "string"},
                            "action": {
                                "type": "string",
                                "enum": ["none", "new", "update", "cancel"],
                            },
                            "deadline_key": {"type": "string"},
                            "category": {
                                "type": "string",
                                "enum": [
                                    "assignment",
                                    "hackathon",
                                    "exam",
                                    "event",
                                    "other",
                                ],
                            },
                            "due_at": {"type": ["string", "null"]},
                            "confidence": {
                                "type": "string",
                                "enum": ["high", "low"],
                            },
                            "related_source_ids": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                        "required": [
                            "source_id",
                            "item_type",
                            "priority",
                            "title",
                            "summary",
                            "action",
                            "deadline_key",
                            "category",
                            "due_at",
                            "confidence",
                            "related_source_ids",
                        ],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["digest", "items"],
            "additionalProperties": False,
        }

    def _log_usage(self, operation: str, response) -> None:
        usage = getattr(response, "usage", None)
        if usage:
            log.info(
                "openai operation=%s model=%s input_tokens=%s output_tokens=%s",
                operation,
                self.model,
                getattr(usage, "input_tokens", None),
                getattr(usage, "output_tokens", None),
            )
