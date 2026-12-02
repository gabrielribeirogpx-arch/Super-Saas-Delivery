"use client";

import { Food99QuoteAction } from "./Food99QuoteAction";
import { useState } from "react";
import { useSession } from "@/hooks/use-session";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Bike, MapPin, Package } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { DeliveryCardHeader } from "./DeliveryCardHeader";
import { api, ApiError } from "@/lib/api";

const endpoint = "/api/delivery/99food/orders";

export interface Food99Delivery {
  food99_order_id: string;
  daily_order_number: number | null;
  status: "ready" | "out_for_delivery" | "delivered";
  delivery_type: number | null;
  created_at?: string | null;
  driver_name?: string | null;
  delivery_address: string | null;
}

function Food99DriverAssignment({ order }: { order: Food99Delivery }) {
  const { data: session } = useSession();
  const tenantId = session?.tenant_id;
  const queryClient = useQueryClient();
  const [driverId, setDriverId] = useState("");
  const drivers = useQuery({
    queryKey: ["admin-delivery-users", tenantId],
    queryFn: () => api.get<{ id: number; name: string; active: boolean }[]>(`/api/admin/${tenantId}/delivery-users`),
    enabled: Boolean(tenantId && ["owner", "admin"].includes(session?.role ?? "")),
  });
  const assignment = useMutation({
    mutationFn: (id: number) => api.patch(`${endpoint}/${order.food99_order_id}/driver`, { driver_id: id }),
    onSuccess: () => {
      setDriverId("");
      return queryClient.invalidateQueries({ queryKey: ["food99-deliveries"] });
    },
  });
  const available = drivers.data?.filter((driver) => driver.active) ?? [];
  return (
    <div className="space-y-2">
      {order.driver_name && <p className="text-sm">Entregador da loja: <strong>{order.driver_name}</strong></p>}
      {available.length > 0 && <form className="flex flex-wrap gap-2" onSubmit={(event) => {
        event.preventDefault();
        if (driverId && !assignment.isPending) assignment.mutate(Number(driverId));
      }}>
        <select aria-label="Entregador da loja" className="min-w-0 flex-1 rounded-md border border-slate-200 px-2 text-sm"
          value={driverId} onChange={(event) => setDriverId(event.target.value)} disabled={assignment.isPending}>
          <option value="">Selecione o entregador da loja</option>
          {available.map((driver) => <option key={driver.id} value={driver.id}>{driver.name}</option>)}
        </select>
        <Button type="submit" variant="outline" disabled={!driverId || assignment.isPending}>
          {assignment.isPending ? "Atribuindo…" : "Atribuir entregador"}
        </Button>
      </form>}
      {assignment.isError && <p role="alert" className="text-sm text-red-700">
        {assignment.error instanceof ApiError ? assignment.error.message : "Não foi possível atribuir o entregador."}
      </p>}
    </div>
  );
}

