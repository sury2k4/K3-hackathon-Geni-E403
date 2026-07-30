import unittest

from app.services.qa_search_service import QaSearchService
from app.utils.text_cleaning import is_question, normalize_text


class FakeQaRepository:
    def __init__(self):
        self.indexed = []

    def index(self, message, normalized, is_question_value):
        self.indexed.append((message, normalized, is_question_value))

    def search(self, guild_id, channel_id, query, threshold, limit):
        return [(guild_id, channel_id, query, threshold, limit)]


class QaSearchServiceTests(unittest.TestCase):
    def test_vietnamese_question_detection_and_normalization(self):
        self.assertTrue(is_question("Cho em hỏi nộp Lab 2 ở đâu ạ?"))
        self.assertEqual(
            normalize_text("  Nộp LAB 2 ở đâu?  "), "nộp lab 2 ở đâu?"
        )

    def test_search_uses_configured_threshold(self):
        repository = FakeQaRepository()
        service = QaSearchService(repository, 0.31)
        result = service.find_similar(1, 2, "Làm sao nộp bài Lab 2?")
        self.assertEqual(result[0][3], 0.31)
