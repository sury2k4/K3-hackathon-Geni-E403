from datetime import datetime

from app.utils.datetime_utils import risk_level


class TaskService:
    def __init__(self, repository, provider):
        self.repository = repository
        self.provider = provider

    def today(self, guild_id: int, user_id: int, now: datetime) -> list[dict]:
        rows = self.repository.today(guild_id, user_id, now)
        return [
            {
                **task,
                "risk": risk_level(
                    task["due_at"], task["estimated_minutes"], now
                ),
            }
            for task in rows
        ]

    async def plan(self, task_id: int, user_id: int, guild_id: int) -> list[dict]:
        task = self.repository.get(task_id, user_id)
        if not task:
            return []
        try:
            plan = await self.provider.plan_task(
                task["title"], task["estimated_minutes"]
            )
            steps = [
                (step.title, step.estimated_minutes) for step in plan.steps
            ]
        except Exception:
            half = max(10, task["estimated_minutes"] // 2)
            steps = [
                (f"Chuẩn bị: {task['title']}", half),
                (
                    f"Hoàn thiện và kiểm tra: {task['title']}",
                    max(10, task["estimated_minutes"] - half),
                ),
            ]
        return self.repository.replace_plan(
            guild_id,
            user_id,
            task,
            steps,
        )

    def done(self, task_id: int, user_id: int) -> bool:
        return self.repository.mark_done(task_id, user_id)
