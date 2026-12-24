/** PathGuard mark: a guard plate with a path stepping through it. Matches public/favicon.svg. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} aria-hidden="true">
      <path className="fill-primary" d="M2 2h20v13l-10 7-10-7z" />
      <path
        className="fill-none stroke-primary-foreground"
        strokeWidth="2"
        d="M7.5 15.5v-4.75h9V6"
      />
    </svg>
  );
}
