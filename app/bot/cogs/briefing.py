import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks

from app.bot.checks import require_guild
from app.bot.views import DeadlineConfirmationView


log = logging.getLogger(__name__)


class BriefingCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.periodic_scan.change_interval(
            hours=bot.deps.settings.scan_interval_hours
        )
        self.periodic_scan.start()

    def cog_unload(self):
        self.periodic_scan.cancel()

    async def resolve_text_channel(self, channel_id: int) -> discord.TextChannel:
        value = self.bot.get_channel(channel_id) or await self.bot.fetch_channel(
            channel_id
        )
        if not isinstance(value, discord.TextChannel):
            raise RuntimeError(f"Channel {channel_id} không phải text channel")
        return value

    async def run_guild_scan(self, guild_id: int) -> None:
        configured = self.bot.deps.setup_service.get(guild_id)
        if not configured:
            return
        source = await self.resolve_text_channel(configured.source_channel_id)
        destination = await self.resolve_text_channel(
            configured.destination_channel_id
        )
        last_id = self.bot.deps.scan_repository.last_message_id(
            guild_id, source.id
        )
        after = (
            discord.Object(id=last_id)
            if last_id
            else datetime.now(timezone.utc)
            - timedelta(hours=self.bot.deps.settings.scan_interval_hours)
        )
        records = await self.bot.deps.collector.collect(
            source,
            after=after,
            bot_user_id=self.bot.user.id,
            limit=None,
        )
        if not records:
            await destination.send(
                "Không có thông tin quan trọng từ lần cuối quét"
            )
            return
        briefing = await self.bot.deps.briefing_service.create(
            guild_id, source.id, records
        )
        await self.send_briefing(destination, briefing, records)
        self.bot.deps.scan_repository.complete(
            guild_id,
            source.id,
            records[-1].message_id,
            datetime.now(timezone.utc),
        )

    async def send_briefing(self, destination, briefing, records) -> None:
        if not briefing.items:
            await destination.send(
                "Không có thông tin quan trọng từ lần cuối quét"
            )
            return
        by_id = {record.message_id: record for record in records}
        lines = [
            f"📰 **Smart Catch-up** · {len(briefing.items)} thông tin",
            self._neutral_digest(briefing.digest) or "Các cập nhật đáng chú ý:",
        ]
        for item in briefing.items[:12]:
            source = by_id.get(item.source_id)
            if source:
                lines.extend(
                    self._format_item(
                        source.guild_id,
                        item,
                        source,
                        show_priority=True,
                    )
                )
        for chunk in self._chunk_lines(lines):
            await destination.send(chunk)
        for item in briefing.items:
            source = by_id.get(item.source_id)
            if (
                source
                and item.priority == "critical"
                and item.item_type != "deadline"
            ):
                summary = self._named_summary(
                    item.summary,
                    source.author_name,
                )
                await destination.send(
                    f"🚨 **{item.title}** — {summary}\n"
                    f"Nguồn: {source.jump_url}"
                )
        now = datetime.now(timezone.utc)
        for item in briefing.items:
            source = by_id.get(item.source_id)
            if not source:
                continue
            now = datetime.now(timezone.utc)
            if item.item_type == "deadline_confirmation":
                deadline, pending = self.bot.deps.deadline_service.verify_pending(
                    source.guild_id, item, source.jump_url, now
                )
                if deadline:
                    due = deadline["due_at"].astimezone(
                        self.bot.deps.settings.timezone
                    )
                    await destination.send(
                        f"✅ **TA đã xác minh {item.title}**\n"
                        f"Hạn: **{due.strftime('%H:%M, %d/%m/%Y')}**\n"
                        "Bạn vẫn cần xác nhận đây là deadline của mình để bật nhắc.",
                        view=DeadlineConfirmationView(
                            self.bot.deps.deadline_service,
                            deadline["id"],
                            self.bot.deps.settings.timezone,
                        ),
                    )
                elif pending and pending.get("due_at"):
                    await destination.send(
                        f"✅ TA đã xác minh nguồn của **{pending['title']}**, "
                        "nhưng mốc thời gian đã qua hoặc không còn hợp lệ; chưa bật nhắc."
                    )
                elif pending:
                    await destination.send(
                        f"✅ TA đã xác minh **{pending['title']}**, "
                        "nhưng chưa có ngày/giờ cụ thể nên chưa bật nhắc."
                    )
                continue
            if item.item_type != "deadline":
                continue
            deadline, changed = self.bot.deps.deadline_service.process(
                source.guild_id, item, source.jump_url, now
            )
            if item.action != "cancel" and not deadline:
                await destination.send(
                    f"⚠️ **Deadline cần xác minh TA**: {item.title}\n"
                    f"Nguồn: {source.jump_url}"
                )
                continue
            if changed and item.action == "cancel":
                await destination.send(
                    f"🚫 Deadline **{deadline['title']}** đã bị hủy.\n"
                    f"Nguồn: {source.jump_url}"
                )
            elif changed:
                due = deadline["due_at"].astimezone(
                    self.bot.deps.settings.timezone
                )
                label = (
                    "Deadline đã thay đổi — xác nhận lại"
                    if item.action == "update"
                    else "Xác nhận deadline"
                )
                await destination.send(
                    f"📌 **{label}**\n"
                    f"{deadline['category']} · {deadline['title']}\n"
                    f"Hạn: **{due.strftime('%H:%M, %d/%m/%Y')}**\n"
                    f"Nguồn: {source.jump_url}",
                    view=DeadlineConfirmationView(
                        self.bot.deps.deadline_service,
                        deadline["id"],
                        self.bot.deps.settings.timezone,
                    ),
                )

    @tasks.loop(hours=2)
    async def periodic_scan(self):
        for guild in self.bot.guilds:
            try:
                await self.run_guild_scan(guild.id)
            except Exception:
                log.exception("Periodic scan failed for guild %s", guild.id)

    @periodic_scan.before_loop
    async def before_periodic_scan(self):
        await self.bot.wait_until_ready()
        await asyncio.sleep(
            timedelta(
                hours=self.bot.deps.settings.scan_interval_hours
            ).total_seconds()
        )

    @app_commands.command(
        name="scan_now", description="Admin quét ngay và gửi sang channel bản tin."
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def scan_now(self, interaction: discord.Interaction):
        if not await require_guild(interaction):
            return
        if not await self._defer_interaction(interaction):
            return
        await self.run_guild_scan(interaction.guild.id)
        await interaction.followup.send("Đã quét xong.", ephemeral=True)

    @commands.command(name="scan_now")
    @commands.has_permissions(manage_guild=True)
    async def legacy_scan_now(self, ctx: commands.Context):
        """Compatibility command retained for the original `.scan_now` flow."""
        if not ctx.guild:
            return
        await self.run_guild_scan(ctx.guild.id)
        await ctx.send("Đã quét xong.", delete_after=10)

    @app_commands.command(
        name="catchup", description="Tóm tắt nội dung bạn đã bỏ lỡ."
    )
    @app_commands.checks.cooldown(1, 20.0, key=lambda i: i.user.id)
    async def catchup(
        self,
        interaction: discord.Interaction,
        hours: app_commands.Range[int, 1, 48] = 2,
        source: discord.TextChannel | None = None,
    ):
        if not await require_guild(interaction):
            return
        # A Discord interaction expires after roughly three seconds. Defer
        # before any synchronous DB lookup so a slow database cannot consume
        # the acknowledgement window.
        if not await self._defer_interaction(interaction):
            return
        configured = self.bot.deps.setup_service.get(interaction.guild.id)
        if not configured and source is None:
            await interaction.followup.send(
                "Server chưa được `/setup`.", ephemeral=True
            )
            return
        target = source or await self.resolve_text_channel(
            configured.source_channel_id
        )
        records = await self.bot.deps.collector.collect(
            target,
            after=datetime.now(timezone.utc) - timedelta(hours=hours),
            bot_user_id=self.bot.user.id,
            limit=500,
        )
        briefing = await self.bot.deps.briefing_service.create(
            interaction.guild.id,
            target.id,
            records,
            focus_user_id=interaction.user.id,
        )
        if not briefing.items:
            await interaction.followup.send(
                f"Không có thông tin quan trọng trong {hours} giờ vừa chọn.",
                ephemeral=True,
            )
            return
        by_id = {record.message_id: record for record in records}
        lines = [
            f"📰 **Catch-up · {hours} giờ** · {len(briefing.items)} thông tin",
            self._neutral_digest(briefing.digest) or "Các cập nhật đáng chú ý:",
        ]
        for item in briefing.items[:10]:
            source_record = by_id.get(item.source_id)
            if source_record:
                lines.extend(
                    self._format_item(
                        source_record.guild_id,
                        item,
                        source_record,
                        show_priority=False,
                    )
                )
        chunks = self._chunk_lines(lines)
        await interaction.followup.send(chunks[0], ephemeral=True)
        for chunk in chunks[1:]:
            await interaction.followup.send(chunk, ephemeral=True)

    async def _defer_interaction(self, interaction: discord.Interaction) -> bool:
        try:
            await interaction.response.defer(ephemeral=True, thinking=True)
            return True
        except discord.NotFound:
            log.warning(
                "Discord interaction expired before defer command=%s guild=%s",
                getattr(interaction.command, "name", "unknown"),
                getattr(interaction.guild, "id", None),
            )
            return False

    @staticmethod
    def _neutral_digest(digest: str) -> str:
        if re.search(r"\bbạn\b", digest, flags=re.IGNORECASE):
            return "Tóm tắt các thông tin quan trọng mới:"
        return digest

    def _format_item(
        self,
        guild_id: int,
        item,
        source,
        *,
        show_priority: bool,
    ) -> list[str]:
        summary = self._named_summary(item.summary, source.author_name)
        label = (
            f"[{item.priority}] {item.title}"
            if show_priority
            else item.title
        )
        icon = self._item_icon(item.item_type)
        lines = [
            f"{icon} **{label}**\n"
            f"  {summary}\n"
            f"  Nguồn: {source.author_name} · [Mở nguồn]({source.jump_url})"
        ]
        for related in self.bot.deps.briefing_service.related_sources(
            guild_id,
            item.related_source_ids,
        ):
            related_name = related["author_name"] or "không rõ người"
            lines.append(
                f"  ↳ Liên quan: {related_name} · "
                f"[Mở đối chiếu]({related['source_url']})"
            )
        return lines

    @staticmethod
    def _item_icon(item_type: str) -> str:
        return {
            "deadline": "⏰",
            "deadline_confirmation": "✅",
            "lost_item": "🔎",
            "room_change": "🏫",
            "session_cancel": "🚫",
            "question_needs_reply": "💬",
            "zoom_recording": "🎥",
            "new_material": "📚",
            "decision": "📌",
            "announcement": "📣",
        }.get(item_type, "•")

    @staticmethod
    def _chunk_lines(lines: list[str], limit: int = 1850) -> list[str]:
        chunks = []
        current = []
        length = 0
        for line in lines:
            extra = len(line) + (1 if current else 0)
            if current and length + extra > limit:
                chunks.append("\n".join(current))
                current = []
                length = 0
            current.append(line)
            length += len(line) + (1 if length else 0)
        if current:
            chunks.append("\n".join(current))
        return chunks or [""]

    @staticmethod
    def _named_summary(summary: str, author_name: str) -> str:
        summary = re.sub(
            r"^bạn\b",
            author_name,
            summary.strip(),
            count=1,
            flags=re.IGNORECASE,
        )
        if author_name.casefold() not in summary.casefold():
            summary = f"{author_name}: {summary}"
        return summary
