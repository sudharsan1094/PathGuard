import { useSuspenseQueries } from "@tanstack/react-query";
import { Link, createFileRoute } from "@tanstack/react-router";

import { EmptyState } from "@/components/pathguard/empty-state";
import { JobList } from "@/components/pathguard/job-list";
import { MissingPage } from "@/components/pathguard/missing-page";
import { PageFrame } from "@/components/pathguard/page-frame";
import { PageHeading } from "@/components/pathguard/page-heading";
import { Button } from "@/components/ui/button";
import { pageMeta } from "@/lib/page-meta";
import { repairJobsQuery, repositoryQuery } from "@/lib/pathguard/queries";

export const Route = createFileRoute("/repositories/$repositoryId")({
  loader: async ({ context, params }) => {
    const [repository] = await Promise.all([
      context.queryClient.ensureQueryData(repositoryQuery(params.repositoryId)),
      context.queryClient.ensureQueryData(repairJobsQuery(params.repositoryId)),
    ]);
    return repository;
  },
  head: ({ loaderData }) =>
    pageMeta(
      loaderData?.name ?? "Repository",
      `Demo repair jobs for ${loaderData?.name ?? "a sample repository"}.`,
    ),
  component: RepositoryPage,
  notFoundComponent: () => (
    <MissingPage title="Repository not found">
      The demo has no repository at this address.
    </MissingPage>
  ),
});

function RepositoryPage() {
  const { repositoryId } = Route.useParams();
  const [{ data: repository }, { data: jobs }] = useSuspenseQueries({
    queries: [repositoryQuery(repositoryId), repairJobsQuery(repositoryId)],
  });
  return (
    <PageFrame
      breadcrumbs={[
        { label: "Repositories", link: { to: "/repositories" } },
        { label: repository.name },
      ]}
    >
      <PageHeading title={repository.name} detail={repository.language} />
      <div className="mt-5">
        {jobs.length > 0 ? (
          <JobList jobs={jobs} />
        ) : (
          <div className="rounded-md border bg-card">
            <EmptyState
              title={`No repair jobs for ${repository.name}`}
              action={
                <Button asChild variant="outline">
                  <Link to="/jobs">View all repair jobs</Link>
                </Button>
              }
            >
              New jobs cannot be started because live repair is unavailable in the demo.
            </EmptyState>
          </div>
        )}
      </div>
    </PageFrame>
  );
}
