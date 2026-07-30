import unittest
from datetime import datetime, timedelta, timezone

from app.models import TaskPlan, TaskStep
from app.services.task_service import TaskService


class FakeTaskRepository:
    def __init__(self, task):
        self.task = task
        self.plan = []

    def today(self, guild_id, user_id, now):
        return [self.task]

    def get(self, task_id, user_id):
        return self.task if task_id == self.task["id"] else None

    def replace_plan(self, guild_id, user_id, task, steps):
        self.plan = steps
        return [{"title": title, "estimated_minutes": minutes} for title, minutes in steps]

    def mark_done(self, task_id, user_id):
        return task_id == self.task["id"]


class FakeProvider:
    async def plan_task(self, title, estimated_minutes, context=""):
        return TaskPlan(
            title=title,
            steps=[TaskStep("Đọc đề", 20), TaskStep("Làm bài", 70)],
        )


class TaskServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_plan_calls_ai_only_for_explicit_plan(self):
        now = datetime.now(timezone.utc)
        repository = FakeTaskRepository(
            {
                "id": 7,
                "title": "Lab 2",
                "estimated_minutes": 90,
                "due_at": now + timedelta(hours=1),
                "deadline_id": 4,
            }
        )
        service = TaskService(repository, FakeProvider())
        today = service.today(1, 2, now)
        self.assertEqual(today[0]["risk"], "late")
        plan = await service.plan(7, 2, 1)
        self.assertEqual(len(plan), 2)
        self.assertEqual(repository.plan[0], ("Đọc đề", 20))
