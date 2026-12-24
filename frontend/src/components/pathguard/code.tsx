import { tokenizePython, type PythonTokenKind } from "@/lib/python-tokens";

const tokenStyles: Record<PythonTokenKind, string | undefined> = {
  keyword: "text-primary",
  string: "text-code-string",
  comment: "text-muted-foreground",
  plain: undefined,
};

export function PythonLine({ text }: { text: string }) {
  // Wrapped lines hang past the code's own indent, so they never read as a dedent.
  const hang = `${text.length - text.trimStart().length + 2}ch`;
  return (
    <code
      className="block min-w-0 whitespace-pre-wrap [overflow-wrap:anywhere]"
      style={{ paddingLeft: hang, textIndent: `-${hang}` }}
    >
      {tokenizePython(text).map((token, index) => (
        <span key={index} className={tokenStyles[token.kind]}>
          {token.text}
        </span>
      ))}
    </code>
  );
}

export function PythonSource({ source, label }: { source: string; label: string }) {
  const lines = source.replace(/\n$/, "").split("\n");
  return (
    <ol aria-label={label} className="py-2 font-mono text-xs leading-[22px] sm:text-[13px]">
      {lines.map((line, index) => (
        <li key={index} className="grid grid-cols-[2.75rem_minmax(0,1fr)] pr-3">
          <span
            aria-hidden="true"
            className="select-none pr-3 text-right text-muted-foreground tabular-nums"
          >
            {index + 1}
          </span>
          <PythonLine text={line} />
        </li>
      ))}
    </ol>
  );
}
