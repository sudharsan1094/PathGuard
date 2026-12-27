import { Check, X } from "lucide-react";
import { Fragment } from "react";

import type { TestOutcome, TestReport, TestResult } from "@/lib/pathguard/types";
import { cn } from "@/lib/utils";
import { PythonSource } from "./code";

function Outcome({ outcome }: { outcome: TestOutcome }) {
  if (outcome === "not_run") return <span className="text-muted-foreground">Not run</span>;
  const passed = outcome === "passed";
  const Icon = passed ? Check : X;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1",
        passed ? "text-diff-added-foreground" : "text-diff-removed-foreground",
      )}
    >
      <Icon aria-hidden="true" strokeWidth={2.5} className="size-3.5" />
      {passed ? "Passed" : "Failed"}
    </span>
  );
}

function ResultsTable({ caption, results }: { caption: string; results: TestResult[] }) {
  return (
    <table className="w-full table-fixed text-left text-[13px]">
      <caption className="sr-only">{caption}</caption>
      <thead className="border-y bg-muted text-muted-foreground">
        <tr>
          <th scope="col" className="px-4 py-2 font-medium sm:px-5">
            Test
          </th>
          <th scope="col" className="w-20 py-2 font-medium sm:w-28">
            Before
          </th>
          <th scope="col" className="w-20 py-2 font-medium sm:w-28">
            After
          </th>
        </tr>
      </thead>
      <tbody className="divide-y">
        {results.map((result) => (
          <tr key={result.name}>
            <th
              scope="row"
              className="px-4 py-2.5 font-mono font-normal [overflow-wrap:anywhere] sm:px-5"
            >
              {result.name.split("_").map((word, index) => (
                <Fragment key={index}>
                  {index > 0 && (
                    <>
                      _<wbr />
                    </>
                  )}
                  {word}
                </Fragment>
              ))}
            </th>
            <td className="py-2.5 align-top">
              <Outcome outcome={result.before} />
            </td>
            <td className="py-2.5 align-top">
              <Outcome outcome={result.after} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function TestsPanel({ report }: { report: TestReport }) {
  const { reproduction, regressions } = report;
  return (
    <>
      <section aria-labelledby="reproduction-title">
        <div className="px-4 py-4 sm:px-5">
          <h2 id="reproduction-title" className="text-base font-semibold">
            Reproduction test
          </h2>
          <p className="mt-1 text-sm leading-6 text-muted-foreground">{reproduction.explanation}</p>
        </div>
        <ResultsTable caption="Reproduction test results" results={[reproduction.result]} />
        <p className="border-y bg-diff-removed px-4 py-2.5 font-mono text-xs leading-5 [overflow-wrap:anywhere] sm:px-5">
          <span className="font-sans font-medium">Before the patch: </span>
          {reproduction.baselineError}
        </p>
        <h3 className="px-4 pt-4 font-mono text-[13px] font-medium sm:px-5">{reproduction.path}</h3>
        <PythonSource source={reproduction.source} label={`Source of ${reproduction.path}`} />
      </section>
      <section aria-labelledby="regression-title" className="border-t">
        <div className="px-4 py-4 sm:px-5">
          <h2 id="regression-title" className="text-base font-semibold">
            Regression tests
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Existing tests in <span className="font-mono text-[13px]">{regressions.path}</span>
          </p>
        </div>
        <ResultsTable caption="Regression test results" results={regressions.results} />
      </section>
    </>
  );
}
