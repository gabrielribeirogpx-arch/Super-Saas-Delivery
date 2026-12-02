"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";

type BillingData = {
  subscription: {
    plan_name: string;
    status: string;
    provider: string | null;
    current_period_start: string | null;
    current_period_end: string | null;
    trial_end: string | null;
    grace_until: string | null;
  } | null;
  access_reason: string;
  events: {
    id: number;
    provider: string;
    environment: string;
    event_type: string;
    received_at: string;
    processed_at: string | null;
    processing_status: string;
    verification_status: string;
    error_code: string | null;
    verification_error_code: string | null;
    decision: string | null;
  }[];
  history: {
    id: number;
    action: string;
    created_at: string | null;
    actor_type: string;
    before_status: string | null;
    after_status: string | null;
    billing_event_id?: number;
  }[];
  next_events_before: number | null;
  next_history_before: number | null;
};

const labels: Record<string, string> = {
  active: "Ativa",
  inactive: "Inativa",
  trialing: "Em teste",
  past_due: "Em atraso",
  canceled: "Cancelada",
  expired: "Expirada",
  pending: "Pendente",
  processing: "Em processamento",
  processed: "Processado",
  failed: "Falhou",
  dead_letter: "Tentativas esgotadas",
  verified: "Verificado",
  rejected: "Rejeitado",
  retrying: "Nova tentativa pendente",
  manual_review: "Aguardando revisão",
  approved: "Aprovado",
  binding_approved: "Vínculo aprovado",
  user: "Usuário",
  system: "Sistema",
  provider: "Provedor",
  "subscription.created": "Assinatura criada",
  "subscription.trial_started": "Período de teste iniciado",
  "subscription.activated": "Assinatura ativada",
  "subscription.renewed": "Assinatura renovada",
  "subscription.past_due": "Pagamento em atraso",
  "subscription.cancellation_scheduled": "Cancelamento agendado",
  "subscription.canceled": "Assinatura cancelada",
  "subscription.expired": "Assinatura expirada",
  "subscription.plan_changed": "Plano alterado",
  "subscription.new_contract": "Novo contrato",
};

const accessLabels: Record<string, string> = {
  not_managed: "Sem bloqueio por assinatura gerenciada",
  store_inactive: "Loja inativa",
  entitled: "Pedidos liberados pelo plano",
  limit_reached: "Limite mensal de pedidos atingido",
  subscription_past_due: "Assinatura em atraso",
  subscription_expired: "Período de acesso encerrado",
  subscription_not_started: "Período de acesso ainda não começou",
  subscription_inactive: "Assinatura inativa",
  subscription_canceled: "Assinatura cancelada",
  plan_inactive: "Plano inativo",
  feature_disabled: "Pedidos desabilitados no plano",
  entitlement_missing: "Limite de pedidos não configurado no plano",
  unsupported_reset_period: "Período de limite de pedidos inválido",
  usage_unavailable: "Uso de pedidos indisponível",
};

function formatDate(value: string) {
  const timestamp = /Z$|[+-]\d{2}:?\d{2}$/.test(value) ? value : value + "Z";
  return new Date(timestamp).toLocaleString("pt-BR");
}

function Pager({ pages, next, change }: {
  pages: number[];
  next: number | null;
  change: (pages: number[]) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2">
      {pages.length > 0 && <Button size="sm" variant="outline" onClick={() => change(pages.slice(0, -1))}>Mais recentes</Button>}
      {next !== null && <Button size="sm" variant="outline" onClick={() => change([...pages, next])}>Mais antigos</Button>}
    </div>
  );
}

