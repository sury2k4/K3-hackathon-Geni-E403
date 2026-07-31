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
    CACHE_VERSION = "v6-semantic-verification-cache"
    ACTIONABLE_TERMS = (
        "deadline",
        "hạn",
        "nộp",
        "bài",
        "đề tài",
        "môn",
        "khóa học",
        "lab",
        "lớp",
        "buổi học",
        "phòng học",
        "zoom",
        "recording",
        "ghi hình",
        "video",
        "tài nguyên",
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
    OBJECT_TERMS = (
        "ví",
        "thẻ",
        "balo",
        "ba lô",
        "áo",
        "mũ",
        "ô",
        "phiếu",
        "xe đạp",
        "headphone",
        "tai nghe",
        "điện thoại",
        "chìa khóa",
        "laptop",
        "sách",
    )

    def __init__(
        self,
        provider,
        repository,
        deadline_repository,
        verify_enabled: bool = True,
    ):
        self.provider = provider
        self.repository = repository
        self.deadline_repository = deadline_repository
        self.verify_enabled = verify_enabled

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
        active_deadlines = self.deadline_repository.active_for_llm(guild_id)
        llm_succeeded = True
        try:
            first_pass = await self.provider.analyze_messages(
                messages,
                active_deadlines,
                recent_items,
                focus_user_id,
            )
        except Exception:
            log.exception("LLM briefing failed; using rule-based fallback")
            llm_succeeded = False
            first_pass = self._rule_based(messages)
        by_id = {message.message_id: message for message in messages}
        allowed_related_ids = {
            int(item["source_message_id"]) for item in recent_items
        } | set(by_id)
        first_pass_items = [
            item for item in first_pass.items if item.source_id in by_id
        ]
        can_verify = self.verify_enabled and hasattr(
            self.provider, "verify_briefing"
        )
        fallback_items = (
            self._rule_based(messages).items if not can_verify else []
        )
        candidate_items = self._deduplicate_items(
            first_pass_items + fallback_items
        )
        candidate = replace(first_pass, items=candidate_items)

        verified = None
        if (
            can_verify
        ):
            try:
                verified = await self.provider.verify_briefing(
                    messages,
                    candidate,
                    active_deadlines,
                    recent_items,
                    focus_user_id,
                )
            except Exception:
                log.exception(
                    "LLM briefing verification failed; "
                    "using deterministic relevance gates"
                )
        chosen = verified or candidate
        semantic_result = verified is not None
        if semantic_result:
            # A clear first-person loss or found report is a high-cost omission:
            # keep it even when the verifier over-penalizes similarity to an
            # older incident in recent_items. The lexical predicate is narrow
            # (asserted loss/found only; questions and banter do not match).
            known_sources = {
                item.source_id
                for item in chosen.items
                if item.item_type == "lost_item"
            }
            rescued = [
                ImportantItem(
                    source_id=message.message_id,
                    item_type="lost_item",
                    priority="high",
                    title="Thông tin mất/nhặt đồ",
                    summary=message.content[:300],
                    confidence="low",
                )
                for message in messages
                if message.message_id not in known_sources
                and self._is_lost_or_found_report(message.content)
            ]
            if rescued:
                chosen = replace(
                    chosen,
                    items=self._deduplicate_items(chosen.items + rescued),
                )
        current_items = self._deduplicate_items(
            [
                item
                for item in chosen.items
                if item.source_id in by_id
                and (
                    self._is_semantically_relevant(
                        item,
                        by_id[item.source_id],
                        active_deadlines,
                    )
                    if semantic_result
                    else self._is_relevant(item, by_id[item.source_id])
                )
                and (
                    semantic_result
                    or not self._is_redundant_with_history(
                        item,
                        by_id[item.source_id],
                        recent_items,
                        active_deadlines,
                    )
                )
            ],
            one_per_source=True,
        )
        briefing = replace(
            chosen,
            digest=chosen.digest if current_items else "",
            items=[
                replace(
                    item,
                    related_source_ids=self._related_source_ids(
                        item,
                        by_id[item.source_id],
                        recent_items,
                        allowed_related_ids,
                    ),
                )
                for item in current_items
            ],
        )
        log.info(
            "briefing batch guild=%s channel=%s messages=%s first_pass=%s "
            "verified=%s final=%s semantic=%s",
            guild_id,
            channel_id,
            len(messages),
            len(first_pass.items),
            len(verified.items) if verified is not None else 0,
            len(briefing.items),
            semantic_result,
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

    @staticmethod
    def _is_structurally_valid(
        item: ImportantItem,
        message: MessageRecord,
    ) -> bool:
        """Keep semantic decisions from the verifier, validate only shape."""
        if not item.title.strip() or not item.summary.strip():
            return False
        if item.item_type == "deadline":
            return item.action in {"new", "update", "cancel"} and (
                item.action == "cancel" or item.due_at is not None
            )
        if item.item_type == "deadline_confirmation":
            return bool(item.deadline_key.strip())
        if item.item_type == "question_needs_reply":
            return len(message.content.strip()) >= 12 and (
                "?" in message.content or bool(message.mentions)
            )
        return len(message.content.strip()) >= 8

    @classmethod
    def _is_semantically_relevant(
        cls,
        item: ImportantItem,
        message: MessageRecord,
        active_deadlines: list[dict],
    ) -> bool:
        """Apply deterministic safety gates after the model verifier.

        The verifier is allowed to understand language that the lexical rules
        cannot, but it must not bypass hard product policy (rumours, banter,
        unsupported resources, and invalid deadline confirmations).
        """
        if not cls._is_structurally_valid(item, message):
            return False
        if item.item_type == "deadline_confirmation":
            return bool(
                item.deadline_key
                and any(
                    deadline.get("deadline_key") == item.deadline_key
                    for deadline in active_deadlines
                )
                and "xác nhận" in message.content.casefold()
            )
        return cls._is_relevant(item, message)

    @classmethod
    def _related_source_ids(
        cls,
        item: ImportantItem,
        message: MessageRecord,
        recent_items: list[dict],
        allowed_related_ids: set[int],
    ) -> tuple[int, ...]:
        if item.item_type not in {"lost_item", "deadline"}:
            return ()
        recent_by_id = {
            int(recent["source_message_id"]): recent
            for recent in recent_items
        }
        related = {
            int(source_id)
            for source_id in item.related_source_ids
            if int(source_id) in allowed_related_ids
            and int(source_id) != item.source_id
            and (
                int(source_id) not in recent_by_id
                or cls._relation_matches_recent(
                    message,
                    recent_by_id[int(source_id)],
                )
            )
        }
        if item.item_type == "lost_item":
            current = message.content.casefold()
            current_objects = cls._matching_objects(current)
            current_locations = cls._location_tokens(current)
            for recent in recent_items:
                if recent.get("item_type") != "lost_item":
                    continue
                recent_id = int(recent["source_message_id"])
                recent_text = (
                    f"{recent.get('title', '')} {recent.get('summary', '')}"
                ).casefold()
                recent_objects = cls._matching_objects(recent_text)
                # Object + one concrete shared detail is enough to surface a
                # possible match, while object-only chatter remains unlinked.
                if current_objects.intersection(recent_objects) and current_locations.intersection(
                    cls._location_tokens(recent_text)
                ):
                    related.add(recent_id)
        return tuple(sorted(related))

    @classmethod
    def _relation_matches_recent(
        cls,
        message: MessageRecord,
        recent: dict,
    ) -> bool:
        current = message.content.casefold()
        historical = (
            f"{recent.get('title', '')} {recent.get('summary', '')}"
        ).casefold()
        return bool(
            cls._matching_objects(current).intersection(
                cls._matching_objects(historical)
            )
            and cls._location_tokens(current).intersection(
                cls._location_tokens(historical)
            )
        )

    @staticmethod
    def _detail_tokens(content: str) -> set[str]:
        tokens = set(
            re.findall(
                r"[a-zà-ỹ]{3,}|[a-zà-ỹ]?\d{1,4}",
                content.casefold(),
            )
        )
        stopwords = {
            "mình", "tôi", "của", "được", "một", "chiếc", "người",
            "thông", "tin", "làm", "rơi", "nhặt", "tìm", "thấy",
            "gần", "trong", "với", "cho", "đã", "bị", "này", "kia",
            "phòng", "sảnh", "tầng", "căng", "tin", "bãi", "phía",
            "thư", "viện", "lab", "khu", "vực", "tại", "ở", "nơi",
        }
        return tokens - stopwords

    @staticmethod
    def _location_tokens(content: str) -> set[str]:
        """Extract concrete location text, excluding object attributes."""
        matches = re.findall(
            r"(?:\bở\b|\btại\b|\bgần\b|\bkhu vực)\s+([^,.;!?]+)",
            content.casefold(),
        )
        return set().union(*(BriefingService._detail_tokens(match) for match in matches))

    @staticmethod
    def _matching_objects(content: str) -> set[str]:
        return {
            term
            for term in BriefingService.OBJECT_TERMS
            if re.search(
                rf"(?<!\w){re.escape(term.casefold())}(?!\w)",
                content.casefold(),
            )
        }

    @staticmethod
    def _deduplicate_items(
        items: list[ImportantItem],
        *,
        one_per_source: bool = False,
    ) -> list[ImportantItem]:
        seen = set()
        result = []
        for item in items:
            key = (
                item.source_id
                if one_per_source
                else (item.source_id, item.item_type)
            )
            if key in seen:
                continue
            seen.add(key)
            result.append(item)
        return result

    @classmethod
    def _is_redundant_with_history(
        cls,
        item: ImportantItem,
        message: MessageRecord,
        recent_items: list[dict],
        active_deadlines: list[dict],
    ) -> bool:
        if item.item_type == "lost_item":
            content = message.content.casefold()
            is_found = cls._is_found_report(content)
            if is_found:
                return False
            current_objects = {
                term for term in cls.OBJECT_TERMS if term in content
            }
            if not current_objects:
                return False
            return any(
                recent.get("item_type") == "lost_item"
                and (
                    recent.get("author_name") or ""
                ).casefold() == message.author_name.casefold()
                and current_objects.intersection(
                    {
                        term
                        for term in cls.OBJECT_TERMS
                        if term in (
                            f"{recent.get('title', '')} "
                            f"{recent.get('summary', '')}"
                        ).casefold()
                    }
                )
                for recent in recent_items
            )
        if item.item_type != "deadline" or not item.deadline_key:
            if (
                item.item_type == "question_needs_reply"
                and active_deadlines
                and any(
                    term in message.content.casefold()
                    for term in ("deadline", "hạn nộp", "thời hạn")
                )
            ):
                return True
            return False
        matching = next(
            (
                deadline
                for deadline in active_deadlines
                if deadline.get("deadline_key") == item.deadline_key
            ),
            None,
        )
        if not matching:
            return False
        content = message.content.casefold()
        if item.action == "cancel":
            return not any(
                term in content
                for term in ("hủy deadline", "huỷ deadline", "hủy hạn")
            )
        if item.action == "update":
            return not any(
                term in content
                for term in (
                    "đổi deadline",
                    "dời deadline",
                    "deadline được dời",
                    "được dời",
                    "dời từ",
                    "chuyển từ",
                    "gia hạn",
                    "cập nhật deadline",
                    "cập nhật:",
                    "deadline mới",
                    "thay đổi thời hạn",
                )
            )
        return True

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
            if cls._is_actionable_question(
                message.content,
                message.mentions,
            ):
                items.append(
                    ImportantItem(
                        source_id=message.message_id,
                        item_type="question_needs_reply",
                        priority="medium",
                        title="Câu hỏi cần phản hồi",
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
            return cls._is_asserted_schedule_change(
                content,
                (
                    "đổi phòng",
                    "chuyển phòng",
                    "dời phòng",
                    "thay đổi phòng",
                ),
            )
        if item.item_type == "session_cancel":
            return cls._is_asserted_schedule_change(
                content,
                (
                    "hủy buổi",
                    "huỷ buổi",
                    "nghỉ học",
                    "hoãn buổi",
                    "không học",
                ),
            )
        if item.item_type == "question_needs_reply":
            return cls._is_actionable_question(content, message.mentions)
        if item.item_type == "deadline":
            return cls._is_deadline_signal(content)
        if item.item_type == "decision":
            return (
                len(content) >= 15
                and not cls._contains_uncertainty(content)
                and "?" not in content
                and any(
                    term in content
                    for term in (
                        "chốt",
                        "quyết định",
                        "thống nhất",
                        "bắt buộc",
                        "cần phải",
                        "sẽ đổi",
                    )
                )
            )
        if item.item_type == "announcement":
            return (
                len(content) >= 20
                and any(term in content for term in cls.ACTIONABLE_TERMS)
                and not cls._contains_uncertainty(content)
                and not any(
                    term in content
                    for term in (
                        "deadline",
                        "hạn nộp",
                        "thời hạn",
                        "đổi phòng",
                        "chuyển phòng",
                        "hủy buổi",
                        "huỷ buổi",
                    )
                )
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
        authoritative = (
            "admin xác nhận",
            "ta xác nhận",
            "trợ giảng xác nhận",
            "giảng viên xác nhận",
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
        is_uncertain = BriefingService._contains_uncertainty(compact)
        is_authoritative = any(term in compact for term in authoritative)
        asks_without_authority = (
            "?" in compact and not is_authoritative
        )
        return not (
            asks_for_deadline
            or asks_without_authority
            or (is_uncertain and not is_authoritative)
        )

    @staticmethod
    def _contains_uncertainty(content: str) -> bool:
        compact = content.casefold()
        return any(
            term in compact
            for term in (
                "nghe nói",
                "nghe bảo",
                "có nghe",
                "hình như",
                "có vẻ",
                "tin đồn",
                "đồn là",
                "có thể",
                "không chắc",
                "không biết",
                "không rõ",
                "chưa có",
                "chưa rõ",
                "biết đâu",
                "chắc là",
                "phải chi",
                "ước gì",
                "mong",
            )
        )

    @classmethod
    def _is_asserted_schedule_change(
        cls,
        content: str,
        phrases: tuple[str, ...],
    ) -> bool:
        compact = " ".join(content.casefold().split())
        if not any(phrase in compact for phrase in phrases):
            return False
        if any(
            marker in compact
            for marker in (
                "chưa có thông báo chính thức",
                "không có thông báo chính thức",
                "không thấy thông báo chính thức",
                "chưa được xác nhận",
                "không ai xác nhận",
            )
        ):
            return False
        if "?" in compact or cls._contains_uncertainty(compact):
            return any(
                marker in compact
                for marker in (
                    "admin xác nhận",
                    "ta xác nhận",
                    "giảng viên xác nhận",
                    "thông báo chính thức",
                    "đã chốt",
                )
            )
        return True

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
        content = content.casefold()
        if len(content.strip()) < 20:
            return False
        rhetorical = (
            "mọi người nghĩ sao",
            "thấy kỳ lạ không",
            "công bằng không",
            "đúng không mọi người",
            "chẳng lẽ",
            "không hợp lý",
            "ai mà biết",
            "tự hỏi",
            "hay lại",
            "không thấy ai nói",
        )
        if any(term in content for term in rhetorical):
            return False
        help_intent = (
            "ai biết",
            "có ai biết",
            "cho mình hỏi",
            "cho em hỏi",
            "làm sao",
            "khi nào",
            "ở đâu",
            "xin link",
            "xin tài liệu",
            "xin ý tưởng",
            "giúp mình",
            "giúp em",
            "gửi cho mình",
            "ai tìm được",
            "có ai giúp",
            "xin ít ý tưởng",
            "có ai để ý",
            "có cần",
            "phải đem",
            "phải nộp",
        )
        looks_like_question = "?" in content and any(
            term in content for term in help_intent
        )
        return (looks_like_question or bool(mentions)) and (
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
                "mới mất",
                "mất cái",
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
        found = BriefingService._is_found_report(compact)
        asks_if_found = (
            re.search(r"\b(có ai|ai).{0,30}(nhặt|tìm thấy)", compact)
            or re.search(
                r"(nhặt được|tìm thấy).{0,30}"
                r"\b(không|ko|chưa)\b\s*[?!.]*$",
                compact,
            )
        )
        loss_report = (
            explicit_loss
            and not BriefingService._contains_uncertainty(compact)
            and (
                bool(first_person)
                or compact.startswith(("mất ", "lạc mất "))
                or "thông báo" in compact
            )
        )
        found_report = found and not asks_if_found
        return bool(loss_report or found_report)

    @staticmethod
    def _is_found_report(content: str) -> bool:
        compact = " ".join(content.casefold().split())
        if any(
            phrase in compact
            for phrase in (
                "không tìm thấy",
                "chưa tìm thấy",
                "chẳng tìm thấy",
            )
        ):
            return False
        return any(
            phrase in compact for phrase in ("nhặt được", "tìm thấy")
        )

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
