from datetime import datetime

from app.repositories.guild_settings_repository import GuildSettings


class GuildSetupService:
    def __init__(self, repository, settings):
        self.repository = repository
        self.settings = settings

    def get(self, guild_id: int) -> GuildSettings | None:
        return self.repository.get(guild_id)

    def setup(
        self,
        guild_id: int,
        source_channel_id: int,
        destination_channel_id: int,
        qa_channel_id: int | None,
        timezone: str,
        user_id: int,
        now: datetime,
    ):
        return self.repository.upsert(
            guild_id,
            source_channel_id,
            destination_channel_id,
            qa_channel_id,
            timezone,
            user_id,
            now,
        )