export function BillingSupport({ storeId }: { storeId: number }) {
  const [open, setOpen] = useState(false);
  const [eventPages, setEventPages] = useState<number[]>([]);
  const [historyPages, setHistoryPages] = useState<number[]>([]);
  const eventCursor = eventPages.at(-1);
  const historyCursor = historyPages.at(-1);
  const billing = useQuery({
    queryKey: ["platform-operations", "billing-support", storeId, eventCursor, historyCursor],
    enabled: open,
    retry: false,
    refetchOnWindowFocus: false,
    queryFn: () => {
      const params = new URLSearchParams();
      if (eventCursor) params.set("events_before", String(eventCursor));
      if (historyCursor) params.set("history_before", String(historyCursor));
      return api.get<BillingData>(`/api/platform/operations/stores/${storeId}/billing-support?${params}`);
    },
  });
  const data = billing.data;
  const subscription = data?.subscription;

  return (
    <Card>
      <CardHeader><CardTitle>Assinatura e cobrança</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        {!open ? <Button variant="outline" onClick={() => setOpen(true)}>Consultar cobrança</Button> : (
          <>
            <Button size="sm" variant="outline" disabled={billing.isFetching} onClick={() => void billing.refetch()}>Atualizar</Button>
            {billing.isFetching && <p role="status">Consultando cobrança…</p>}
            {billing.isError && <p role="alert">Não foi possível consultar a cobrança.</p>}
            {data && (
              <>
                <dl className="grid gap-3 rounded-xl border p-4 text-sm sm:grid-cols-2">
                  <div>
                    <dt className="font-semibold">Plano e situação</dt>
                    <dd>{subscription
                      ? `${subscription.plan_name} · ${labels[subscription.status] ?? subscription.status}${subscription.provider ? ` · ${subscription.provider}` : ""}`
                      : "Sem assinatura registrada"}</dd>
                  </div>
                  <div>
                    <dt className="font-semibold">Acesso comercial aos pedidos</dt>
                    <dd>{accessLabels[data.access_reason] ?? data.access_reason}</dd>
                  </div>
                  {subscription?.current_period_start && <div><dt className="font-semibold">Início do período</dt><dd>{formatDate(subscription.current_period_start)}</dd></div>}
                  {subscription?.current_period_end && <div><dt className="font-semibold">Fim do período</dt><dd>{formatDate(subscription.current_period_end)}</dd></div>}
                  {subscription?.trial_end && <div><dt className="font-semibold">Fim do teste</dt><dd>{formatDate(subscription.trial_end)}</dd></div>}
                  {subscription?.grace_until && <div><dt className="font-semibold">Prazo para regularização</dt><dd>{formatDate(subscription.grace_until)}</dd></div>}
                </dl>
                <div className="grid items-start gap-4 lg:grid-cols-2">
                  <section className="space-y-3 rounded-xl border p-4 text-sm">
                    <h3 className="font-semibold">Eventos vinculados à loja</h3>
                    {data.events.length === 0 && <p>Nenhum evento de cobrança vinculado.</p>}
                    <ol className="divide-y">
                      {data.events.map((event) => (
                        <li key={event.id} className="break-words py-2">
                          <strong>#{event.id} · {event.provider} · {event.event_type}</strong>
                          <p>{event.environment === "sandbox" ? "Teste" : "Produção"} · Recebido em {formatDate(event.received_at)}</p>
                          <p>Processamento · {labels[event.processing_status] ?? event.processing_status}</p>
                          {event.processed_at && <p>Processado em {formatDate(event.processed_at)}</p>}
                          <p>Verificação · {labels[event.verification_status] ?? event.verification_status}</p>
                          {event.decision && <p>Revisão · {labels[event.decision] ?? event.decision}</p>}
                          {[event.error_code, event.verification_error_code].filter(Boolean).map((code, index) => <p key={index}>Código · {code}</p>)}
                        </li>
                      ))}
                    </ol>
                    <Pager pages={eventPages} next={data.next_events_before} change={setEventPages} />
                  </section>
                  <section className="space-y-3 rounded-xl border p-4 text-sm">
                    <h3 className="font-semibold">Histórico da assinatura</h3>
                    {data.history.length === 0 && <p>Nenhuma mudança registrada.</p>}
                    <ol className="divide-y">
                      {data.history.map((entry) => (
                        <li key={entry.id} className="break-words py-2">
                          <strong>{labels[entry.action] ?? entry.action}</strong>
                          <p>{labels[entry.actor_type] ?? entry.actor_type}{entry.created_at && ` · ${formatDate(entry.created_at)}`}</p>
                          {entry.after_status && <p>{entry.before_status && `${labels[entry.before_status] ?? entry.before_status} → `}{labels[entry.after_status] ?? entry.after_status}</p>}
                          {entry.billing_event_id && <p>Evento de cobrança #{entry.billing_event_id}</p>}
                        </li>
                      ))}
                    </ol>
                    <Pager pages={historyPages} next={data.next_history_before} change={setHistoryPages} />
                  </section>
                </div>
              </>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
