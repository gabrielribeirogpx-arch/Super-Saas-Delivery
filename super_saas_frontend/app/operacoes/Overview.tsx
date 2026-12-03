"use client";

import {
  Activity, ArrowRight, Bell, CircleCheck, CircleX, Clock, CreditCard, Database, Headset, Layers3,
  Monitor, Plug, Store, TrendingUp, TriangleAlert, Wallet, type LucideIcon,
} from "lucide-react";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Card } from "@/components/ui/card";
import { OperationsSkeleton } from "./OperationsUI";
import { flowLabels, HealthBadge, type MenuProbe, type ServiceHealth } from "./ServiceHealth";

export type Workspace = "overview" | "stores" | "commercial" | "finance" | "cases" | "integrations" | "monitoring" | "reports" | "team";
export type CommercialFilter = "" | "active" | "trialing" | "past_due" | "canceled" | "inactive" | "expired" | "trial_ending";
export type OverviewData = {
  operator: { name: string; role: string };
  checked_at: string;
  service_health?: ServiceHealth;
  menu_probe?: MenuProbe | null;
  stores: { total: number; active: number; inactive: number; new_this_month: number };
  subscriptions: { active: number; trial: number; past_due: number; trial_ending: number };
  delinquency_rate: number | null;
  cancellations: number;
  support: Record<string, number>;
  open_cases: number;
  pending_food99: number;
  registrations: { month: string; count: number }[];
  activities: { kind: string; title: string; at: string; store_id: number }[];
};

const formatNumber = new Intl.NumberFormat("pt-BR");
const formatPercent = new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 1 });
const monthName = new Intl.DateTimeFormat("pt-BR", { month: "short", timeZone: "UTC" });
const monthFull = new Intl.DateTimeFormat("pt-BR", { month: "long", year: "numeric", timeZone: "UTC" });

export function operationTime(value: string, dateOnly = false) {
  const timestamp = /Z$|[+-]\d{2}:?\d{2}$/.test(value) ? value : value + "Z";
  return new Date(timestamp).toLocaleString("pt-BR", {
    day: "2-digit", month: "short", ...(dateOnly ? { year: "numeric" } : { hour: "2-digit", minute: "2-digit" }),
    timeZone: "America/Sao_Paulo",
  });
}

function Metric({ icon: Icon, label, value, detail, onClick, tone = "red" }: {
  icon: LucideIcon; label: string; value: string | number; detail?: string; onClick?: () => void;
  tone?: "red" | "green" | "slate";
}) {
  const className = "flex w-full min-w-0 items-start gap-3 rounded-[16px] border border-slate-200/80 bg-white p-4 text-left shadow-[0_2px_5px_rgba(15,23,42,.035)]";
  const content = <>
    <span className={`grid size-10 shrink-0 place-items-center rounded-xl ${tone === "green" ? "bg-emerald-50 text-emerald-700" : tone === "slate" ? "bg-slate-100 text-slate-600" : "bg-red-50 text-red-700"}`}>
      <Icon className="size-5" aria-hidden="true" />
    </span>
    <span className="min-w-0 flex-1">
      <span className="block text-sm font-semibold text-slate-700">{label}</span>
      <span className="mt-1 block text-2xl font-bold tracking-tight text-slate-950 tabular-nums">{typeof value === "number" ? formatNumber.format(value) : value}</span>
      {detail && <span className="mt-1 block text-xs text-slate-600">{detail}</span>}
    </span>
    {onClick && <ArrowRight className="mt-0.5 size-4 shrink-0 text-slate-500" aria-hidden="true" />}
  </>;
  return onClick
    ? <button type="button" className={`${className} transition-colors hover:border-red-200 hover:bg-red-50/30 focus-visible:outline-red-600`} onClick={onClick}>{content}</button>
    : <div className={className}>{content}</div>;
}

