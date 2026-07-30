from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands

from app.bot.checks import require_guild


RISK_LABELS = {
    "late": "🔴 không đủ thời gian ước tính",
    "at_risk": "🟠 có nguy cơ trễ",
    "on_track": "🟢 đúng tiến độ",
    "unknown": "⚪ chưa có hạn",
}


class TasksCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="today", description="Xem task cần làm hôm nay.")
    async def today(self, interaction: discord.Interaction):
        if not await require_guild(interaction):
            return
        tasks = self.bot.deps.task_service.today(
            interaction.guild.id,
            interaction.user.id,
            datetime.now(self.bot.deps.settings.timezone),
        )
        if not tasks:
            await interaction.response.send_message(
                "Hôm nay chưa có task cần làm.", ephemeral=True
            )
            return
        lines = ["📋 **Hôm nay**"]
        for task in tasks[:15]:
            due = (
                task["due_at"]
                .astimezone(self.bot.deps.settings.timezone)
                .strftime("%H:%M %d/%m")
                if task["due_at"]
                else "không hạn"
            )
            lines.append(
                f"• `#{task['id']}` {task['title']} · "
                f"{task['estimated_minutes']}p · {due} · "
                f"{RISK_LABELS[task['risk']]}"
            )
        await interaction.response.send_message(
            "\n".join(lines)[:1900], ephemeral=True
        )

    @app_commands.command(name="task_done", description="Đánh dấu task hoàn tất.")
    async def task_done(
        self, interaction: discord.Interaction, task_id: int
    ):
        done = self.bot.deps.task_service.done(task_id, interaction.user.id)
        await interaction.response.send_message(
            "✅ Đã hoàn tất." if done else "Không tìm thấy task của bạn.",
            ephemeral=True,
        )

    @app_commands.command(
        name="plan", description="Dùng AI chia một task thành các bước nhỏ."
    )
    @app_commands.checks.cooldown(1, 20.0, key=lambda i: i.user.id)
    async def plan(self, interaction: discord.Interaction, task_id: int):
        if not await require_guild(interaction):
            return
        if not self.bot.deps.settings.feature_task_planning:
            await interaction.response.send_message(
                "Tính năng AI planning đang tắt.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True)
        steps = await self.bot.deps.task_service.plan(
            task_id, interaction.user.id, interaction.guild.id
        )
        if not steps:
            await interaction.followup.send(
                "Không tìm thấy task của bạn.", ephemeral=True
            )
            return
        lines = ["🧩 **Kế hoạch đã tạo**"]
        lines += [
            f"• `#{step['id']}` {step['title']} · "
            f"{step['estimated_minutes']} phút"
            for step in steps
        ]
        await interaction.followup.send(
            "\n".join(lines)[:1900], ephemeral=True
        )
