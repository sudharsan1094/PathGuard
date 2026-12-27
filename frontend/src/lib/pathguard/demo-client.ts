import { DEMO_JOB_ID, demoJobs, demoRepositories } from "./fixtures";
import type { PathGuardClient, RepairJob, RepairJobSummary } from "./types";

function toSummary({ id, title, status, repository }: RepairJob): RepairJobSummary {
  return { id, title, status, repository };
}

/** Serves the bundled fixture. It makes no network requests. */
export const demoClient: PathGuardClient = {
  capabilities: { dataSource: "demo_fixture", liveRepair: false, sampleJobId: DEMO_JOB_ID },
  async listRepositories() {
    return demoRepositories;
  },
  async getRepository(repositoryId) {
    return demoRepositories.find((repository) => repository.id === repositoryId) ?? null;
  },
  async listRepairJobs(filter) {
    const repositoryId = filter?.repositoryId;
    return demoJobs
      .filter((job) => repositoryId === undefined || job.repository.id === repositoryId)
      .map(toSummary);
  },
  async getRepairJob(jobId) {
    return demoJobs.find((job) => job.id === jobId) ?? null;
  },
};
