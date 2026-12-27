/**
 * Synthetic functional-bug fixture. TaskFlow and NoteShelf are not real
 * projects, and nothing here was produced by a live repair.
 */
import type { RepairJob, Repository, Stage, StageState } from "../types";
import statusUpdatePatch from "./taskflow/status-update-title.patch?raw";
import modelsSource from "./taskflow/taskflow/models.py?raw";
import storeSource from "./taskflow/taskflow/store.py?raw";
import tasksSource from "./taskflow/taskflow/tasks.py?raw";
import reproductionSource from "./taskflow/tests/test_reproduction.py?raw";
import regressionSource from "./taskflow/tests/test_tasks.py?raw";

const taskflow: Repository = {
  id: "taskflow",
  name: "TaskFlow",
  language: "Python",
  description: "Small task tracker used for the sample repair.",
};

const noteshelf: Repository = {
  id: "noteshelf",
  name: "NoteShelf",
  language: "Python",
  description: "Sample repository with no repair jobs.",
};

function stagesIn(state: StageState): Stage[] {
  return [
    { id: "ingest", label: "Ingest", state },
    { id: "retrieve", label: "Retrieve", state },
    { id: "reproduce", label: "Reproduce", state },
    { id: "repair", label: "Repair", state },
    { id: "verify", label: "Verify", state },
  ];
}

const regressionTests = [
  "test_create_task_sets_defaults",
  "test_update_title",
  "test_update_title_and_status",
  "test_update_assignee",
  "test_complete_task_sets_status",
  "test_unknown_task_raises",
];

const statusUpdateJob: RepairJob = {
  id: "status-update-title",
  title: "Status update resets the task title",
  status: "verified",
  repository: taskflow,
  stages: stagesIn("complete"),
  patch: { fileName: "taskflow-status-update-title.patch", unifiedDiff: statusUpdatePatch },
  verification: {
    checks: [
      {
        id: "baseline",
        label: "Baseline reproduction",
        outcome: "failed_as_expected",
        detail: "A status-only update set the title to None.",
      },
      {
        id: "policy",
        label: "Policy check",
        outcome: "passed",
        detail: "1 source file changed. No tests or dependencies changed.",
      },
      {
        id: "reproduction",
        label: "Patched reproduction",
        outcome: "passed",
        detail: "The title is kept after a status-only update.",
      },
      {
        id: "regressions",
        label: "Regression tests",
        outcome: "passed",
        detail: "6 of 6 existing tests pass.",
      },
    ],
    environment: { runtime: "Docker", image: "python:3.12-slim", network: "Network off" },
  },
  tests: {
    reproduction: {
      path: "tests/test_reproduction.py",
      source: reproductionSource,
      explanation:
        "Sends an update that contains only a status, then checks that the title is unchanged.",
      baselineError: "AssertionError: assert None == 'Write release notes'",
      result: { name: "test_status_update_keeps_title", before: "failed", after: "passed" },
    },
    regressions: {
      path: "tests/test_tasks.py",
      results: regressionTests.map((name) => ({ name, before: "passed", after: "passed" })),
    },
  },
  retrievedFiles: [
    {
      path: "taskflow/tasks.py",
      reason: "Defines update_task, where the title is overwritten. Shown before the patch.",
      source: tasksSource,
    },
    {
      path: "taskflow/models.py",
      reason: "Defines TaskUpdate, where None means the field was not sent.",
      source: modelsSource,
    },
    {
      path: "taskflow/store.py",
      reason: "Saves the task that update_task returns.",
      source: storeSource,
    },
    {
      path: "tests/test_tasks.py",
      reason: "Existing tests for update_task, reused as the regression suite.",
      source: regressionSource,
    },
  ],
  logs: [
    {
      id: "baseline",
      title: "Baseline reproduction",
      command: "pytest tests/test_reproduction.py -q",
      output: `F                                      [100%]
    assert updated.status == "in_progress"
>   assert updated.title == "Write release notes"
E   AssertionError: assert None == 'Write release notes'

tests/test_reproduction.py:14: AssertionError
FAILED tests/test_reproduction.py::test_status_update_keeps_title
1 failed`,
    },
    {
      id: "policy",
      title: "Policy check",
      command: "policy check status-update-title.patch",
      output: `files changed:       taskflow/tasks.py
lines:               +2 -1
tests changed:       none
dependencies added:  none
policy passed`,
    },
    {
      id: "reproduction",
      title: "Patched reproduction",
      command: "pytest tests/test_reproduction.py -v",
      output: `tests/test_reproduction.py::test_status_update_keeps_title PASSED
1 passed`,
    },
    {
      id: "regressions",
      title: "Regression tests",
      command: "pytest tests/test_tasks.py -v",
      output: [
        ...regressionTests.map((name) => `tests/test_tasks.py::${name} PASSED`),
        `${regressionTests.length} passed`,
      ].join("\n"),
    },
  ],
};

const overdueFilterJob: RepairJob = {
  id: "overdue-filter",
  title: "Overdue filter includes completed tasks",
  status: "not_started",
  repository: taskflow,
  stages: stagesIn("not_started"),
  patch: null,
  verification: {
    checks: [
      { id: "baseline", label: "Baseline reproduction", outcome: "not_run", detail: "" },
      { id: "policy", label: "Policy check", outcome: "not_run", detail: "" },
      { id: "reproduction", label: "Patched reproduction", outcome: "not_run", detail: "" },
      { id: "regressions", label: "Regression tests", outcome: "not_run", detail: "" },
    ],
    environment: null,
  },
  tests: null,
  retrievedFiles: [],
  logs: [],
};

export const demoRepositories: Repository[] = [taskflow, noteshelf];
export const demoJobs: RepairJob[] = [statusUpdateJob, overdueFilterJob];
/** The completed job that the app opens on. */
export const DEMO_JOB_ID = statusUpdateJob.id;
