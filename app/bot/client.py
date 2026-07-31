from dataclasses import dataclass
import logging
from datetime import datetime

import discord
from discord.ext import commands

from app.bot.cogs.briefing import BriefingCog
from app.bot.cogs.deadlines import DeadlinesCog
from app.bot.cogs.qa_search import QaSearchCog
from app.bot.cogs.reminders import RemindersCog
from app.bot.cogs.setup import SetupCog
from app.bot.cogs.tasks import TasksCog
from app.bot.views import DeadlineConfirmationView


@dataclass
class Dependencies:
    settings: object
    setup_service: object
    collector: object
    briefing_service: object
    deadline_service: object
    qa_service: object
    task_service: object
    reminder_service: object
    scan_repository: object
    deadline_repository: object


class CopilotBot(commands.Bot):
    def __init__(self, deps: Dependencies):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix=".", intents=intents)
        self.deps = deps
        self._persistent_views_loaded = False

    async def setup_hook(self):
        await self.add_cog(SetupCog(self))
        await self.add_cog(BriefingCog(self))
        if self.deps.settings.feature_qa_search:
            await self.add_cog(QaSearchCog(self))
        await self.add_cog(DeadlinesCog(self))
        await self.add_cog(TasksCog(self))
        await self.add_cog(RemindersCog(self))
        self.tree.on_error = self.on_tree_error
        await self.tree.sync()

    async def on_tree_error(self, interaction, error):
        logging.getLogger(__name__).error(
            "App command failed: %s",
            error,
            exc_info=(type(error), error, error.__traceback__),
        )
        message = (
            "Bạn đang thao tác quá nhanh, hãy thử lại sau."
            if isinstance(error, discord.app_commands.CommandOnCooldown)
            else "Lệnh gặp lỗi; bot đã ghi log để kiểm tra."
        )
        try:
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)
        except (discord.NotFound, discord.HTTPException):
            # The interaction may have expired or already been acknowledged;
            # logging the original failure is more useful than raising a
            # second Discord error from the error handler.
            logging.getLogger(__name__).warning(
                "Could not send app-command error response; interaction expired"
            )

    async def on_error(self, event_method, *args, **kwargs):
        import logging

        logging.getLogger(__name__).exception(
            "Unhandled Discord event error: %s", event_method
        )

    async def on_command_error(self, ctx, error):
        logging.getLogger(__name__).error(
            "Prefix command failed: %s",
            error,
            exc_info=(type(error), error, error.__traceback__),
        )
        await ctx.send("Lệnh gặp lỗi; bot đã ghi log để kiểm tra.", delete_after=10)

    async def on_ready(self):
        await self._bootstrap_default_channels()
        qa_cog = self.get_cog("QaSearchCog")
        if qa_cog:
            qa_cog.start_auto_reindex()
        if not self._persistent_views_loaded:
            for deadline in self.deps.deadline_repository.all_active():
                self.add_view(
                    DeadlineConfirmationView(
                        self.deps.deadline_service,
                        deadline["id"],
                        self.deps.settings.timezone,
                    )
                )
            self._persistent_views_loaded = True
        print(f"Đã đăng nhập: {self.user} | Discord AI Copilot sẵn sàng")

    async def _bootstrap_default_channels(self):
        source_id = self.deps.settings.default_source_channel_id
        destination_id = self.deps.settings.default_destination_channel_id
        if not source_id or not destination_id:
            return
        source = self.get_channel(source_id)
        destination = self.get_channel(destination_id)
        if (
            not source
            or not destination
            or not getattr(source, "guild", None)
            or source.guild.id != destination.guild.id
        ):
            return
        if self.deps.setup_service.get(source.guild.id):
            return
        self.deps.setup_service.setup(
            source.guild.id,
            source_id,
            destination_id,
            self.deps.settings.default_qa_channel_id,
            self.deps.settings.timezone.key,
            self.user.id,
            datetime.now(self.deps.settings.timezone),
        )
        logging.getLogger(__name__).info(
            "Bootstrapped guild %s from environment channel IDs",
            source.guild.id,
        )
