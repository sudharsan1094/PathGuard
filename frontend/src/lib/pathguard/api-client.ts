import type {
  BackendWorkflowClient,
  GithubRepository,
  RepairJob,
  RepairJobSummary,
  Repository,
  SnapshotSummary,
  TestPlanResponse,
} from "./types";

const snapshotsKey = "pathguard.api.snapshots.v1";
const jobsKey = "pathguard.api.jobs.v1";
type StoredSnapshot = SnapshotSummary & { name: string };
type StoredJob = { id: string; snapshotId: string; title: string };
const read = <T>(key: string): T[] => {
  try {
    return JSON.parse(localStorage.getItem(key) ?? "[]") as T[];
  } catch {
    return [];
  }
};
const write = (key: string, data: unknown) => localStorage.setItem(key, JSON.stringify(data));
type JobResponse = {
  state: string;
  verified?: boolean;
  verdict?: string;
  result?: Record<string, unknown>;
};
function jobStatus(data: JobResponse): RepairJob["status"] {
  if (data.verified === true && data.state === "completed") return "verified";
  if (data.state === "cancelled") return "cancelled";
  if (
    data.state === "completed" &&
    (data.verdict === "tests_passed" || data.verdict === "tests_failed")
  )
    return data.verdict;
  return ["failed", "completed"].includes(data.state) ? "failed" : "running";
}
const record = (value: unknown): Record<string, unknown> =>
  value && typeof value === "object" ? (value as Record<string, unknown>) : {};
