from app.models import MessageRecord
from app.utils.text_cleaning import is_question, normalize_text, search_tokens


class QaSearchService:
    def __init__(
        self,
        repository,
        embedding_provider,
        vector_min_similarity: float = 0.35,
        rrf_k: int = 60,
        candidate_limit: int = 20,
    ):
        self.repository = repository
        self.embedding_provider = embedding_provider
        self.vector_min_similarity = vector_min_similarity
        self.rrf_k = rrf_k
        self.candidate_limit = candidate_limit

    @staticmethod
    def is_question(content: str) -> bool:
        return is_question(content)

    @staticmethod
    def is_question_record(message: MessageRecord) -> bool:
        return message.is_question_hint or is_question(message.content)

    async def index_message(self, message: MessageRecord) -> bool:
        question = self.is_question_record(message)
        if len(message.content.strip()) < 12 or not question:
            return False
        embeddings = await self.embedding_provider.embed_texts([message.content])
        self.repository.index(
            message,
            normalize_text(message.content),
            search_tokens(message.content),
            question,
            embeddings[0],
        )
        return question

    async def index_messages(self, messages: list[MessageRecord]) -> int:
        candidates = [
            message
            for message in messages
            if len(message.content.strip()) >= 12
            and self.is_question_record(message)
        ]
        candidates = self.repository.pending(candidates)
        if not candidates:
            return 0
        embeddings = await self.embedding_provider.embed_texts(
            [message.content for message in candidates]
        )
        return self.repository.bulk_index(
            (
                message,
                normalize_text(message.content),
                search_tokens(message.content),
                self.is_question_record(message),
                embedding,
            )
            for message, embedding in zip(candidates, embeddings, strict=True)
        )

    async def find_similar(
        self, guild_id: int, channel_id: int, question: str, limit: int = 3
    ):
        normalized = normalize_text(question)
        if len(normalized) < 8:
            return []
        embedding = (await self.embedding_provider.embed_texts([question]))[0]
        return self.repository.search(
            guild_id,
            channel_id,
            search_tokens(question),
            embedding,
            self.vector_min_similarity,
            self.rrf_k,
            self.candidate_limit,
            limit,
        )
