from datetime import datetime


class ScanRepository:
    def __init__(self, connection):
        self.connection = connection

    def last_message_id(self, guild_id: int, channel_id: int) -> int | None:
        row = self.connection.execute(
            "SELECT last_message_id FROM scan_state WHERE guild_id=%s AND channel_id=%s",
            (guild_id, channel_id),
        ).fetchone()
        return row["last_message_id"] if row else None

    def complete(
        self, guild_id: int, channel_id: int, message_id: int, now: datetime
    ) -> None:
        self.connection.execute(
            """INSERT INTO scan_state(guild_id, channel_id, last_message_id, scanned_at)
               VALUES (%s,%s,%s,%s)
               ON CONFLICT(guild_id,channel_id) DO UPDATE SET
                 last_message_id=EXCLUDED.last_message_id,
                 scanned_at=EXCLUDED.scanned_at""",
            (guild_id, channel_id, message_id, now),
        )
        self.connection.commit()
