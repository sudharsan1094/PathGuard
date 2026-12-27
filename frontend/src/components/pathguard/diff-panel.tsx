import { Check, Copy } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { useMediaQuery } from "@/hooks/use-media-query";
import { copyText } from "@/lib/browser-files";
import type { Patch } from "@/lib/pathguard/types";
import {
  parseUnifiedDiff,
  toSplitRows,
  type DiffFile,
  type DiffLine,
  type DiffLineKind,
} from "@/lib/unified-diff";
import { cn } from "@/lib/utils";
import { PythonLine } from "./code";

type DiffLayout = "split" | "unified";

const layouts: { layout: DiffLayout; label: string }[] = [
  { layout: "split", label: "Split" },
  { layout: "unified", label: "Unified" },
];

const lineStyles: Record<
  DiffLineKind,
  { sign: string; spoken: string | null; code: string; gutter: string; signColor: string }
> = {
  context: {
    sign: " ",
    spoken: null,
    code: "",
    gutter: "text-muted-foreground",
    signColor: "",
  },
  added: {
    sign: "+",
    spoken: "Added: ",
    code: "bg-diff-added",
    gutter: "bg-diff-added-gutter text-diff-added-foreground",
    signColor: "text-diff-added-foreground",
  },
  removed: {
    sign: "−",
    spoken: "Removed: ",
    code: "bg-diff-removed",
    gutter: "bg-diff-removed-gutter text-diff-removed-foreground",
    signColor: "text-diff-removed-foreground",
  },
};

function NumberCell({ value, kind }: { value: number | null; kind: DiffLineKind | null }) {
  return (
    <td
      className={cn(
        "select-none px-1.5 text-right align-top tabular-nums sm:px-2",
        kind ? lineStyles[kind].gutter : "bg-muted",
      )}
    >
      {value}
    </td>
  );
}

function CodeCell({ line, className }: { line: DiffLine | null; className?: string }) {
  if (!line) return <td className={cn("bg-muted", className)} />;
  const style = lineStyles[line.kind];
  return (
    <td className={cn("align-top", style.code, className)}>
      <div className="grid grid-cols-[1.25rem_minmax(0,1fr)] pr-2">
        <span
          aria-hidden="true"
          className={cn("select-none text-center font-semibold", style.signColor)}
        >
          {style.sign}
        </span>
        <span className="min-w-0">
          {style.spoken && <span className="sr-only">{style.spoken}</span>}
          <PythonLine text={line.text} />
        </span>
      </div>
    </td>
  );
}

function HunkHeader({ header, columns }: { header: string; columns: number }) {
  return (
    <tr>
      <td colSpan={columns} className="border-b bg-muted px-3 py-1 text-muted-foreground">
        {header}
      </td>
    </tr>
  );
}

function SplitDiff({ file }: { file: DiffFile }) {
  return (
    <table className="w-full table-fixed border-collapse font-mono text-[13px] leading-[22px]">
      <caption className="sr-only">Split diff of {file.path}</caption>
      <colgroup>
        <col className="w-11" />
        <col />
        <col className="w-11" />
        <col />
      </colgroup>
      <thead className="border-b bg-card text-left font-sans text-xs text-muted-foreground">
        <tr>
          <th colSpan={2} scope="colgroup" className="border-r px-4 py-2 font-medium">
            Before
          </th>
          <th colSpan={2} scope="colgroup" className="px-4 py-2 font-medium">
            After
          </th>
        </tr>
      </thead>
      {file.hunks.map((hunk) => (
        <tbody key={hunk.header}>
          <HunkHeader header={hunk.header} columns={4} />
          {toSplitRows(hunk.lines).map((row, index) => (
            <tr key={index}>
              <NumberCell value={row.left?.oldNumber ?? null} kind={row.left?.kind ?? null} />
              <CodeCell line={row.left} className="border-r" />
              <NumberCell value={row.right?.newNumber ?? null} kind={row.right?.kind ?? null} />
              <CodeCell line={row.right} />
            </tr>
          ))}
        </tbody>
      ))}
    </table>
  );
}

