import { Check, Container, Minus, X, type LucideIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { CheckOutcome, Verification } from "@/lib/pathguard/types";
import { cn } from "@/lib/utils";
import { pathguard } from "@/lib/pathguard/client";

const outcomes: Record<CheckOutcome, { label: string; icon: LucideIcon; color: string }> = {
  passed: { label: "Passed", icon: Check, color: "text-diff-added-foreground" },
  failed_as_expected: {
    label: "Failed as expected",
    icon: X,
    color: "text-diff-removed-foreground",
  },
  failed: { label: "Failed", icon: X, color: "text-diff-removed-foreground" },
  not_run: { label: "Not run", icon: Minus, color: "text-muted-foreground" },
};

export function VerificationPanel({
  verification,
  onViewLogs,
}: {
  verification: Verification;
  onViewLogs: () => void;
}) {
  const { checks, environment } = verification;
  return (
    <aside aria-labelledby="verification-title" className="p-4 lg:sticky lg:top-16 lg:p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h2 id="verification-title" className="text-base font-semibold">
          Verification
        </h2>
        <p className="text-[13px] text-muted-foreground">
          {pathguard.capabilities.dataSource === "api" ? "Backend results" : "Fixture results"}
        </p>
      </div>
      <ul className="mt-3 divide-y border-y">
        {checks.map((check) => {
          const { label, icon: Icon, color } = outcomes[check.outcome];
          return (
            <li key={check.id} className="grid grid-cols-[1rem_minmax(0,1fr)] gap-x-2.5 py-3">
              <Icon
                aria-hidden="true"
                strokeWidth={2.5}
                className={cn("mt-0.5 size-4 shrink-0", color)}
              />
              <div className="min-w-0">
                <p className="flex flex-wrap justify-between gap-x-2 text-sm leading-5">
                  <span className="font-medium">{check.label}</span>
                  <span className={color}>{label}</span>
                </p>
                {check.detail && (
                  <p className="mt-0.5 text-[13px] leading-[18px] text-muted-foreground">
                    {check.detail}
                  </p>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {environment && (
        <div className="grid grid-cols-[1rem_minmax(0,1fr)] gap-x-2.5 py-3">
          <Container aria-hidden="true" className="mt-0.5 size-4 text-muted-foreground" />
          <div>
            <p className="text-sm font-medium leading-5">{environment.runtime}</p>
            <p className="mt-0.5 text-[13px] leading-[18px] text-muted-foreground">
              <span className="font-mono text-xs">{environment.image}</span>, {environment.network}
            </p>
          </div>
        </div>
      )}
      <Button variant="outline" className="mt-2 h-10 w-full lg:h-9" onClick={onViewLogs}>
        View logs
      </Button>
    </aside>
  );
}
