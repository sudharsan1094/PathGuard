import { useSuspenseQueries } from "@tanstack/react-query";
import { Link, createFileRoute } from "@tanstack/react-router";
import { ChevronRight } from "lucide-react";

import { PageFrame } from "@/components/pathguard/page-frame";
import { PageHeading } from "@/components/pathguard/page-heading";
import { pageMeta } from "@/lib/page-meta";
import { repairJobsQuery, repositoriesQuery } from "@/lib/pathguard/queries";
import { pathguard } from "@/lib/pathguard/client";
import { ApiWorkflow } from "@/components/pathguard/api-workflow";

export const Route = createFileRoute("/repositories/")({
  loader: async ({ context }) => {
    await Promise.all([
      context.queryClient.ensureQueryData(repositoriesQuery),
      context.queryClient.ensureQueryData(repairJobsQuery()),
    ]);
  },
  head: () => pageMeta("Repositories", "Sample repositories in the PathGuard demo fixture."),
  component: RepositoriesPage,
});

function jobCount(count: number): string {
  if (count === 0) return "No repair jobs";
  return count === 1 ? "1 repair job" : `${count} repair jobs`;
}

function RepositoriesPage() {
  const [{ data: repositories }, { data: jobs }] = useSuspenseQueries({
    queries: [repositoriesQuery, repairJobsQuery()],
  });
  return (
    <PageFrame breadcrumbs={[{ label: "Repositories" }]}>
      <PageHeading
        title="Repositories"
        detail={
          pathguard.capabilities.dataSource === "api"
            ? "Imported repository snapshots"
            : "Sample repositories from the demo fixture"
        }
      />
      {pathguard.capabilities.dataSource === "api" && <ApiWorkflow />}
      <ul className="mt-5 divide-y rounded-md border bg-card">
        {repositories.map((repository) => (
          <li key={repository.id}>
            <Link
              to="/repositories/$repositoryId"
              params={{ repositoryId: repository.id }}
              className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4 px-4 py-4 transition-colors hover:bg-muted sm:px-5"
            >
              <span className="flex min-w-0 flex-col gap-1 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
                <span className="min-w-0">
                  <span className="block text-sm font-medium">
                    {repository.name}
                    <span className="font-normal text-muted-foreground">
                      {" "}
                      · {repository.language}
                    </span>
                  </span>
                  <span className="mt-0.5 block text-[13px] text-muted-foreground">
                    {repository.description}
                  </span>
                </span>
                <span className="shrink-0 text-[13px] text-muted-foreground">
                  {jobCount(jobs.filter((job) => job.repository.id === repository.id).length)}
                </span>
              </span>
              <ChevronRight aria-hidden="true" className="size-4 shrink-0 text-muted-foreground" />
            </Link>
          </li>
        ))}
      </ul>
    </PageFrame>
  );
}
