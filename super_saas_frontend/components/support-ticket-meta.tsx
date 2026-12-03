"use client";

import { useEffect, useState } from "react";
import { Clock3, Hash } from "lucide-react";

import { cn } from "@/lib/utils";

export type SupportTiming = {
  id: number;
  created_at?: string | null;
  first_response_at?: string | null;
  first_resolution_at?: string | null;
};

function supportProtocol(id: number) {
  return `FZ-${String(id).padStart(6, "0")}`;
}

function parseDate(value?: string | null) {
  return value ? Date.parse(/Z$|[+-]\d{2}:?\d{2}$/.test(value) ? value : value + "Z") : NaN;
}

export function SupportTicketMeta({ ticket, compact = false, className }: {
  ticket: SupportTiming; compact?: boolean; className?: string;
}) {
  const created = parseDate(ticket.created_at);
  const responded = parseDate(ticket.first_response_at);
  const resolved = parseDate(ticket.first_resolution_at);
  const end = Math.min(responded || Infinity, resolved || Infinity);
  const waiting = !Number.isFinite(end);
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    if (!waiting || !Number.isFinite(created)) return;
    const timer = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, [waiting, created]);

  const minutes = Math.max(0, Math.floor(((waiting ? now : end) - created) / 60_000));
  const duration = minutes === 0 ? "Menos de 1 min" : [
    minutes >= 1440 && `${Math.floor(minutes / 1440)}d`,
    minutes >= 60 && `${Math.floor(minutes / 60) % 24}h`,
    `${minutes % 60} min`,
  ].filter(Boolean).join(" ");
  const label = waiting ? "Aguardando primeira resposta" : responded <= end ? "Primeira resposta em" : "Encerrado em";

  return (
    <span className={cn(compact ? "grid gap-1.5 text-xs" : "grid gap-2 text-sm sm:grid-cols-2", className)}>
      <span className={compact ? "flex flex-wrap items-center gap-x-1.5 text-slate-600" : "grid gap-1 rounded-xl border border-slate-200 bg-white p-3"}>
        <span className="inline-flex items-center gap-1.5 text-slate-600"><Hash className="size-3.5 shrink-0" aria-hidden="true" />Protocolo</span>
        <span className="font-semibold tabular-nums text-slate-900">{supportProtocol(ticket.id)}</span>
      </span>
      {Number.isFinite(created) && <span className={compact ? "flex flex-wrap items-center gap-x-1.5 text-slate-600" : "grid gap-1 rounded-xl border border-slate-200 bg-white p-3"}>
        <span className="inline-flex items-center gap-1.5 text-slate-600"><Clock3 className="size-3.5 shrink-0" aria-hidden="true" />{label}</span>
        <span className="font-semibold tabular-nums text-slate-900">{duration}</span>
      </span>}
    </span>
  );
}
