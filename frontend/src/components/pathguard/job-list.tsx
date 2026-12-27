import { Link } from "@tanstack/react-router";
import { Check, ChevronRight, Circle } from "lucide-react";

import type { RepairJobSummary } from "@/lib/pathguard/types";
import { pathguard } from "@/lib/pathguard/client";

export function JobList({ jobs }: { jobs: RepairJobSummary[] }) {
  return (
    <ul className="divide-y rounded-md border bg-card">
      {jobs.map((job) => {
        const isVerified = job.status === "verified";
        return (
          <li key={job.id}>
            <Link
              to="/jobs/$jobId"
              params={{ jobId: job.id }}
              className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4 px-4 py-4 transition-colors hover:bg-muted sm:px-5"
            >
              <span className="flex min-w-0 flex-col gap-1 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{job.title}</span>
                  <span className="mt-0.5 block text-[13px] text-muted-foreground">
                    {job.repository.name} · {job.repository.language}
                  </span>
                </span>
                <span
                  className={
                    isVerified
                      ? "flex shrink-0 items-center gap-1.5 text-[13px] text-diff-added-foreground"
                      : "flex shrink-0 items-center gap-1.5 text-[13px] text-muted-foreground"
                  }
                >
                  {isVerified ? (
                    <Check aria-hidden="true" strokeWidth={2.5} className="size-3.5" />
                  ) : (
                    <Circle aria-hidden="true" className="size-3" />
                  )}
                  {isVerified && pathguard.capabilities.dataSource === "demo_fixture"
                    ? "Verified in fixture"
                    : job.status.replaceAll("_", " ")}
                </span>
              </span>
              <ChevronRight aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
