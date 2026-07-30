"""Quét kênh Discord nguồn mỗi 2 giờ, tóm tắt và quản lý deadline cá nhân."""

import asyncio
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
SOURCE_CHANNEL_ID = int(os.getenv("SOURCE_CHANNEL_ID", "1532216876380196864"))
DESTINATION_CHANNEL_ID = int(os.getenv("DESTINATION_CHANNEL_ID", "1532239311125086318"))
OWNER_USER_ID = int(os.getenv("OWNER_USER_ID", "0"))
TIMEZONE = ZoneInfo(os.getenv("BOT_TIMEZONE", "Asia/Ho_Chi_Minh"))
STATE_FILE = Path("daily_briefing_state.json")
SCAN_INTERVAL_HOURS = 2

intents = discord.Intents.default()
intents.message_content = True
intents.reactions = True
bot = commands.Bot(command_prefix=".", intents=intents)
openai_client = AsyncOpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None


def empty_state() -> dict:
    return {"last_scan_id": None, "pending": {}, "deadlines": {}}


def load_state() -> dict:
    try:
        saved = json.loads(STATE_FILE.read_text(encoding="utf-8")) if STATE_FILE.exists() else {}
        return {**empty_state(), **saved}
    except (OSError, json.JSONDecodeError):
        return empty_state()


state = load_state()


def save_state() -> None:
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


async def text_channel(channel_id: int) -> discord.TextChannel:
    channel = bot.get_channel(channel_id) or await bot.fetch_channel(channel_id)
    if not isinstance(channel, discord.TextChannel):
        raise RuntimeError(f"Kênh {channel_id} không phải text channel")
    return channel


async def collect_new_messages(channel: discord.TextChannel) -> list[discord.Message]:
    after: discord.Object | datetime = (
        discord.Object(id=int(state["last_scan_id"]))
        if state.get("last_scan_id")
        else datetime.now(TIMEZONE) - timedelta(hours=SCAN_INTERVAL_HOURS)
    )
    return [m async for m in channel.history(after=after, oldest_first=True, limit=None) if m.author.id != bot.user.id]


def current_deadlines() -> list[dict]:
    return [
        {"deadline_key": key, "category": item["category"], "title": item["title"], "due_at": item["due_at"], "status": item["status"]}
        for key, item in state["deadlines"].items() if item.get("status") != "cancelled"
    ][-40:]


async def analyze(messages: list[discord.Message]) -> dict:
    if not openai_client:
        raise RuntimeError("Thiếu OPENAI_API_KEY")
    messages_json = [{"id": str(m.id), "author": m.author.display_name, "sent_at": m.created_at.astimezone(TIMEZONE).isoformat(), "content": " ".join(m.content.split())[:1000]} for m in messages]
    schema = {"type": "object", "properties": {
        "digest": {"type": "string"},
        "important": {"type": "array", "items": {"type": "object", "properties": {"source_id": {"type": "string"}, "kind": {"type": "string", "enum": ["deadline", "lost_item", "announcement", "link", "other"]}, "summary": {"type": "string"}}, "required": ["source_id", "kind", "summary"], "additionalProperties": False}},
        "deadline_changes": {"type": "array", "items": {"type": "object", "properties": {"source_id": {"type": "string"}, "action": {"type": "string", "enum": ["new", "update", "cancel"]}, "deadline_key": {"type": "string"}, "category": {"type": "string", "enum": ["assignment", "hackathon", "exam", "event", "other"]}, "title": {"type": "string"}, "due_at": {"type": ["string", "null"]}, "confidence": {"type": "string", "enum": ["high", "low"]}, "reason": {"type": "string"}}, "required": ["source_id", "action", "deadline_key", "category", "title", "due_at", "confidence", "reason"], "additionalProperties": False}},
    }, "required": ["digest", "important", "deadline_changes"], "additionalProperties": False}
    prompt = f"""Bạn là trợ lý Discord cho một học viên, giờ hiện tại {datetime.now(TIMEZONE).isoformat()} ({TIMEZONE.key}).
Chỉ tổng hợp thông tin quan trọng: deadline, mất đồ, thông báo chính thức, link cần hành động. Không bịa.
Deadline phải phân loại assignment (bài tập/lab), hackathon, exam, event hoặc other; deadline_key là slug tiếng Anh ổn định và dùng lại khi thay đổi cùng deadline.
Deadline hiện có: {json.dumps(current_deadlines(), ensure_ascii=False)}.
Nếu tin nói đổi hạn/đổi giờ/hủy, dùng action update/cancel với key cũ. Nếu chỉ đổi giờ mà deadline cũ có ngày, giữ ngày cũ để tạo due_at ISO-8601 có offset. Chỉ high khi mốc mới rõ ràng; còn lại low, due_at=null và giải thích cần xác minh TA."""
    response = await openai_client.responses.create(model="gpt-4o-mini", input=[{"role": "developer", "content": prompt}, {"role": "user", "content": json.dumps(messages_json, ensure_ascii=False)}], text={"format": {"type": "json_schema", "name": "course_update", "strict": True, "schema": schema}})
    return json.loads(response.output_text)


