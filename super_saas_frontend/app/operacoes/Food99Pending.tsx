"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ApiError, api } from "@/lib/api";

import { Food99RetryFeedback, useFood99Retry } from "./food99Retry";
import { SupportCase } from "./SupportCases";
import { failureReasons } from "./IntegrationHealth";

type Cursor = { at: string; id: string };
type Failure = {
  tenant_id: number;
  store_name: string;
  event_type: string;
  order_id: string | null;
  reason: string;
  failed_at: string;
  retry_id?: string;
  escalation_id?: string;
  case_id?: number | null;
};

export function Food99Pending({ onDiagnose }: {
  onDiagnose: (storeId: number, orderId: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState("");
  const [store, setStore] = useState("");
  const [pages, setPages] = useState<Cursor[]>([]);
  const cursor = pages.at(-1);
  const retry = useFood99Retry();
  const [caseId, setCaseId] = useState<number | null>(null);
  const client = useQueryClient();
  const escalate = useMutation({
    mutationFn: ({ storeId, id }: { storeId: number; id: string }) =>
      api.post<{ id: number }>(
        `/api/platform/operations/stores/${storeId}/food99-failures/${id}/support-case`,
        undefined,
        { "X-Platform-Support": "1" },
      ),
    onSuccess: ({ id }) => {
      setCaseId(id);
      void client.invalidateQueries({ queryKey: ["platform-operations", "support-cases"] });
      void client.invalidateQueries({ queryKey: ["platform-operations", "food99-pending"] });
    },
  });
  const pending = useQuery({
    queryKey: ["platform-operations", "food99-pending", store, cursor],
    enabled: open,
    retry: false,
    refetchOnWindowFocus: false,
    queryFn: () => {
      const params = new URLSearchParams();
      if (store) params.set("store_id", store);
      if (cursor) {
        params.set("before_at", cursor.at);
        params.set("before_id", cursor.id);
      }
      return api.get<{ failures: Failure[]; next_cursor: Cursor | null }>(
        `/api/platform/operations/food99-pending?${params}`,
      );
    },
  });
  const next = pending.data?.next_cursor;

  return (
    <Card>
      <CardHeader><CardTitle>Pendências da 99Food em teste</CardTitle></CardHeader>
      <CardContent className="space-y-4">
        {!open ? <Button variant="outline" onClick={() => setOpen(true)}>Ver pendências</Button> : (
          <>
            <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
              event.preventDefault();
              setStore(filter.trim());
              setPages([]);
              setCaseId(null);
            }}>
              <label className="block text-sm">ID da loja
                <Input value={filter} placeholder="Todas as lojas" inputMode="numeric" pattern="[1-9][0-9]*"
                  maxLength={10} onChange={(event) => setFilter(event.target.value)} />
              </label>
              <Button type="submit">Filtrar</Button>
              <Button type="button" variant="outline" disabled={pending.isFetching} onClick={() => void pending.refetch()}>
                Atualizar
              </Button>
            </form>
            <Food99RetryFeedback retry={retry} />
            {escalate.isError && <p role="alert" className="text-sm text-red-700">
              {escalate.error instanceof ApiError && [403, 404, 409].includes(escalate.error.status)
                ? escalate.error.message : "Não foi possível abrir o chamado."}
            </p>}
            {caseId !== null && <SupportCase key={caseId} caseId={caseId} onClose={() => setCaseId(null)} />}
            {pending.isFetching && <p role="status">Carregando pendências…</p>}
            {pending.isError && <p role="alert">Não foi possível consultar as pendências.</p>}
            {pending.data?.failures.length === 0 && <p>Nenhuma pendência registrada.</p>}
            <ul className="divide-y">
              {pending.data?.failures.map((failure, index) => {
                const timestamp = /Z$|[+-]\d{2}:?\d{2}$/.test(failure.failed_at)
                  ? failure.failed_at : failure.failed_at + "Z";
                return (
                  <li key={index} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                    <div>
                      <strong>{failure.store_name} #{failure.tenant_id}</strong>
                      <p>{failure.event_type} · {failure.order_id ? `Pedido ${failure.order_id}` : "Pedido sem ID"}</p>
                      <p>{failureReasons[failure.reason] ?? "Falha de processamento"} · <time dateTime={timestamp}>{new Date(timestamp).toLocaleString("pt-BR")}</time></p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {failure.case_id ? (
                        <Button size="sm" variant="outline" onClick={() => setCaseId(failure.case_id ?? null)}>Ver chamado</Button>
                      ) : failure.escalation_id && (
                        <Button size="sm" variant="outline" disabled={escalate.isPending} onClick={() => {
                          if (failure.escalation_id) escalate.mutate({ storeId: failure.tenant_id, id: failure.escalation_id });
                        }}>Abrir chamado</Button>
                      )}
                      {failure.retry_id && <Button variant="outline" size="sm" disabled={retry.isPending}
                        onClick={() => {
                          if (failure.retry_id) retry.mutate({ id: failure.retry_id, storeId: failure.tenant_id, orderId: failure.order_id });
                        }}>
                        {retry.isPending && retry.variables.id === failure.retry_id ? "Reprocessando…" : "Tentar novamente"}
                      </Button>}
                      {failure.order_id && <Button variant="outline" size="sm" onClick={() => {
                      if (failure.order_id) onDiagnose(failure.tenant_id, failure.order_id);
                    }}>Ver diagnóstico</Button>}
                    </div>
                  </li>
                );
              })}
            </ul>
            <div className="flex flex-wrap gap-2">
              {pages.length > 0 && <Button variant="outline" onClick={() => setPages(pages.slice(0, -1))}>Mais recentes</Button>}
              {next && <Button variant="outline" onClick={() => setPages([...pages, next])}>Mais antigas</Button>}
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
