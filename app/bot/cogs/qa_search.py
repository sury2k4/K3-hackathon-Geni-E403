from datetime import timezone

import discord
from discord import app_commands
from discord.ext import commands

from app.bot.checks import require_guild
from app.bot.views import SimilarQuestionView
from app.models import MessageRecord


class QaSearchCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def record(
        self, message: discord.Message, index_channel_id: int | None = None
    ) -> MessageRecord:
        return MessageRecord(
            message_id=message.id,
            guild_id=message.guild.id,
            channel_id=index_channel_id or message.channel.id,
            author_id=message.author.id,
            author_name=message.author.display_name,
            content=" ".join(message.content.split()),
            created_at=message.created_at,
            jump_url=message.jump_url,
            mentions=tuple(user.id for user in message.mentions),
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if (
            message.author.bot
            or not message.guild
            or not isinstance(message.channel, (discord.TextChannel, discord.Thread))
        ):
            return
        configured = self.bot.deps.setup_service.get(message.guild.id)
        if not configured or not configured.qa_channel_id:
            return
        belongs_to_qa = (
            message.channel.id == configured.qa_channel_id
            or (
                isinstance(message.channel, discord.Thread)
                and message.channel.parent_id == configured.qa_channel_id
            )
        )
        if not belongs_to_qa:
            return
        record = self.record(message, configured.qa_channel_id)
        similar = self.bot.deps.qa_service.find_similar(
            message.guild.id, message.channel.id, message.content
        )
        is_question = self.bot.deps.qa_service.index_message(record)
        if is_question and similar:
            lines = ["💡 **Có thể câu hỏi này đã xuất hiện:**"]
            for result in similar:
                lines.append(
                    f"• {result.content[:180]}\n  {result.jump_url}"
                )
            await message.reply(
                "\n".join(lines)[:1900],
                view=SimilarQuestionView(),
                mention_author=False,
            )

    @app_commands.command(
        name="ask_before", description="Tìm câu hỏi tương tự trước khi hỏi."
    )
    async def ask_before(
        self, interaction: discord.Interaction, question: str
    ):
        if not await require_guild(interaction):
            return
        configured = self.bot.deps.setup_service.get(interaction.guild.id)
        if not configured or not configured.qa_channel_id:
            await interaction.response.send_message(
                "Chưa cấu hình channel hỏi đáp bằng `/setup`.", ephemeral=True
            )
            return
        results = self.bot.deps.qa_service.find_similar(
            interaction.guild.id, configured.qa_channel_id, question
        )
        if not results:
            await interaction.response.send_message(
                "Chưa tìm thấy câu hỏi tương tự. Bạn có thể đăng câu hỏi mới.",
                ephemeral=True,
            )
            return
        lines = ["💡 **Các câu hỏi gần nhất:**"]
        for result in results:
            lines.append(
                f"• {result.content[:220]}\n"
                f"  {result.author_name} · {result.jump_url}"
            )
        await interaction.response.send_message(
            "\n".join(lines)[:1900],
            ephemeral=True,
            view=SimilarQuestionView(),
        )

    @app_commands.command(
        name="qa_reindex", description="Admin index lại lịch sử channel hỏi đáp."
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def qa_reindex(
        self,
        interaction: discord.Interaction,
        limit: app_commands.Range[int, 50, 2000] = 500,
    ):
        if not await require_guild(interaction):
            return
        configured = self.bot.deps.setup_service.get(interaction.guild.id)
        if not configured or not configured.qa_channel_id:
            await interaction.response.send_message(
                "Chưa cấu hình channel hỏi đáp.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True)
        qa_channel = self.bot.get_channel(
            configured.qa_channel_id
        ) or await self.bot.fetch_channel(configured.qa_channel_id)
        indexed = 0
        if isinstance(qa_channel, discord.ForumChannel):
            threads = list(qa_channel.threads)
            seen = {thread.id for thread in threads}
            async for thread in qa_channel.archived_threads(limit=None):
                if thread.id not in seen:
                    threads.append(thread)
                    seen.add(thread.id)
            for thread in threads:
                remaining = limit - indexed
                if remaining <= 0:
                    break
                async for message in thread.history(
                    limit=remaining, oldest_first=True
                ):
                    if not message.author.bot and message.content.strip():
                        self.bot.deps.qa_service.index_message(
                            self.record(message, configured.qa_channel_id)
                        )
                        indexed += 1
        elif isinstance(qa_channel, discord.TextChannel):
            async for message in qa_channel.history(
                limit=limit, oldest_first=True
            ):
                if not message.author.bot and message.content.strip():
                    self.bot.deps.qa_service.index_message(
                        self.record(message, configured.qa_channel_id)
                    )
                    indexed += 1
        else:
            await interaction.followup.send(
                "Channel hỏi đáp phải là Text Channel hoặc Forum.",
                ephemeral=True,
            )
            return
        await interaction.followup.send(
            f"Đã index {indexed} tin nhắn từ channel hỏi đáp.",
            ephemeral=True,
        )
