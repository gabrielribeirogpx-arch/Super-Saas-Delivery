"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

const endpoint = "/api/admin/ifood-orders";
const localTime = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
const deliveryStatuses: Record<string, string> = {
  PLACED: "Aguardando confirmação da loja",
  CONFIRMED: "Em preparo",
  PREPARATION_STARTED: "Em preparo",
  READY_TO_PICKUP: "Aguardando coleta",
  DISPATCHED: "Saiu para entrega",
  DELIVERED: "Entregue",
  CONCLUDED: "Concluído",
  CANCELLED: "Cancelado",
};

export interface PartnerDelivery {
  order_id: string;
  display_id: string;
  state: string;
  driver_assigned: boolean;
  ready_pending?: boolean;
  can_track: boolean;
}

interface Tracking {
  latitude?: number;
  longitude?: number;
  expectedDelivery?: string;
  trackDate?: string;
}

function DeliveryTracking({ tenantId, orderId }: { tenantId: number; orderId: string }) {
  const query = useQuery({
    queryKey: ["tenant", tenantId, "ifood-tracking", orderId],
    queryFn: () => api.get<{ tracking: Tracking | null }>(`${endpoint}/${orderId}/tracking`),
    refetchInterval: 30_000,
    staleTime: 30_000,
    retry: false,
  });
  const tracking = query.data?.tracking;
  if (query.isPending) return <p role="status">Consultando localização…</p>;
  if (query.isError || !tracking) {
    return (
      <div className="space-y-2">
        <p role="status">Localização ainda indisponível no iFood.</p>
        <a className="font-medium underline" href="https://portal.ifood.com.br/" target="_blank" rel="noopener noreferrer">
          Abrir Portal do Parceiro
        </a>
      </div>
    );
  }

  const hasLocation = typeof tracking.latitude === "number" && typeof tracking.longitude === "number";
  const coordinates = encodeURIComponent(`${tracking.latitude},${tracking.longitude}`);
  return (
    <div className="space-y-2">
      {tracking.expectedDelivery && <p>Previsão de entrega {localTime.format(new Date(tracking.expectedDelivery))}</p>}
      {tracking.trackDate && <p>Última posição em {localTime.format(new Date(tracking.trackDate))}</p>}
      {hasLocation && (
        <Button asChild variant="outline" size="sm">
          <a href={`https://www.google.com/maps/search/?api=1&query=${coordinates}`} target="_blank" rel="noopener noreferrer">
            Ver localização no mapa
          </a>
        </Button>
      )}
    </div>
  );
}

export function PartnerDeliveryCard({ tenantId, delivery }: { tenantId: number; delivery: PartnerDelivery }) {
  const [trackingOpen, setTrackingOpen] = useState(false);
  const stateTone = ["DELIVERED", "CONCLUDED"].includes(delivery.state) ? "bg-emerald-50 text-emerald-800"
    : delivery.state === "DISPATCHED" ? "bg-violet-50 text-violet-800"
    : delivery.state === "CANCELLED" ? "bg-red-50 text-red-800" : "bg-amber-50 text-amber-900";
  return (
    <article className="flex h-full min-w-0 flex-col gap-3 rounded-2xl border border-slate-200 border-t-2 border-t-red-500 bg-white p-4 text-sm text-slate-700 shadow-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-red-600">
          <img src="/brand/ifood.svg" width={23} height={13} className="brightness-0 invert" alt="" />
        </span>
        <h3 className="text-base font-semibold text-slate-950">Pedido #{delivery.display_id}</h3>
        <Badge className="border-red-200 bg-red-50 text-red-700" variant="outline">Entrega parceira iFood</Badge>
      </div>
      <p role="status" className={`rounded-xl px-3 py-2.5 font-semibold ${stateTone}`}>{deliveryStatuses[delivery.state] ?? "Status indisponível"}</p>
      {delivery.ready_pending && <p>Aviso de pedido pronto enviado. Aguardando retorno do iFood.</p>}
      {delivery.state === "READY_TO_PICKUP" && !delivery.driver_assigned && (
        <p>O iFood ainda não informou a atribuição do entregador.</p>
      )}
      {delivery.can_track && (
        <>
          {delivery.driver_assigned && <p>Entregador atribuído</p>}
          <Button type="button" variant="outline" size="sm" aria-expanded={trackingOpen}
            onClick={() => setTrackingOpen((open) => !open)}>
            {trackingOpen ? "Ocultar rastreamento" : "Acompanhar entregador"}
          </Button>
          {trackingOpen && <DeliveryTracking tenantId={tenantId} orderId={delivery.order_id} />}
        </>
      )}
    </article>
  );
}

export function useIFoodPartnerDeliveries(tenantId: number | null, enabled: boolean) {
  return useQuery({
    queryKey: ["tenant", tenantId, "ifood-partner-deliveries"],
    queryFn: () => api.get<{ enabled: boolean; deliveries: PartnerDelivery[] }>(`${endpoint}/deliveries`),
    enabled,
    refetchInterval: (query) => query.state.data?.enabled ? 10_000 : false,
    retry: false,
  });
}
