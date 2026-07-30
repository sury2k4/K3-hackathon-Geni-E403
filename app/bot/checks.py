import discord


async def require_guild(interaction: discord.Interaction) -> bool:
    if interaction.guild is not None:
        return True
    await interaction.response.send_message(
        "Lệnh này chỉ dùng trong server Discord.", ephemeral=True
    )
    return False