export function Panel({ icon: Icon, title, children }: {
  icon: LucideIcon; title: string; children: React.ReactNode;
}) {
  return <Card className="min-w-0 rounded-[16px] border-slate-200/80 p-4 shadow-[0_2px_5px_rgba(15,23,42,.035)] sm:p-5">
    <h2 className="mb-4 flex items-center gap-2.5 text-base font-bold"><Icon className="size-5 shrink-0 text-red-700" aria-hidden="true" />{title}</h2>
    {children}
  </Card>;
}

export function RegistrationChart({ data }: { data: OverviewData["registrations"] }) {
  return <Panel icon={TrendingUp} title="Evolução da base de clientes">
    <p className="mb-3 text-sm text-slate-600">Novas lojas cadastradas por mês</p>
    {data.some((row) => row.count > 0) ? (
      <div className="h-56 min-w-0" role="img" aria-label="Gráfico de novas lojas cadastradas nos últimos 12 meses">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -20 }}>
            <defs><linearGradient id="registrations-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#dc2626" stopOpacity={0.27}/><stop offset="100%" stopColor="#dc2626" stopOpacity={0.03}/></linearGradient></defs>
            <CartesianGrid vertical={false} stroke="#e2e8f0" />
            <XAxis dataKey="month" minTickGap={12} stroke="#64748b" fontSize={11} tickLine={false}
              tickFormatter={(value) => monthName.format(new Date(`${value}-01T00:00:00Z`)).replace(".", "")} />
            <YAxis allowDecimals={false} stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} />
            <Tooltip labelFormatter={(value) => monthFull.format(new Date(`${value}-01T00:00:00Z`))}
              formatter={(value) => [formatNumber.format(Number(value)), "Novas lojas"]} />
            <Area type="linear" dataKey="count" stroke="#dc2626" strokeWidth={2.5} fill="url(#registrations-fill)" dot={{ r: 3, strokeWidth: 2, fill: "#fff" }} isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    ) : <div className="grid min-h-48 place-items-center rounded-xl bg-slate-50 p-4 text-center text-sm text-slate-600">Nenhuma loja cadastrada neste período.</div>}
    <details className="mt-2 text-xs text-slate-600">
      <summary className="cursor-pointer font-medium">Ver dados do gráfico</summary>
      <dl className="mt-2 grid grid-cols-2 gap-1">
        {data.map(({ month, count }) => <div key={month} className="flex justify-between gap-2"><dt>{monthFull.format(new Date(`${month}-01T00:00:00Z`))}</dt><dd>{count}</dd></div>)}
      </dl>
    </details>
  </Panel>;
}

export function RevenuePanel() {
  return <Panel icon={Wallet} title="Receita recorrente mensal">
    <div className="grid min-h-48 place-content-center gap-2 rounded-xl border border-dashed border-slate-200 bg-slate-50 p-5 text-center">
      <Wallet className="mx-auto size-7 text-slate-500" aria-hidden="true" />
      <p className="text-sm font-semibold">Histórico de MRR indisponível</p>
      <p className="text-xs leading-relaxed text-slate-600">O cálculo depende do valor e do ciclo de cada contrato.</p>
    </div>
  </Panel>;
}

function HealthRow({ label, icon: Icon, children }: {
  label: string; icon: LucideIcon; children: React.ReactNode;
}) {
  return <li className="grid grid-cols-[minmax(0,1fr)_minmax(0,44%)] items-center gap-2 py-2.5 text-sm">
    <span className="flex min-w-0 items-center gap-2">
      <Icon className="size-4 shrink-0 text-slate-500" aria-hidden="true" />
      <span className="min-w-0 break-words leading-snug">{label}</span>
    </span>
    <span className="max-w-full justify-self-end text-center leading-tight [&>span]:block [&>span]:break-words">{children}</span>
  </li>;
}

