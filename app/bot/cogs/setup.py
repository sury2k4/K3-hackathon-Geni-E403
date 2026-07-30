from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import discord
from discord import app_commands
from discord.ext import commands

from app.bot.checks import require_guild


class SetupCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="setup", description="Chọn channel nguồn, bản tin và hỏi đáp."
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def setup(
        self,
        interaction: discord.Interaction,
        source: discord.TextChannel,
        destination: discord.TextChannel,
        qa: discord.TextChannel | discord.ForumChannel | None = None,
        timezone: str = "Asia/Ho_Chi_Minh",
    ):
        if not await require_guild(interaction):
            return
        try:
            ZoneInfo(timezone)
        except ZoneInfoNotFoundError:
            await interaction.response.send_message(
                "Timezone không hợp lệ, ví dụ đúng: `Asia/Ho_Chi_Minh`.",
                ephemeral=True,
            )
            return
        configured = self.bot.deps.setup_service.setup(
            interaction.guild.id,
            source.id,
            destination.id,
            qa.id if qa else None,
            timezone,
            interaction.user.id,
            datetime.now(self.bot.deps.settings.timezone),
        )
        await interaction.response.send_message(
            f"✅ Đã cấu hình:\n"
            f"• nguồn: {source.mention}\n"
            f"• bản tin: {destination.mention}\n"
            f"• hỏi đáp: {qa.mention if qa else 'chưa chọn'}\n"
            f"• timezone: `{configured.timezone}`",
            ephemeral=True,
        )

    @app_commands.command(name="setup_show", description="Xem cấu hình server.")
    async def setup_show(self, interaction: discord.Interaction):
        if not await require_guild(interaction):
            return
        configured = self.bot.deps.setup_service.get(interaction.guild.id)
        if not configured:
            await interaction.response.send_message(
                "Server chưa được `/setup`.", ephemeral=True
            )
            return
        qa = f"<#{configured.qa_channel_id}>" if configured.qa_channel_id else "chưa chọn"
        await interaction.response.send_message(
            f"Nguồn: <#{configured.source_channel_id}>\n"
            f"Bản tin: <#{configured.destination_channel_id}>\n"
            f"Hỏi đáp: {qa}\nTimezone: `{configured.timezone}`",
            ephemeral=True,
        )