function UnifiedDiff({ file }: { file: DiffFile }) {
  return (
    <table className="w-full table-fixed border-collapse font-mono text-xs leading-[22px] sm:text-[13px]">
      <caption className="sr-only">Unified diff of {file.path}</caption>
      <colgroup>
        <col className="w-7 sm:w-11" />
        <col className="w-7 sm:w-11" />
        <col />
      </colgroup>
      <thead className="sr-only">
        <tr>
          <th scope="col">Old line</th>
          <th scope="col">New line</th>
          <th scope="col">Code</th>
        </tr>
      </thead>
      {file.hunks.map((hunk) => (
        <tbody key={hunk.header}>
          <HunkHeader header={hunk.header} columns={3} />
          {hunk.lines.map((line, index) => (
            <tr key={index}>
              <NumberCell value={line.oldNumber} kind={line.kind} />
              <NumberCell value={line.newNumber} kind={line.kind} />
              <CodeCell line={line} />
            </tr>
          ))}
        </tbody>
      ))}
    </table>
  );
}

function LayoutToggle({
  value,
  onChange,
}: {
  value: DiffLayout;
  onChange: (layout: DiffLayout) => void;
}) {
  return (
    <div role="group" aria-label="Diff layout" className="flex rounded-md border bg-muted p-0.5">
      {layouts.map(({ layout, label }) => (
        <button
          key={layout}
          type="button"
          aria-pressed={value === layout}
          onClick={() => onChange(layout)}
          className="h-8 cursor-pointer rounded-sm border border-transparent px-2.5 text-[13px] text-muted-foreground hover:text-foreground aria-pressed:border-border aria-pressed:bg-card aria-pressed:font-medium aria-pressed:text-foreground sm:h-7"
        >
          {label}
        </button>
      ))}
    </div>
  );
}

function CopyDiffButton({ diff }: { diff: string }) {
  const [result, setResult] = useState<"copied" | "failed" | null>(null);

  useEffect(() => {
    if (!result) return;
    const timer = setTimeout(() => setResult(null), 2500);
    return () => clearTimeout(timer);
  }, [result]);

  const label = result === "copied" ? "Copied" : result === "failed" ? "Copy failed" : "Copy diff";
  return (
    <>
      <Button
        variant="outline"
        className="h-9 min-w-28 px-3 text-[13px] sm:h-8"
        onClick={async () => setResult((await copyText(diff)) ? "copied" : "failed")}
      >
        {result === "copied" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        {label}
      </Button>
      <span role="status" className="sr-only">
        {result === "copied" && "Diff copied to clipboard"}
        {result === "failed" && "The diff could not be copied"}
      </span>
    </>
  );
}

export function DiffPanel({ patch }: { patch: Patch }) {
  const files = useMemo(() => parseUnifiedDiff(patch.unifiedDiff), [patch.unifiedDiff]);
  const isWide = useMediaQuery("(min-width: 1280px)", true);
  // A choice applies only to the width it was made at, so a narrow screen always starts unified.
  const [choice, setChoice] = useState<{ isWide: boolean; layout: DiffLayout } | null>(null);
  const chosen = choice?.isWide === isWide ? choice.layout : null;
  const layout = chosen ?? (isWide ? "split" : "unified");

  if (files.length === 0) {
    return <p className="p-5 text-sm text-muted-foreground">No file changes can be displayed.</p>;
  }

  return files.map((file, index) => (
    <section key={file.path} aria-label={file.path} className={index > 0 ? "border-t" : ""}>
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b px-3 py-2 sm:px-4">
        <h2 className="min-w-0 break-all font-mono text-[13px] font-medium">{file.path}</h2>
        <p className="flex gap-2 font-mono text-[13px]">
          <span className="text-diff-added-foreground">
            +{file.added}
            <span className="sr-only"> lines added</span>
          </span>
          <span className="text-diff-removed-foreground">
            −{file.removed}
            <span className="sr-only"> lines removed</span>
          </span>
        </p>
        {index === 0 && (
          <div className="flex w-full items-center justify-between gap-2 sm:ml-auto sm:w-auto">
            <LayoutToggle value={layout} onChange={(next) => setChoice({ isWide, layout: next })} />
            <CopyDiffButton diff={patch.unifiedDiff} />
          </div>
        )}
      </header>
      {chosen ? (
        layout === "split" ? (
          <div
            role="region"
            aria-label="Split diff, scrolls sideways"
            tabIndex={isWide ? undefined : 0}
            className="relative overflow-x-auto"
          >
            <div className="min-w-[760px]">
              <SplitDiff file={file} />
            </div>
          </div>
        ) : (
          <UnifiedDiff file={file} />
        )
      ) : (
        // CSS picks the default layout, so the server-rendered page is right at every width.
        <>
          <div className="hidden xl:block">
            <SplitDiff file={file} />
          </div>
          <div className="xl:hidden">
            <UnifiedDiff file={file} />
          </div>
        </>
      )}
    </section>
  ));
}
