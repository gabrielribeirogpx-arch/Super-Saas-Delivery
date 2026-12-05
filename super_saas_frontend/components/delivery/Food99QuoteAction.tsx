"use client";

import { useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";

interface Quote {
  quote_id?: string;
  price_cents: number;
  expires_at: string;
  distance_meters: number | null;
  duration_minutes?: number | null;
}

export function useFood99QuoteAvailability(tenantId: number | null, allowed: boolean) {
  return useQuery({
    queryKey: ["99entrega-availability", tenantId],
    queryFn: () => api.get<{ enabled: boolean }>("/api/admin/99entrega/availability"),
    enabled: tenantId !== null && allowed,
    staleTime: 60000,
  });
}

const addressFields = [
  ["street", "Logradouro"], ["number", "Número"], ["neighborhood", "Bairro"],
  ["city", "Cidade"], ["state", "UF"], ["cep", "CEP"], ["complement", "Complemento"],
] as const;

export function Food99QuoteAction({ orderId, marketplace = false, dispatch, dispatchBlocked = false }: {
  orderId: number | string;
  marketplace?: boolean;
  dispatch?: ReactNode;
  dispatchBlocked?: boolean;
}) {
  const endpoint = marketplace ? "/api/admin/99food/entrega" : "/api/admin/99entrega";
  const activation = useMutation({
    mutationFn: () => api.post("/api/admin/99food/entrega/activate"),
  });
  const [open, setOpen] = useState(false);
  const [editAddresses, setEditAddresses] = useState(false);
  const [addresses, setAddresses] = useState<Record<string, Record<string, string>>>({});
  const [weight, setWeight] = useState("");
  const queryClient = useQueryClient();
  const [vehicle, setVehicle] = useState("entrega_moto");
  const quote = useMutation({
    mutationFn: () => api.post<Quote>(`${endpoint}/orders/${orderId}/quote`, { vehicle_type: vehicle, ...(marketplace && editAddresses ? addresses : {}) }),
  });

  const contract = useMutation({
    mutationFn: (quoteId: string) => api.post(`${endpoint}/orders/${orderId}/contract`, { quote_id: quoteId, package_weight: weight }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["tenant-delivery-orders"] }),
  });
  const expires = quote.data ? Date.parse(quote.data.expires_at) : 0;

  return (
    <section className="space-y-3 text-sm">
      <div className={dispatch ? "grid grid-cols-[repeat(auto-fit,minmax(min(100%,12.5rem),1fr))] gap-2" : undefined}>
        {dispatch}
        <Button type="button" variant="outline"
          className="h-auto min-h-10 w-full gap-2 whitespace-nowrap rounded-xl border-yellow-200 bg-yellow-50/60 px-2 py-2 font-semibold leading-tight text-slate-900 shadow-sm hover:border-yellow-300 hover:bg-yellow-100"
          aria-expanded={open} onClick={() => setOpen((value) => !value)}>
          <span className="grid h-6 w-8 shrink-0 place-items-center rounded-md bg-white ring-1 ring-yellow-100">
            <img src="/brand/99.png" alt="" width={20} height={20} />
          </span>
          Cotar entrega pela 99
        </Button>
      </div>
      {open && <div className="space-y-3 rounded-xl border border-yellow-100 bg-gradient-to-br from-yellow-50/60 to-white p-3 shadow-sm">
        {marketplace && !activation.isSuccess && (
          <Button type="button" size="sm" variant="outline" disabled={activation.isPending || quote.isPending}
            onClick={() => activation.mutate()}>
            {activation.isPending ? "Ativando…" : "Ativar Entrega na 99Food"}
          </Button>
        )}
        {activation.isSuccess && <p role="status">Entrega ativada para a loja.</p>}
        {activation.isError && <p role="alert" className="text-red-700">
          {activation.error instanceof ApiError ? activation.error.message : "Não foi possível ativar a Entrega."}
        </p>}
        <label className="flex items-center justify-between gap-2">
          Veículo
          <select value={vehicle} disabled={quote.isPending} className="rounded-md border border-slate-200 p-2"
            onChange={(event) => { quote.reset(); setVehicle(event.target.value); }}>
            <option value="entrega_moto">Moto</option>
            <option value="entrega_car">Carro</option>
          </select>
        </label>
        {marketplace && quote.error instanceof ApiError && quote.error.status === 422 && !editAddresses && (
          <Button type="button" size="sm" variant="outline" onClick={() => setEditAddresses(true)}>Preencher endereços</Button>
        )}
        {marketplace && editAddresses && ([
          ["pickup_address", "Endereço de coleta"], ["dropoff_address", "Endereço de entrega"],
        ] as const).map(([key, label]) => (
          <fieldset key={key} className="grid grid-cols-2 gap-2" disabled={quote.isPending}>
            <legend className="font-medium">{label}</legend>
            {addressFields.map(([field, fieldLabel]) => (
              <label key={field} className="block min-w-0">
                {fieldLabel}
                <input value={addresses[key]?.[field] ?? ""} maxLength={120}
                  className="block w-full rounded-md border border-slate-200 p-1"
                  onChange={(event) => setAddresses((current) => ({
                    ...current,
                    [key]: { ...current[key], [field]: event.target.value },
                  }))}
                />
              </label>
            ))}
          </fieldset>
        ))}
        <Button type="button" size="sm" disabled={quote.isPending || activation.isPending || contract.isPending} onClick={() => { contract.reset(); quote.mutate(); }}>
          {quote.isPending ? "Consultando…" : quote.data ? "Atualizar cotação" : "Consultar preço"}
        </Button>
        {quote.data && <p role="status">
          <strong>{new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(quote.data.price_cents / 100)}</strong>
          {typeof quote.data.distance_meters === "number" && ` · ${(quote.data.distance_meters / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} km`}
          {typeof quote.data.duration_minutes === "number" && ` · ${quote.data.duration_minutes} min`}
          {` · válida até ${new Date(quote.data.expires_at).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`}
        </p>}
        {!marketplace && quote.data?.quote_id && (
          <div className="space-y-2 border-t border-yellow-100 pt-3">
            <label className="flex flex-wrap items-center justify-between gap-2">
              Peso do pacote
              <select value={weight} disabled={contract.isPending} onChange={(event) => setWeight(event.target.value)}
                className="rounded-md border border-slate-200 bg-white p-2">
                <option value="">Selecione</option>
                <option value="1kg">Até 1 kg</option>
                <option value="5kg">Até 5 kg</option>
                <option value="10kg">Até 10 kg</option>
              </select>
            </label>
            <Button type="button" className="w-full" disabled={dispatchBlocked || !weight || contract.isPending || quote.isPending || expires <= Date.now()}
              onClick={() => {
                if (quote.data?.quote_id && expires > Date.now()) contract.mutate(quote.data.quote_id);
              }}>
              {contract.isPending ? "Contratando…" : "Confirmar contratação"}
            </Button>
          </div>
        )}
        {contract.isError && <p role="alert" className="text-red-700">
          {contract.error instanceof ApiError ? contract.error.message : "Não foi possível confirmar a contratação."}
        </p>}
        {quote.isError && <p role="alert" className="text-red-700">
          {quote.error instanceof ApiError ? quote.error.message : "Não foi possível consultar a cotação."}
        </p>}
      </div>}
    </section>
  );
}

