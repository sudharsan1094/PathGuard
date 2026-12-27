import { createFileRoute } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/lib/pathguard/api-client";

import { PageFrame } from "@/components/pathguard/page-frame";
import { PageHeading } from "@/components/pathguard/page-heading";
import { pageMeta } from "@/lib/page-meta";
import { pathguard } from "@/lib/pathguard/client";

export const Route = createFileRoute("/settings")({
  head: () => pageMeta("Settings", "Data source and repair status of the PathGuard demo."),
  component: SettingsPage,
});

function SettingsPage() {
  const { dataSource, liveRepair } = pathguard.capabilities;
  const isDemo = dataSource === "demo_fixture";
  const readiness = useQuery({
    queryKey: ["backend-readiness"],
    queryFn: () => apiClient.getReadiness(),
    enabled: !isDemo,
    retry: 1,
  });
  const repairAvailable = isDemo ? liveRepair : readiness.data?.repairAvailable;
  const rows = [
    {
      label: "Data source",
      value: isDemo ? "Demo fixture" : "PathGuard API",
      detail: isDemo
        ? "Repositories, jobs and results are bundled with the app."
        : "Repositories, jobs and results come from the API.",
    },
    {
      label: "Live repair",
      value: repairAvailable ? "Available" : "Unavailable",
      detail: repairAvailable
        ? "New repair jobs can be started."
        : "Provider repair is unavailable. API mode supports offline test and verification jobs.",
    },
  ];
  return (
    <PageFrame breadcrumbs={[{ label: "Settings" }]}>
      <PageHeading
        title="Settings"
        detail={isDemo ? "Nothing can be changed in the demo" : "Local backend capabilities"}
      />
      {!isDemo && (
        <p className="mt-4 text-sm text-muted-foreground">
          {readiness.isPending
            ? "Checking backend…"
            : readiness.isError
              ? "Backend offline"
              : `Backend connected · Docker ${readiness.data?.docker ? "ready" : "unavailable"} · Runner ${readiness.data?.runner ? "ready" : "unavailable"}`}
        </p>
      )}
      <dl className="mt-5 divide-y rounded-md border bg-card">
        {rows.map((row) => (
          <div
            key={row.label}
            className="grid gap-1 px-4 py-4 text-sm sm:grid-cols-[12rem_minmax(0,1fr)] sm:px-5"
          >
            <dt className="text-muted-foreground">{row.label}</dt>
            <dd>
              <span className="font-medium">{row.value}</span>
              <span className="mt-0.5 block text-[13px] text-muted-foreground">{row.detail}</span>
            </dd>
          </div>
        ))}
      </dl>
    </PageFrame>
  );
}
