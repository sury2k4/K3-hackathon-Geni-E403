from dataclasses import dataclass, field


@dataclass(frozen=True)
class TaskStep:
    title: str
    estimated_minutes: int


@dataclass(frozen=True)
class TaskPlan:
    title: str
    steps: list[TaskStep] = field(default_factory=list)
