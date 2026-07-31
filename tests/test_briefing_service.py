import unittest
from dataclasses import replace
from datetime import datetime, timezone

from app.models import Briefing, ImportantItem, MessageRecord
from app.services.briefing_service import BriefingService


class FakeProvider:
    calls = 0

    async def analyze_messages(
        self, messages, deadlines, recent_items, focus_user_id=None
    ):
        self.calls += 1
        return Briefing(
            digest="Có một deadline.",
            items=[
                ImportantItem(
                    source_id=messages[0].message_id,
                    item_type="deadline",
                    priority="high",
                    title="Lab 2",
                    summary="Nộp Lab 2.",
                    action="new",
                    due_at=datetime(2026, 8, 3, 16, 59, tzinfo=timezone.utc),
                )
            ],
        )


class FakeBriefingRepository:
    def __init__(self):
        self.cache = {}
        self.items = []

    def get_cache(self, key):
        return self.cache.get(key)

    def save_cache(self, key, guild_id, channel_id, response):
        self.cache[key] = response

    def record_item(self, *args):
        self.items.append(args)

    def latest_items(self, guild_id, limit=30):
        return []

    def sources_by_message_ids(self, guild_id, message_ids):
        return []


class FakeDeadlineRepository:
    def active_for_llm(self, guild_id):
        return []


class HistoricalProvider:
    async def analyze_messages(
        self, messages, deadlines, recent_items, focus_user_id=None
    ):
        return Briefing(
            digest="Có thông tin mất đồ.",
            items=[
                ImportantItem(
                    source_id=900,
                    item_type="lost_item",
                    priority="high",
                    title="Item lịch sử không hợp lệ",
                    summary="Nguồn cũ.",
                    related_source_ids=(messages[0].message_id,),
                )
            ],
        )


class HistoricalRepository(FakeBriefingRepository):
    def latest_items(self, guild_id, limit=30):
        return [
            {
                "source_message_id": 900,
                "author_name": "Người mất",
                "title": "Mất ví",
                "summary": "Người mất làm rơi ví đỏ.",
            }
        ]


class RepeatedLossRepository(FakeBriefingRepository):
    def latest_items(self, guild_id, limit=30):
        return [
            {
                "source_message_id": 900,
                "item_type": "lost_item",
                "author_name": "Linh",
                "title": "Linh mất áo khoác",
                "summary": "Linh mất áo khoác jean tại thư viện.",
            }
        ]


class NoisyConversationProvider:
    async def analyze_messages(
        self, messages, deadlines, recent_items, focus_user_id=None
    ):
        definitions = (
            (1, "lost_item", "Rơi thẻ"),
            (2, "lost_item", "Hỏi thẻ"),
            (3, "lost_item", "Thẻ cũng rơi"),
            (4, "lost_item", "Nhặt được thẻ"),
            (5, "question_needs_reply", "Sao lại pass"),
            (6, "question_needs_reply", "Của tôi"),
            (7, "question_needs_reply", "Điêu"),
            (8, "question_needs_reply", "Của t"),
        )
        return Briefing(
            digest="Cuộc trò chuyện về thẻ.",
            items=[
                ImportantItem(
                    source_id=source_id,
                    item_type=item_type,
                    priority="high" if item_type == "lost_item" else "medium",
                    title=title,
                    summary=title,
                    related_source_ids=(1,) if source_id == 4 else (),
                )
                for source_id, item_type, title in definitions
            ],
        )


