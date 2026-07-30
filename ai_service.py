import json
from datetime import datetime

import discord
from openai import AsyncOpenAI


class CourseAnalyzer:
    def __init__(self, api_key: str, timezone, active_deadlines):
        self.client = AsyncOpenAI(api_key=api_key)
        self.timezone = timezone
        self.active_deadlines = active_deadlines

    async def analyze(self, messages: list[discord.Message]) -> dict:
        schema = {"type": "object", "properties": {"digest": {"type": "string"}, "items": {"type": "array", "items": {"type": "object", "properties": {"source_id": {"type": "string"}, "item_type": {"type": "string", "enum": ["deadline", "lost_item", "room_change", "session_cancel", "zoom_recording", "new_material", "announcement", "other"]}, "priority": {"type": "string", "enum": ["critical", "high", "medium", "low"]}, "title": {"type": "string"}, "summary": {"type": "string"}, "action": {"type": "string", "enum": ["none", "new", "update", "cancel"]}, "deadline_key": {"type": "string"}, "category": {"type": "string", "enum": ["assignment", "hackathon", "exam", "event", "other"]}, "due_at": {"type": ["string", "null"]}, "confidence": {"type": "string", "enum": ["high", "low"]}}, "required": ["source_id", "item_type", "priority", "title", "summary", "action", "deadline_key", "category", "due_at", "confidence"], "additionalProperties": False}}}, "required": ["digest", "items"], "additionalProperties": False}
        content = [{"id": str(m.id), "author": m.author.display_name, "sent_at": m.created_at.astimezone(self.timezone).isoformat(), "content": " ".join(m.content.split())[:1000]} for m in messages]
        prompt = f"""Bạn là AI tổng hợp thông tin khoá học Discord. Thời gian hiện tại: {datetime.now(self.timezone).isoformat()}.
Chỉ xuất các mục quan trọng, không bịa: deadline, lost_item (mất đồ), room_change, session_cancel, zoom_recording, new_material, announcement.
Ưu tiên: critical=cancel/đổi phòng gấp, high=deadline/mất đồ, medium=Zoom/recording/thông báo, low=tài liệu mới. Link hoặc recording chỉ là medium/low.
Deadline: phân loại assignment/hackathon/exam/event/other, dùng deadline_key slug ổn định. Deadline hiện có: {json.dumps(self.active_deadlines(), ensure_ascii=False)}. Tin đổi hạn/giờ phải action=update và dùng lại key; tin hủy action=cancel. Nếu chỉ đổi giờ, chỉ được giữ ngày deadline cũ khi khớp rõ ràng. due_at phải ISO-8601 có offset, high chỉ khi an toàn; không chắc thì due_at=null, confidence=low."""
        response = await self.client.responses.create(model="gpt-4o-mini", input=[{"role": "developer", "content": prompt}, {"role": "user", "content": json.dumps(content, ensure_ascii=False)}], text={"format": {"type": "json_schema", "name": "briefing", "strict": True, "schema": schema}})
        return json.loads(response.output_text)
