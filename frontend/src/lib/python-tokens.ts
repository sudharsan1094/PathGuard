export type PythonTokenKind = "keyword" | "string" | "comment" | "plain";

export interface PythonToken {
  kind: PythonTokenKind;
  text: string;
}

const TOKEN =
  /(?<comment>#.*$)|(?<string>"""[^]*?"""|'''[^]*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|(?<keyword>\b(?:and|as|assert|class|def|elif|else|except|finally|for|from|if|import|in|is|not|or|pass|raise|return|try|while|with|yield|None|True|False)\b)/g;

/** Splits one line of Python for light syntax colouring. Joining the parts returns the line. */
export function tokenizePython(line: string): PythonToken[] {
  const tokens: PythonToken[] = [];
  let end = 0;
  for (const match of line.matchAll(TOKEN)) {
    if (match.index > end) tokens.push({ kind: "plain", text: line.slice(end, match.index) });
    const groups = match.groups ?? {};
    const kind = groups["comment"] ? "comment" : groups["string"] ? "string" : "keyword";
    tokens.push({ kind, text: match[0] });
    end = match.index + match[0].length;
  }
  if (end < line.length) tokens.push({ kind: "plain", text: line.slice(end) });
  return tokens;
}
