from app.bot.client import CopilotBot, Dependencies
from app.config import load_settings
from app.repositories import (
    BriefingRepository,
    DeadlineRepository,
    GuildSettingsRepository,
    QaRepository,
    ScanRepository,
    TaskRepository,
)
from app.repositories.database import Database
from app.services.briefing_service import BriefingService
from app.services.deadline_service import DeadlineService
from app.services.guild_setup_service import GuildSetupService
from app.services.llm.openai_provider import OpenAIProvider
from app.services.llm.local_provider import LocalProvider
from app.services.message_collector import MessageCollector
from app.services.qa_search_service import QaSearchService
from app.services.reminder_service import ReminderService
from app.services.task_service import TaskService
from app.utils.logging import configure_logging


def build_bot() -> CopilotBot:
    settings = load_settings()
    database = Database(settings.database_url)
    database.migrate()
    connection = database.connection

    guild_settings_repository = GuildSettingsRepository(connection)
    scan_repository = ScanRepository(connection)
    briefing_repository = BriefingRepository(connection)
    deadline_repository = DeadlineRepository(connection)
    qa_repository = QaRepository(connection)
    task_repository = TaskRepository(connection)

    provider = (
        OpenAIProvider(
            settings.openai_api_key,
            settings.llm_model,
            settings.timezone,
            settings.embedding_model,
            settings.embedding_dimensions,
        )
        if settings.llm_provider == "openai"
        else LocalProvider()
    )
    deadline_service = DeadlineService(deadline_repository)
    deps = Dependencies(
        settings=settings,
        setup_service=GuildSetupService(guild_settings_repository, settings),
        collector=MessageCollector(),
        briefing_service=BriefingService(
            provider,
            briefing_repository,
            deadline_repository,
            verify_enabled=settings.briefing_verify,
        ),
        deadline_service=deadline_service,
        qa_service=QaSearchService(
            qa_repository,
            provider,
            vector_min_similarity=settings.qa_vector_min_similarity,
            rrf_k=settings.qa_rrf_k,
            candidate_limit=settings.qa_candidate_limit,
        ),
        task_service=TaskService(task_repository, provider),
        reminder_service=ReminderService(deadline_repository),
        scan_repository=scan_repository,
        deadline_repository=deadline_repository,
    )
    return CopilotBot(deps)


def run() -> None:
    configure_logging()
    bot = build_bot()
    bot.run(bot.deps.settings.discord_token)


if __name__ == "__main__":
    run()
