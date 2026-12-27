from taskflow.models import Task


class TaskStore:
    """In-memory task storage."""

    def __init__(self) -> None:
        self._tasks: dict[int, Task] = {}

    def next_id(self) -> int:
        return len(self._tasks) + 1

    def get(self, task_id: int) -> Task | None:
        return self._tasks.get(task_id)

    def save(self, task: Task) -> Task:
        self._tasks[task.id] = task
        return task
