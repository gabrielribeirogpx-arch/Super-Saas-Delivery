"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Truck } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";

type Quote = { quote_id: string; expires_at: string; price: number; minimum_seconds: number; maximum_seconds: number };
type Shipment = {
  status: string;
  tracking_url?: string | null;
  pickup_code?: string | null;
  address_change_event?: string | null;
  proposed_address?: string | null;
  can_check_cancellation?: boolean;
};
type Reason = { code: number; description: string };

const money = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const statusLabels: Record<string, string> = {
  pending: "Aguardando confirmação do iFood. Confira a entrega no Portal do Parceiro antes de solicitar novamente.",
  requested: "Solicitação recebida pelo iFood",
  assigned: "Entregador a caminho da loja",
  at_store: "Entregador na loja",
  in_route: "Saiu para entrega",
  delivered: "Entregue pelo iFood",
  concluded: "Entrega concluída no iFood",
  cancellation_pending: "Cancelamento solicitado ao iFood",
  cancellation_failed: "O iFood não confirmou o cancelamento",
  cancelled: "Entrega cancelada pelo iFood",
};

export function ifoodShipmentQuery(tenantId: number | null, orderId: number) {
  return {
    queryKey: ["ifood-on-demand", tenantId, orderId],
    queryFn: () => api.get<{ shipment: Shipment | null }>(`/api/admin/ifood-on-demand/${orderId}`),
  };
}

