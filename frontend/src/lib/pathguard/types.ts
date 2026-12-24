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

export type JobStatus = "verified" | "not_started";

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

export type TestOutcome = "passed" | "failed";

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
