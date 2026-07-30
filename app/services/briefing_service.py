import hashlib
import json
import logging
from dataclasses import asdict
from datetime import datetime

from app.models import Briefing, ImportantItem, MessageRecord


log = logging.getLogger(__name__)


class BriefingService:
    BATCH_SIZE = 80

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
        chunks = [
            filtered[index : index + self.BATCH_SIZE]
            for index in range(0, len(filtered), self.BATCH_SIZE)
        ]
        briefings = [
            await self._create_batch(
                guild_id, channel_id, chunk, focus_user_id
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
    ) -> Briefing:
        batch_key = hashlib.sha256(
            (
                ",".join(str(message.message_id) for message in messages)
                + f":focus:{focus_user_id or 0}"
            ).encode()
        ).hexdigest()
        cached = self.repository.get_cache(batch_key)
        if cached:
            return self._from_dict(cached, cached=True)
        try:
            briefing = await self.provider.analyze_messages(
                messages,
                self.deadline_repository.active_for_llm(guild_id),
                focus_user_id,
            )
        except Exception:
            log.exception("LLM briefing failed; using rule-based fallback")
            briefing = self._rule_based(messages)
        raw = self._to_dict(briefing)
        self.repository.save_cache(batch_key, guild_id, channel_id, raw)
        now = datetime.now(messages[0].created_at.tzinfo)
        by_id = {message.message_id: message for message in messages}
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
                    now,
                )
        return briefing

    @staticmethod
    def _rule_based(messages: list[MessageRecord]) -> Briefing:
        rules = (
            ("deadline", ("deadline", "hạn nộp", "23:59", "nộp bài"), "high"),
            ("lost_item", ("mất đồ", "nhặt được", "thất lạc"), "high"),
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
                    }
                )
                for item in raw["items"]
            ],
        )
