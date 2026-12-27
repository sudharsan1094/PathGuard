import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { apiClient } from "@/lib/pathguard/api-client";
import type { GithubRepository, SnapshotSummary, TestPlanResponse } from "@/lib/pathguard/types";
import { Button } from "@/components/ui/button";

export function ApiWorkflow() {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState("Checking backend…");
  const [readinessAttempt, setReadinessAttempt] = useState(0);
  const [ready, setReady] = useState<{
    online: boolean;
    docker: boolean;
    runner: boolean;
    repairAvailable: boolean;
    providers: string[];
  } | null>(null);
  const [login, setLogin] = useState("");
  const [repos, setRepos] = useState<GithubRepository[]>([]);
  const [snapshot, setSnapshot] = useState<SnapshotSummary | null>(null);
  const [analysis, setAnalysis] = useState<Record<string, unknown> | null>(null);
  const [bug, setBug] = useState("");
  const [expected, setExpected] = useState("");
  const [plan, setPlan] = useState<TestPlanResponse | null>(null);
  const [patch, setPatch] = useState("");
  const [allowRemoteRepair, setAllowRemoteRepair] = useState(false);
  const [reproductionSource, setReproductionSource] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    void apiClient
      .getReadiness()
      .then((value) => {
        if (active) {
          setReady(value);
          setStatus(value.online ? "Backend connected" : "Backend offline");
        }
      })
      .catch((reason: unknown) => {
        if (active) setStatus("Backend offline");
      });
    return () => {
      active = false;
    };
  }, [readinessAttempt]);
  const run = async (task: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await task();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Request failed");
    } finally {
      setBusy(false);
    }
  };
  const saveSnapshot = async (value: SnapshotSummary) => {
    setPlan(null);
    setAnalysis(null);
    setPatch("");
    setReproductionSource("");
    setAllowRemoteRepair(false);
    setSnapshot(value);
    setAnalysis(await apiClient.analyze(value.snapshot_id));
    await queryClient.invalidateQueries({ queryKey: ["repositories"] });
  };
  return (
    <section
      className="mt-5 space-y-4 rounded-md border bg-card p-4 sm:p-5"
      aria-label="Backend workflows"
    >
      <div>
        <h2 className="font-semibold">Local backend workflow</h2>
        <p className="text-sm text-muted-foreground">
          {status} · Docker {ready?.docker ? "ready" : "unavailable"} · Runner{" "}
          {ready?.runner ? "ready" : "unavailable"} · Live repair{" "}
          {ready?.repairAvailable ? `available (${ready.providers.join(", ")})` : "unavailable"}
        </p>
        {status === "Backend offline" && (
          <Button
            variant="outline"
            onClick={() => {
              setStatus("Checking backend…");
              setReadinessAttempt((attempt) => attempt + 1);
            }}
          >
            Retry connection
          </Button>
        )}
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <label className="text-sm">
          Import ZIP{" "}
          <input
            className="mt-1 block w-full text-sm"
            type="file"
            accept=".zip,application/zip"
            disabled={busy}
            onChange={(e) => {
              const file = e.currentTarget.files?.[0];
              if (file) void run(async () => saveSnapshot(await apiClient.importZip(file)));
            }}
          />
        </label>
        <div className="flex flex-wrap items-end gap-2">
          <label className="min-w-0 flex-1 text-sm">
            Public GitHub owner
            <input
              className="mt-1 h-9 w-full rounded border bg-background px-2"
              value={login}
              onChange={(e) => setLogin(e.target.value)}
              placeholder="owner"
            />
          </label>
          <Button
            variant="outline"
            disabled={busy || !login.trim()}
            onClick={() =>
              void run(async () => setRepos(await apiClient.discoverGithub(login.trim())))
            }
          >
            Discover
          </Button>
        </div>
      </div>
      {repos.length > 0 && (
        <ul className="divide-y rounded border">
          {repos.map((repo) => (
            <li
              key={`${repo.owner}/${repo.name}`}
              className="flex items-center justify-between gap-3 p-2 text-sm"
            >
              <span>
                {repo.owner}/{repo.name}{" "}
                <span className="text-muted-foreground">({repo.default_branch})</span>
              </span>
              <Button
                variant="outline"
                disabled={busy}
                onClick={() =>
                  void run(async () =>
                    saveSnapshot(await apiClient.importGithub(repo.owner, repo.name)),
                  )
                }
              >
                Import
              </Button>
            </li>
          ))}
        </ul>
      )}
      {snapshot && (
        <div className="space-y-2 rounded border p-3 text-sm">
          <p className="break-all font-medium">
            Snapshot {snapshot.snapshot_id} · {snapshot.file_count} files ·{" "}
            {snapshot.digest.slice(0, 12)}
          </p>
          <details>
            <summary className="cursor-pointer">Repository analysis</summary>
            <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap text-xs">
              {JSON.stringify(analysis, null, 2)}
            </pre>
          </details>
          <label className="block">
            Bug description
            <textarea
              className="mt-1 min-h-20 w-full rounded border bg-background p-2"
              value={bug}
              onChange={(e) => setBug(e.target.value)}
              placeholder="Describe the observed bug and expected behavior"
            />
          </label>
          <label className="block">
            Expected behavior (optional)
            <input
              className="mt-1 h-9 w-full rounded border bg-background px-2"
              value={expected}
              onChange={(e) => setExpected(e.target.value)}
            />
          </label>
          <Button
            disabled={busy || !bug.trim()}
            onClick={() =>
              void run(async () =>
                setPlan(
                  await apiClient.plan(snapshot.snapshot_id, {
                    bug_description: bug,
                    ...(expected ? { expected_behavior: expected } : {}),
                  }),
                ),
              )
            }
          >
            Plan reproduction
          </Button>
        </div>
      )}
      {plan && (
        <div className="space-y-2 rounded border p-3 text-sm">
          <h3 className="font-medium">Test plan: {plan.plan.status}</h3>
          <p>
            Recipe: {plan.plan.strategy ?? "none"} · Target:{" "}
            {plan.plan.target_file ?? "not selected"}{" "}
            {plan.plan.target_symbol ? `· ${plan.plan.target_symbol}` : ""}
          </p>
          <p>Expected: {plan.plan.expected_behavior ?? "not specified"}</p>
          {plan.plan.needs_input && (
            <p className="text-amber-700">Needs input: {plan.plan.needs_input}</p>
          )}
          {plan.plan.status === "ready" && (
            <details>
              <summary>Review reproduction recipe</summary>
              <pre className="mt-2 overflow-auto text-xs">
                {JSON.stringify(plan.plan.reproduction, null, 2)}
              </pre>
            </details>
          )}
          <label className="block">
            Reproduction test source (optional; can supply a focused pytest when planning needs
            input)
            <textarea
              className="mt-1 min-h-28 w-full rounded border bg-background p-2 font-mono text-xs"
              value={reproductionSource}
              onChange={(event) => setReproductionSource(event.target.value)}
              placeholder="Paste a focused pytest reproduction"
            />
          </label>
          {(plan.plan.reproduction || reproductionSource.trim()) && (
            <div className="flex flex-wrap gap-2">
              <Button
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    const job = await apiClient.submit({
                      snapshot_id: snapshot?.snapshot_id,
                      mode: "test",
                      reproduction: reproductionSource.trim()
                        ? {
                            kind: "test_source",
                            filename: "tests/test_pathguard_reproduction.py",
                            source: reproductionSource,
                          }
                        : plan.plan.reproduction,
                      bug_description: bug,
                    });
                    window.location.assign(`/jobs/${job.job_id}`);
                  })
                }
              >
                Run baseline test
              </Button>
              <label className="sr-only" htmlFor="candidate-patch">
                Candidate patch
              </label>
              <textarea
                id="candidate-patch"
                className="min-h-20 w-full rounded border bg-background p-2 font-mono text-xs"
                value={patch}
                onChange={(e) => setPatch(e.target.value)}
                placeholder="Paste a reviewed unified diff to verify offline"
              />
              <Button
                variant="outline"
                disabled={busy || !patch.trim()}
                onClick={() =>
                  void run(async () => {
                    const job = await apiClient.submit({
                      snapshot_id: snapshot?.snapshot_id,
                      mode: "verify",
                      reproduction: reproductionSource.trim()
                        ? {
                            kind: "test_source",
                            filename: "tests/test_pathguard_reproduction.py",
                            source: reproductionSource,
                          }
                        : plan.plan.reproduction,
                      candidate_patch: patch,
                      bug_description: bug,
                    });
                    window.location.assign(`/jobs/${job.job_id}`);
                  })
                }
              >
                Verify supplied patch
              </Button>
              {ready?.repairAvailable && (
                <div className="basis-full space-y-2 rounded border p-3">
                  <label className="flex items-start gap-2">
                    <input
                      className="mt-1"
                      type="checkbox"
                      checked={allowRemoteRepair}
                      onChange={(event) => setAllowRemoteRepair(event.target.checked)}
                    />
                    <span>
                      I authorize sending this repository snapshot and bug description to the
                      configured {ready.providers.join(" / ")} provider for one repair attempt.
                    </span>
                  </label>
                  <Button
                    variant="outline"
                    disabled={busy || !allowRemoteRepair || !plan.plan.reproduction}
                    onClick={() =>
                      void run(async () => {
                        const provider = ready.providers[0];
                        if (!provider) throw new Error("No repair provider is available.");
                        const job = await apiClient.submit({
                          snapshot_id: snapshot?.snapshot_id,
                          mode: "repair",
                          proposer: "llm",
                          provider,
                          allow_remote: true,
                          reproduction: reproductionSource.trim()
                            ? {
                                kind: "test_source",
                                filename: "tests/test_pathguard_reproduction.py",
                                source: reproductionSource,
                              }
                            : plan.plan.reproduction,
                          bug_description: bug,
                        });
                        window.location.assign(`/jobs/${job.job_id}`);
                      })
                    }
                  >
                    Start provider repair
                  </Button>
                </div>
              )}
            </div>
          )}
        </div>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <p className="text-xs text-muted-foreground">
        Snapshots and jobs are tracked in this browser because the API has no listing endpoint.{" "}
        <Link className="underline" to="/jobs">
          Open jobs
        </Link>
      </p>
    </section>
  );
}
