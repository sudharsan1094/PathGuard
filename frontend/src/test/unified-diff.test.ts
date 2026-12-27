import { describe, expect, it } from "vitest";

import { demoJobs, DEMO_JOB_ID } from "@/lib/pathguard/fixtures";
import { parseUnifiedDiff, toSplitRows } from "@/lib/unified-diff";

const job = demoJobs.find((candidate) => candidate.id === DEMO_JOB_ID)!;

describe("demo patch", () => {
  it("guards the title assignment in taskflow/tasks.py", () => {
    const [file] = parseUnifiedDiff(job.patch!.unifiedDiff);
    const lines = file!.hunks.flatMap((hunk) => hunk.lines);

    expect(file!.path).toBe("taskflow/tasks.py");
    expect(lines.filter((line) => line.kind === "removed").map((line) => line.text)).toEqual([
      "    task.title = update.title",
    ]);
    expect(lines.filter((line) => line.kind === "added").map((line) => line.text)).toEqual([
      "    if update.title is not None:",
      "        task.title = update.title",
    ]);
  });

  it("numbers its lines to match the retrieved source file", () => {
    const [file] = parseUnifiedDiff(job.patch!.unifiedDiff);
    const source = job.retrievedFiles
      .find((entry) => entry.path === file!.path)!
      .source.replace(/\r\n/g, "\n")
      .split("\n");
    const oldLines = file!.hunks.flatMap((h) => h.lines).filter((line) => line.oldNumber !== null);

    expect(oldLines.length).toBeGreaterThan(0);
    for (const line of oldLines) expect(line.text).toBe(source[line.oldNumber! - 1]);
  });
});

describe("parseUnifiedDiff", () => {
  it("keeps removed lines that look like a file header", () => {
    const [file] = parseUnifiedDiff(
      "--- a/q.sql\n+++ b/q.sql\n@@ -1,2 +1 @@\n--- note\n select 1;\n",
    );
    expect(file!.hunks[0]!.lines.map((line) => [line.kind, line.text])).toEqual([
      ["removed", "-- note"],
      ["context", "select 1;"],
    ]);
  });

  it("returns no files for an empty diff", () => {
    expect(parseUnifiedDiff("")).toEqual([]);
  });
});

describe("toSplitRows", () => {
  it("pairs replaced lines and leaves the shorter side empty", () => {
    const [file] = parseUnifiedDiff(job.patch!.unifiedDiff);
    const changed = toSplitRows(file!.hunks[0]!.lines).filter((row) => row.left !== row.right);

    expect(changed.map((row) => [row.left?.text ?? null, row.right?.text ?? null])).toEqual([
      ["    task.title = update.title", "    if update.title is not None:"],
      [null, "        task.title = update.title"],
    ]);
  });
});
