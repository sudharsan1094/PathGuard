import { Link } from "@tanstack/react-router";
import { FolderGit2, Menu, Settings, Wrench } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { BrandMark } from "./brand-mark";

const links = [
  { to: "/repositories", label: "Repositories", icon: FolderGit2 },
  { to: "/jobs", label: "Repair jobs", icon: Wrench },
  { to: "/settings", label: "Settings", icon: Settings },
] as const;

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <nav aria-label="Main" className="flex flex-1 flex-col gap-1">
      {links.map(({ to, label, icon: Icon }) => (
        <Link
          key={to}
          to={to}
          {...(onNavigate ? { onClick: onNavigate } : {})}
          className="group flex min-h-10 items-center gap-3 rounded-md border-l-2 border-transparent px-3 text-sm text-sidebar-foreground transition-colors last:mt-auto hover:bg-sidebar-accent/60 data-[status=active]:border-l-primary data-[status=active]:bg-secondary data-[status=active]:font-medium"
        >
          <Icon
            aria-hidden="true"
            className="size-4 shrink-0 text-muted-foreground group-data-[status=active]:text-primary"
          />
          {label}
        </Link>
      ))}
    </nav>
  );
}

function Brand() {
  return (
    <span className="flex items-center gap-2.5 text-base font-semibold tracking-tight">
      <BrandMark className="size-6 shrink-0" />
      PathGuard
    </span>
  );
}

export function AppRail() {
  return (
    <aside className="sticky top-0 hidden h-dvh w-[16%] min-w-[200px] shrink-0 flex-col border-r bg-sidebar lg:flex">
      <div className="flex h-16 shrink-0 items-center px-5">
        <Brand />
      </div>
      <div className="flex flex-1 flex-col justify-between overflow-y-auto px-3 pb-5 pt-3">
        <NavLinks />
      </div>
    </aside>
  );
}

export function MobileMenu() {
  const [open, setOpen] = useState(false);
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger asChild>
        <Button variant="outline" className="h-10 px-3 lg:hidden">
          <Menu aria-hidden="true" />
          Menu
        </Button>
      </SheetTrigger>
      <SheetContent side="left" className="flex flex-col bg-sidebar p-0 sm:max-w-xs">
        <SheetTitle className="flex h-16 items-center px-5">
          <Brand />
        </SheetTitle>
        <SheetDescription className="sr-only">Main navigation</SheetDescription>
        <div className="flex flex-1 flex-col justify-between px-3 pb-5">
          <NavLinks onNavigate={() => setOpen(false)} />
        </div>
      </SheetContent>
    </Sheet>
  );
}
