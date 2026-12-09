"use client";

import { useState, useSyncExternalStore } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";

const root = "/api/kds/99food-production/orders";
const referenceRefreshMs = 5_000;

function isKdsPageFocused() {
  return document.visibilityState === "visible" && document.hasFocus();
}

function subscribeToPageFocus(notify: () => void) {
  const events = ["focus", "blur"];
  document.addEventListener("visibilitychange", notify);
  for (const event of events) window.addEventListener(event, notify);
  return () => {
    document.removeEventListener("visibilitychange", notify);
    for (const event of events) window.removeEventListener(event, notify);
  };
}

function canRefreshReferences(error: Error | null) {
  return !(error instanceof ApiError && [401, 403, 404].includes(error.status));
}

type Order = {
  order_id: string;
  order_index: number;
  state: "ready" | "pending" | "accepted" | "unavailable";
  items: { name: string; quantity: number }[];
};

export function Food99ProductionPanel({ tenantId, userId }: { tenantId: number; userId: number }) {
  const [orderId, setOrderId] = useState("");
  const [printError, setPrintError] = useState(false);
  const pageFocused = useSyncExternalStore(subscribeToPageFocus, isKdsPageFocused, () => false);
  const orders = useQuery({
    queryKey: ["99food-production-references", tenantId, userId],
    queryFn: () => api.get<{ orders: string[] }>(root),
    retry: false,
    refetchInterval: (query) =>
      pageFocused && canRefreshReferences(query.state.error) ? referenceRefreshMs : false,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: (query) => isKdsPageFocused() && canRefreshReferences(query.state.error),
    refetchOnReconnect: (query) => isKdsPageFocused() && canRefreshReferences(query.state.error),
  });
  const detail = useQuery({
    queryKey: ["99food-production-detail", tenantId, userId, orderId],
    queryFn: () => api.get<Order>(root + "/" + orderId),
    enabled: Boolean(orderId),
    retry: false,
  });
  const accept = useMutation({
    mutationFn: () => api.post(root + "/" + orderId + "/accept", { confirm: true }),
    onSettled: () => detail.refetch(),
  });

  async function openReceipt(paper: 58 | 80) {
    setPrintError(false);
    const popup = window.open("about:blank", "_blank");
    if (!popup) {
      setPrintError(true);
      return;
    }
    popup.opener = null;
    try {
      const markup = await api.get<string>(root + "/" + orderId + "/receipt?paper_mm=" + paper);
      const url = URL.createObjectURL(new Blob([markup], { type: "text/html" }));
      popup.location.replace(url);
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch {
      popup.close();
      setPrintError(true);
    }
  }

  if (!orders.data || orders.isError) return null;
  const order = detail.isError ? undefined : detail.data;

  return (
    <section className="space-y-3 rounded-lg border p-4" aria-label="Pedidos 99Food">
      <h2 className="font-semibold">Pedidos 99Food</h2>
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Pedido 99Food" value={orderId} disabled={accept.isPending}
          onChange={(event) => { accept.reset(); setOrderId(event.target.value); setPrintError(false); }}>
          <option value="">Selecione um pedido</option>
          {orders.data.orders.map((id) => <option key={id} value={id}>{id}</option>)}
        </select>
        <Button variant="outline" onClick={() => { void orders.refetch(); if (orderId) void detail.refetch(); }}>
          Atualizar
        </Button>
      </div>
      {detail.isError && <p role="status">Pedido 99Food indisponível.</p>}
      {order && (
        <div className="space-y-2">
          <p className="break-words">Pedido 99Food <span className="font-mono">{order.order_id}</span> · Conferência {order.order_index}</p>
          <ul>{order.items.map((item, index) => <li key={index}>{item.quantity} × {item.name}</li>)}</ul>
          {order.state === "ready" && (
            <Button disabled={accept.isPending || detail.isFetching} onClick={() => accept.mutate()}>Aceitar pedido</Button>
          )}
          {order.state === "pending" && <p role="status">Aceite pendente de confirmação.</p>}
          {order.state === "unavailable" && <p role="status">Pedido indisponível para aceite.</p>}
          {order.state === "accepted" && (
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={() => void openReceipt(58)}>Comprovante 58 mm</Button>
              <Button variant="outline" onClick={() => void openReceipt(80)}>Comprovante 80 mm</Button>
            </div>
          )}
          {accept.isError && <p role="status">Não foi possível confirmar o aceite.</p>}
          {printError && <p role="status">Não foi possível abrir o comprovante.</p>}
        </div>
      )}
    </section>
  );
}
