import { Link } from "@tanstack/react-router";
import { Download } from "lucide-react";
import { useRef, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { saveTextFile } from "@/lib/browser-files";
import { pathguard } from "@/lib/pathguard/client";
import type { Patch, RepairJob, StageId } from "@/lib/pathguard/types";
import { DiffPanel } from "./diff-panel";
import { EmptyState } from "./empty-state";
import { FilesPanel } from "./files-panel";
import { LogsPanel } from "./logs-panel";
import { PageHeading } from "./page-heading";
import { Pipeline } from "./pipeline";
import { TestsPanel } from "./tests-panel";
import { VerificationPanel } from "./verification-panel";

export const JOB_TABS = ["patch", "tests", "files", "logs"] as const;
export type JobTab = (typeof JOB_TABS)[number];

const tabLabels: Record<JobTab, string> = {
  patch: "Patch",
  tests: "Tests",
  files: "Retrieved files",
  logs: "Logs",
};

const stageEvidence: Record<StageId, JobTab> = {
  ingest: "logs",
  retrieve: "files",
  reproduce: "tests",
  repair: "patch",
  verify: "tests",
};

export function DownloadPatchButton({ patch }: { patch: Patch | null }) {
  return (
    <Button
      className="h-10 max-[359px]:px-3 max-[359px]:[&_svg]:hidden lg:h-9"
      disabled={!patch}
      onClick={() => {
        if (patch) void saveTextFile(patch.unifiedDiff, patch.fileName);
      }}
    >
      <Download aria-hidden="true" />
      Download patch
    </Button>
  );
}

function NotStarted({ title, children }: { title: string; children: ReactNode }) {
  const { liveRepair, sampleJobId } = pathguard.capabilities;
  return (
    <EmptyState
      title={title}
      action={
        sampleJobId && (
          <Button asChild variant="outline">
            <Link to="/jobs/$jobId" params={{ jobId: sampleJobId }}>
              Open the completed demo job
            </Link>
          </Button>
        )
      }
    >
      {children}{" "}
      {pathguard.capabilities.dataSource === "demo_fixture"
        ? liveRepair
          ? "This job has not started."
          : "Live repair is unavailable in the demo."
        : "The backend has not provided this evidence."}
    </EmptyState>
  );
}

function TabBody({ job, tab }: { job: RepairJob; tab: JobTab }) {
  switch (tab) {
    case "patch":
      return job.patch ? (
        <DiffPanel patch={job.patch} />
      ) : (
        <NotStarted title="No patch yet">The proposed change will appear here.</NotStarted>
      );
    case "tests":
      return job.tests ? (
        <TestsPanel report={job.tests} />
      ) : (
        <NotStarted title="No test results yet">
          Reproduction and regression results will appear here.
        </NotStarted>
      );
    case "files":
      return job.retrievedFiles.length > 0 ? (
        <FilesPanel files={job.retrievedFiles} />
      ) : (
        <NotStarted title="No files retrieved yet">
          Source files relevant to the bug will appear here.
        </NotStarted>
      );
    case "logs":
      return job.logs.length > 0 ? (
        <LogsPanel sections={job.logs} />
      ) : (
        <NotStarted title="No logs yet">Output from each check will appear here.</NotStarted>
      );
  }
}

export function JobWorkbench({
  job,
  tab,
  onTabChange,
}: {
  job: RepairJob;
  tab: JobTab;
  onTabChange: (tab: JobTab) => void;
}) {
  const tabButtons = useRef<Partial<Record<JobTab, HTMLButtonElement>>>({});

  function openEvidence(next: JobTab) {
    onTabChange(next);
    tabButtons.current[next]?.focus();
  }

  return (
    <>
      <div className="space-y-3">
        <PageHeading
          title={job.title}
          detail={`${job.status === "verified" ? "Verified" : job.status.replaceAll("_", " ")} · ${job.repository.name} · ${job.repository.language}`}
        />
        {pathguard.capabilities.dataSource === "api" && (
          <p className="break-all text-xs text-muted-foreground">
            Job {job.id} · {job.verdict?.replaceAll("_", " ")}
          </p>
        )}
        <Pipeline
          stages={job.stages}
          onOpenEvidence={(stage) => openEvidence(stageEvidence[stage])}
        />
      </div>
      <Tabs
        value={tab}
        onValueChange={(value) => {
          const next = JOB_TABS.find((candidate) => candidate === value);
          if (next) onTabChange(next);
        }}
        className="mt-4 lg:mt-5"
      >
        <TabsList aria-label="Repair job">
          {JOB_TABS.map((value) => (
            <TabsTrigger
              key={value}
              value={value}
              ref={(element) => {
                if (element) tabButtons.current[value] = element;
                else delete tabButtons.current[value];
              }}
              className="scroll-mt-20"
            >
              {tabLabels[value]}
            </TabsTrigger>
          ))}
        </TabsList>
        <div className="mt-4 grid grid-cols-[minmax(0,1fr)] rounded-md border bg-card lg:grid-cols-[minmax(0,1fr)_17rem] xl:grid-cols-[minmax(0,72fr)_minmax(0,28fr)]">
          {JOB_TABS.map((value) => (
            <TabsContent key={value} value={value}>
              <TabBody job={job} tab={value} />
            </TabsContent>
          ))}
          <div className="border-t lg:border-l lg:border-t-0">
            <VerificationPanel
              verification={job.verification}
              onViewLogs={() => openEvidence("logs")}
            />
          </div>
        </div>
      </Tabs>
    </>
  );
}
