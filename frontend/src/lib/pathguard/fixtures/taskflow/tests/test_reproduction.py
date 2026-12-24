from taskflow.models import TaskUpdate
from taskflow.store import TaskStore
from taskflow.tasks import create_task, update_task


def test_status_update_keeps_title():
    store = TaskStore()
    task = create_task(store, "Write release notes")

    update = TaskUpdate(status="in_progress")
    updated = update_task(store, task.id, update)

    assert updated.status == "in_progress"
    assert updated.title == "Write release notes"
