import * as TabsPrimitive from "@radix-ui/react-tabs";

import type { RetrievedFile } from "@/lib/pathguard/types";
import { PythonSource } from "./code";

export function FilesPanel({ files }: { files: RetrievedFile[] }) {
  return (
    <TabsPrimitive.Root
      defaultValue={files[0]?.path ?? ""}
      orientation="vertical"
      className="grid h-full grid-cols-[minmax(0,1fr)] md:grid-cols-[13rem_minmax(0,1fr)]"
    >
      <TabsPrimitive.List
        aria-label="Retrieved files"
        className="flex flex-col gap-0.5 border-b p-2 md:border-b-0 md:border-r"
      >
        {files.map((file) => (
          <TabsPrimitive.Trigger
            key={file.path}
            value={file.path}
            className="min-h-9 cursor-pointer break-all rounded-sm px-2.5 text-left font-mono text-[13px] text-muted-foreground transition-colors hover:text-foreground data-[state=active]:bg-secondary data-[state=active]:text-foreground"
          >
            {file.path}
          </TabsPrimitive.Trigger>
        ))}
      </TabsPrimitive.List>
      {files.map((file) => (
        <TabsPrimitive.Content key={file.path} value={file.path} className="min-w-0">
          <p className="border-b px-4 py-3 text-sm leading-5 text-muted-foreground">
            {file.reason}
          </p>
          <PythonSource source={file.source} label={`Source of ${file.path}`} />
        </TabsPrimitive.Content>
      ))}
    </TabsPrimitive.Root>
  );
}
