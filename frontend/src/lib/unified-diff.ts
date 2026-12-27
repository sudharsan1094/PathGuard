export type DiffLineKind = "context" | "added" | "removed";

export interface DiffLine {
  kind: DiffLineKind;
  text: string;
  oldNumber: number | null;
  newNumber: number | null;
}

export interface DiffHunk {
  header: string;
  lines: DiffLine[];
}

export interface DiffFile {
  path: string;
  hunks: DiffHunk[];
  added: number;
  removed: number;
}

/** One row of the split view. A null side has no matching line. */
export interface SplitRow {
  left: DiffLine | null;
  right: DiffLine | null;
}

const HUNK_HEADER = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/;

function stripPrefix(path: string): string {
  return path.split("\t")[0]!.replace(/^[ab]\//, "");
}

/** Parses a standard unified diff, such as the output of `git diff`. */
export function parseUnifiedDiff(diff: string): DiffFile[] {
  const files: DiffFile[] = [];
  let file: DiffFile | null = null;
  let hunk: DiffHunk | null = null;
  let oldPath = "";
  let oldNumber = 0;
  let newNumber = 0;
  // Counting the lines left in a hunk keeps "--- x" inside a hunk from reading as a file header.
  let oldLeft = 0;
  let newLeft = 0;

  for (const input of diff.split("\n")) {
    const raw = input.endsWith("\r") ? input.slice(0, -1) : input;
    if (file && hunk && (oldLeft > 0 || newLeft > 0)) {
      const sign = raw[0];
      const text = raw.slice(1);
      if (sign === "+") {
        hunk.lines.push({ kind: "added", text, oldNumber: null, newNumber: newNumber++ });
        file.added++;
        newLeft--;
      } else if (sign === "-") {
        hunk.lines.push({ kind: "removed", text, oldNumber: oldNumber++, newNumber: null });
        file.removed++;
        oldLeft--;
      } else if (sign === " " || sign === undefined) {
        hunk.lines.push({
          kind: "context",
          text,
          oldNumber: oldNumber++,
          newNumber: newNumber++,
        });
        oldLeft--;
        newLeft--;
      }
      continue;
    }

    if (raw.startsWith("--- ")) {
      oldPath = stripPrefix(raw.slice(4));
      continue;
    }
    if (raw.startsWith("+++ ")) {
      const newPath = stripPrefix(raw.slice(4));
      file = {
        path: newPath === "/dev/null" ? oldPath : newPath,
        hunks: [],
        added: 0,
        removed: 0,
      };
      files.push(file);
      hunk = null;
      continue;
    }

    const match = HUNK_HEADER.exec(raw);
    if (match && file) {
      oldNumber = Number(match[1]);
      oldLeft = Number(match[2] ?? 1);
      newNumber = Number(match[3]);
      newLeft = Number(match[4] ?? 1);
      hunk = { header: raw, lines: [] };
      file.hunks.push(hunk);
    }
  }

  return files;
}

/** Pairs each run of removed lines with the added lines that follow it. */
export function toSplitRows(lines: DiffLine[]): SplitRow[] {
  const rows: SplitRow[] = [];
  let removed: DiffLine[] = [];
  let added: DiffLine[] = [];

  const flush = () => {
    for (let i = 0; i < Math.max(removed.length, added.length); i++) {
      rows.push({ left: removed[i] ?? null, right: added[i] ?? null });
    }
    removed = [];
    added = [];
  };

  for (const line of lines) {
    if (line.kind === "removed") {
      if (added.length > 0) flush();
      removed.push(line);
    } else if (line.kind === "added") {
      added.push(line);
    } else {
      flush();
      rows.push({ left: line, right: line });
    }
  }
  flush();
  return rows;
}
