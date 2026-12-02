"use client";

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";

interface Quote {
  price_cents: number;
  expires_at: string;
  distance_meters: number | null;
}

export function useFood99QuoteAvailability(tenantId: number | null, allowed: boolean) {
  return useQuery({
    queryKey: ["99entrega-availability", tenantId],
    queryFn: () => api.get<{ enabled: boolean }>("/api/admin/99entrega/availability"),
    enabled: tenantId !== null && allowed,
    staleTime: 60000,
  });
}

export function Food99QuoteAction({ orderId }: { orderId: number }) {
  const [open, setOpen] = useState(false);
  const [vehicle, setVehicle] = useState("entrega_moto");
  const quote = useMutation({
    mutationFn: () => api.post<Quote>(`/api/admin/99entrega/orders/${orderId}/quote`, { vehicle_type: vehicle }),
  });

  return (
    <div className="space-y-2">
      <Button type="button" variant="outline" className="min-h-10 w-full gap-2 border-yellow-300"
        aria-expanded={open} onClick={() => setOpen((value) => !value)}>
        Cotar pela 99Entrega
      </Button>
      {open && <div className="space-y-2 rounded-lg border border-slate-200 p-3 text-sm">
        <label className="flex items-center justify-between gap-2">
          Veículo
          <select value={vehicle} disabled={quote.isPending} className="rounded-md border border-slate-200 p-2"
            onChange={(event) => { quote.reset(); setVehicle(event.target.value); }}>
            <option value="entrega_moto">Moto</option>
            <option value="entrega_car">Carro</option>
          </select>
        </label>
        <Button type="button" size="sm" disabled={quote.isPending} onClick={() => quote.mutate()}>
          {quote.isPending ? "Consultando…" : quote.data ? "Atualizar cotação" : "Consultar preço"}
        </Button>
        {quote.data && <p role="status">
          <strong>{new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(quote.data.price_cents / 100)}</strong>
          {typeof quote.data.distance_meters === "number" && ` · ${(quote.data.distance_meters / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} km`}
          {` · válida até ${new Date(quote.data.expires_at).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`}
        </p>}
        {quote.isError && <p role="alert" className="text-red-700">
          {quote.error instanceof ApiError ? quote.error.message : "Não foi possível consultar a cotação."}
        </p>}
      </div>}
    </div>
  );
}
