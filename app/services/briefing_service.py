import hashlib
import json
import logging
from dataclasses import asdict, replace
from datetime import datetime

from app.models import Briefing, ImportantItem, MessageRecord


log = logging.getLogger(__name__)


class BriefingService:
    BATCH_SIZE = 80
    CACHE_VERSION = "v2-history-and-fair-names"

    def __init__(self, provider, repository, deadline_repository):
        self.provider = provider
        self.repository = repository
        self.deadline_repository = deadline_repository

    async def create(
        self,
        guild_id: int,
        channel_id: int,
        messages: list[MessageRecord],
        focus_user_id: int | None = None,
    ) -> Briefing:
        filtered = [
            message
            for message in messages
            if len(message.content.strip()) >= 3
            and not self._is_noise(message.content)
        ]
        if not filtered:
            return Briefing(digest="", items=[])
        recent_items = self.repository.latest_items(guild_id, limit=30)
        chunks = [
            filtered[index : index + self.BATCH_SIZE]
            for index in range(0, len(filtered), self.BATCH_SIZE)
        ]
        briefings = [
            await self._create_batch(
                guild_id,
                channel_id,
                chunk,
                focus_user_id,
                recent_items,
            )
            for chunk in chunks
        ]
        return Briefing(
            digest="\n".join(
                briefing.digest for briefing in briefings if briefing.digest
            ),
            items=[
                item for briefing in briefings for item in briefing.items
            ],
            cached=all(briefing.cached for briefing in briefings),
        )

    async def _create_batch(
        self,
        guild_id: int,
        channel_id: int,
        messages: list[MessageRecord],
        focus_user_id: int | None,
        recent_items: list[dict],
    ) -> Briefing:
        batch_key = hashlib.sha256(
            (
                ",".join(str(message.message_id) for message in messages)
                + f":focus:{focus_user_id or 0}"
                + f":version:{self.CACHE_VERSION}"
                + ":history:"
                + ",".join(
                    str(item["source_message_id"])
                    for item in recent_items
                )
            ).encode()
        ).hexdigest()
        cached = self.repository.get_cache(batch_key)
        if cached:
            return self._from_dict(cached, cached=True)
        try:
            briefing = await self.provider.analyze_messages(
                messages,
                self.deadline_repository.active_for_llm(guild_id),
                recent_items,
                focus_user_id,
            )
        except Exception:
            log.exception("LLM briefing failed; using rule-based fallback")
            briefing = self._rule_based(messages)
        by_id = {message.message_id: message for message in messages}
        allowed_related_ids = {
            item["source_message_id"] for item in recent_items
        } | set(by_id)
        current_items = [
            item for item in briefing.items if item.source_id in by_id
        ]
        represented_ids = {item.source_id for item in current_items}
        supplements = self._rule_based(
            [
                message
                for message in messages
                if message.message_id not in represented_ids
            ]
        ).items
        briefing = replace(
            briefing,
            items=[
                replace(
                    item,
                    related_source_ids=tuple(
                        source_id
                        for source_id in item.related_source_ids
                        if source_id in allowed_related_ids
                        and source_id != item.source_id
                    ),
                )
                for item in current_items + supplements
            ],
        )
        raw = self._to_dict(briefing)
        self.repository.save_cache(batch_key, guild_id, channel_id, raw)
        now = datetime.now(messages[0].created_at.tzinfo)
        for item in briefing.items:
            source = by_id.get(item.source_id)
            if source:
                self.repository.record_item(
                    guild_id,
                    item.source_id,
                    item.item_type,
                    item.priority,
                    item.title,
                    item.summary,
                    source.jump_url,
                    source.author_id,
                    source.author_name,
                    now,
                )
        return briefing

    def related_sources(
        self,
        guild_id: int,
        message_ids: tuple[int, ...],
    ) -> list[dict]:
        return self.repository.sources_by_message_ids(guild_id, message_ids)

    @staticmethod
    def _rule_based(messages: list[MessageRecord]) -> Briefing:
        rules = (
            ("deadline", ("deadline", "hạn nộp", "23:59", "nộp bài"), "high"),
            (
                "lost_item",
                (
                    "mất đồ",
                    "nhặt được",
                    "thất lạc",
                    "đánh mất",
                    "bị rơi",
                    "rơi mất",
                    "bỏ quên",
                    "tìm thấy",
                ),
                "high",
            ),
            ("room_change", ("đổi phòng", "chuyển phòng"), "critical"),
            ("session_cancel", ("hủy buổi", "nghỉ học"), "critical"),
            ("zoom_recording", ("zoom", "recording"), "medium"),
            ("new_material", ("tài liệu", "slide", "document"), "low"),
        )
        items = []
        for message in messages:
            lowered = message.content.casefold()
            for item_type, keywords, priority in rules:
                if any(keyword in lowered for keyword in keywords):
                    items.append(
                        ImportantItem(
                            source_id=message.message_id,
                            item_type=item_type,
                            priority=priority,
                            title="Thông tin cần chú ý",
                            summary=message.content[:300],
                            confidence="low",
                        )
                    )
                    break
        digest = (
            "AI tạm thời không khả dụng; đây là kết quả lọc theo từ khóa."
            if items
            else ""
        )
        return Briefing(digest=digest, items=items)

    @staticmethod
    def _is_noise(content: str) -> bool:
        compact = content.strip()
        return len(compact) < 3 or all(not char.isalnum() for char in compact)

    @staticmethod
    def _to_dict(briefing: Briefing) -> dict:
        raw = asdict(briefing)
        raw["cached"] = False
        for item in raw["items"]:
            if item["due_at"]:
                item["due_at"] = item["due_at"].isoformat()
        return raw

    @staticmethod
    def _from_dict(raw: dict, cached: bool) -> Briefing:
        return Briefing(
            digest=raw["digest"],
            cached=cached,
            items=[
                ImportantItem(
                    **{
                        **item,
                        "due_at": (
                            datetime.fromisoformat(item["due_at"])
                            if item.get("due_at")
                            else None
                        ),
                        "related_source_ids": tuple(
                            item.get("related_source_ids", ())
                        ),
                    }
                )
                for item in raw["items"]
            ],
        )