export function HealthPanel({ checkedAt, flows, probe }: {
  checkedAt?: string; flows?: ServiceHealth; probe?: MenuProbe | null;
}) {
  const services = [
    { label: "API administrativa", icon: Activity, checked: !!checkedAt },
    { label: "Banco de dados", icon: Database, checked: !!checkedAt },
    ...(!flows ? [{ label: "PDV e cardápio digital", icon: Monitor, checked: false }] : []),
    { label: "iFood e 99Food", icon: Plug, checked: false },
    { label: "Entregas e processos em segundo plano", icon: Clock, checked: false },
  ];
  return <Panel icon={Activity} title="Saúde da plataforma">
    <ul className="divide-y divide-slate-100">
      {flows && (Object.keys(flowLabels) as (keyof ServiceHealth)[]).map((flow) => (
        <HealthRow key={flow} label={flowLabels[flow]} icon={Monitor}>
          <HealthBadge status={flows[flow].status} />
        </HealthRow>
      ))}
      {probe && <HealthRow label="Cardápio de teste" icon={Clock}>
        <HealthBadge status={probe.status} />
      </HealthRow>}
      {services.map(({ label, icon, checked }) => (
        <HealthRow key={label} label={label} icon={icon}>
          <span className={`rounded-full px-2 py-1 text-xs font-semibold ${checked ? "bg-emerald-50 text-emerald-800" : "bg-slate-100 text-slate-600"}`}>{checked ? "Resposta verificada" : "Não monitorado"}</span>
        </HealthRow>
      ))}
    </ul>
    {checkedAt && <p className="mt-3 text-xs text-slate-600">Resposta da Central em {operationTime(checkedAt)}.</p>}
  </Panel>;
}

const supportLabels: [string, string, string][] = [
  ["open", "Abertos", "bg-sky-500"], ["in_progress", "Em atendimento", "bg-indigo-500"],
  ["waiting_customer", "Aguardando cliente", "bg-amber-500"], ["waiting_partner", "Aguardando parceiro", "bg-orange-500"],
  ["resolved", "Resolvidos", "bg-emerald-500"],
];

const activityLabels: Record<string, string> = {
  store: "Nova loja cadastrada", case: "Chamado aberto",
  "subscription.activated": "Assinatura ativada", "subscription.renewed": "Assinatura renovada",
  "subscription.plan_changed": "Plano alterado", "subscription.canceled": "Assinatura cancelada",
};

