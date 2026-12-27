import pytest

from taskflow.models import TaskUpdate
from taskflow.store import TaskStore
from taskflow.tasks import (
    TaskNotFound,
    complete_task,
    create_task,
    update_task,
)


@pytest.fixture
def store():
    return TaskStore()


@pytest.fixture
def task(store):
    return create_task(store, "Plan sprint")


def test_create_task_sets_defaults(task):
    assert task.title == "Plan sprint"
    assert task.status == "todo"


def test_update_title(store, task):
    update = TaskUpdate(title="Plan next sprint")
    updated = update_task(store, task.id, update)
    assert updated.title == "Plan next sprint"


def test_update_title_and_status(store, task):
    update = TaskUpdate(title="Plan", status="done")
    updated = update_task(store, task.id, update)
    assert updated.title == "Plan"
    assert updated.status == "done"


def test_update_assignee(store, task):
    update = TaskUpdate(assignee="mira")
    updated = update_task(store, task.id, update)
    assert updated.assignee == "mira"


def test_complete_task_sets_status(store, task):
    assert complete_task(store, task.id).status == "done"


def test_unknown_task_raises(store):
    with pytest.raises(TaskNotFound):
        update_task(store, 99, TaskUpdate())