export function Food99DeliveryCard({ order }: { order: Food99Delivery }) {
  const { data: session } = useSession();
  const quoteAccess = useQuery({
    queryKey: ["99food-entrega-availability", session?.tenant_id],
    queryFn: () => api.get<{ enabled: boolean }>("/api/admin/99food/entrega/availability"),
    enabled: order.delivery_type === 2 && order.status === "ready" && !order.driver_name
      && Boolean(session?.tenant_id && ["owner", "admin"].includes(session?.role ?? "")),
    staleTime: 60000,
  });
  const queryClient = useQueryClient();
  const own = order.delivery_type === 2;
  const partner = order.delivery_type === 1;
  const enRoute = order.status === "out_for_delivery";
  const completed = order.status === "delivered";
  const action = enRoute ? "delivered" : "dispatch";
  const modality = useQuery({
    queryKey: ["food99-delivery-mode", order.food99_order_id],
    enabled: !own && !partner && order.status === "ready",
    retry: false,
    retryOnMount: false,
    refetchOnWindowFocus: false,
    staleTime: Infinity,
    queryFn: async () => {
      await api.post(`${endpoint}/${order.food99_order_id}/check`);
      await queryClient.invalidateQueries({ queryKey: ["food99-deliveries"] });
      return true;
    },
  });
  const mutation = useMutation({
    mutationFn: () => api.post(`${endpoint}/${order.food99_order_id}/${action}`),
    onSettled: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["food99-deliveries"] }),
        queryClient.invalidateQueries({ queryKey: ["kds"] }),
      ]);
    },
  });

  const canQuote = own && order.status === "ready" && !order.driver_name && quoteAccess.data?.enabled;
  const dispatchButton = (
    <Button type="button" variant={enRoute ? "outline" : "default"}
      className={`h-auto min-h-10 w-full gap-2 whitespace-normal px-2 py-2 font-semibold leading-tight ${enRoute ? "border-slate-200 text-slate-700 hover:bg-slate-50" : "bg-red-600 text-white hover:bg-red-700"}`}
      disabled={mutation.isPending} onClick={() => mutation.mutate()}>
      {action === "dispatch" && <Bike size={16} aria-hidden="true" />}
      {mutation.isPending ? "Atualizando…" : {
        dispatch: "Iniciar entrega",
        delivered: "Marcar entregue",
      }[action]}
      {action === "dispatch" && !mutation.isPending && <ArrowRight size={15} aria-hidden="true" />}
    </Button>
  );

  return (
    <Card className="flex min-w-0 flex-col overflow-hidden rounded-2xl border-slate-200/80 shadow-sm transition-shadow hover:shadow-md">
      <div className={enRoute ? "h-0.5 bg-violet-500" : "h-0.5 bg-amber-500"} aria-hidden="true" />
      <CardHeader className="space-y-0 p-5 pb-4">
        <DeliveryCardHeader
          number={order.daily_order_number ?? order.food99_order_id}
          mode={own ? "Entrega própria" : partner ? "Entrega da plataforma" : completed || modality.isError ? "Entrega a identificar" : "Identificando quem entrega…"}
          status={completed ? "Entregue" : enRoute ? "Em rota" : "Pronto para entrega"}
          tone={completed ? "bg-emerald-50 text-emerald-800" : enRoute ? "bg-violet-50 text-violet-800" : "bg-amber-50 text-amber-800"}
          brand={<img src="/brand/99food.png" alt="99Food" width={40} height={40} className="size-10 shrink-0" />}
        />
      </CardHeader>
      <CardContent className="flex flex-1 flex-col gap-4 px-5 pb-5 pt-0">
        <p className="break-words text-xs text-slate-600">Pedido de teste · {order.food99_order_id}</p>
        {own && order.delivery_address && (
          <div className="flex min-w-0 items-start gap-3">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-600"><MapPin className="h-4 w-4" aria-hidden="true" /></span>
            <div className="min-w-0">
              <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Endereço de entrega</p>
              <p className="mt-0.5 break-words text-sm leading-5 text-slate-800">{order.delivery_address}</p>
            </div>
          </div>
        )}
        {own && order.status === "ready" && (
          <div className="flex items-center gap-2 rounded-xl bg-amber-50 px-3 py-2.5 text-sm font-medium text-amber-900">
            <Package size={16} className="shrink-0" aria-hidden="true" />Aguardando despacho
          </div>
        )}
        {own && !completed && <Food99DriverAssignment order={order} />}
        {!completed && <div className="mt-auto border-t border-slate-100 pt-4">
          {partner ? (
            <p className="text-sm text-slate-600">A 99Food gerencia a coleta e a entrega.</p>
          ) : own ? (
            canQuote ? <Food99QuoteAction orderId={order.food99_order_id} marketplace dispatch={dispatchButton} /> : dispatchButton
          ) : modality.isError && (
            <div className="space-y-2">
              <p role="alert" className="text-sm text-red-700">Não foi possível identificar quem entrega.</p>
              <Button type="button" variant="outline" disabled={modality.isFetching} onClick={() => void modality.refetch()}>Tentar novamente</Button>
            </div>
          )}
        </div>}
        {mutation.isError && (
          <p role="alert" className="text-sm text-red-700">
            {mutation.error instanceof ApiError ? mutation.error.message : "Não foi possível atualizar a entrega."}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

export function useFood99Deliveries(tenantId?: number) {
  return useQuery({
    queryKey: ["food99-deliveries", tenantId],
    queryFn: () => api.get<Food99Delivery[]>(endpoint),
    enabled: Boolean(tenantId),
    refetchInterval: 10000,
  });
}

export function Food99Deliveries({ tenantId }: { tenantId?: number }) {
  const orders = useFood99Deliveries(tenantId);
  if (orders.isError) return <p role="alert" className="text-sm text-red-700">Não foi possível consultar as entregas da 99Food.</p>;
  const active = orders.data?.filter((order) => order.status !== "delivered") ?? [];
  if (!active.length) return null;

  const sections = [
    { title: "Entrega própria · 99Food", orders: active.filter((order) => order.delivery_type === 2) },
    { title: "Entrega pela plataforma · 99Food", orders: active.filter((order) => order.delivery_type === 1) },
    { title: "99Food · Modalidade a conferir", orders: active.filter((order) => order.delivery_type !== 1 && order.delivery_type !== 2) },
  ];
  return sections.filter((section) => section.orders.length).map((section) => (
    <section key={section.title} className="space-y-3">
      <h2 className="text-base font-semibold">{section.title}</h2>
      <div className="grid items-start gap-4 md:grid-cols-2 xl:grid-cols-3">
        {section.orders.map((order) => <Food99DeliveryCard key={order.food99_order_id} order={order} />)}
      </div>
    </section>
  ));
}
