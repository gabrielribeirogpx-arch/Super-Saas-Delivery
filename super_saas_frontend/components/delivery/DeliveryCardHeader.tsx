import type { ReactNode } from "react";
import { CardTitle } from "@/components/ui/card";

export function DeliveryCardHeader({ number, mode, status, tone, brand }: {
  number: number | string;
  mode: string;
  status: string;
  tone: string;
  brand?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0">
        <CardTitle className="break-all text-base font-bold tracking-tight text-slate-950">Pedido #{number}</CardTitle>
        <p className="mt-1 inline-flex rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">{mode}</p>
      </div>
      <div className="flex max-w-full items-center gap-2">
        <span className={`rounded-full px-2.5 py-1 text-xs font-bold leading-tight ${tone}`}>{status}</span>
        {brand}
      </div>
    </div>
  );
}
