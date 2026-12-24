import { createFileRoute, redirect } from "@tanstack/react-router";

import { pathguard } from "@/lib/pathguard/client";

// The app opens on the sample job when the data source has one.
export const Route = createFileRoute("/")({
  beforeLoad: () => {
    const { sampleJobId } = pathguard.capabilities;
    if (sampleJobId) throw redirect({ to: "/jobs/$jobId", params: { jobId: sampleJobId } });
    throw redirect({ to: "/jobs" });
  },
});
