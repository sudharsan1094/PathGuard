export function PageHeading({ title, detail }: { title: string; detail?: string }) {
  return (
    <div className="min-w-0">
      <h1 className="text-balance text-xl font-semibold leading-7 tracking-tight sm:text-2xl sm:leading-8">
        {title}
      </h1>
      {detail && <p className="mt-0.5 text-sm text-muted-foreground">{detail}</p>}
    </div>
  );
}
