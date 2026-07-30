import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from dotenv import load_dotenv


load_dotenv()


def optional_int(name: str) -> int | None:
    value = os.getenv(name, "").strip()
    return int(value) if value else None


@dataclass(frozen=True)
class Settings:
    discord_token: str
    openai_api_key: str
    database_url: str
    timezone: ZoneInfo
    llm_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    llm_provider: str = "openai"
    scan_interval_hours: int = 2
    qa_vector_min_similarity: float = 0.35
    qa_rrf_k: int = 60
    qa_candidate_limit: int = 20
    default_source_channel_id: int | None = None
    default_destination_channel_id: int | None = None
    default_qa_channel_id: int | None = None
    feature_qa_search: bool = True
    feature_task_planning: bool = True
    briefing_verify: bool = True

    def validate_runtime(self) -> None:
        missing = [
            name
            for name, value in (
                ("DISCORD_TOKEN", self.discord_token),
                ("OPENAI_API_KEY", self.openai_api_key),
                ("DATABASE_URL", self.database_url),
            )
            if not value
        ]
        if missing:
            raise RuntimeError(f"Thiếu biến môi trường: {', '.join(missing)}")


def load_settings(validate: bool = True) -> Settings:
    settings = Settings(
        discord_token=os.getenv("DISCORD_TOKEN", "").strip(),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        timezone=ZoneInfo(os.getenv("BOT_TIMEZONE", "Asia/Ho_Chi_Minh")),
        llm_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip(),
        embedding_model=os.getenv(
            "OPENAI_EMBEDDING_MODEL", "text-embedding-3-small"
        ).strip(),
        embedding_dimensions=int(os.getenv("OPENAI_EMBEDDING_DIMENSIONS", "1536")),
        llm_provider=os.getenv("LLM_PROVIDER", "openai").strip(),
        scan_interval_hours=int(os.getenv("SCAN_INTERVAL_HOURS", "2")),
        qa_vector_min_similarity=float(
            os.getenv(
                "QA_VECTOR_MIN_SIMILARITY",
                os.getenv("QA_SIMILARITY_THRESHOLD", "0.35"),
            )
        ),
        qa_rrf_k=int(os.getenv("QA_RRF_K", "60")),
        qa_candidate_limit=int(os.getenv("QA_CANDIDATE_LIMIT", "20")),
        default_source_channel_id=optional_int("SOURCE_CHANNEL_ID"),
        default_destination_channel_id=optional_int("DESTINATION_CHANNEL_ID"),
        default_qa_channel_id=optional_int("QA_CHANNEL_ID"),
        feature_qa_search=os.getenv("FEATURE_QA_SEARCH", "true").lower()
        in ("1", "true", "yes"),
        feature_task_planning=os.getenv(
            "FEATURE_TASK_PLANNING", "true"
        ).lower()
        in ("1", "true", "yes"),
        briefing_verify=os.getenv(
            "BRIEFING_VERIFY", "true"
        ).lower()
        in ("1", "true", "yes"),
    )
    if validate:
        settings.validate_runtime()
    return settings
