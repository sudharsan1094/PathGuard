import { useQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { z } from "zod";

import { DownloadPatchButton, JOB_TABS, JobWorkbench } from "@/components/pathguard/job-workbench";
import { MissingPage } from "@/components/pathguard/missing-page";
import { PageFrame } from "@/components/pathguard/page-frame";
import { pageMeta } from "@/lib/page-meta";
import { repairJobQuery } from "@/lib/pathguard/queries";
import { apiClient } from "@/lib/pathguard/api-client";
import { pathguard } from "@/lib/pathguard/client";
import { Button } from "@/components/ui/button";

export const Route = createFileRoute("/jobs/$jobId")({
  validateSearch: z.object({ tab: z.string().optional().catch(undefined) }),
  loader: ({ context, params }) =>
    context.queryClient.ensureQueryData(repairJobQuery(params.jobId)),
  head: ({ loaderData }) =>
    pageMeta(
      loaderData?.title ?? "Repair job",
      loaderData
        ? `Demo repair job for ${loaderData.repository.name}: patch, tests, retrieved files and logs from a synthetic fixture.`
        : "A repair job in the PathGuard demo.",
    ),
  component: JobPage,
  notFoundComponent: () => (
    <MissingPage title="Repair job not found">
      The demo has no repair job at this address.
    </MissingPage>
  ),
});

function JobPage() {
  const { jobId } = Route.useParams();
  const search = Route.useSearch();
  const navigate = Route.useNavigate();
  const { data: job } = useQuery({
    ...repairJobQuery(jobId),
    refetchInterval: (query) => (query.state.data?.status === "running" ? 1200 : false),
  });
  if (!job)
    return (
      <MissingPage title="Repair job unavailable">
        This job was not found in the current browser session.
      </MissingPage>
    );
  const tab = JOB_TABS.find((candidate) => candidate === search.tab) ?? "patch";

  return (
    <PageFrame
      breadcrumbs={[
        { label: "Repositories", link: { to: "/repositories" } },
        {
          label: job.repository.name,
          link: {
            to: "/repositories/$repositoryId",
            params: { repositoryId: job.repository.id },
          },
        },
        { label: "Repair job" },
      ]}
      action={
        <div className="flex flex-wrap gap-2">
          {pathguard.capabilities.dataSource === "demo_fixture" && (
            <DownloadPatchButton patch={job.patch} />
          )}
          {pathguard.capabilities.dataSource === "api" && (
            <>
              <Button
                disabled={!job.artifacts?.includes("candidate_patch")}
                variant="outline"
                onClick={() =>
                  void apiClient
                    .download(job.id, "candidate_patch")
                    .catch(() => window.alert("Candidate patch artifact is not available."))
                }
              >
                Download patch artifact
              </Button>
              <Button
                disabled={!job.artifacts?.includes("report")}
                variant="outline"
                onClick={() =>
                  void apiClient
                    .download(job.id, "report")
                    .catch(() => window.alert("Report artifact is not available yet."))
                }
              >
                Download report
              </Button>
              <Button
                disabled={!job.artifacts?.includes("manifest")}
                variant="outline"
                onClick={() =>
                  void apiClient
                    .download(job.id, "manifest")
                    .catch(() => window.alert("Manifest artifact is not available yet."))
                }
              >
                Download manifest
              </Button>
              {job.status === "running" && (
                <Button variant="outline" onClick={() => void apiClient.cancel(job.id)}>
                  Cancel job
                </Button>
              )}
            </>
          )}
        </div>
      }
    >
      <JobWorkbench
        key={job.id}
        job={job}
        tab={tab}
        onTabChange={(next) =>
          void navigate({
            to: ".",
            search: next === "patch" ? {} : { tab: next },
            replace: true,
            resetScroll: false,
          })
        }
      />
    </PageFrame>
  );
}
