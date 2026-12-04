"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";

const base = "/api/admin/delmatch";

export function DelMatchPreview({ orderId, tenantId }: { orderId: number; tenantId: number }) {
  const availability = useQuery({
    queryKey: ["delmatch-preview", tenantId],
    queryFn: () => api.get<{ preview_enabled: boolean }>(`${base}/availability`),
    retry: false,
  });
  const preview = useMutation({
    mutationFn: () => api.get<{ preview_valid: boolean }>(`${base}/orders/${orderId}/preview`),
  });

  if (availability.isError || availability.data?.preview_enabled !== true) return null;

  return (
    <div className="space-y-2">
      <Button type="button" size="sm" variant="outline" disabled={preview.isPending}
        onClick={() => preview.mutate()}>
        {preview.isPending ? "Validando pedido…" : "Validar prévia Del Match"}
      </Button>
      {preview.data?.preview_valid && (
        <p role="status" className="text-sm text-slate-700">Prévia validada. Nenhuma entrega foi enviada.</p>
      )}
      {preview.isError && (
        <p role="alert" className="text-sm text-red-700">
          {preview.error instanceof ApiError ? preview.error.message : "Não foi possível validar o pedido."}
        </p>
      )}
    </div>
  );
}

export function DelMatchDispatchStatus({ state }: { state?: "pending" | "requested" }) {
  if (!state) return null;
  return (
    <p role="status" className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm font-medium text-slate-800">
      {state === "pending" ? "Aguardando confirmação da Del Match" : "Entrega solicitada"}
    </p>
  );
}
