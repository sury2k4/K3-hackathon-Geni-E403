import discord
from discord import app_commands
from discord.ext import commands

from app.bot.checks import require_guild
from app.bot.views import DeadlineStatusView


class DeadlinesCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="deadlines", description="Xem deadline bạn đã xác nhận."
    )
    async def deadlines(self, interaction: discord.Interaction):
        if not await require_guild(interaction):
            return
        rows = self.bot.deps.deadline_repository.user_active(
            interaction.user.id, interaction.guild.id
        )
        if not rows:
            await interaction.response.send_message(
                "Bạn chưa xác nhận deadline nào.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            "**Deadline của bạn**", ephemeral=True
        )
        for row in rows[:10]:
            due = row["due_at"].astimezone(self.bot.deps.settings.timezone)
            await interaction.followup.send(
                f"`#{row['id']}` **{row['title']}** ({row['category']})\n"
                f"Hạn: {due.strftime('%H:%M, %d/%m/%Y')} · "
                f"`{row['user_status']}`",
                ephemeral=True,
                view=DeadlineStatusView(
                    self.bot.deps.deadline_repository,
                    interaction.user.id,
                    row["id"],
                    self.bot.deps.settings.timezone,
                ),
            )
