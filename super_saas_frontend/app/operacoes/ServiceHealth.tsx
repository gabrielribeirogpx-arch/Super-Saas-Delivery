import { Activity } from "lucide-react";

import { Card, CardContent, CardHeader } from "@/components/ui/card";

import { OperationsHeading } from "./OperationsUI";

export const flowLabels = {
  pdv: "PDV · Registro de pedidos",
  menu: "Cardápio digital",
  checkout: "Checkout do cardápio",
} as const;

const states = {
  operational: ["Operacional", "bg-emerald-50 text-emerald-800"],
  unstable: ["Instável", "bg-amber-50 text-amber-800"],
  failure: ["Falha detectada", "bg-red-50 text-red-800"],
  idle: ["Sem atividade recente", "bg-slate-100 text-slate-600"],
  observing: ["Coletando sinais", "bg-slate-100 text-slate-600"],
  waiting: ["Aguardando checagem", "bg-slate-100 text-slate-600"],
} as const;

type FlowName = keyof typeof flowLabels;
type HealthStatus = keyof typeof states;
type FlowHealth = {
  status: HealthStatus;
  successes: number;
  errors: number;
  average_ms: number | null;
  last_success_at: string | null;
  last_failure: { at: string; code: number; reference: string | null } | null;
};
export type ServiceHealth = Record<FlowName, FlowHealth>;
export type MenuProbe = { status: HealthStatus; checked_at: string | null };

export function HealthBadge({ status }: { status: HealthStatus }) {
  const [label, color] = states[status];
  return <span className={`shrink-0 rounded-full px-2 py-1 text-xs font-semibold ${color}`}>{label}</span>;
}

const time = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo",
});

export function StoreServiceHealth({ flows }: { flows: ServiceHealth }) {
  return <Card className="rounded-2xl">
    <CardHeader><OperationsHeading icon={Activity} title="Diagnóstico do PDV e cardápio" /></CardHeader>
    <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {(Object.keys(flowLabels) as FlowName[]).map((key) => {
        const flow = flows[key];
        return <section key={key} className="min-w-0 space-y-2 rounded-xl border p-3 text-sm">
          <h3 className="font-semibold">{flowLabels[key]}</h3>
          <HealthBadge status={flow.status} />
          <p className="text-slate-600">Últimos 15 min · {flow.successes} sucessos · {flow.errors} falhas da API</p>
          {flow.average_ms !== null && <p className="text-slate-600">Tempo médio: {Math.round(flow.average_ms)} ms</p>}
          {flow.last_success_at && <p>Último sucesso em {time.format(new Date(flow.last_success_at))}</p>}
          {flow.last_failure && <div>
            <p>Última falha em {time.format(new Date(flow.last_failure.at))} · HTTP {flow.last_failure.code}</p>
            {flow.last_failure.reference && <p className="break-all text-xs text-slate-600">Referência {flow.last_failure.reference}</p>}
          </div>}
        </section>;
      })}
      <p className="text-xs text-slate-500 sm:col-span-full">Sinais recentes do servidor. O histórico é reiniciado em um novo deploy.</p>
    </CardContent>
  </Card>;
}
