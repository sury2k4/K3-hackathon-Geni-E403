import asyncio
from datetime import datetime, timedelta

import discord
from discord import app_commands
from discord.ext import commands, tasks

from ai_service import CourseAnalyzer
from config import load_settings
from database import Database
from views import DeadlineConfirmationView, DeadlineStatusView


settings = load_settings()
database = Database(settings.database_url)
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix=".", intents=intents)
analyzer = CourseAnalyzer(settings.openai_api_key, settings.timezone, database.active_deadlines)


async def channel(channel_id: int) -> discord.TextChannel:
    value = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
    if not isinstance(value, discord.TextChannel):
        raise RuntimeError(f"Kênh {channel_id} không phải text channel")
    return value


async def notify_owner(text: str, item_type: str) -> None:
    if database.is_muted(settings.owner_user_id, item_type):
        return
    owner = bot.get_user(settings.owner_user_id) or await bot.fetch_user(settings.owner_user_id)
    try:
        await owner.send(text)
    except discord.Forbidden:
        pass


async def scan_and_report() -> None:
    source, destination = await channel(settings.source_channel_id), await channel(settings.destination_channel_id)
    last_id = database.last_message_id(settings.source_channel_id)
    after = discord.Object(id=int(last_id)) if last_id else datetime.now(settings.timezone) - timedelta(hours=settings.scan_interval_hours)
    messages = [m async for m in source.history(after=after, oldest_first=True, limit=None) if m.author.id != bot.user.id]
    if not messages:
        await destination.send("Không có thông tin quan trọng từ lần cuối quét")
        return
    try:
        result = await analyzer.analyze(messages)
    except Exception as error:
        await destination.send(f"⚠️ AI không quét được ở lần này (`{type(error).__name__}`); bot sẽ thử lại.")
        return
    by_id, now = {str(m.id): m for m in messages}, datetime.now(settings.timezone)
    items = [item for item in result["items"] if item["source_id"] in by_id]
    if not items:
        await destination.send("Không có thông tin quan trọng từ lần cuối quét")
    else:
        lines = ["📰 **Tổng hợp 2 giờ**", result["digest"]]
        for item in items[:12]:
            source_message = by_id[item["source_id"]]
            database.record_item(item["source_id"], item["item_type"], item["priority"], item["title"], item["summary"], source_message.jump_url, now)
            lines.append(f"• **[{item['priority']}] {item['title']}** — {item['summary']}\n  {source_message.jump_url}")
        await destination.send("\n".join(lines)[:1900])
    for item in items:
        source_message = by_id[item["source_id"]]
        if item["item_type"] == "deadline":
            if item["action"] == "cancel":
                cancelled = database.cancel_deadline(item["deadline_key"], source_message.jump_url, now)
                if cancelled:
                    await destination.send(f"🚫 Deadline **{cancelled['title']}** đã bị hủy. Nguồn: {source_message.jump_url}")
                continue
            if item["action"] in ("new", "update") and item["confidence"] == "high" and item["due_at"]:
                try:
                    due = datetime.fromisoformat(item["due_at"])
                    if due.tzinfo is None:
                        raise ValueError
                except ValueError:
                    await destination.send(f"⚠️ Deadline cần xác minh TA: {item['title']} — thời gian không hợp lệ.")
                    continue
                deadline, changed = database.upsert_deadline(item["deadline_key"], item["category"], item["title"], due, item["action"], source_message.jump_url, now)
                if changed:
                    title = "Deadline đã đổi — xác nhận lại" if item["action"] == "update" else "Xác nhận deadline"
                    await destination.send(f"📌 **{title}**\n{deadline['category']} · {deadline['title']}\nHạn: **{due.astimezone(settings.timezone).strftime('%H:%M, %d/%m/%Y')}**\nNguồn: {source_message.jump_url}", view=DeadlineConfirmationView(database, settings.owner_user_id, deadline["id"], settings.timezone))
            elif item["action"] != "none":
                await destination.send(f"⚠️ **Deadline cần xác minh TA**: {item['title']}\nNguồn: {source_message.jump_url}")
        elif item["item_type"] in ("room_change", "session_cancel", "lost_item") and item["priority"] in ("critical", "high"):
            await notify_owner(f"🔔 **{item['title']}**\n{item['summary']}\n{source_message.jump_url}", item["item_type"])
    database.complete_scan(settings.source_channel_id, str(messages[-1].id), now)


