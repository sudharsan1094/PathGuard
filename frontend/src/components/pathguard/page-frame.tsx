import { Link, type LinkProps } from "@tanstack/react-router";
import { Unplug } from "lucide-react";
import { Fragment, type ReactNode } from "react";

import { pathguard } from "@/lib/pathguard/client";
import { cn } from "@/lib/utils";
import { MobileMenu } from "./navigation";

export interface Crumb {
  label: string;
  /** Omit for the current page. */
  link?: Pick<LinkProps, "to" | "params">;
}

function Breadcrumbs({ items, className }: { items: Crumb[]; className?: string }) {
  return (
    <nav aria-label="Breadcrumb" className={cn("min-w-0", className)}>
      <ol className="flex min-w-0 items-center gap-2 text-sm">
        {items.map((item, index) => (
          <Fragment key={item.label}>
            {index > 0 && (
              <li aria-hidden="true" className="text-muted-foreground">
                /
              </li>
            )}
            <li className="min-w-0 truncate">
              {item.link ? (
                <Link
                  {...item.link}
                  className="rounded-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
                >
                  {item.label}
                </Link>
              ) : (
                <span aria-current="page">{item.label}</span>
              )}
            </li>
          </Fragment>
        ))}
      </ol>
    </nav>
  );
}

function DemoNotice() {
  const { dataSource, liveRepair } = pathguard.capabilities;
  if (dataSource !== "demo_fixture") return null;
  return (
    <div
      role="note"
      className="flex flex-col gap-x-6 gap-y-1 border-b bg-secondary px-4 py-2.5 text-[13px] leading-5 sm:flex-row sm:justify-between lg:px-8"
    >
      {dataSource === "demo_fixture" && (
        <p>
          <strong className="font-semibold">Demo fixture.</strong> A synthetic functional bug with
          bundled sample results.
        </p>
      )}
      {!liveRepair && (
        <p className="flex shrink-0 items-center gap-1.5 font-medium">
          <Unplug aria-hidden="true" className="size-3.5" />
          Live repair unavailable
        </p>
      )}
    </div>
  );
}

export function PageFrame({
  breadcrumbs,
  action,
  children,
}: {
  breadcrumbs: Crumb[];
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <>
      <header className="sticky top-0 z-20 flex min-h-16 flex-wrap items-center gap-2 border-b bg-card px-4 py-2 sm:gap-3 lg:px-8">
        <MobileMenu />
        <Breadcrumbs items={breadcrumbs} className="hidden lg:block" />
        {pathguard.capabilities.dataSource === "demo_fixture" && (
          <span className="rounded-sm border border-primary px-1.5 py-0.5 text-xs font-semibold text-primary">
            Demo
          </span>
        )}
        {action && <div className="ml-auto min-w-0 max-w-full">{action}</div>}
      </header>
      <DemoNotice />
      <main id="main" tabIndex={-1} className="px-4 pb-12 pt-5 outline-hidden lg:px-8 lg:pt-7">
        <Breadcrumbs items={breadcrumbs} className="mb-4 lg:hidden" />
        {children}
      </main>
    </>
  );
}
