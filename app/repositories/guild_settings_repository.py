from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class GuildSettings:
    guild_id: int
    source_channel_id: int
    destination_channel_id: int
    qa_channel_id: int | None
    timezone: str


class GuildSettingsRepository:
    def __init__(self, connection):
        self.connection = connection

    def get(self, guild_id: int) -> GuildSettings | None:
        row = self.connection.execute(
            "SELECT * FROM guild_settings WHERE guild_id=%s", (guild_id,)
        ).fetchone()
        if not row:
            return None
        return GuildSettings(
            guild_id=row["guild_id"],
            source_channel_id=row["source_channel_id"],
            destination_channel_id=row["destination_channel_id"],
            qa_channel_id=row["qa_channel_id"],
            timezone=row["timezone"],
        )

    def list_all(self) -> list[GuildSettings]:
        rows = self.connection.execute("SELECT * FROM guild_settings").fetchall()
        return [
            GuildSettings(
                guild_id=row["guild_id"],
                source_channel_id=row["source_channel_id"],
                destination_channel_id=row["destination_channel_id"],
                qa_channel_id=row["qa_channel_id"],
                timezone=row["timezone"],
            )
            for row in rows
        ]

    def upsert(
        self,
        guild_id: int,
        source_channel_id: int,
        destination_channel_id: int,
        qa_channel_id: int | None,
        timezone: str,
        configured_by: int,
        now: datetime,
    ) -> GuildSettings:
        self.connection.execute(
            """INSERT INTO guild_settings
               (guild_id, source_channel_id, destination_channel_id, qa_channel_id,
                timezone, configured_by, updated_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT(guild_id) DO UPDATE SET
                 source_channel_id=EXCLUDED.source_channel_id,
                 destination_channel_id=EXCLUDED.destination_channel_id,
                 qa_channel_id=EXCLUDED.qa_channel_id,
                 timezone=EXCLUDED.timezone,
                 configured_by=EXCLUDED.configured_by,
                 updated_at=EXCLUDED.updated_at""",
            (
                guild_id,
                source_channel_id,
                destination_channel_id,
                qa_channel_id,
                timezone,
                configured_by,
                now,
            ),
        )
        self.connection.commit()
        return self.get(guild_id)
