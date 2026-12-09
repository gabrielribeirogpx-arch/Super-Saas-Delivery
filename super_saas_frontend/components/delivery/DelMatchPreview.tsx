"use client";

import { Bike } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";

const base = "/api/admin/delmatch";

type DispatchState = "pending" | "requested";
type RegistrationResult = { state: DispatchState; reference: string | null };

type DispatchCandidate = {
  order_type?: string | null;
  channel?: string | null;
  dispatch_reserved?: boolean;
  delmatch_dispatch?: DispatchState;
  ifood_on_demand?: boolean;
  entrega99_delivery?: string | null;
  assigned_delivery_user_id?: number | null;
  start_delivery_at?: string | null;
};

export function isDelMatchDispatchCandidate(order: DispatchCandidate) {
  return order.order_type === "delivery"
    && ["", "own_store", "public_menu", "pdv"].includes(order.channel?.trim().toLowerCase() ?? "")
    && !order.dispatch_reserved && !order.delmatch_dispatch && !order.ifood_on_demand && !order.entrega99_delivery
    && order.assigned_delivery_user_id == null && !order.start_delivery_at;
}

export function DelMatchPreview({ orderId, tenantId, state }: {
  orderId: number;
  tenantId: number;
  state?: DispatchState;
}) {
  const queryClient = useQueryClient();
  const availability = useQuery({
    queryKey: ["delmatch-preview", tenantId],
    queryFn: () => api.get<{ preview_enabled: boolean; dispatch_enabled: boolean }>(`${base}/availability`),
    retry: false,
  });
  const preview = useMutation({
    mutationFn: () => api.get<{ preview_valid: boolean }>(`${base}/orders/${orderId}/preview`),
  });

  const registration = useMutation({
    mutationFn: () => api.post<RegistrationResult>(`${base}/orders/${orderId}/submit`, { confirmed: true }),
    retry: false,
    onSettled: () => Promise.all([
      queryClient.invalidateQueries({ queryKey: ["delivery-orders", tenantId] }),
      queryClient.invalidateQueries({ queryKey: ["tenant-delivery-orders", tenantId] }),
    ]),
  });

  if (availability.isError || availability.data?.preview_enabled !== true) return null;

  if (state) return null;
  if (registration.data) {
    return <DelMatchDispatchStatus state={registration.data.state} reference={registration.data.reference} />;
  }

  return (
    <div className="space-y-2">
      <Button type="button" size="sm" variant="outline" disabled={preview.isPending}
        onClick={() => preview.mutate()}>
        {preview.isPending ? "Validando pedido…" : "Validar prévia Del Match"}
      </Button>
      {preview.data?.preview_valid && !registration.isPending && !registration.isError && (
        <p role="status" className="text-sm text-slate-700">Prévia validada. Nenhuma entrega foi enviada.</p>
      )}
      {preview.data?.preview_valid && availability.data.dispatch_enabled && (
        <Button type="button" size="sm" variant="outline"
          className="h-auto min-h-10 w-full gap-2 whitespace-normal rounded-xl border-slate-200 bg-slate-50 px-2 py-2 font-semibold leading-tight text-slate-900 shadow-sm hover:bg-slate-100"
          disabled={registration.isPending || registration.isError || preview.isPending}
          onClick={() => {
            if (window.confirm("Solicitar entrega com Del Match para este pedido em homologação?")) registration.mutate();
          }}>
          <Bike className="size-4 shrink-0" aria-hidden="true" />
          {registration.isPending ? "Enviando solicitação…" : "Entrega com Del Match"}
        </Button>
      )}
      {registration.isError && (
        <p role="alert" className="text-sm text-red-700">
          Não foi possível verificar o envio. Atualize a lista e confira a reserva antes de agir.
        </p>
      )}
      {preview.isError && (
        <p role="alert" className="text-sm text-red-700">
          {preview.error instanceof ApiError ? preview.error.message : "Não foi possível validar o pedido."}
        </p>
      )}
    </div>
  );
}

export function DelMatchDispatchStatus({ state, reference }: {
  state?: DispatchState;
  reference?: string | null;
}) {
  if (!state) return null;
  return (
    <div role="status" className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-800">
      <p>{state === "pending" ? "Aguardando confirmação da Del Match" : "Solicitação enviada à Del Match"}</p>
      {state === "pending" && reference && (
        <p>Confira a referência {reference} no painel Del Match da mesma loja antes de agir.</p>
      )}
    </div>
  );
}
