import { Inbox, type LucideIcon } from "lucide-react";

export function OperationsHeading({ icon: Icon, title }: { icon: LucideIcon; title: string }) {
  return <h2 className="flex items-center gap-3 text-lg font-semibold text-slate-950">
    <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-red-50 text-red-700"><Icon className="size-5" aria-hidden="true" /></span>
    {title}
  </h2>;
}

export function OperationsSkeleton({ label }: { label: string }) {
  return <div role="status" className="space-y-2">
    <span className="sr-only">{label}</span>
    {[1, 2, 3].map((row) => <div key={row} aria-hidden="true" className="flex items-center gap-3 rounded-xl border border-slate-100 p-3 motion-safe:animate-pulse">
      <div className="size-9 shrink-0 rounded-lg bg-slate-100" />
      <div className="flex-1 space-y-2"><div className="h-3 w-1/3 rounded bg-slate-200" /><div className="h-2 w-1/5 rounded bg-slate-100" /></div>
    </div>)}
  </div>;
}

export function OperationsEmpty({ children }: { children: string }) {
  return <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-slate-200 bg-slate-50/60 px-4 py-8 text-center text-sm font-medium text-slate-700">
    <Inbox className="size-6 text-slate-500" aria-hidden="true" />
    <p>{children}</p>
  </div>;
}