const toRepo = (item: StoredSnapshot): Repository => ({
  id: item.snapshot_id,
  name: item.name,
  language: "Python",
  description: `${item.file_count} files · ${item.digest.slice(0, 12)}`,
});

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, init);
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      error?: { message?: string };
    } | null;
    throw new Error(body?.error?.message ?? `PathGuard API returned ${response.status}`);
  }
  return response.json() as Promise<T>;
}
const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const apiClient: BackendWorkflowClient = {
  capabilities: { dataSource: "api", liveRepair: false, sampleJobId: null },
  async getReadiness() {
    const [health, cap] = await Promise.all([
      request<{ status: string }>("/health"),
      request<{
        docker_daemon: boolean;
        runner_image: boolean;
        repair_available: boolean;
        repair_providers: string[];
      }>("/v1/capabilities"),
    ]);
    return {
      online: health.status === "ok",
      docker: cap.docker_daemon,
      runner: cap.runner_image,
      repairAvailable: cap.repair_available,
      providers: cap.repair_providers,
    };
  },
  async listRepositories() {
    return read<StoredSnapshot>(snapshotsKey).map(toRepo);
  },
  async getRepository(id) {
    const item = read<StoredSnapshot>(snapshotsKey).find((x) => x.snapshot_id === id);
    if (item) return toRepo(item);
    const snapshot = await request<SnapshotSummary>(
      `/v1/snapshots/${encodeURIComponent(id)}`,
    ).catch(() => null);
    return snapshot ? toRepo({ ...snapshot, name: `Snapshot ${id.slice(-8)}` }) : null;
  },
  async listRepairJobs(filter) {
    return Promise.all(
      read<StoredJob>(jobsKey)
        .filter((j) => !filter?.repositoryId || j.snapshotId === filter.repositoryId)
        .map(async (j) => ({
          id: j.id,
          title: j.title,
          status: await request<JobResponse>(`/v1/jobs/${encodeURIComponent(j.id)}`)
            .then(jobStatus)
            .catch(() => "unavailable" as const),
          repository: toRepo(
            read<StoredSnapshot>(snapshotsKey).find((s) => s.snapshot_id === j.snapshotId) ?? {
              snapshot_id: j.snapshotId,
              digest: "unknown",
              file_count: 0,
              name: "Repository",
            },
          ),
        })),
    );
  },
  async getRepairJob(id) {
    const stored = read<StoredJob>(jobsKey).find((j) => j.id === id);
    if (!stored) return null;
    const data = await request<JobResponse>(`/v1/jobs/${encodeURIComponent(id)}`).catch(() => null);
    if (!data) return null;
    const result = record(data.result);
    const repo =
      (await this.getRepository(stored.snapshotId)) ??
      toRepo({
        snapshot_id: stored.snapshotId,
        digest: "unknown",
        file_count: 0,
        name: "Repository",
      });
    let patchText = typeof result["candidate_patch"] === "string" ? result["candidate_patch"] : "";
    const artifacts = Object.keys(record(result["artifacts"]));
    if (!patchText && artifacts.includes("candidate_patch")) {
      const artifact = await fetch(
        `/api/v1/jobs/${encodeURIComponent(id)}/artifacts/candidate_patch`,
      );
      if (artifact.ok) patchText = await artifact.text();
    }
    const checks = [
      {
        id: "baseline" as const,
        label: "Baseline reproduction",
        outcome:
          result["reproduced_before"] === true
            ? ("failed_as_expected" as const)
            : ("not_run" as const),
        detail:
          result["reproduced_before"] === true
            ? "Bug reproduced on the original snapshot."
            : "Baseline evidence unavailable.",
      },
      {
        id: "policy" as const,
        label: "Patch policy",
        outcome:
          result["policy_ok"] === true
            ? ("passed" as const)
            : result["policy_ok"] === false
              ? ("failed" as const)
              : ("not_run" as const),
        detail:
          result["policy_ok"] === true
            ? "Candidate passed policy checks."
            : result["policy_ok"] === false
              ? "Candidate rejected by patch policy."
              : "Policy evidence unavailable.",
      },
      {
        id: "reproduction" as const,
        label: "Patched reproduction",
        outcome:
          result["repro_passes_after"] === true
            ? ("passed" as const)
            : result["repro_passes_after"] === false
              ? ("failed" as const)
              : ("not_run" as const),
        detail: "Independent Docker reproduction result.",
      },
      {
        id: "regressions" as const,
        label:
          data.verdict === "tests_passed" || data.verdict === "tests_failed"
            ? "Test run"
            : "Regression suite",
        outcome:
          result["regression_green"] === true
            ? ("passed" as const)
            : result["regression_green"] === false
              ? ("failed" as const)
              : ("not_run" as const),
        detail:
          data.verdict === "tests_passed" || data.verdict === "tests_failed"
            ? "Independent Docker test-only result."
            : "Independent Docker regression result.",
      },
    ];
    const log = (label: string, value: unknown) => ({
      id: label.toLowerCase(),
      title: label,
      command: "PathGuard backend evidence",
      output: value == null ? "Unavailable" : JSON.stringify(value, null, 2),
    });
    const state = jobStatus(data);
    const beforeRuns = Array.isArray(result["baseline_reproduction"])
      ? (result["baseline_reproduction"] as Record<string, unknown>[])
      : Array.isArray(result["baseline"])
        ? (result["baseline"] as Record<string, unknown>[])
        : [];
    const afterRun = record(result["reproduction_after"] ?? result["reproduction"]);
    const beforeRegression = record(result["regression_before"]);
    const afterRegression = record(result["regression_after"]);
    const testSummary = (value: Record<string, unknown>) => record(value["summary"]);
    const testNames = (value: Record<string, unknown>) => {
      const report = record(value["pytest_report"]);
      return Array.isArray(report["collected_nodeids"])
        ? report["collected_nodeids"].filter((name): name is string => typeof name === "string")
        : [];
    };
    const baseline = testSummary(beforeRuns[0] ?? {});
    const afterSummary = testSummary(afterRun);
    const reproName = testNames(beforeRuns[0] ?? {})[0] ?? "Reproduction test";
    const regressionNames = testNames(beforeRegression);
    const eventOutcome = (
      suite: Record<string, unknown>,
      name: string,
    ): "passed" | "failed" | "not_run" => {
      const report = record(suite["pytest_report"]);
      const events = Array.isArray(report["events"])
        ? (report["events"] as Record<string, unknown>[])
        : [];
      const calls = events.filter((event) => event["nodeid"] === name && event["phase"] === "call");
      if (!calls.length) return "not_run";
      return calls.every((event) => event["outcome"] === "passed") ? "passed" : "failed";
    };
    const regressionResults = regressionNames.map((name) => ({
      name,
      before: eventOutcome(beforeRegression, name),
      after: eventOutcome(afterRegression, name),
    }));
    return {
      id,
      title: stored.title,
      status: state,
      verdict: data.verdict ?? data.state,
      artifacts,
      repository: repo,
      stages: (["ingest", "retrieve", "reproduce", "repair", "verify"] as const).map((stage) => ({
        id: stage,
        label: `${stage[0]?.toUpperCase() ?? ""}${stage.slice(1)}`,
        state:
          stage === "ingest" ||
          (stage === "reproduce" && result["reproduced_before"] === true) ||
          (stage === "repair" && !!patchText) ||
          (stage === "verify" && data.verified === true) ||
          (stage === "retrieve" && !!result["retrieval_mode"])
            ? ("complete" as const)
            : ("not_started" as const),
      })),
      patch: patchText ? { fileName: "candidate.patch", unifiedDiff: patchText } : null,
      verification: {
        checks,
        environment:
          beforeRuns.length || Object.keys(afterRun).length || result["result"]
            ? { runtime: "Docker", image: "PathGuard runner", network: "isolated" }
            : null,
      },
      tests:
        beforeRuns.length || Object.keys(afterRun).length
          ? {
              reproduction: {
                path: reproName,
                source: "Reproduction source was not included in the job result from the API.",
                explanation:
                  "Independent Docker reproduction before and after applying the candidate.",
                baselineError:
                  typeof beforeRuns[0]?.["stdout_tail"] === "string"
                    ? beforeRuns[0]["stdout_tail"]
                    : "Baseline output unavailable.",
                result: {
                  name: reproName,
                  before:
                    Number(baseline["failed"] ?? 0) > 0
                      ? "failed"
                      : Number(baseline["passed"] ?? 0) > 0
                        ? "passed"
                        : "not_run",
                  after:
                    Number(afterSummary["failed"] ?? 0) > 0
                      ? "failed"
                      : Number(afterSummary["passed"] ?? 0) > 0
                        ? "passed"
                        : "not_run",
                },
              },
              regressions: { path: "Repository regression suite", results: regressionResults },
            }
          : null,
      retrievedFiles: [],
      logs: [log("Job result", result), log("Job state", data)],
    } satisfies RepairJob;
  },
  async importZip(file) {
    const body = new FormData();
    body.append("file", file);
    const s = await request<SnapshotSummary>("/v1/snapshots/zip", { method: "POST", body });
    saveSnapshot(s, file.name.replace(/\.zip$/i, ""));
    return s;
  },
  async discoverGithub(login) {
    return request<GithubRepository[]>(
      `/v1/github/users/${encodeURIComponent(login)}/repos?per_page=30`,
    );
  },
  async importGithub(owner, repo) {
    const s = await request<SnapshotSummary>("/v1/snapshots/github", json({ owner, repo }));
    saveSnapshot(s, `${owner}/${repo}`);
    return s;
  },
  async analyze(id) {
    return request(`/v1/snapshots/${encodeURIComponent(id)}/analysis`);
  },
  async plan(id, input) {
    return request<TestPlanResponse>(
      `/v1/snapshots/${encodeURIComponent(id)}/test-plans`,
      json(input),
    );
  },
  async submit(input) {
    const response = await request<{ job_id: string; state: string }>("/v1/jobs", json(input));
    write(jobsKey, [
      {
        id: response.job_id,
        snapshotId: String(input["snapshot_id"]),
        title:
          input["mode"] === "verify"
            ? "Supplied patch verification"
            : input["mode"] === "test"
              ? "Baseline test"
              : "Provider repair",
      },
      ...read<StoredJob>(jobsKey),
    ]);
    return response;
  },
  async cancel(id) {
    return request(`/v1/jobs/${encodeURIComponent(id)}/cancel`, { method: "POST" });
  },
  async download(id, kind) {
    const response = await fetch(`/api/v1/jobs/${encodeURIComponent(id)}/artifacts/${kind}`);
    if (!response.ok) throw new Error(`Artifact unavailable (${response.status})`);
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${id}-${kind}`;
    anchor.click();
    URL.revokeObjectURL(url);
  },
};
export function rememberJob(jobId: string, snapshotId = "") {
  if (!jobId.trim()) return;
  const jobs = read<StoredJob>(jobsKey);
  if (!jobs.some((job) => job.id === jobId.trim())) {
    write(jobsKey, [{ id: jobId.trim(), snapshotId, title: "Backend job" }, ...jobs]);
  }
}
function saveSnapshot(snapshot: SnapshotSummary, name: string) {
  write(snapshotsKey, [
    { ...snapshot, name },
    ...read<StoredSnapshot>(snapshotsKey).filter(
      (item) => item.snapshot_id !== snapshot.snapshot_id,
    ),
  ]);
}
