import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from app.bot.checks import require_guild
from app.bot.views import SimilarQuestionView
from app.models import MessageRecord


log = logging.getLogger(__name__)


class QaSearchCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._startup_index_task: asyncio.Task | None = None

    def record(
        self,
        message: discord.Message,
        index_channel_id: int | None = None,
        thread_name: str | None = None,
    ) -> MessageRecord:
        content = " ".join(message.content.split())
        if thread_name and message.id == message.channel.id:
            content = f"{thread_name}\n{content}"
        return MessageRecord(
            message_id=message.id,
            guild_id=message.guild.id,
            channel_id=index_channel_id or message.channel.id,
            author_id=message.author.id,
            author_name=message.author.display_name,
            content=content,
            created_at=message.created_at,
            jump_url=message.jump_url,
            mentions=tuple(user.id for user in message.mentions),
            is_question_hint=bool(
                thread_name and message.id == message.channel.id
            ),
        )

    def start_auto_reindex(self) -> None:
        if self._startup_index_task and not self._startup_index_task.done():
            return
        self._startup_index_task = asyncio.create_task(
            self._auto_reindex(),
            name="qa-forum-auto-reindex",
        )

    async def _auto_reindex(self) -> None:
        for guild in self.bot.guilds:
            configured = self.bot.deps.setup_service.get(guild.id)
            if not configured or not configured.qa_channel_id:
                continue
            try:
                channel = self.bot.get_channel(
                    configured.qa_channel_id
                ) or await self.bot.fetch_channel(configured.qa_channel_id)
                scanned, indexed = await self._reindex_channel(channel, 2000)
                log.info(
                    "QA auto-index guild=%s channel=%s scanned=%s indexed=%s",
                    guild.id,
                    configured.qa_channel_id,
                    scanned,
                    indexed,
                )
            except Exception:
                log.exception(
                    "QA auto-index failed guild=%s channel=%s",
                    guild.id,
                    configured.qa_channel_id,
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

        thread_name = (
            message.channel.name
            if isinstance(message.channel, discord.Thread)
            else None
        )
        record = self.record(
            message,
            configured.qa_channel_id,
            thread_name=thread_name,
        )
        if not self.bot.deps.qa_service.is_question_record(record):
            return
        similar = await self.bot.deps.qa_service.find_similar(
            message.guild.id,
            configured.qa_channel_id,
            record.content,
        )
        await self.bot.deps.qa_service.index_message(record)
        if similar:
            lines = ["💡 **Có thể câu hỏi này đã xuất hiện:**"]
            for result in similar:
                lines.append(f"• {result.content[:180]}\n  {result.jump_url}")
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
        await interaction.response.defer(ephemeral=True)
        results = await self.bot.deps.qa_service.find_similar(
            interaction.guild.id,
            configured.qa_channel_id,
            question,
        )
        if not results:
            await interaction.followup.send(
                "Chưa tìm thấy câu hỏi tương tự. Bạn có thể đăng câu hỏi mới.",
                ephemeral=True,
            )
            return
        lines = ["💡 **Các câu hỏi tương tự:**"]
        for result in results:
            lines.append(
                f"• {result.content[:220]}\n"
                f"  {result.author_name} · {result.jump_url}"
            )
        await interaction.followup.send(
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
        scanned, indexed = await self._reindex_channel(qa_channel, limit)
        await interaction.followup.send(
            f"Đã quét {scanned} tin và index/cập nhật {indexed} câu hỏi.",
            ephemeral=True,
        )

    async def _reindex_channel(
        self,
        qa_channel: discord.abc.GuildChannel,
        limit: int,
    ) -> tuple[int, int]:
        records: list[MessageRecord] = []
        if isinstance(qa_channel, discord.ForumChannel):
            active_threads = [
                thread
                for thread in await qa_channel.guild.active_threads()
                if thread.parent_id == qa_channel.id
            ]
            threads = list(active_threads)
            seen = {thread.id for thread in threads}
            async for thread in qa_channel.archived_threads(limit=None):
                if thread.id not in seen:
                    threads.append(thread)
                    seen.add(thread.id)
            for thread in threads:
                remaining = limit - len(records)
                if remaining <= 0:
                    break
                async for message in thread.history(
                    limit=remaining,
                    oldest_first=True,
                ):
                    if not message.author.bot and message.content.strip():
                        records.append(
                            self.record(
                                message,
                                qa_channel.id,
                                thread_name=thread.name,
                            )
                        )
        elif isinstance(qa_channel, discord.TextChannel):
            async for message in qa_channel.history(
                limit=limit,
                oldest_first=True,
            ):
                if not message.author.bot and message.content.strip():
                    records.append(self.record(message, qa_channel.id))
        else:
            raise ValueError(
                "Channel hỏi đáp phải là Text Channel hoặc Forum."
            )
        indexed = await self.bot.deps.qa_service.index_messages(records)
        return len(records), indexed
