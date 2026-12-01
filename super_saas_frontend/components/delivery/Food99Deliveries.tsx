"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Bike, MapPin, Package } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";

const endpoint = "/api/delivery/99food/orders";

export interface Food99Delivery {
  food99_order_id: string;
  daily_order_number: number | null;
  status: "ready" | "out_for_delivery";
  delivery_type: number | null;
  created_at?: string | null;
  delivery_address: string | null;
}

export function Food99DeliveryCard({ order }: { order: Food99Delivery }) {
  const queryClient = useQueryClient();
  const own = order.delivery_type === 2;
  const partner = order.delivery_type === 1;
  const enRoute = order.status === "out_for_delivery";
  const action = own ? (enRoute ? "delivered" : "dispatch") : "check";
  const mutation = useMutation({
    mutationFn: () => api.post(`${endpoint}/${order.food99_order_id}/${action}`),
    onSettled: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["food99-deliveries"] }),
        queryClient.invalidateQueries({ queryKey: ["kds"] }),
      ]);
    },
  });

  return (
    <Card className="flex h-full min-w-0 flex-col overflow-hidden rounded-2xl border-slate-200/80 shadow-sm transition-shadow hover:shadow-md">
      <div className={enRoute ? "h-0.5 bg-violet-500" : "h-0.5 bg-amber-500"} aria-hidden="true" />
      <CardHeader className="space-y-0 p-5 pb-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <CardTitle className="text-base font-bold tracking-tight text-slate-950">Pedido #{order.daily_order_number ?? order.food99_order_id}</CardTitle>
            <p className="mt-1 inline-flex rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
              {own ? "Entrega própria" : partner ? "Entrega pela plataforma" : "Modalidade a conferir"}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <span className={`rounded-full px-2.5 py-1 text-xs font-bold ${enRoute ? "bg-violet-50 text-violet-800" : "bg-amber-50 text-amber-800"}`}>
              {enRoute ? "Em rota" : "Pronto para entrega"}
            </span>
            <img src="/brand/99food.png" alt="99Food" width={40} height={40} className="size-10 shrink-0" />
          </div>
        </div>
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
        {own && !enRoute && (
          <div className="flex items-center gap-2 rounded-xl bg-amber-50 px-3 py-2.5 text-sm font-medium text-amber-900">
            <Package size={16} className="shrink-0" aria-hidden="true" />Aguardando despacho
          </div>
        )}
        <div className="mt-auto border-t border-slate-100 pt-4">
          {partner ? (
            <p className="text-sm text-slate-600">A 99Food gerencia a coleta e a entrega.</p>
          ) : (
            <Button type="button" variant={enRoute ? "outline" : "default"}
              className={`h-auto min-h-10 w-full gap-2 whitespace-normal px-2 py-2 font-semibold leading-tight ${enRoute ? "border-slate-200 text-slate-700 hover:bg-slate-50" : "bg-red-600 text-white hover:bg-red-700"}`}
              disabled={mutation.isPending} onClick={() => mutation.mutate()}>
              {action === "dispatch" && <Bike size={16} aria-hidden="true" />}
              {mutation.isPending ? "Atualizando…" : {
                dispatch: "Iniciar entrega",
                delivered: "Marcar entregue",
                check: "Conferir modalidade",
              }[action]}
              {action === "dispatch" && !mutation.isPending && <ArrowRight size={15} aria-hidden="true" />}
            </Button>
          )}
        </div>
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
  if (!orders.data?.length) return null;

  const sections = [
    { title: "Entrega própria · 99Food", orders: orders.data.filter((order) => order.delivery_type === 2) },
    { title: "Entrega pela plataforma · 99Food", orders: orders.data.filter((order) => order.delivery_type === 1) },
    { title: "99Food · Modalidade a conferir", orders: orders.data.filter((order) => order.delivery_type !== 1 && order.delivery_type !== 2) },
  ];
  return sections.filter((section) => section.orders.length).map((section) => (
    <section key={section.title} className="space-y-3">
      <h2 className="text-base font-semibold">{section.title}</h2>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {section.orders.map((order) => <Food99DeliveryCard key={order.food99_order_id} order={order} />)}
      </div>
    </section>
  ));
}
