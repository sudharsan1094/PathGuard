import { useSuspenseQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";

import { EmptyState } from "@/components/pathguard/empty-state";
import { JobList } from "@/components/pathguard/job-list";
import { PageFrame } from "@/components/pathguard/page-frame";
import { PageHeading } from "@/components/pathguard/page-heading";
import { repairJobsQuery } from "@/lib/pathguard/queries";
import { pageMeta } from "@/lib/page-meta";

export const Route = createFileRoute("/jobs/")({
  loader: ({ context }) => context.queryClient.ensureQueryData(repairJobsQuery()),
  head: () => pageMeta("Repair jobs", "Repair jobs in the PathGuard demo fixture."),
  component: JobsPage,
});

function JobsPage() {
  const { data: jobs } = useSuspenseQuery(repairJobsQuery());
  return (
    <PageFrame breadcrumbs={[{ label: "Repair jobs" }]}>
      <PageHeading title="Repair jobs" detail="Sample jobs from the demo fixture" />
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
