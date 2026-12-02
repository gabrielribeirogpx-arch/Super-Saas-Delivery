"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";

type EventSummary = { code: string; received_at: string };
type Health = {
  status: keyof typeof statuses;
  environment: "test" | "production" | null;
  last_event: EventSummary | null;
};
type IntegrationData = {
  ifood: Health & { last_failure: EventSummary | null };
  food99: Health & {
    last_failure?: {
      event_type: string;
      order_id: string | null;
      reason: string;
      failed_at: string;
      retry_id?: string;
    } | null;
  };
};

const statuses = {
  configured: "Configurada",
  configuration_required: "Configuração incompleta",
  expired: "Token de teste expirado",
  production_token_expired: "Token salvo expirado",
  registered: "Vínculo registrado",
  unlinked: "Sem vínculo registrado",
};

export const failureReasons: Record<string, string> = {
  configuration_incomplete: "Configuração da loja de teste incompleta",
  invalid_order_id: "ID do pedido ausente ou inválido",
  order_lookup_failed: "Falha ao consultar ou importar o pedido da 99Food",
  processing_failed: "Falha interna no processamento",
};

const retryResults = {
  recovered: "Pedido recuperado.",
  already_processed: "Pedido ou evento já processado.",
  order_closed: "Pedido já encerrado na 99Food.",
  failed: "A consulta ou importação ainda falhou.",
};

function EventDetails({ event, empty }: { event: EventSummary | null; empty: string }) {
  if (!event) return <span>{empty}</span>;

  const timestamp = /Z$|[+-]\d{2}:?\d{2}$/.test(event.received_at)
    ? event.received_at
    : event.received_at + "Z";
  return (
    <>
      <span>{event.code}</span>
      {" · "}
      <time dateTime={timestamp}>{new Date(timestamp).toLocaleString("pt-BR")}</time>
    </>
  );
}

export function IntegrationHealth({ storeId }: { storeId: number }) {
  const [open, setOpen] = useState(false);
  const client = useQueryClient();
  const retry = useMutation({
    mutationFn: (id: string) => api.post<{ outcome: keyof typeof retryResults }>(
      `/api/platform/operations/stores/${storeId}/food99-failures/${id}/retry`,
      undefined,
      { "X-Platform-Support": "1" },
    ),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["platform-operations", "integration-health", storeId] });
      void client.invalidateQueries({ queryKey: ["platform-operations", "food99-pending"] });
      void client.invalidateQueries({ queryKey: ["platform-operations", "support-notes", storeId] });
      void client.invalidateQueries({ queryKey: ["platform-operations", "order-diagnostic", storeId] });
    },
  });
  const health = useQuery({
    queryKey: ["platform-operations", "integration-health", storeId],
    queryFn: () => api.get<IntegrationData>(`/api/platform/operations/stores/${storeId}/integration-health`),
    enabled: open,
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 30_000,
  });
  const data = health.data;

  return (
    <Card>
      <CardHeader><CardTitle>Saúde das integrações</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        {!open ? (
          <Button variant="outline" onClick={() => setOpen(true)}>Consultar integrações</Button>
        ) : (
          <>
            <Button variant="outline" size="sm" disabled={health.isFetching} onClick={() => void health.refetch()}>
              Atualizar
            </Button>
            {health.isFetching && <p role="status">Consultando registros…</p>}
            {health.isError && <p role="alert">Não foi possível consultar as integrações.</p>}
            {data && (
              <div className="grid gap-4 sm:grid-cols-2">
                <section className="space-y-2 rounded-xl border p-4 text-sm">
                  <h3 className="font-semibold">iFood {data.ifood.environment === "test" && "· Ambiente de teste"}</h3>
                  <p>{statuses[data.ifood.status]}</p>
                  <p><strong>Último evento</strong><br /><EventDetails event={data.ifood.last_event} empty="Nenhum evento registrado" /></p>
                  <p><strong>Última falha de logística</strong><br /><EventDetails event={data.ifood.last_failure} empty="Nenhuma falha de logística registrada" /></p>
                  {data.ifood.environment === "test" && ["expired", "configuration_required"].includes(data.ifood.status) && (
                    <p>Confira a configuração do piloto e renove o token de teste se estiver vencido.</p>
                  )}
                  {["production_token_expired", "unlinked"].includes(data.ifood.status) && (
                    <p>Peça ao responsável pela loja para verificar a conexão em Minha Loja → Integrações → iFood.</p>
                  )}
                </section>
                <section className="space-y-2 rounded-xl border p-4 text-sm">
                  <h3 className="font-semibold">99Food · Ambiente de teste</h3>
                  <p>{statuses[data.food99.status]}</p>
                  <p><strong>Último evento registrado</strong><br /><EventDetails event={data.food99.last_event} empty="Nenhum evento registrado" /></p>
                  {data.food99.environment === "test" && (
                    <>
                      <p>
                        <strong>Última falha de processamento</strong><br />
                        <EventDetails event={data.food99.last_failure ? {
                          code: data.food99.last_failure.event_type,
                          received_at: data.food99.last_failure.failed_at,
                        } : null} empty="Nenhuma falha de processamento registrada" />
                      </p>
                      {data.food99.last_failure && (
                        <div>
                          <p>{failureReasons[data.food99.last_failure.reason] ?? "Falha de processamento"}</p>
                          {data.food99.last_failure.order_id && <p>Pedido {data.food99.last_failure.order_id}</p>}
                          {data.food99.last_failure.retry_id && (
                            <Button size="sm" variant="outline" className="mt-2" disabled={retry.isPending}
                              onClick={() => {
                                const id = data.food99.last_failure?.retry_id;
                                if (id) retry.mutate(id);
                              }}>
                              {retry.isPending ? "Reprocessando…" : "Tentar novamente"}
                            </Button>
                          )}
                        </div>
                      )}
                    </>
                  )}
                  {retry.data && <p role="status">{retryResults[retry.data.outcome]}</p>}
                  {retry.isError && <p role="alert" className="text-red-700">
                    {retry.error instanceof ApiError && [403, 404, 409].includes(retry.error.status)
                      ? retry.error.message : "Não foi possível confirmar o reprocessamento."}
                  </p>}
                </section>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
