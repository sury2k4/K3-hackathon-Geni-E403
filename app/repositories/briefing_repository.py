import json
from datetime import datetime


class BriefingRepository:
    def __init__(self, connection):
        self.connection = connection

    def get_cache(self, batch_key: str) -> dict | None:
        row = self.connection.execute(
            "SELECT response_json FROM briefing_cache WHERE batch_key=%s", (batch_key,)
        ).fetchone()
        return row["response_json"] if row else None

    def save_cache(
        self, batch_key: str, guild_id: int, channel_id: int, response: dict
    ) -> None:
        self.connection.execute(
            """INSERT INTO briefing_cache(batch_key,guild_id,channel_id,response_json)
               VALUES (%s,%s,%s,%s::jsonb) ON CONFLICT(batch_key) DO NOTHING""",
            (batch_key, guild_id, channel_id, json.dumps(response, ensure_ascii=False)),
        )
        self.connection.commit()

    def record_item(
        self,
        guild_id: int,
        source_message_id: int,
        item_type: str,
        priority: str,
        title: str,
        summary: str,
        source_url: str,
        author_id: int,
        author_name: str,
        now: datetime,
    ) -> None:
        self.connection.execute(
            """INSERT INTO information_items
               (guild_id,source_message_id,item_type,priority,title,summary,
                source_url,author_id,author_name,created_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(guild_id,source_message_id,item_type) DO UPDATE SET
                 priority=EXCLUDED.priority,
                 title=EXCLUDED.title,
                 summary=EXCLUDED.summary,
                 source_url=EXCLUDED.source_url,
                 author_id=EXCLUDED.author_id,
                 author_name=EXCLUDED.author_name""",
            (
                guild_id,
                source_message_id,
                item_type,
                priority,
                title,
                summary,
                source_url,
                author_id,
                author_name,
                now,
            ),
        )
        self.connection.commit()

    def latest_items(self, guild_id: int, limit: int = 15) -> list[dict]:
        return self.connection.execute(
            """SELECT * FROM information_items WHERE guild_id=%s
               ORDER BY id DESC LIMIT %s""",
            (guild_id, limit),
        ).fetchall()

    def sources_by_message_ids(
        self,
        guild_id: int,
        message_ids: tuple[int, ...],
    ) -> list[dict]:
        if not message_ids:
            return []
        return self.connection.execute(
            """SELECT DISTINCT ON (source_message_id)
                      source_message_id,source_url,author_name,title,summary
               FROM information_items
               WHERE guild_id=%s AND source_message_id=ANY(%s)
               ORDER BY source_message_id,id DESC""",
            (guild_id, list(message_ids)),
        ).fetchall()