export function IFoodOnDemandAction({
  orderId, tenantId, hasShipment, refresh, ownDispatch, ownDispatchPending = false, managedStatus = false,
}: {
  orderId: number; tenantId: number; hasShipment: boolean; refresh: () => void;
  ownDispatch?: (busy: boolean) => ReactNode;
  ownDispatchPending?: boolean;
  managedStatus?: boolean;
}) {
  const path = `/api/admin/ifood-on-demand/${orderId}`;
  const quote = useMutation({ mutationFn: () => api.post<Quote>(path + "/quote") });
  const request = useMutation({
    mutationFn: (quoteId: string) => api.post<{ status: string }>(path + "/request", { quote_id: quoteId }),
    onSuccess: refresh,
  });
  const active = hasShipment || request.isSuccess;
  const status = useQuery({
    ...ifoodShipmentQuery(tenantId, orderId),
    enabled: active && !(managedStatus && hasShipment),
    refetchInterval: 30_000,
  });
  const [selectedCode, setSelectedCode] = useState("");
  const reasons = useMutation({
    mutationFn: () => api.get<{ reasons: Reason[] }>(path + "/cancellation-reasons"),
  });
  const cancel = useMutation({
    mutationFn: (code: number) => api.post(path + "/cancel", { code }),
    onSuccess: () => { reasons.reset(); setSelectedCode(""); void status.refetch(); },
  });
  const address = useMutation({
    mutationFn: ({ eventId, decision }: { eventId: string; decision: "accept" | "deny" }) =>
      api.post(path + "/address-change", { event_id: eventId, decision }),
    onSuccess: () => { void status.refetch(); },
  });
  const shipment = status.data?.shipment;
  const addressEvent = shipment?.address_change_event;
  const acting = address.isPending || cancel.isPending;
  const nextStatus = shipment?.status ?? request.data?.status;
  const error = request.error ?? quote.error ?? status.error ?? address.error ?? cancel.error ?? reasons.error;
  const quoteButton = (
    <Button type="button" size="sm" variant="outline"
      className={ownDispatch ? "h-auto min-h-10 whitespace-normal px-2 py-2 leading-tight" : undefined}
      disabled={quote.isPending || request.isPending || ownDispatchPending}
      onClick={() => { request.reset(); quote.mutate(); }}>
      {ownDispatch && <img src="/brand/ifood.svg" width={24} height={13} className="mr-1.5 shrink-0" alt="" />}
      {quote.isPending ? "Consultando…" : "Cotar entrega pelo iFood"}
    </Button>
  );
  return <section className={ownDispatch && !active ? "space-y-3 text-sm" : "space-y-2 rounded-xl border border-red-100 bg-red-50/40 p-3 text-sm"}>
    {(!ownDispatch || active) && <h3 className="flex items-center gap-2 font-semibold text-slate-950"><Truck className="size-4 text-red-600" aria-hidden="true" /> Entrega pelo iFood</h3>}
    {active ? <>
      <p role="status">{nextStatus ? statusLabels[nextStatus] ?? "Entrega encaminhada ao iFood" : "Consultando entrega…"}</p>
      {shipment?.pickup_code && <p>Código de coleta: <strong>{shipment.pickup_code}</strong></p>}
      {addressEvent && !(address.isSuccess && address.variables?.eventId === addressEvent) && (
        <div className="space-y-2">
          <p>O cliente solicitou uma alteração no endereço de entrega pelo iFood.</p>
          {shipment?.proposed_address && <p className="font-medium">{shipment.proposed_address}</p>}
          <div className="flex flex-wrap gap-2">
            <Button type="button" size="sm" disabled={acting}
              onClick={() => address.mutate({ eventId: addressEvent, decision: "accept" })}>Aceitar alteração</Button>
            <Button type="button" size="sm" variant="outline" disabled={acting}
              onClick={() => address.mutate({ eventId: addressEvent, decision: "deny" })}>Recusar alteração</Button>
          </div>
        </div>
      )}
      {shipment?.can_check_cancellation && <div className="space-y-2">
        <Button type="button" size="sm" variant="outline" disabled={acting || reasons.isPending}
          onClick={() => { cancel.reset(); setSelectedCode(""); reasons.mutate(); }}>Consultar motivos de cancelamento</Button>
        {reasons.data && (reasons.data.reasons.length ? <>
          <label className="block" htmlFor={`ifood-cancel-${orderId}`}>Motivo do cancelamento</label>
          <select id={`ifood-cancel-${orderId}`} className="w-full rounded-md border bg-white p-2"
            value={selectedCode} disabled={acting} onChange={(event) => setSelectedCode(event.target.value)}>
            <option value="">Selecione um motivo</option>
            {reasons.data.reasons.map(({ code, description }) => <option key={code} value={code}>{description}</option>)}
          </select>
          <Button type="button" size="sm" variant="destructive" disabled={!selectedCode || acting}
            onClick={() => cancel.mutate(Number(selectedCode))}>Confirmar cancelamento da entrega</Button>
        </> : <p>O iFood não disponibilizou motivos para cancelar esta entrega.</p>)}
      </div>}
      {shipment?.tracking_url && <>
        <Button asChild size="sm" variant="outline">
          <a href={shipment.tracking_url} target="_blank" rel="noopener noreferrer">Acompanhar no iFood</a>
        </Button>
        <p className="text-xs text-slate-600">Compartilhe o link com o cliente para que ele acompanhe a entrega.</p>
      </>}
    </> : <>
      {ownDispatch ? <div className="grid gap-2 min-[480px]:grid-cols-2">
        {ownDispatch(request.isPending)}
        {quoteButton}
      </div> : quoteButton}
      {quote.data && <div className="space-y-2">
        <p className="font-medium">{money.format(quote.data.price)} · {Math.ceil(quote.data.minimum_seconds / 60)}–{Math.ceil(quote.data.maximum_seconds / 60)} min</p>
        <Button type="button" size="sm" disabled={request.isPending || quote.isPending || ownDispatchPending} onClick={() => {
          const estimate = quote.data;
          if (!estimate) return;
          if (Date.parse(estimate.expires_at) <= Date.now()) { quote.mutate(); return; }
          request.mutate(estimate.quote_id);
        }}>{request.isPending ? "Contratando…" : "Confirmar contratação"}</Button>
      </div>}
    </>}
    {error && <p role="alert" className="text-red-700">{error instanceof ApiError ? error.message : "Não foi possível consultar o iFood."}</p>}
  </section>;
}