export function Overview({ data, navigate, openStore }: {
  data: OverviewData;
  navigate: (workspace: Workspace, filter?: CommercialFilter | "store_active" | "store_inactive") => void;
  openStore: (id: number) => void;
}) {
  const alerts = [
    { count: data.subscriptions.past_due, label: "Assinaturas em atraso", icon: CreditCard, style: "bg-red-50 text-red-800", action: () => navigate("commercial", "past_due") },
    { count: data.pending_food99, label: "Pendências da 99Food em teste", icon: TriangleAlert, style: "bg-amber-50 text-amber-900", action: () => navigate("integrations") },
    { count: data.subscriptions.trial_ending, label: "Testes vencendo em 7 dias", icon: Clock, style: "bg-sky-50 text-sky-800", action: () => navigate("commercial", "trial_ending") },
  ].filter(({ count }) => count > 0);

  return <div className="space-y-4">
    <div className="grid gap-3 grid-cols-[repeat(auto-fit,minmax(min(100%,max(13.5rem,calc(25%_-_0.5625rem))),1fr))]">
      <Metric icon={Store} label="Lojas (total)" value={data.stores.total} detail={`${formatNumber.format(data.stores.new_this_month)} cadastradas neste mês`} onClick={() => navigate("stores")} />
      <Metric icon={CircleCheck} label="Lojas ativas" value={data.stores.active} tone="green" onClick={() => navigate("stores", "store_active")} />
      <Metric icon={Clock} label="Em período de teste" value={data.subscriptions.trial} onClick={() => navigate("commercial", "trialing")} />
      <Metric icon={CircleX} label="Lojas inativas" value={data.stores.inactive} onClick={() => navigate("stores", "store_inactive")} />
      <Metric icon={Wallet} label="Receita recorrente (MRR)" value="—" detail="Valor contratual indisponível" tone="slate" onClick={() => navigate("finance")} />
      <Metric icon={Layers3} label="Assinaturas vigentes" value={data.subscriptions.active} onClick={() => navigate("commercial", "active")} />
      <Metric icon={TriangleAlert} label="Inadimplência" value={data.delinquency_rate === null ? "—" : formatPercent.format(data.delinquency_rate)} detail={`${data.subscriptions.past_due} assinaturas em atraso`} onClick={() => navigate("commercial", "past_due")} />
      <Metric icon={CircleX} label="Cancelamentos no mês" value={data.cancellations} detail="Eventos registrados neste mês" />
    </div>
    <div className="grid gap-4 grid-cols-[repeat(auto-fit,minmax(min(100%,17rem),1fr))]">
      <RegistrationChart data={data.registrations} />
      <RevenuePanel />
      <HealthPanel checkedAt={data.checked_at} flows={data.service_health} probe={data.menu_probe} />
    </div>
    <div className="grid items-start gap-4 grid-cols-[repeat(auto-fit,minmax(min(100%,17rem),1fr))]">
      <Panel icon={Headset} title="Chamados">
        <p className="mb-3 text-sm text-slate-600"><strong className="mr-1 text-2xl text-slate-950">{formatNumber.format(Object.values(data.support).reduce((sum, count) => sum + count, 0))}</strong> abertos neste mês</p>
        <ul className="divide-y divide-slate-100">
          {supportLabels.map(([status, label, color]) => <li className="flex items-center gap-2 py-2 text-sm" key={status}>
            <span className={`size-2 shrink-0 rounded-full ${color}`} aria-hidden="true" />{label}<strong className="ml-auto">{data.support[status] ?? 0}</strong>
          </li>)}
        </ul>
        <button type="button" onClick={() => navigate("cases")} className="mt-3 inline-flex items-center gap-2 rounded-lg border px-3 py-2 text-sm font-semibold hover:bg-slate-50">Ver chamados <ArrowRight className="size-4" aria-hidden="true" /></button>
      </Panel>
      <Panel icon={Bell} title="Alertas e pendências">
        {alerts.length ? <ul className="space-y-2">{alerts.map(({ count, icon: Icon, label, style, action }) => <li key={label}>
          <button type="button" onClick={action} className={`flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm font-semibold hover:brightness-95 ${style}`}>
            <Icon className="size-5 shrink-0" aria-hidden="true" /> <span className="flex-1">{formatNumber.format(count)} · {label}</span><ArrowRight className="size-4 shrink-0" aria-hidden="true" />
          </button>
        </li>)}</ul> : <p className="rounded-xl bg-slate-50 p-4 text-sm text-slate-600">Nenhum alerta nas fontes consultadas.</p>}
      </Panel>
      <Panel icon={Layers3} title="Atividades recentes">
        {data.activities.length ? <ul className="divide-y divide-slate-100">{data.activities.map((item, index) => <li key={index}>
          <button type="button" className="flex w-full items-center justify-between gap-2 rounded-lg px-1 py-2.5 text-left hover:bg-slate-50"
            onClick={() => item.kind === "case" ? navigate("cases") : openStore(item.store_id)}>
            <span className="min-w-0 break-words text-sm"><strong className="block">{activityLabels[item.kind]}</strong><span className="text-slate-600">{item.title}</span></span>
            <span className="shrink-0 text-right text-xs text-slate-600">{operationTime(item.at)}</span>
          </button>
        </li>)}</ul> : <p className="text-sm text-slate-600">Nenhuma atividade registrada.</p>}
      </Panel>
    </div>
  </div>;
}

export function OverviewSkeleton() {
  return <div className="grid gap-3 grid-cols-[repeat(auto-fit,minmax(min(100%,max(13.5rem,calc(25%_-_0.5625rem))),1fr))]">
    {Array.from({ length: 8 }, (_, index) => <Card className="rounded-[16px] p-3" key={index}><OperationsSkeleton label={index === 0 ? "Carregando visão geral" : ""} /></Card>)}
  </div>;
}
