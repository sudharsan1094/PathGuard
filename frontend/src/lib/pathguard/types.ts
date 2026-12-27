/**
 * PathGuard domain types. The UI depends only on these and on PathGuardClient,
 * so a FastAPI client can replace the demo client without touching components.
 */

export type StageId = "ingest" | "retrieve" | "reproduce" | "repair" | "verify";
export type StageState = "complete" | "not_started";

export interface Stage {
  id: StageId;
  label: string;
  state: StageState;
}

export type JobStatus =
  | "verified"
  | "running"
  | "failed"
  | "cancelled"
  | "not_started"
  | "tests_passed"
  | "tests_failed"
  | "unavailable";

export interface Repository {
  id: string;
  name: string;
  language: string;
  description: string;
}

export interface RepairJobSummary {
  id: string;
  title: string;
  status: JobStatus;
  repository: Repository;
}

export interface Patch {
  /** File name used for the download. */
  fileName: string;
  /** Standard unified diff. Rendered, copied and downloaded from this one string. */
  unifiedDiff: string;
}

/** `failed_as_expected`: the bug was reproduced on the unpatched code. */
export type CheckOutcome = "passed" | "failed_as_expected" | "failed" | "not_run";

export interface VerificationCheck {
  id: "baseline" | "policy" | "reproduction" | "regressions";
  label: string;
  outcome: CheckOutcome;
  detail: string;
}

export interface Verification {
  checks: VerificationCheck[];
  environment: { runtime: string; image: string; network: string } | null;
}

export type TestOutcome = "passed" | "failed" | "not_run";

export interface TestResult {
  name: string;
  before: TestOutcome;
  after: TestOutcome;
}

export interface TestReport {
  reproduction: {
    path: string;
    source: string;
    explanation: string;
    baselineError: string;
    result: TestResult;
  };
  regressions: { path: string; results: TestResult[] };
}

export interface RetrievedFile {
  path: string;
  reason: string;
  source: string;
}

export interface LogSection {
  id: string;
  title: string;
  command: string;
  output: string;
}

export interface RepairJob extends RepairJobSummary {
  verdict?: string;
  artifacts?: string[];
  stages: Stage[];
  patch: Patch | null;
  verification: Verification;
  tests: TestReport | null;
  retrievedFiles: RetrievedFile[];
  logs: LogSection[];
}

export interface Capabilities {
  dataSource: "demo_fixture" | "api";
  liveRepair: boolean;
  /** A finished job to open first, or null when there is no sample. */
  sampleJobId: string | null;
}

export interface PathGuardClient {
  readonly capabilities: Capabilities;
  listRepositories(): Promise<Repository[]>;
  /** Resolves to null when the repository does not exist. */
  getRepository(repositoryId: string): Promise<Repository | null>;
  listRepairJobs(filter?: { repositoryId?: string }): Promise<RepairJobSummary[]>;
  /** Resolves to null when the job does not exist. */
  getRepairJob(jobId: string): Promise<RepairJob | null>;
}

export interface BackendWorkflowClient extends PathGuardClient {
  getReadiness(): Promise<{
    online: boolean;
    docker: boolean;
    runner: boolean;
    repairAvailable: boolean;
    providers: string[];
  }>;
  importZip(file: File): Promise<SnapshotSummary>;
  discoverGithub(login: string): Promise<GithubRepository[]>;
  importGithub(owner: string, repo: string): Promise<SnapshotSummary>;
  analyze(snapshotId: string): Promise<Record<string, unknown>>;
  plan(
    snapshotId: string,
    input: {
      bug_description: string;
      expected_behavior?: string;
      target_file?: string;
      target_symbol?: string;
    },
  ): Promise<TestPlanResponse>;
  submit(input: Record<string, unknown>): Promise<{ job_id: string; state: string }>;
  cancel(jobId: string): Promise<{ job_id: string; state: string }>;
  download(jobId: string, kind: "report" | "candidate_patch" | "manifest"): Promise<void>;
}

export interface SnapshotSummary {
  snapshot_id: string;
  digest: string;
  file_count: number;
  commit?: string;
}
export interface GithubRepository {
  owner: string;
  name: string;
  default_branch: string;
  private: boolean;
}
export interface TestPlanResponse {
  snapshot_id: string;
  plan: {
    status: string;
    strategy: string | null;
    target_file: string | null;
    target_symbol: string | null;
    expected_behavior: string | null;
    reproduction: Record<string, unknown> | null;
    needs_input: string | null;
    [key: string]: unknown;
  };
  repository: Record<string, number>;
}
