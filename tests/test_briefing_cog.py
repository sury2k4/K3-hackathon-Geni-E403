import unittest
from types import SimpleNamespace

from app.bot.cogs.briefing import BriefingCog
from app.models import ImportantItem


class FakeBriefingService:
    def related_sources(self, guild_id, message_ids):
        return [
            {
                "author_name": "Nguyễn Tiến Dũng",
                "source_url": "https://discord/lost-wallet",
            }
        ]


class BriefingFormattingTests(unittest.TestCase):
    def setUp(self):
        self.cog = BriefingCog.__new__(BriefingCog)
        self.cog.bot = SimpleNamespace(
            deps=SimpleNamespace(briefing_service=FakeBriefingService())
        )

    def test_neutralizes_second_person_digest(self):
        self.assertNotIn(
            "Bạn",
            self.cog._neutral_digest("Bạn đã làm mất phiếu ăn."),
        )

    def test_always_names_source_and_related_people(self):
        item = ImportantItem(
            source_id=1,
            item_type="lost_item",
            priority="high",
            title="Nhặt được ví",
            summary="Bạn đã nhặt được ví màu đỏ.",
            related_source_ids=(2,),
        )
        source = SimpleNamespace(
            author_name="Rectangle",
            jump_url="https://discord/found-wallet",
        )
        rendered = "\n".join(
            self.cog._format_item(10, item, source, show_priority=True)
        )
        self.assertIn("Rectangle đã nhặt được", rendered)
        self.assertIn("Nguồn: Rectangle", rendered)
        self.assertIn("Liên quan: Nguyễn Tiến Dũng", rendered)
        self.assertNotIn("Bạn đã", rendered)
