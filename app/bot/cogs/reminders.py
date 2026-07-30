import logging
from datetime import datetime

import discord
from discord.ext import commands, tasks


log = logging.getLogger(__name__)


class RemindersCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.remind.start()

    def cog_unload(self):
        self.remind.cancel()

    @tasks.loop(minutes=1)
    async def remind(self):
        now = datetime.now(self.bot.deps.settings.timezone)
        for deadline, kind in self.bot.deps.reminder_service.due(now):
            try:
                user = self.bot.get_user(
                    deadline["user_id"]
                ) or await self.bot.fetch_user(deadline["user_id"])
                due = deadline["due_at"].astimezone(
                    self.bot.deps.settings.timezone
                )
                await user.send(
                    f"⏰ Còn **{kind}** — **{deadline['title']}**\n"
                    f"Hạn: {due.strftime('%H:%M, %d/%m/%Y')}\n"
                    f"{deadline['source_url']}"
                )
                self.bot.deps.reminder_service.sent(
                    deadline["user_id"], deadline["id"], kind, now
                )
            except discord.Forbidden:
                log.warning("Cannot DM user %s", deadline["user_id"])
            except Exception:
                log.exception("Reminder failed for deadline %s", deadline["id"])

    @remind.before_loop
    async def before_remind(self):
        await self.bot.wait_until_ready()