async def request_confirmation(destination: discord.TextChannel, change: dict, source: discord.Message) -> None:
    try:
        due = datetime.fromisoformat(change["due_at"])
        if due.tzinfo is None:
            raise ValueError
    except (TypeError, ValueError):
        await destination.send(f"⚠️ **Deadline cần xác minh TA** — {change['reason']}\nNguồn: {source.jump_url}")
        return
    key, old = change["deadline_key"], state["deadlines"].get(change["deadline_key"])
    history = (old or {}).get("history", [])
    if change["action"] == "update" and old:
        history.append({"due_at": old["due_at"], "changed_at": datetime.now(TIMEZONE).isoformat(), "source_url": source.jump_url})
        # Thẻ xác nhận của mốc cũ không còn hiệu lực sau khi có thay đổi.
        state["pending"] = {
            card_id: item for card_id, item in state["pending"].items()
            if item.get("deadline_key") != key
        }
    state["deadlines"][key] = {"category": change["category"], "title": change["title"], "due_at": due.isoformat(), "status": "pending_confirmation", "source_url": source.jump_url, "history": history}
    prefix = "Deadline đã thay đổi — xác nhận lại" if change["action"] == "update" else "Xác nhận deadline mới"
    card = await destination.send(f"📌 **{prefix}**\nLoại: **{change['category']}** · {change['title']}\nHạn hiện tại: **{due.astimezone(TIMEZONE).strftime('%H:%M, %d/%m/%Y')}**\nNguồn: {source.jump_url}\nReact ✅ nếu đây là deadline của bạn. Bot sẽ DM xác nhận.")
    await card.add_reaction("✅")
    state["pending"][str(card.id)] = {"deadline_key": key}


async def scan_and_report() -> None:
    source, destination = await text_channel(SOURCE_CHANNEL_ID), await text_channel(DESTINATION_CHANNEL_ID)
    messages = await collect_new_messages(source)
    if not messages:
        await destination.send("Không có thông tin quan trọng từ lần cuối quét")
        return
    try:
        result = await analyze(messages)
    except Exception as error:
        await destination.send(f"⚠️ Không thể quét bằng AI (`{type(error).__name__}`); sẽ thử lại ở lần sau.")
        return
    by_id = {str(m.id): m for m in messages}
    important = [x for x in result["important"] if x["source_id"] in by_id]
    changes = [x for x in result["deadline_changes"] if x["source_id"] in by_id]
    if not important and not changes:
        await destination.send("Không có thông tin quan trọng từ lần cuối quét")
    else:
        lines = ["📰 **Tổng hợp 2 giờ**", result["digest"]]
        lines += [f"• [{x['kind']}] {x['summary']}\n  {by_id[x['source_id']].jump_url}" for x in important[:12]]
        await destination.send("\n".join(lines)[:1900])
    for change in changes:
        source_message = by_id[change["source_id"]]
        if change["action"] == "cancel":
            if change["deadline_key"] in state["deadlines"]:
                state["deadlines"][change["deadline_key"]]["status"] = "cancelled"
            await destination.send(f"🚫 Deadline **{change['title']}** đã được báo hủy. Nguồn: {source_message.jump_url}")
        elif change["confidence"] == "high" and change["due_at"]:
            await request_confirmation(destination, change, source_message)
        else:
            await destination.send(f"⚠️ **Deadline cần xác minh TA** — {change['reason']}\nNguồn: {source_message.jump_url}")
    state["last_scan_id"] = str(messages[-1].id)
    save_state()


@tasks.loop(hours=SCAN_INTERVAL_HOURS)
async def two_hour_scan() -> None:
    await scan_and_report()


@two_hour_scan.before_loop
async def wait_before_first_scan() -> None:
    await bot.wait_until_ready()
    await asyncio.sleep(timedelta(hours=SCAN_INTERVAL_HOURS).total_seconds())


@bot.event
async def on_raw_reaction_add(payload: discord.RawReactionActionEvent) -> None:
    if payload.user_id != OWNER_USER_ID or str(payload.emoji) != "✅" or payload.channel_id != DESTINATION_CHANNEL_ID:
        return
    pending = state["pending"].pop(str(payload.message_id), None)
    if not pending or pending["deadline_key"] not in state["deadlines"]:
        return
    deadline = state["deadlines"][pending["deadline_key"]]
    deadline["status"], deadline["confirmed_at"] = "confirmed", datetime.now(TIMEZONE).isoformat()
    save_state()
    owner = bot.get_user(OWNER_USER_ID) or await bot.fetch_user(OWNER_USER_ID)
    due = datetime.fromisoformat(deadline["due_at"]).astimezone(TIMEZONE)
    await owner.send(f"✅ Đã xác nhận deadline của bạn: **{deadline['title']}** ({deadline['category']})\nHạn: **{due.strftime('%H:%M, %d/%m/%Y')}**\nNguồn: {deadline['source_url']}")


@bot.event
async def on_ready() -> None:
    if not two_hour_scan.is_running():
        two_hour_scan.start()
    print(f"Đã đăng nhập: {bot.user} | quét {SOURCE_CHANNEL_ID} mỗi 2 giờ, gửi đến {DESTINATION_CHANNEL_ID}")


@bot.command()
@commands.has_permissions(manage_guild=True)
async def scan_now(ctx: commands.Context) -> None:
    await scan_and_report()
    await ctx.send("Đã chạy quét thử.", delete_after=10)


if not TOKEN or not OPENAI_API_KEY or not OWNER_USER_ID:
    raise RuntimeError(".env phải có DISCORD_TOKEN, OPENAI_API_KEY và OWNER_USER_ID")
bot.run(TOKEN)
