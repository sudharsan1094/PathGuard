from taskflow.models import Task, TaskUpdate
from taskflow.store import TaskStore


class TaskNotFound(LookupError):
    """Raised when a task id is unknown."""


def create_task(
    store: TaskStore, title: str
) -> Task:
    """Create a task and save it."""
    task = Task(id=store.next_id(), title=title)
    return store.save(task)


def update_task(
    store: TaskStore,
    task_id: int,
    update: TaskUpdate,
) -> Task:
    """Apply a partial update to a task."""
    task = store.get(task_id)
    if task is None:
        raise TaskNotFound(task_id)

    task.title = update.title
    if update.status is not None:
        task.status = update.status
    if update.assignee is not None:
        task.assignee = update.assignee

    return store.save(task)


def complete_task(
    store: TaskStore, task_id: int
) -> Task:
    """Mark a task as done."""
    update = TaskUpdate(status="done")
    return update_task(store, task_id, update)
