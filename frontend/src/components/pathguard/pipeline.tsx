import { ArrowRight, Check, Circle } from "lucide-react";

import type { Stage, StageId } from "@/lib/pathguard/types";

export function Pipeline({
  stages,
  onOpenEvidence,
}: {
  stages: Stage[];
  onOpenEvidence: (stage: StageId) => void;
}) {
  return (
    <ol
      aria-label="Repair stages"
      className="flex flex-wrap justify-between gap-1 text-xs sm:justify-start sm:gap-2.5 sm:text-[13px]"
    >
      {stages.map((stage, index) => {
        const isComplete = stage.state === "complete";
        const Icon = isComplete ? Check : Circle;
        return (
          <li key={stage.id} className="flex flex-col gap-1 sm:flex-row sm:items-center sm:gap-2.5">
            {index > 0 && (
              <ArrowRight
                aria-hidden="true"
                className="hidden size-3.5 shrink-0 text-muted-foreground sm:block"
              />
            )}
            <button
              type="button"
              onClick={() => onOpenEvidence(stage.id)}
              aria-label={`${stage.label}: ${isComplete ? "complete" : "not started"}. Open evidence`}
              className="flex cursor-pointer items-center gap-1.5 rounded-md px-1.5 py-2 text-left hover:bg-secondary sm:px-2"
            >
              <Icon
                aria-hidden="true"
                strokeWidth={isComplete ? 2.5 : 2}
                className={
                  isComplete
                    ? "size-3.5 shrink-0 text-primary"
                    : "size-3 shrink-0 text-muted-foreground"
                }
              />
              <span className={isComplete ? "font-medium" : "text-muted-foreground"}>
                {stage.label}
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
