import { useSuspenseQuery } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { z } from "zod";

import { DownloadPatchButton, JOB_TABS, JobWorkbench } from "@/components/pathguard/job-workbench";
import { MissingPage } from "@/components/pathguard/missing-page";
import { PageFrame } from "@/components/pathguard/page-frame";
import { pageMeta } from "@/lib/page-meta";
import { repairJobQuery } from "@/lib/pathguard/queries";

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
  const { data: job } = useSuspenseQuery(repairJobQuery(jobId));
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
      action={<DownloadPatchButton patch={job.patch} />}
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
