import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiClient, rememberJob } from "@/lib/pathguard/api-client";

describe("PathGuard API client result mapping", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    const values = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      clear: () => values.clear(),
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
      removeItem: (key: string) => values.delete(key),
    });
  });

  it("only marks a job verified when the backend returns verified=true", async () => {
    rememberJob("job_fixture", "snap_00000000000000000000000000000000");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/v1/jobs/job_fixture")) {
          return new Response(
            JSON.stringify({
              state: "completed",
              verified: false,
              result: {
                policy_ok: true,
                reproduced_before: true,
                repro_passes_after: true,
                regression_green: false,
              },
            }),
            { status: 200 },
          );
        }
        return new Response("missing", { status: 404 });
      }),
    );

    const job = await apiClient.getRepairJob("job_fixture");
    expect(job?.status).toBe("failed");
    expect(job?.verification.checks.find((check) => check.id === "regressions")?.outcome).toBe(
      "failed",
    );
  });

  it("loads the actual candidate patch artifact when it is not embedded in the job response", async () => {
    rememberJob("job_patch", "snap_00000000000000000000000000000000");
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/artifacts/candidate_patch"))
          return new Response("--- a/a.py\n+++ b/a.py\n", { status: 200 });
        if (url.includes("/v1/jobs/job_patch"))
          return new Response(
            JSON.stringify({
              state: "completed",
              verified: true,
              result: { artifacts: { candidate_patch: {} } },
            }),
            {
              status: 200,
            },
          );
        return new Response("missing", { status: 404 });
      }),
    );

    const job = await apiClient.getRepairJob("job_patch");
    expect(job?.status).toBe("verified");
    expect(job?.patch?.unifiedDiff).toContain("--- a/a.py");
  });
});
