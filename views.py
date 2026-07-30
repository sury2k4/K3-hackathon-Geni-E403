from datetime import datetime, timedelta

import discord


class DeadlineConfirmationView(discord.ui.View):
    def __init__(self, database, owner_id: int, deadline_id: int, timezone):
        super().__init__(timeout=None)
        self.database, self.owner_id, self.deadline_id, self.timezone = database, owner_id, deadline_id, timezone
        self.confirm.custom_id = f"deadline:confirm:{deadline_id}"
        self.ignore.custom_id = f"deadline:ignore:{deadline_id}"

    async def allowed(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Chỉ chủ tài khoản mới xác nhận deadline này.", ephemeral=True)
        return False

    @discord.ui.button(label="Đây là deadline của tôi", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.allowed(interaction):
            return
        deadline = self.database.confirm_deadline(self.deadline_id, datetime.now(self.timezone))
        if not deadline:
            await interaction.response.send_message("Deadline này không còn chờ xác nhận.", ephemeral=True)
            return
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)
        due = deadline["due_at"].astimezone(self.timezone)
        await interaction.user.send(f"✅ Đã xác nhận: **{deadline['title']}**\nHạn: **{due.strftime('%H:%M, %d/%m/%Y')}**\nNguồn: {deadline['source_url']}")

    @discord.ui.button(label="Không liên quan", style=discord.ButtonStyle.secondary)
    async def ignore(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not await self.allowed(interaction):
            return
        self.database.ignore_deadline(self.deadline_id)
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)


class DeadlineStatusView(discord.ui.View):
    def __init__(self, database, owner_id: int, deadline_id: int, timezone):
        super().__init__(timeout=300)
        self.database, self.owner_id, self.deadline_id, self.timezone = database, owner_id, deadline_id, timezone

    async def allowed(self, interaction):
        if interaction.user.id == self.owner_id:
            return True
        await interaction.response.send_message("Chỉ chủ tài khoản mới thay đổi deadline này.", ephemeral=True)
        return False

    @discord.ui.button(label="Đã nộp", style=discord.ButtonStyle.success)
    async def submitted(self, interaction, button):
        if await self.allowed(interaction):
            self.database.submit_deadline(self.deadline_id)
            await interaction.response.send_message("Đã đánh dấu đã nộp.", ephemeral=True)

    @discord.ui.button(label="Snooze 1 giờ", style=discord.ButtonStyle.secondary)
    async def snooze(self, interaction, button):
        if await self.allowed(interaction):
            self.database.snooze_deadline(self.deadline_id, datetime.now(self.timezone) + timedelta(hours=1))
            await interaction.response.send_message("Đã tạm hoãn nhắc trong 1 giờ.", ephemeral=True)
