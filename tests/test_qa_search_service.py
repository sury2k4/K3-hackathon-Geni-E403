import unittest

from app.models import MessageRecord
from app.services.qa_search_service import QaSearchService
from app.utils.text_cleaning import is_question, normalize_text, search_tokens


class FakeEmbeddingProvider:
    async def embed_texts(self, texts):
        return [[1.0, 0.0] for _ in texts]


class FakeQaRepository:
    def __init__(self):
        self.indexed = []
        self.search_args = None

    def pending(self, messages):
        return messages

    def index(self, message, normalized, tokens, is_question_value, embedding):
        self.indexed.append(
            (message, normalized, tokens, is_question_value, embedding)
        )

    def bulk_index(self, rows):
        self.indexed.extend(rows)
        return len(self.indexed)

    def search(self, *args):
        self.search_args = args
        return ["hybrid-result"]


class QaSearchServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_vietnamese_question_detection_and_normalization(self):
        self.assertTrue(is_question("Cho em hỏi nộp Lab 2 ở đâu ạ?"))
        self.assertEqual(
            normalize_text("  Nộp LAB 2 ở đâu?  "), "nộp lab 2 ở đâu?"
        )
        self.assertEqual(
            search_tokens("Cho em hỏi nộp LAB 2 ở đâu ạ?"),
            ["nop", "lab"],
        )

    async def test_search_builds_embedding_and_rrf_arguments(self):
        repository = FakeQaRepository()
        service = QaSearchService(
            repository,
            FakeEmbeddingProvider(),
            vector_min_similarity=0.41,
            rrf_k=50,
            candidate_limit=12,
        )
        result = await service.find_similar(
            1,
            2,
            "Làm sao nộp bài Lab 2?",
        )
        self.assertEqual(result, ["hybrid-result"])
        self.assertEqual(repository.search_args[0:2], (1, 2))
        self.assertEqual(repository.search_args[2], ["nop", "bai", "lab"])
        self.assertEqual(repository.search_args[4:7], (0.41, 50, 12))

    async def test_only_questions_are_embedded_and_indexed(self):
        repository = FakeQaRepository()
        service = QaSearchService(repository, FakeEmbeddingProvider())
        message = MessageRecord(
            message_id=1,
            guild_id=2,
            channel_id=3,
            author_id=4,
            author_name="Minh",
            content="Cho em hỏi slide bài giảng ở đâu ạ?",
            created_at=None,
            jump_url="https://discord/question",
        )
        self.assertTrue(await service.index_message(message))
        self.assertEqual(len(repository.indexed), 1)

    async def test_forum_starter_is_a_question_without_question_mark(self):
        repository = FakeQaRepository()
        service = QaSearchService(repository, FakeEmbeddingProvider())
        message = MessageRecord(
            message_id=10,
            guild_id=2,
            channel_id=3,
            author_id=4,
            author_name="Minh",
            content="Slide bài giảng\nEm muốn xem lại slide trên lớp",
            created_at=None,
            jump_url="https://discord/forum-post",
            is_question_hint=True,
        )
        self.assertTrue(await service.index_message(message))
        self.assertEqual(len(repository.indexed), 1)
