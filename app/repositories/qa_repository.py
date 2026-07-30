from collections.abc import Iterable

from app.models import MessageRecord, QaResult


class QaRepository:
    def __init__(self, connection):
        self.connection = connection

    @staticmethod
    def _vector_literal(embedding: list[float]) -> str:
        return "[" + ",".join(f"{value:.9g}" for value in embedding) + "]"

    def index(
        self,
        message: MessageRecord,
        normalized: str,
        tokens: list[str],
        is_question: bool,
        embedding: list[float],
        *,
        commit: bool = True,
    ) -> None:
        self.connection.execute(
            """INSERT INTO message_index
               (message_id,guild_id,channel_id,author_id,author_name,content,
                normalized_content,search_tokens,embedding,jump_url,created_at,
                is_question)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,%s,%s,%s)
               ON CONFLICT(message_id) DO UPDATE SET
                 guild_id=EXCLUDED.guild_id,
                 channel_id=EXCLUDED.channel_id,
                 author_id=EXCLUDED.author_id,
                 author_name=EXCLUDED.author_name,
                 content=EXCLUDED.content,
                 normalized_content=EXCLUDED.normalized_content,
                 search_tokens=EXCLUDED.search_tokens,
                 embedding=EXCLUDED.embedding,
                 jump_url=EXCLUDED.jump_url,
                 created_at=EXCLUDED.created_at,
                 is_question=EXCLUDED.is_question""",
            (
                message.message_id,
                message.guild_id,
                message.channel_id,
                message.author_id,
                message.author_name,
                message.content,
                normalized,
                tokens,
                self._vector_literal(embedding),
                message.jump_url,
                message.created_at,
                is_question,
            ),
        )
        if commit:
            self.connection.commit()

    def bulk_index(
        self,
        rows: Iterable[
            tuple[MessageRecord, str, list[str], bool, list[float]]
        ],
    ) -> int:
        indexed = 0
        try:
            for message, normalized, tokens, is_question, embedding in rows:
                self.index(
                    message,
                    normalized,
                    tokens,
                    is_question,
                    embedding,
                    commit=False,
                )
                indexed += 1
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise
        return indexed

    def pending(self, messages: list[MessageRecord]) -> list[MessageRecord]:
        if not messages:
            return []
        rows = self.connection.execute(
            """SELECT message_id,content,embedding IS NOT NULL AS has_embedding
               FROM message_index
               WHERE message_id=ANY(%s)""",
            ([message.message_id for message in messages],),
        ).fetchall()
        self.connection.commit()
        current = {
            row["message_id"]: (row["content"], row["has_embedding"])
            for row in rows
        }
        return [
            message
            for message in messages
            if message.message_id not in current
            or current[message.message_id][0] != message.content
            or not current[message.message_id][1]
        ]

    def search(
        self,
        guild_id: int,
        channel_id: int,
        query_tokens: list[str],
        query_embedding: list[float],
        vector_min_similarity: float,
        rrf_k: int,
        candidate_limit: int,
        limit: int = 3,
    ) -> list[QaResult]:
        vector_rows = self._vector_search(
            guild_id,
            channel_id,
            query_embedding,
            vector_min_similarity,
            candidate_limit,
        )
        bm25_rows = self._bm25_search(
            guild_id,
            channel_id,
            query_tokens,
            candidate_limit,
        )
        self.connection.commit()
        return self._rrf(vector_rows, bm25_rows, rrf_k, limit)

    def _vector_search(
        self,
        guild_id: int,
        channel_id: int,
        query_embedding: list[float],
        min_similarity: float,
        limit: int,
    ) -> list[dict]:
        vector = self._vector_literal(query_embedding)
        rows = self.connection.execute(
            """SELECT message_id,content,author_name,created_at,jump_url,
                      1 - (embedding <=> %s::vector) AS score
               FROM message_index
               WHERE guild_id=%s AND channel_id=%s AND is_question=TRUE
                 AND embedding IS NOT NULL
               ORDER BY embedding <=> %s::vector
               LIMIT %s""",
            (vector, guild_id, channel_id, vector, limit),
        ).fetchall()
        return [row for row in rows if float(row["score"]) >= min_similarity]

    def _bm25_search(
        self,
        guild_id: int,
        channel_id: int,
        query_tokens: list[str],
        limit: int,
    ) -> list[dict]:
        if not query_tokens:
            return []
        return self.connection.execute(
            """WITH corpus AS (
                   SELECT message_id,content,author_name,created_at,jump_url,
                          search_tokens,
                          GREATEST(cardinality(search_tokens), 1) AS doc_length
                   FROM message_index
                   WHERE guild_id=%s AND channel_id=%s AND is_question=TRUE
               ),
               stats AS (
                   SELECT COUNT(*)::double precision AS document_count,
                          GREATEST(AVG(doc_length), 1)::double precision
                              AS avg_doc_length
                   FROM corpus
               ),
               query_terms AS (
                   SELECT DISTINCT UNNEST(%s::text[]) AS term
               ),
               document_terms AS (
                   SELECT corpus.*,
                          query_terms.term,
                          cardinality(
                              array_positions(corpus.search_tokens, query_terms.term)
                          )::double precision AS term_frequency,
                          (
                              SELECT COUNT(*)::double precision
                              FROM corpus AS other
                              WHERE other.search_tokens @> ARRAY[query_terms.term]
                          ) AS document_frequency
                   FROM corpus
                   JOIN query_terms
                     ON corpus.search_tokens @> ARRAY[query_terms.term]
               )
               SELECT dt.message_id,dt.content,dt.author_name,dt.created_at,
                      dt.jump_url,
                      SUM(
                          LN(
                              1.0 + (
                                  stats.document_count
                                  - dt.document_frequency + 0.5
                              ) / (dt.document_frequency + 0.5)
                          )
                          * (
                              dt.term_frequency * 2.2
                              / (
                                  dt.term_frequency
                                  + 1.2 * (
                                      0.25
                                      + 0.75
                                      * dt.doc_length / stats.avg_doc_length
                                  )
                              )
                          )
                      ) AS score
               FROM document_terms AS dt
               CROSS JOIN stats
               GROUP BY dt.message_id,dt.content,dt.author_name,dt.created_at,
                        dt.jump_url
               ORDER BY score DESC, dt.created_at DESC
               LIMIT %s""",
            (guild_id, channel_id, query_tokens, limit),
        ).fetchall()

    @staticmethod
    def _rrf(
        vector_rows: list[dict],
        bm25_rows: list[dict],
        rrf_k: int,
        limit: int,
    ) -> list[QaResult]:
        fused: dict[int, dict] = {}
        for rows in (vector_rows, bm25_rows):
            for rank, row in enumerate(rows, start=1):
                message_id = row["message_id"]
                entry = fused.setdefault(
                    message_id,
                    {"row": row, "score": 0.0, "signals": 0},
                )
                entry["score"] += 1.0 / (rrf_k + rank)
                entry["signals"] += 1

        ranked = sorted(
            fused.values(),
            key=lambda item: (
                item["score"],
                item["signals"],
                item["row"]["created_at"],
            ),
            reverse=True,
        )[:limit]
        return [
            QaResult(
                message_id=item["row"]["message_id"],
                content=item["row"]["content"],
                author_name=item["row"]["author_name"],
                created_at=item["row"]["created_at"],
                jump_url=item["row"]["jump_url"],
                similarity=item["score"],
            )
            for item in ranked
        ]
