from dataclasses import dataclass


@dataclass
class Task:
    id: int
    title: str
    status: str = "todo"
    assignee: str | None = None


@dataclass
class TaskUpdate:
    """Fields left as None were not sent."""

    title: str | None = None
    status: str | None = None
    assignee: str | None = None
