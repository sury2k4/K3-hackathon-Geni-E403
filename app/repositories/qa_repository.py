from app.models import MessageRecord, QaResult


class QaRepository:
    def __init__(self, connection):
        self.connection = connection

    def index(self, message: MessageRecord, normalized: str, is_question: bool) -> None:
        self.connection.execute(
            """INSERT INTO message_index
               (message_id,guild_id,channel_id,author_id,author_name,content,
                normalized_content,jump_url,created_at,is_question)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(message_id) DO UPDATE SET
                 content=EXCLUDED.content,
                 normalized_content=EXCLUDED.normalized_content,
                 is_question=EXCLUDED.is_question""",
            (
                message.message_id,
                message.guild_id,
                message.channel_id,
                message.author_id,
                message.author_name,
                message.content,
                normalized,
                message.jump_url,
                message.created_at,
                is_question,
            ),
        )
        self.connection.commit()

    def search(
        self,
        guild_id: int,
        channel_id: int,
        normalized_query: str,
        threshold: float,
        limit: int = 3,
    ) -> list[QaResult]:
        rows = self.connection.execute(
            """SELECT message_id,content,author_name,created_at,jump_url,
                      similarity(normalized_content,%s) AS score
               FROM message_index
               WHERE guild_id=%s AND channel_id=%s AND is_question=TRUE
                 AND similarity(normalized_content,%s) >= %s
               ORDER BY score DESC, created_at DESC LIMIT %s""",
            (normalized_query, guild_id, channel_id, normalized_query, threshold, limit),
        ).fetchall()
        return [
            QaResult(
                message_id=row["message_id"],
                content=row["content"],
                author_name=row["author_name"],
                created_at=row["created_at"],
                jump_url=row["jump_url"],
                similarity=float(row["score"]),
            )
            for row in rows
        ]
