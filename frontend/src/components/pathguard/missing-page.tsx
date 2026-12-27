import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { PageFrame } from "./page-frame";

export function MissingPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <PageFrame breadcrumbs={[{ label: "Not found" }]}>
      <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">{title}</h1>
      <p className="mb-5 mt-1.5 text-sm text-muted-foreground">{children}</p>
      <Button asChild variant="outline">
        <Link to="/jobs">View repair jobs</Link>
      </Button>
    </PageFrame>
  );
}