@tasks.loop(hours=2)
async def scanner() -> None:
    await scan_and_report()


@scanner.before_loop
async def scanner_wait() -> None:
    await bot.wait_until_ready()
    await asyncio.sleep(timedelta(hours=2).total_seconds())


@tasks.loop(minutes=1)
async def reminders() -> None:
    now = datetime.now(settings.timezone)
    for deadline, kind in database.due_reminders(now, {"24h": 86400, "3h": 10800, "1h": 3600}):
        due = deadline["due_at"].astimezone(settings.timezone)
        await notify_owner(f"⏰ Nhắc deadline còn **{kind}**: **{deadline['title']}**\nHạn: {due.strftime('%H:%M, %d/%m/%Y')}\n{deadline['source_url']}", "deadline")
        database.mark_reminder_sent(deadline["id"], kind, now)


@bot.tree.command(name="scan_now", description="Quét ngay bây giờ và gửi vào kênh tổng hợp.")
@app_commands.checks.has_permissions(manage_guild=True)
async def scan_now(interaction: discord.Interaction) -> None:
    await interaction.response.defer(ephemeral=True)
    await scan_and_report()
    await interaction.followup.send("Đã quét xong.", ephemeral=True)


@bot.tree.command(name="deadlines", description="Xem deadline đang theo dõi.")
async def deadlines(interaction: discord.Interaction) -> None:
    if interaction.user.id != settings.owner_user_id:
        await interaction.response.send_message("Dashboard này chỉ dành cho chủ tài khoản.", ephemeral=True)
        return
    rows = database.active_deadlines()
    if not rows:
        await interaction.response.send_message("Không có deadline đang theo dõi.", ephemeral=True)
        return
    await interaction.response.send_message("**Deadline của bạn**", ephemeral=True)
    for row in rows[:10]:
        due = row["due_at"].astimezone(settings.timezone)
        await interaction.followup.send(f"`#{row['id']}` **{row['title']}** ({row['category']}) · {row['status']}\nHạn: {due.strftime('%H:%M, %d/%m/%Y')}", ephemeral=True, view=DeadlineStatusView(database, settings.owner_user_id, row["id"], settings.timezone))


@bot.tree.command(name="digest", description="Xem các thông tin quan trọng gần đây.")
async def digest(interaction: discord.Interaction) -> None:
    rows = database.latest_items()
    text = "\n".join(f"• [{row['priority']}] **{row['title']}** — {row['summary']}\n  {row['source_url']}" for row in rows) or "Chưa có thông tin nào."
    await interaction.response.send_message(text[:1900], ephemeral=True)


@bot.tree.command(name="settings", description="Bật/tắt DM cho một loại thông tin.")
@app_commands.choices(item_type=[app_commands.Choice(name=name, value=name) for name in ("deadline", "lost_item", "room_change", "session_cancel", "zoom_recording", "new_material", "announcement")])
async def settings_command(interaction: discord.Interaction, item_type: app_commands.Choice[str], mute: bool) -> None:
    if interaction.user.id != settings.owner_user_id:
        await interaction.response.send_message("Chỉ chủ tài khoản được đổi cài đặt.", ephemeral=True)
        return
    database.set_muted(interaction.user.id, item_type.value, mute)
    await interaction.response.send_message(f"Đã {'tắt' if mute else 'bật'} DM cho `{item_type.value}`.", ephemeral=True)


@bot.event
async def on_ready() -> None:
    # Đăng ký lại các nút chờ xác nhận để restart không làm mất thao tác của người dùng.
    for deadline in database.pending_deadlines():
        bot.add_view(DeadlineConfirmationView(database, settings.owner_user_id, deadline["id"], settings.timezone))
    if not scanner.is_running():
        scanner.start()
    if not reminders.is_running():
        reminders.start()
    await bot.tree.sync()
    print(f"Đã đăng nhập: {bot.user} | quét mỗi 2 giờ")


bot.run(settings.discord_token)
