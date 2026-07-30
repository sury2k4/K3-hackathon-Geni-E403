import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    discord_token: str
    openai_api_key: str
    source_channel_id: int
    destination_channel_id: int
    owner_user_id: int
    timezone: ZoneInfo
    database_url: str
    scan_interval_hours: int = 2


def load_settings() -> Settings:
    settings = Settings(
        discord_token=os.getenv("DISCORD_TOKEN", ""),
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        source_channel_id=int(os.getenv("SOURCE_CHANNEL_ID", "1532216876380196864")),
        destination_channel_id=int(os.getenv("DESTINATION_CHANNEL_ID", "1532239311125086318")),
        owner_user_id=int(os.getenv("OWNER_USER_ID", "0")),
        timezone=ZoneInfo(os.getenv("BOT_TIMEZONE", "Asia/Ho_Chi_Minh")),
        database_url=os.getenv("DATABASE_URL", ""),
    )
    if not settings.discord_token or not settings.openai_api_key or not settings.owner_user_id or not settings.database_url:
        raise RuntimeError(".env phải có DISCORD_TOKEN, OPENAI_API_KEY, OWNER_USER_ID và DATABASE_URL")
    return settings