const entrega99Statuses: Record<string, string> = {
  pending: "Aguardando confirmação da 99",
  finding: "Buscando entregador",
  waiting: "Aguardando coleta",
  delivering: "Em rota",
  completed: "Entregue",
  canceled: "Cancelada",
  closed: "Encerrada pela 99",
};

export function Food99BookedDelivery({ orderId, status }: { orderId: number; status: string }) {
  const queryClient = useQueryClient();
  const refresh = useMutation({
    mutationFn: () => api.post(`/api/admin/99entrega/orders/${orderId}/refresh`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["tenant-delivery-orders"] }),
  });
  return (
    <div className="space-y-2 rounded-xl border border-yellow-200 bg-yellow-50 p-3 text-sm">
      <p role="status"><strong>Entrega pela 99</strong> · {entrega99Statuses[status] ?? "Aguardando atualização"}</p>
      {!["completed", "canceled", "closed"].includes(status) && <Button type="button" variant="outline" size="sm"
        disabled={refresh.isPending} onClick={() => refresh.mutate()}>
        {refresh.isPending ? "Atualizando…" : "Atualizar status da 99"}
      </Button>}
      {refresh.isError && <p role="alert" className="text-red-700">
        {refresh.error instanceof ApiError ? refresh.error.message : "Não foi possível atualizar a entrega."}
      </p>}
    </div>
  );
}