class TwoPassProvider:
    def __init__(self, verification_error=False):
        self.verify_calls = 0
        self.verification_error = verification_error

    async def analyze_messages(
        self, messages, deadlines, recent_items, focus_user_id=None
    ):
        return Briefing(
            digest="Lượt đầu còn nhiễu.",
            items=[
                ImportantItem(
                    source_id=messages[0].message_id,
                    item_type="deadline",
                    priority="high",
                    title="Tin đồn deadline",
                    summary=messages[0].content,
                ),
                ImportantItem(
                    source_id=messages[1].message_id,
                    item_type="lost_item",
                    priority="high",
                    title="Mất thẻ",
                    summary=messages[1].content,
                ),
            ],
        )

    async def verify_briefing(
        self,
        messages,
        candidate,
        deadlines,
        recent_items,
        focus_user_id=None,
    ):
        self.verify_calls += 1
        if self.verification_error:
            raise RuntimeError("verifier unavailable")
        return Briefing(
            digest="An làm rơi thẻ học viên.",
            items=[
                ImportantItem(
                    source_id=messages[1].message_id,
                    item_type="lost_item",
                    priority="high",
                    title="An làm rơi thẻ học viên",
                    summary="An làm rơi thẻ học viên.",
                )
            ],
        )


class BriefingServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_caches_same_message_batch(self):
        provider = FakeProvider()
        repository = FakeBriefingRepository()
        service = BriefingService(
            provider, repository, FakeDeadlineRepository()
        )
        message = MessageRecord(
            message_id=1,
            guild_id=10,
            channel_id=20,
            author_id=30,
            author_name="TA",
            content="Deadline Lab 2 là 23:59 ngày 03/08/2026",
            created_at=datetime.now(timezone.utc),
            jump_url="https://discord/message/1",
        )
        first = await service.create(10, 20, [message])
        second = await service.create(10, 20, [message])
        self.assertFalse(first.cached)
        self.assertTrue(second.cached)
        self.assertEqual(provider.calls, 1)
        self.assertEqual(second.items[0].title, "Lab 2")

    async def test_rejects_historical_primary_item_and_restores_omitted_loss(self):
        repository = HistoricalRepository()
        service = BriefingService(
            HistoricalProvider(),
            repository,
            FakeDeadlineRepository(),
        )
        message = MessageRecord(
            message_id=1001,
            guild_id=10,
            channel_id=20,
            author_id=30,
            author_name="Rectangle",
            content="Mình nhặt được một chiếc ví màu đỏ ở C401.",
            created_at=datetime.now(timezone.utc),
            jump_url="https://discord/message/1001",
        )
        result = await service.create(10, 20, [message])
        self.assertEqual([item.source_id for item in result.items], [1001])
        self.assertEqual(result.items[0].item_type, "lost_item")
        self.assertEqual(repository.items[0][1], 1001)

    async def test_filters_banter_and_false_lost_found_items(self):
        repository = FakeBriefingRepository()
        service = BriefingService(
            NoisyConversationProvider(),
            repository,
            FakeDeadlineRepository(),
        )
        contents = (
            ("khoihoang", "ô vãi tôi làm rơi thẻ học viên rồi"),
            ("khoihoang", "có ai nhặt được thẻ ko"),
            ("Rectangle", "ccó cái thẻ cx rơi"),
            ("Hoàng Quang Minh", "tôi nhặt được thẻ của ai này"),
            ("khoihoang", "sao lại pass"),
            ("khoihoang", "của tôi mà 🙂"),
            ("Rectangle", "điêu"),
            ("Rectangle", "của t mà"),
        )
        now = datetime.now(timezone.utc)
        messages = [
            MessageRecord(
                message_id=index,
                guild_id=10,
                channel_id=20,
                author_id=100 + index,
                author_name=author,
                content=content,
                created_at=now,
                jump_url=f"https://discord/message/{index}",
            )
            for index, (author, content) in enumerate(contents, start=1)
        ]
        result = await service.create(10, 20, messages)
        self.assertEqual(
            {item.source_id for item in result.items},
            {1, 4},
        )
        found_item = next(
            item for item in result.items if item.source_id == 4
        )
        self.assertEqual(found_item.related_source_ids, (1,))

    async def test_relevance_policy_keeps_course_question_not_casual_chat(self):
        self.assertTrue(
            BriefingService._is_actionable_question(
                "cho em hỏi nộp bài lab 2 ở đâu ạ?",
            )
        )
        self.assertFalse(
            BriefingService._is_actionable_question("sao lại pass"),
        )
        self.assertFalse(
            BriefingService._is_lost_or_found_report(
                "có ai nhặt được thẻ ko",
            )
        )
        self.assertFalse(
            BriefingService._is_lost_or_found_report(
                "ccó cái thẻ cx rơi",
            )
        )
        self.assertTrue(
            BriefingService._is_lost_or_found_report(
                "tôi nhặt được thẻ của ai này",
            )
        )

    async def test_relevance_policy_rejects_deadline_rumors_and_questions(self):
        self.assertFalse(
            BriefingService._is_deadline_signal(
                "Mình nghe nói deadline có thể hoãn, nhưng không chắc.",
            )
        )
        self.assertFalse(
            BriefingService._is_deadline_signal(
                "Deadline nộp báo cáo là khi nào nhỉ?",
            )
        )
        self.assertTrue(
            BriefingService._is_deadline_signal(
                "TA xác nhận deadline nộp báo cáo là 17h thứ Sáu.",
            )
        )

    async def test_relevance_policy_requires_an_actually_shared_resource(self):
        self.assertFalse(
            BriefingService._is_shared_resource(
                "Có ai tìm thấy link recording chưa?",
                ("zoom", "recording", "bản ghi"),
            )
        )
        self.assertFalse(
            BriefingService._is_shared_resource(
                "Mình không thấy tài liệu mới, chỉ là quảng cáo.",
                ("tài liệu", "slide"),
            )
        )
        self.assertTrue(
            BriefingService._is_shared_resource(
                "Mình đã upload recording mới, link đây: [link_video]",
                ("zoom", "recording", "bản ghi"),
            )
        )

    async def test_relevance_policy_understands_indirect_loss_report(self):
        self.assertTrue(
            BriefingService._is_lost_or_found_report(
                "Mình để áo ở thư viện mà giờ không thấy nữa.",
            )
        )

    async def test_semantic_gate_rejects_verified_banter_and_invalid_confirmation(
        self,
    ):
        message = MessageRecord(
            message_id=1,
            guild_id=10,
            channel_id=20,
            author_id=30,
            author_name="Linh",
            content="Sao lại pass vậy?",
            created_at=datetime.now(timezone.utc),
            jump_url="https://discord/message/1",
        )
        banter = ImportantItem(
            source_id=1,
            item_type="question_needs_reply",
            priority="medium",
            title="Câu hỏi",
            summary=message.content,
        )
        self.assertFalse(
            BriefingService._is_semantically_relevant(banter, message, [])
        )
        confirmation = ImportantItem(
            source_id=1,
            item_type="deadline_confirmation",
            priority="medium",
            title="Xác nhận deadline",
            summary="TA xác nhận deadline.",
            deadline_key="lab-2",
        )
        confirmation_message = replace(
            message,
            content="TA xác nhận deadline lab 2.",
        )
        self.assertFalse(
            BriefingService._is_semantically_relevant(
                confirmation,
                confirmation_message,
                [],
            )
        )

    async def test_second_pass_verifier_removes_first_pass_false_positive(self):
        provider = TwoPassProvider()
        service = BriefingService(
            provider,
            FakeBriefingRepository(),
            FakeDeadlineRepository(),
        )
        now = datetime.now(timezone.utc)
        messages = [
            MessageRecord(
                message_id=1,
                guild_id=10,
                channel_id=20,
                author_id=101,
                author_name="Bình",
                content=(
                    "Nghe nói deadline có thể hoãn, nhưng chưa có "
                    "thông báo chính thức."
                ),
                created_at=now,
                jump_url="https://discord/message/1",
            ),
            MessageRecord(
                message_id=2,
                guild_id=10,
                channel_id=20,
                author_id=102,
                author_name="An",
                content="Mình làm rơi thẻ học viên ở C401.",
                created_at=now,
                jump_url="https://discord/message/2",
            ),
        ]
        result = await service.create(10, 20, messages)
        self.assertEqual(provider.verify_calls, 1)
        self.assertEqual(
            [(item.source_id, item.item_type) for item in result.items],
            [(2, "lost_item")],
        )

    async def test_verifier_failure_falls_back_to_deterministic_policy(self):
        provider = TwoPassProvider(verification_error=True)
        service = BriefingService(
            provider,
            FakeBriefingRepository(),
            FakeDeadlineRepository(),
        )
        now = datetime.now(timezone.utc)
        messages = [
            MessageRecord(
                message_id=1,
                guild_id=10,
                channel_id=20,
                author_id=101,
                author_name="Bình",
                content="Nghe nói deadline có thể hoãn, không chắc.",
                created_at=now,
                jump_url="https://discord/message/1",
            ),
            MessageRecord(
                message_id=2,
                guild_id=10,
                channel_id=20,
                author_id=102,
                author_name="An",
                content="Mình làm rơi thẻ học viên ở C401.",
                created_at=now,
                jump_url="https://discord/message/2",
            ),
        ]
        result = await service.create(10, 20, messages)
        self.assertEqual(provider.verify_calls, 1)
        self.assertEqual(
            [(item.source_id, item.item_type) for item in result.items],
            [(2, "lost_item")],
        )

    async def test_does_not_repeat_same_authors_historical_loss(self):
        service = BriefingService(
            NoisyConversationProvider(),
            RepeatedLossRepository(),
            FakeDeadlineRepository(),
            verify_enabled=False,
        )
        message = MessageRecord(
            message_id=1,
            guild_id=10,
            channel_id=20,
            author_id=101,
            author_name="Linh",
            content=(
                "Có ai thấy áo khoác jean của mình không? "
                "Giờ mình không thấy nữa."
            ),
            created_at=datetime.now(timezone.utc),
            jump_url="https://discord/message/1",
        )
        result = await service.create(10, 20, [message])
        self.assertEqual(result.items, [])

    async def test_found_report_with_followup_sentence_is_not_a_question(self):
        self.assertTrue(
            BriefingService._is_lost_or_found_report(
                "Tao nhặt được cái áo mà không thấy ai tìm, "
                "có ai mất áo không?",
            )
        )

    async def test_rejects_unconfirmed_schedule_change(self):
        self.assertFalse(
            BriefingService._is_asserted_schedule_change(
                "Theo mình biết đã hủy buổi học nhưng chưa có "
                "thông báo chính thức.",
                ("hủy buổi",),
            )
        )

    async def test_accepts_third_person_found_report(self):
        self.assertTrue(
            BriefingService._is_lost_or_found_report(
                "Hoàng Quang Minh nhặt được một thẻ học viên màu xanh ở C401."
            )
        )

    async def test_history_dedupe_matches_object_not_author_only(self):
        message = MessageRecord(
            message_id=1,
            guild_id=10,
            channel_id=20,
            author_id=101,
            author_name="Hoàng Quang Minh",
            content="Tôi làm rơi thẻ học viên ở C401.",
            created_at=datetime.now(timezone.utc),
            jump_url="https://discord/message/1",
        )
        item = ImportantItem(
            source_id=1,
            item_type="lost_item",
            priority="high",
            title="Mất thẻ",
            summary=message.content,
        )
        self.assertFalse(
            BriefingService._is_redundant_with_history(
                item,
                message,
                [
                    {
                        "item_type": "lost_item",
                        "author_name": "Hoàng Quang Minh",
                        "title": "Mất ví",
                        "summary": "Hoàng Quang Minh mất ví đỏ.",
                    }
                ],
                [],
            )
        )
