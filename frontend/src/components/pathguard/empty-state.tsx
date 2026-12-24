import type { ReactNode } from "react";

export function EmptyState({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex min-h-64 flex-col items-start justify-center px-5 py-10 sm:px-10">
      <h2 className="text-base font-semibold">{title}</h2>
      <p className="mt-1.5 max-w-prose text-sm leading-6 text-muted-foreground">{children}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
