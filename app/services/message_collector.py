from datetime import datetime

import discord

from app.models import MessageRecord


class MessageCollector:
    async def collect(
        self,
        channel: discord.TextChannel,
        *,
        after: discord.Object | datetime,
        bot_user_id: int,
        limit: int | None = None,
    ) -> list[MessageRecord]:
        records = []
        async for message in channel.history(
            after=after, oldest_first=True, limit=limit
        ):
            if message.author.id == bot_user_id or not message.content.strip():
                continue
            records.append(
                MessageRecord(
                    message_id=message.id,
                    guild_id=message.guild.id,
                    channel_id=message.channel.id,
                    author_id=message.author.id,
                    author_name=message.author.display_name,
                    content=" ".join(message.content.split()),
                    created_at=message.created_at,
                    jump_url=message.jump_url,
                    mentions=tuple(user.id for user in message.mentions),
                )
            )
        return records
