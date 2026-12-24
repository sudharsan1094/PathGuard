import { useId, useState } from "react";

import type { LogSection } from "@/lib/pathguard/types";

export function LogsPanel({ sections }: { sections: LogSection[] }) {
  const filterId = useId();
  const [selectedStage, setSelectedStage] = useState("");
  const shown = sections.filter((section) => !selectedStage || section.id === selectedStage);

  return (
    <div className="divide-y">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5">
        <p className="text-sm text-muted-foreground">Sample output from the TaskFlow fixture.</p>
        <div className="flex items-center gap-2 text-sm">
          <label htmlFor={filterId}>Stage</label>
          <select
            id={filterId}
            value={selectedStage}
            onChange={(event) => setSelectedStage(event.currentTarget.value)}
            className="h-9 max-w-52 rounded-md border bg-card px-2"
          >
            <option value="">All stages</option>
            {sections.map((section) => (
              <option key={section.id} value={section.id}>
                {section.title}
              </option>
            ))}
          </select>
        </div>
      </div>
      {shown.map((section) => (
        <section
          key={section.id}
          aria-labelledby={`log-${section.id}`}
          className="px-4 py-4 sm:px-5"
        >
          <h2 id={`log-${section.id}`} className="text-sm font-semibold">
            {section.title}
          </h2>
          <pre className="mt-2 whitespace-pre-wrap font-mono text-xs leading-5 [overflow-wrap:anywhere] sm:text-[13px]">
            <span className="font-medium text-primary">$ {section.command}</span>
            {"\n"}
            {section.output}
          </pre>
        </section>
      ))}
    </div>
  );
}
