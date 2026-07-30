import hashlib
import json
import logging
import re
from dataclasses import asdict, replace
from datetime import datetime

from app.models import Briefing, ImportantItem, MessageRecord


log = logging.getLogger(__name__)


class BriefingService:
    BATCH_SIZE = 80
    CACHE_VERSION = "v4-verified-signals"
    ACTIONABLE_TERMS = (
        "deadline",
        "hạn",
        "nộp",
        "bài",
        "lab",
        "lớp",
        "buổi học",
        "phòng học",
        "zoom",
        "recording",
        "link",
        "tài liệu",
        "slide",
        "lịch",
        "thi",
        "hackathon",
        "codelab",
        "mentor",
        "giảng viên",
        "trợ giảng",
        "repo",
        "github",
        "vlearn",
        "phoenix",
        "đăng nhập",
        "đổi phòng",
        "hủy buổi",
    )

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
            item
            for item in briefing.items
            if item.source_id in by_id
            and self._is_relevant(item, by_id[item.source_id])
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

    @classmethod
    def _rule_based(cls, messages: list[MessageRecord]) -> Briefing:
        rules = (
            ("deadline", ("deadline", "hạn nộp", "23:59", "nộp bài"), "high"),
            ("room_change", ("đổi phòng", "chuyển phòng"), "critical"),
            ("session_cancel", ("hủy buổi", "nghỉ học"), "critical"),
            ("zoom_recording", ("zoom", "recording"), "medium"),
            ("new_material", ("tài liệu", "slide", "document"), "low"),
        )
        items = []
        for message in messages:
            lowered = message.content.casefold()
            if cls._is_lost_or_found_report(message.content):
                items.append(
                    ImportantItem(
                        source_id=message.message_id,
                        item_type="lost_item",
                        priority="high",
                        title="Thông tin mất/nhặt đồ",
                        summary=message.content[:300],
                        confidence="low",
                    )
                )
                continue
            for item_type, keywords, priority in rules:
                if any(keyword in lowered for keyword in keywords):
                    candidate = ImportantItem(
                        source_id=message.message_id,
                        item_type=item_type,
                        priority=priority,
                        title="Thông tin cần chú ý",
                        summary=message.content[:300],
                        confidence="low",
                    )
                    if cls._is_relevant(candidate, message):
                        items.append(candidate)
                    break
        digest = (
            "AI tạm thời không khả dụng; đây là kết quả lọc theo từ khóa."
            if items
            else ""
        )
        return Briefing(digest=digest, items=items)

    @classmethod
    def _is_relevant(
        cls,
        item: ImportantItem,
        message: MessageRecord,
    ) -> bool:
        content = message.content.casefold()
        if item.item_type == "lost_item":
            return cls._is_lost_or_found_report(content)
        if item.item_type == "room_change":
            return any(
                phrase in content
                for phrase in (
                    "đổi phòng",
                    "chuyển phòng",
                    "dời phòng",
                    "thay đổi phòng",
                )
            )
        if item.item_type == "session_cancel":
            return any(
                phrase in content
                for phrase in (
                    "hủy buổi",
                    "huỷ buổi",
                    "nghỉ học",
                    "hoãn buổi",
                    "không học",
                )
            )
        if item.item_type == "question_needs_reply":
            return cls._is_actionable_question(content, message.mentions)
        if item.item_type == "deadline":
            return cls._is_deadline_signal(content)
        if item.item_type == "decision":
            return len(content) >= 15 and any(
                term in content
                for term in (
                    "chốt",
                    "quyết định",
                    "thống nhất",
                    "bắt buộc",
                    "cần phải",
                    "sẽ đổi",
                    "hủy",
                    "huỷ",
                )
            )
        if item.item_type == "announcement":
            return len(content) >= 20 and any(
                term in content for term in cls.ACTIONABLE_TERMS
            )
        if item.item_type == "other":
            return False
        if item.item_type == "zoom_recording":
            return cls._is_shared_resource(
                content,
                ("zoom", "recording", "bản ghi", "ghi hình"),
            )
        if item.item_type == "new_material":
            return cls._is_shared_resource(
                content,
                ("tài liệu", "slide", "document", "codelab"),
            )
        return False

    @staticmethod
    def _is_deadline_signal(content: str) -> bool:
        compact = " ".join(content.casefold().split())
        deadline_terms = (
            "deadline",
            "hạn nộp",
            "thời hạn",
            "phải nộp",
            "nộp trước",
            "nộp vào",
        )
        if not any(term in compact for term in deadline_terms):
            return False
        uncertainty = (
            "nghe nói",
            "nghe bảo",
            "hình như",
            "tin đồn",
            "đồn là",
            "có thể",
            "không chắc",
            "chưa rõ",
            "biết đâu",
            "phải chi",
            "ước gì",
            "mong",
        )
        authoritative = (
            "admin",
            "ta ",
            "trợ giảng",
            "giảng viên",
            "thông báo chính thức",
            "chốt",
            "xác nhận",
        )
        asks_for_deadline = bool(
            re.search(
                r"(deadline|hạn nộp|thời hạn).{0,35}"
                r"(khi nào|bao giờ|đúng không|phải không|\?)",
                compact,
            )
            or re.search(
                r"(khi nào|bao giờ).{0,35}(deadline|hạn nộp|thời hạn)",
                compact,
            )
        )
        is_uncertain = any(term in compact for term in uncertainty)
        is_authoritative = any(term in compact for term in authoritative)
        return not (asks_for_deadline or (is_uncertain and not is_authoritative))

    @staticmethod
    def _is_shared_resource(
        content: str,
        resource_terms: tuple[str, ...],
    ) -> bool:
        compact = " ".join(content.casefold().split())
        if not any(term in compact for term in resource_terms):
            return False
        negative = (
            "không có",
            "chả có",
            "chẳng có",
            "không thấy",
            "chả thấy",
            "chưa có",
            "chỉ là quảng cáo",
        )
        if any(term in compact for term in negative):
            return False
        shared = (
            "http://",
            "https://",
            "[link",
            "link đây",
            "đã upload",
            "đã tải lên",
            "đã gửi",
            "đã chia sẻ",
            "mới upload",
            "tài liệu mới",
            "recording mới",
            "bản ghi mới",
        )
        return any(term in compact for term in shared)

    @classmethod
    def _is_actionable_question(
        cls,
        content: str,
        mentions: tuple[int, ...] = (),
    ) -> bool:
        if len(content.strip()) < 20:
            return False
        looks_like_question = (
            "?" in content
            or content.startswith(
                (
                    "ai biết",
                    "cho mình hỏi",
                    "cho em hỏi",
                    "làm sao",
                    "tại sao",
                    "khi nào",
                    "ở đâu",
                    "có ai",
                )
            )
        )
        return looks_like_question and (
            bool(mentions)
            or any(term in content for term in cls.ACTIONABLE_TERMS)
        )

    @staticmethod
    def _is_lost_or_found_report(content: str) -> bool:
        compact = " ".join(content.casefold().split())
        first_person = re.search(
            r"\b(tôi|mình|em|tao|tớ|tui)\b",
            compact,
        )
        explicit_loss = any(
            phrase in compact
            for phrase in (
                "làm rơi",
                "đánh rơi",
                "rơi mất",
                "bị mất",
                "bị rơi",
                "thất lạc",
                "bỏ quên",
                "không thấy nữa",
                "không thấy đâu",
                "không tìm thấy",
                "tìm hoài mà không ra",
                "để đâu rồi",
                "đi đâu mất",
            )
        ) or compact.startswith(("mất ", "lạc mất "))
        found = any(
            phrase in compact for phrase in ("nhặt được", "tìm thấy")
        )
        asks_if_found = (
            re.search(r"\b(có ai|ai).{0,30}(nhặt|tìm thấy)", compact)
            or re.search(
                r"(nhặt được|tìm thấy).{0,20}\b(không|ko|chưa)\b",
                compact,
            )
        )
        loss_report = explicit_loss and (
            bool(first_person)
            or compact.startswith(("mất ", "lạc mất "))
            or "thông báo" in compact
        )
        found_report = found and not asks_if_found and (
            bool(first_person)
            or compact.startswith(("nhặt được", "tìm thấy"))
        )
        return bool(loss_report or found_report)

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
