"use client";

import { useQuery } from "@tanstack/react-query";
import { CreditCard, Layers3, Users } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api } from "@/lib/api";
import { PlatformTeamManagement } from "./PlatformTeamManagement";
import { OperationsEmpty, OperationsSkeleton } from "./OperationsUI";
import { operationTime, Panel, RevenuePanel, type CommercialFilter } from "./Overview";

const base = "/api/platform/operations";
const queryOptions = { retry: false, refetchOnWindowFocus: false, staleTime: 30_000 };
export const planStatuses: Record<string, string> = {
  active: "Vigente", trialing: "Em teste", past_due: "Em atraso", canceled: "Cancelada",
  inactive: "Inativa", expired: "Expirada", trial_ending: "Teste vencendo em até 7 dias",
};

function Pager({ pages, next, setPages }: { pages: number[]; next?: number | null; setPages: (value: number[]) => void }) {
  return <div className="mt-4 flex gap-2">
    {!!pages.length && <Button variant="outline" onClick={() => setPages(pages.slice(0, -1))}>Mais recentes</Button>}
    {next && <Button variant="outline" onClick={() => setPages([...pages, next])}>Mais antigos</Button>}
  </div>;
}

export function CommercialWorkspace({ filter, onFilter, openStore, browsePlan }: {
  filter: CommercialFilter; onFilter: (filter: CommercialFilter) => void; openStore: (id: number) => void;
  browsePlan: (code: string) => void;
}) {
  const [pages, setPages] = useState<number[]>([]);
  const cursor = pages.at(-1);
  const query = useQuery({
    ...queryOptions,
    queryKey: ["platform-operations", "commercial", filter, cursor],
    queryFn: () => {
      const params = new URLSearchParams();
      if (filter) params.set("status", filter);
      if (cursor) params.set("before", String(cursor));
      return api.get<{
        subscriptions: { id: number; tenant_id: number; store_name: string; status: string; plan_name: string; provider: string | null; current_period_end: string | null; trial_end: string | null }[];
        plans: { name: string; code: string; active: boolean }[];
        next_before: number | null;
      }>(`${base}/commercial?${params}`);
    },
  });
  return <div className="grid items-start gap-4 xl:grid-cols-[2fr_1fr]">
    <Panel icon={CreditCard} title="Assinaturas">
      <label className="mb-4 flex w-fit flex-col gap-1.5 text-sm font-medium">Situação
        <select value={filter} className="h-10 rounded-lg border bg-white px-3"
          onChange={(event) => { setPages([]); onFilter(event.target.value as CommercialFilter); }}>
          <option value="">Todas as assinaturas</option>
          {Object.entries(planStatuses).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      {query.isLoading && <OperationsSkeleton label="Carregando assinaturas" />}
      {query.isError && <p role="alert">Não foi possível carregar as assinaturas.</p>}
      {query.data?.subscriptions.length === 0 && <OperationsEmpty>Nenhuma assinatura encontrada.</OperationsEmpty>}
      {!!query.data?.subscriptions.length && <Table mobileCards>
        <TableHeader><TableRow><TableHead>Loja</TableHead><TableHead>Plano</TableHead><TableHead>Situação</TableHead><TableHead>Vigência</TableHead><TableHead>Ações</TableHead></TableRow></TableHeader>
        <TableBody>{query.data.subscriptions.map((item) => <TableRow key={item.id}>
          <TableCell mobileLabel="Loja">{item.store_name}</TableCell><TableCell mobileLabel="Plano">{item.plan_name}</TableCell>
          <TableCell mobileLabel="Situação">{item.status === "active" ? "Ativa registrada" : planStatuses[item.status] ?? item.status}</TableCell>
          <TableCell mobileLabel="Vigência">{item.current_period_end || item.trial_end ? operationTime(item.current_period_end ?? item.trial_end!) : "—"}</TableCell>
          <TableCell mobileLabel="Ações"><Button size="sm" variant="outline" onClick={() => openStore(item.tenant_id)}>Ver ficha</Button></TableCell>
        </TableRow>)}</TableBody>
      </Table>}
      <Pager pages={pages} next={query.data?.next_before} setPages={setPages} />
    </Panel>
    <Panel icon={Layers3} title="Planos cadastrados">
      {query.isLoading && <OperationsSkeleton label="Carregando planos" />}
      {query.data?.plans.length === 0 && <OperationsEmpty>Nenhum plano cadastrado.</OperationsEmpty>}
      <ul className="divide-y">{query.data?.plans.map((plan) => <li key={plan.code} className="flex items-center justify-between gap-2 py-2.5 text-sm">
        <span className="font-medium">{plan.name}<span className="block text-xs text-slate-600">{plan.active ? "Ativo" : "Inativo"}</span></span>
        <Button variant="outline" size="sm" onClick={() => browsePlan(plan.code)} aria-label={`Ver lojas no plano ${plan.name}`}>Ver lojas</Button>
      </li>)}</ul>
    </Panel>
  </div>;
}

export function FinanceWorkspace({ openStore }: { openStore: (id: number) => void }) {
  const [pages, setPages] = useState<number[]>([]);
  const cursor = pages.at(-1);
  const query = useQuery({
    ...queryOptions,
    queryKey: ["platform-operations", "billing-events", cursor],
    queryFn: () => api.get<{
      events: { id: number; tenant_id: number | null; store_name: string | null; provider: string; event_type: string; received_at: string; processing_status: string; verification_status: string }[];
      next_before: number | null;
    }>(`${base}/billing-events${cursor ? `?before=${cursor}` : ""}`),
  });
  const billingStatus: Record<string, string> = {
    pending: "Pendente", processed: "Processado", processing: "Em processamento", failed: "Falhou", dead_letter: "Tentativas esgotadas",
    verified: "Verificado", rejected: "Rejeitado", retrying: "Nova tentativa", manual_review: "Em revisão",
  };
  return <div className="space-y-4">
    <RevenuePanel />
    <Panel icon={CreditCard} title="Eventos de cobrança em produção">
      {query.isLoading && <OperationsSkeleton label="Carregando cobranças" />}
      {query.isError && <p role="alert">Não foi possível carregar as cobranças.</p>}
      {query.data?.events.length === 0 && <OperationsEmpty>Nenhum evento de cobrança registrado em produção.</OperationsEmpty>}
      {!!query.data?.events.length && <Table mobileCards>
        <TableHeader><TableRow><TableHead>Evento</TableHead><TableHead>Loja</TableHead><TableHead>Processamento e verificação</TableHead><TableHead>Horário</TableHead></TableRow></TableHeader>
        <TableBody>{query.data.events.map((item) => <TableRow key={item.id}>
          <TableCell mobileLabel="Evento"><span className="font-medium">{item.provider}</span><span className="block break-all text-xs text-slate-600">{item.event_type}</span></TableCell>
          <TableCell mobileLabel="Loja">{item.tenant_id
            ? <Button size="sm" variant="ghost" onClick={() => { if (item.tenant_id) openStore(item.tenant_id); }}>{item.store_name ?? `Loja #${item.tenant_id}`}</Button>
            : "Sem vínculo"}</TableCell>
          <TableCell mobileLabel="Processamento e verificação">{billingStatus[item.processing_status] ?? item.processing_status} · {billingStatus[item.verification_status] ?? item.verification_status}</TableCell>
          <TableCell mobileLabel="Horário">{operationTime(item.received_at)}</TableCell>
        </TableRow>)}</TableBody>
      </Table>}
      <Pager pages={pages} next={query.data?.next_before} setPages={setPages} />
    </Panel>
  </div>;
}

export function TeamWorkspace() {
  const query = useQuery({
    ...queryOptions,
    queryKey: ["platform-operations", "team"],
    queryFn: () => api.get<{ operators: { id: number; name: string; active: boolean; permissions: string[] }[] }>(`${base}/team`),
  });
  const permissions: Record<string, string> = { support: "Editar chamados", recovery: "Recuperar acesso", food99_retry: "Reprocessar 99Food" };
  return <div className="space-y-4"><PlatformTeamManagement /><Panel icon={Users} title="Operadores configurados">
    {query.isLoading && <OperationsSkeleton label="Carregando operadores" />}
    {query.isError && <p role="alert">Não foi possível carregar os operadores.</p>}
    {query.data?.operators.length === 0 && <OperationsEmpty>Nenhum operador cadastrado.</OperationsEmpty>}
    <ul className="divide-y">{query.data?.operators.map((operator) => <li key={operator.id} className="flex flex-wrap justify-between gap-2 py-3 text-sm">
      <span><strong>{operator.name}</strong> · {operator.active ? "Ativo" : "Inativo"}</span>
      <span className="text-slate-600">{operator.permissions.map((item) => permissions[item]).join(" · ") || "Permissões de consulta"}</span>
    </li>)}</ul>
  </Panel></div>;
}
