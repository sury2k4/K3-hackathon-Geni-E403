from datetime import datetime, timedelta

import discord


class DeadlineConfirmationView(discord.ui.View):
    def __init__(self, service, deadline_id: int, timezone):
        super().__init__(timeout=None)
        self.service = service
        self.deadline_id = deadline_id
        self.timezone = timezone
        self.confirm.custom_id = f"copilot:deadline:confirm:{deadline_id}"
        self.ignore.custom_id = f"copilot:deadline:ignore:{deadline_id}"

    @discord.ui.button(
        label="Deadline của tôi", style=discord.ButtonStyle.success
    )
    async def confirm(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        deadline = self.service.confirm(
            interaction.user.id,
            self.deadline_id,
            datetime.now(self.timezone),
        )
        if not deadline:
            await interaction.response.send_message(
                "Deadline này không còn hiệu lực.", ephemeral=True
            )
            return
        due = deadline["due_at"].astimezone(self.timezone)
        await interaction.response.send_message(
            "Đã thêm deadline vào `/deadlines` và tạo task trong `/today`.",
            ephemeral=True,
        )
        try:
            await interaction.user.send(
                f"✅ **{deadline['title']}**\n"
                f"Hạn: **{due.strftime('%H:%M, %d/%m/%Y')}**\n"
                f"Nguồn: {deadline['source_url']}"
            )
        except discord.Forbidden:
            await interaction.followup.send(
                "Discord đang chặn DM; hãy bật Direct Messages từ server.",
                ephemeral=True,
            )

    @discord.ui.button(
        label="Không liên quan", style=discord.ButtonStyle.secondary
    )
    async def ignore(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        self.service.ignore(
            interaction.user.id,
            self.deadline_id,
            datetime.now(self.timezone),
        )
        await interaction.response.send_message(
            "Đã ẩn deadline này khỏi danh sách của bạn.", ephemeral=True
        )


class DeadlineStatusView(discord.ui.View):
    def __init__(self, repository, user_id: int, deadline_id: int, timezone):
        super().__init__(timeout=300)
        self.repository = repository
        self.user_id = user_id
        self.deadline_id = deadline_id
        self.timezone = timezone

    async def allowed(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.user_id:
            return True
        await interaction.response.send_message(
            "Đây không phải dashboard của bạn.", ephemeral=True
        )
        return False

    @discord.ui.button(label="Snooze 1 giờ", style=discord.ButtonStyle.secondary)
    async def snooze(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        if not await self.allowed(interaction):
            return
        self.repository.snooze(
            self.user_id,
            self.deadline_id,
            datetime.now(self.timezone) + timedelta(hours=1),
        )
        await interaction.response.send_message(
            "Đã tạm hoãn nhắc trong 1 giờ.", ephemeral=True
        )


class SimilarQuestionView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=120)

    @discord.ui.button(
        label="Vẫn đăng câu hỏi mới", style=discord.ButtonStyle.primary
    )
    async def continue_question(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        button.disabled = True
        await interaction.response.edit_message(view=self)
        await interaction.followup.send(
            "Đã giữ câu hỏi mới. Hãy bổ sung phần bạn chưa tìm thấy trong kết quả cũ.",
            ephemeral=True,
        )
