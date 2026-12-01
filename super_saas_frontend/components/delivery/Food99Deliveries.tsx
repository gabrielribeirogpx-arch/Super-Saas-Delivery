"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { api, ApiError } from "@/lib/api";

const endpoint = "/api/delivery/99food/orders";

interface Food99Delivery {
  food99_order_id: string;
  daily_order_number: number | null;
  status: "ready" | "out_for_delivery";
  delivery_type: number | null;
  delivery_address: string | null;
}

function DeliveryCard({ order }: { order: Food99Delivery }) {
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
    <Card>
      <CardHeader className="flex flex-row items-center justify-between gap-3 space-y-0">
        <CardTitle>#{order.daily_order_number ?? order.food99_order_id}</CardTitle>
        <img src="/brand/99food.png" alt="99Food" width={48} height={48} className="size-12 shrink-0" />
      </CardHeader>
      <CardContent className="space-y-3">
        <Badge variant="secondary">{enRoute ? "Em rota" : "Pronto"}</Badge>
        <p className="text-sm text-slate-600">Pedido de teste · {order.food99_order_id}</p>
        {own && order.delivery_address && <p className="text-sm">{order.delivery_address}</p>}
        {partner ? (
          <p className="text-sm text-slate-600">A 99Food gerencia a coleta e a entrega.</p>
        ) : (
          <Button disabled={mutation.isPending} onClick={() => mutation.mutate()}>
            {mutation.isPending ? "Atualizando…" : {
              dispatch: "Saiu para entrega",
              delivered: "Confirmar entrega",
              check: "Conferir modalidade",
            }[action]}
          </Button>
        )}
        {mutation.isError && (
          <p role="alert" className="text-sm text-red-700">
            {mutation.error instanceof ApiError ? mutation.error.message : "Não foi possível atualizar a entrega."}
          </p>
        )}
      </CardContent>
    </Card>
  );
}

export function Food99Deliveries({ tenantId }: { tenantId?: number }) {
  const orders = useQuery({
    queryKey: ["food99-deliveries", tenantId],
    queryFn: () => api.get<Food99Delivery[]>(endpoint),
    enabled: Boolean(tenantId),
    refetchInterval: 10000,
  });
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
        {section.orders.map((order) => <DeliveryCard key={order.food99_order_id} order={order} />)}
      </div>
    </section>
  ));
}
