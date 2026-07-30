from app.models import MessageRecord
from app.utils.text_cleaning import is_question, normalize_text


class QaSearchService:
    def __init__(self, repository, threshold: float):
        self.repository = repository
        self.threshold = threshold

    def index_message(self, message: MessageRecord) -> bool:
        question = is_question(message.content)
        if len(message.content.strip()) < 12:
            return False
        self.repository.index(message, normalize_text(message.content), question)
        return question

    def find_similar(
        self, guild_id: int, channel_id: int, question: str, limit: int = 3
    ):
        normalized = normalize_text(question)
        if len(normalized) < 8:
            return []
        return self.repository.search(
            guild_id, channel_id, normalized, self.threshold, limit
        )
