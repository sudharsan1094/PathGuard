import { useSuspenseQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";

import { EmptyState } from "@/components/pathguard/empty-state";
import { JobList } from "@/components/pathguard/job-list";
import { PageFrame } from "@/components/pathguard/page-frame";
import { PageHeading } from "@/components/pathguard/page-heading";
import { repairJobQuery, repairJobsQuery } from "@/lib/pathguard/queries";
import { pathguard } from "@/lib/pathguard/client";
import { rememberJob } from "@/lib/pathguard/api-client";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { useNavigate } from "@tanstack/react-router";
import { pageMeta } from "@/lib/page-meta";

export const Route = createFileRoute("/jobs/")({
  loader: ({ context }) => context.queryClient.ensureQueryData(repairJobsQuery()),
  head: () => pageMeta("Repair jobs", "Repair jobs in the PathGuard demo fixture."),
  component: JobsPage,
});

function JobsPage() {
  const { data: jobs } = useSuspenseQuery(repairJobsQuery());
  const [jobId, setJobId] = useState("");
  const [lookupError, setLookupError] = useState("");
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  return (
    <PageFrame breadcrumbs={[{ label: "Repair jobs" }]}>
      <PageHeading
        title="Repair jobs"
        detail={
          pathguard.capabilities.dataSource === "api"
            ? "Jobs tracked in this browser"
            : "Sample jobs from the demo fixture"
        }
      />
      {pathguard.capabilities.dataSource === "api" && (
        <form
          className="mt-4 flex flex-wrap gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            const id = jobId.trim();
            if (!id) return;
            rememberJob(id);
            void queryClient
              .fetchQuery(repairJobQuery(id))
              .then((job) => {
                if (job) void navigate({ to: "/jobs/$jobId", params: { jobId: id } });
                else setLookupError("Job not found.");
              })
              .catch(() => setLookupError("Job not found or unavailable."));
          }}
        >
          <label className="sr-only" htmlFor="job-id-lookup">
            Look up job ID
          </label>
          <input
            id="job-id-lookup"
            className="h-10 min-w-0 flex-1 rounded border bg-background px-3 text-sm"
            value={jobId}
            onChange={(event) => setJobId(event.target.value)}
            placeholder="Look up a job ID"
          />
          <Button type="submit" variant="outline">
            Open job
          </Button>
          {lookupError && (
            <p role="alert" className="basis-full text-sm text-destructive">
              {lookupError}
            </p>
          )}
        </form>
      )}
      <div className="mt-5">
        {jobs.length > 0 ? (
          <JobList jobs={jobs} />
        ) : (
          <div className="rounded-md border bg-card">
            <EmptyState title="No repair jobs">Jobs for your repositories appear here.</EmptyState>
          </div>
        )}
      </div>
    </PageFrame>
  );
}
