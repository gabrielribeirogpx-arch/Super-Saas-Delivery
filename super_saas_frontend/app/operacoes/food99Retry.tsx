"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ApiError, api } from "@/lib/api";

const retryResults = {
  recovered: "Pedido recuperado.",
  already_processed: "Pedido ou evento já processado.",
  order_closed: "Pedido já encerrado na 99Food.",
  failed: "A consulta ou importação ainda falhou.",
};

export function useFood99Retry() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, storeId }: { id: string; storeId: number; orderId?: string | null }) =>
      api.post<{ outcome: keyof typeof retryResults }>(
        `/api/platform/operations/stores/${storeId}/food99-failures/${id}/retry`,
        undefined,
        { "X-Platform-Support": "1" },
      ),
    onSuccess: (_result, { storeId }) => {
      void client.invalidateQueries({ queryKey: ["platform-operations", "integration-health", storeId] });
      void client.invalidateQueries({ queryKey: ["platform-operations", "food99-pending"] });
      void client.invalidateQueries({ queryKey: ["platform-operations", "overview"] });
      void client.invalidateQueries({ queryKey: ["platform-operations", "support-cases", "detail"] });
      void client.invalidateQueries({ queryKey: ["platform-operations", "support-notes", storeId] });
      void client.invalidateQueries({ queryKey: ["platform-operations", "order-diagnostic", storeId] });
    },
  });
}

export function Food99RetryFeedback({ retry }: { retry: ReturnType<typeof useFood99Retry> }) {
  if (retry.isError) {
    return <p role="alert" className="text-red-700">
      {retry.error instanceof ApiError && [403, 404, 409].includes(retry.error.status)
        ? retry.error.message : "Não foi possível confirmar o reprocessamento."}
    </p>;
  }
  if (!retry.data) return null;

  return <p role="status">
    {retry.variables?.orderId && `Pedido ${retry.variables.orderId} · `}
    {retryResults[retry.data.outcome]}
  </p>;
}
