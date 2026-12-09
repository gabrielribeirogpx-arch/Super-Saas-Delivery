"use client";

import { Food99BookedDelivery, Food99QuoteAction, useFood99QuoteAvailability } from "@/components/delivery/Food99QuoteAction";
import { DeliveryCardHeader } from "@/components/delivery/DeliveryCardHeader";
import { Food99DeliveryCard, useFood99Deliveries } from "@/components/delivery/Food99Deliveries";
import { PartnerDeliveryCard, useIFoodPartnerDeliveries, type PartnerDelivery } from "@/components/ifood-partner-deliveries";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useParams } from "next/navigation";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Bike, CheckCircle2, ChevronRight, Clock3, MapPin, Navigation2, Package, Phone, RefreshCw, Search, Truck, UserRound } from "lucide-react";
import { AccessDenied } from "@/components/access-denied";
import { isForbiddenError, RequestErrorState } from "@/components/request-error-state";

import { DelMatchDispatchStatus, DelMatchPreview, isDelMatchDispatchCandidate } from "@/components/delivery/DelMatchPreview";
import { IFoodOnDemandAction, ifoodShipmentQuery } from "@/components/delivery/IFoodOnDemandAction";
import { DeliveryEtaBadge } from "@/components/delivery/DeliveryEtaBadge";
import { Button } from "@/components/ui/button";
import { LoadingExperience } from "@/components/ui/loading-experience";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { ApiError, api } from "@/lib/api";
import { authApi } from "@/lib/auth";

interface DeliveryAddress {
  street?: string | null;
  number?: string | null;
  neighborhood?: string | null;
  complement?: string | null;
}

interface DeliveryOrder {
  order_type?: string | null;
  dispatch_reserved?: boolean;
  delmatch_reference?: string | null;
  delmatch_dispatch?: "pending" | "requested";
  id: number;
  daily_order_number?: number | null;
  channel?: string | null;
  status: string;
  cliente_nome: string;
  cliente_telefone: string;
  endereco: string;
  created_at?: string | null;
  ready_at?: string | null;
  out_for_delivery_at?: string | null;
  start_delivery_at?: string | null;
  delivery_address?: DeliveryAddress | null;
  assigned_delivery_user_id?: number | null;
  assigned_delivery_user_name?: string | null;
  tracking_token?: string | null;
  ifood_on_demand?: boolean;
  entrega99_delivery?: string | null;
}

const STATUS_LABEL: Record<string, string> = {
  READY: "Pronto para entrega",
  PRONTO: "Pronto para entrega",
  OUT_FOR_DELIVERY: "Saiu para entrega",
  SAIU: "Saiu para entrega",
  SAIU_PARA_ENTREGA: "Saiu para entrega",
  DELIVERED: "Entregue",
  ENTREGUE: "Entregue",
};

function isOrderOutForDelivery(status: string): boolean {
  return ["OUT_FOR_DELIVERY", "SAIU", "SAIU_PARA_ENTREGA"].includes(status.toUpperCase());
}

function formatAddress(order: DeliveryOrder): string {
  const address = order.delivery_address;
  if (!address) return order.endereco || "Não informado";

  const street = (address.street ?? "").trim();
  const number = (address.number ?? "").trim();
  const neighborhood = (address.neighborhood ?? "").trim();
  const complement = (address.complement ?? "").trim();

  const streetWithNumber = [street, number].filter(Boolean).join(", ");
  const streetSection = streetWithNumber || street;

  const locationSection = [streetSection, neighborhood].filter(Boolean).join(" – ");
  const completeAddress = [locationSection, complement].filter(Boolean).join(" • ");

  return completeAddress || order.endereco || "Não informado";
}

function getElapsedMinutesFrom(referenceDate: string | null | undefined, nowMs: number): number | null {
  if (!referenceDate) return null;

  const parsed = new Date(referenceDate).getTime();
  if (Number.isNaN(parsed) || parsed > nowMs) return 0;

  return Math.floor((nowMs - parsed) / 60000);
}

function getTimeBadge(order: DeliveryOrder, nowMs: number): { label: string; className: string } | null {
  const upperStatus = (order.status || "").toUpperCase();

  const reference =
    upperStatus === "OUT_FOR_DELIVERY" || upperStatus === "SAIU" || upperStatus === "SAIU_PARA_ENTREGA"
      ? order.out_for_delivery_at ?? order.start_delivery_at
      : upperStatus === "READY" || upperStatus === "PRONTO"
        ? order.ready_at
        : null;

  const elapsed = getElapsedMinutesFrom(reference, nowMs);
  if (elapsed === null) return null;

  const hours = Math.floor(elapsed / 60);
  const minutes = elapsed % 60;
  const duration = hours ? `${hours} h${minutes ? ` ${minutes} min` : ""}` : `${minutes} min`;
  const label = `${isOrderOutForDelivery(order.status) ? "Em rota" : "Pronto"} há ${duration}`;
  if (elapsed < 10) return { label, className: "bg-emerald-50 text-emerald-800" };
  if (elapsed <= 20) return { label, className: "bg-slate-100 text-slate-700" };
  return { label, className: "bg-red-50 text-red-700" };
}

type DeliveryStage = "waiting" | "ready" | "route" | "completed" | "cancelled" | "problem";
type DeliveryView = "active" | "completed" | "all";
const stages: Record<DeliveryStage, string> = {
  waiting: "Aguardando", ready: "Pronto para entrega", route: "Em rota", completed: "Concluída", cancelled: "Cancelada", problem: "Com problema",
};
const views = [
  { id: "active", label: "Entregas ativas", icon: Bike },
  { id: "completed", label: "Concluídas", icon: CheckCircle2 },
  { id: "all", label: "Todas as entregas", icon: Clock3 },
] as const;
const priority: Record<DeliveryStage, number> = { problem: 0, ready: 1, route: 2, waiting: 3, completed: 4, cancelled: 5 };
const filterClass = "min-h-10 min-w-0 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-600";

function logisticsStage(state: string, native: boolean): DeliveryStage {
  if (["DELIVERED", "CONCLUDED", "ENTREGUE"].includes(state)) return "completed";
  if (["CANCELLED", "CANCELED"].includes(state)) return "cancelled";
  if (state === "CANCELLATION_FAILED") return "problem";
  if (["DISPATCHED", "IN_ROUTE"].includes(state) || (native && isOrderOutForDelivery(state))) return "route";
  if (["READY", "PRONTO", "READY_TO_PICKUP"].includes(state)) return "ready";
  return "waiting";
}

function searchText(value: string) {
  return value.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().replace(/^#/, "").trim();
}

export default function AdminDeliveryPage() {
  const params = useParams<{ tenant_id: string }>();
  const queryClient = useQueryClient();
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [view, setView] = useState<DeliveryView>("active");
  const [search, setSearch] = useState("");
  const [provider, setProvider] = useState("all");
  const [stage, setStage] = useState("");
  const [sort, setSort] = useState("priority");

  const tenantId = useMemo(() => {
    const parsed = Number(params.tenant_id);
    return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
  }, [params.tenant_id]);

  const { data: currentUser, isLoading: meLoading } = useQuery({
    queryKey: ["admin-auth-me"],
    queryFn: () => authApi.me(),
  });

  const tenantMismatch =
    tenantId !== null &&
    currentUser?.tenant_id !== undefined &&
    Number(currentUser.tenant_id) !== Number(tenantId);

  useEffect(() => {
    const timer = window.setInterval(() => {
      setNowMs(Date.now());
    }, 30000);

    return () => window.clearInterval(timer);
  }, []);

  const ordersQuery = useQuery({
    queryKey: ["tenant-delivery-orders", tenantId],
    queryFn: () => api.get<DeliveryOrder[]>("/api/delivery/orders?status=READY,OUT_FOR_DELIVERY"),
    enabled: tenantId !== null && !tenantMismatch,
    refetchInterval: 10000,
  });

  const food99 = useFood99Deliveries(tenantMismatch ? undefined : tenantId ?? undefined);

  const canReadPartner = tenantId !== null && !tenantMismatch
    && ["owner", "admin", "operator", "cashier"].includes(currentUser?.role ?? "");
  const isOwner = currentUser?.role === "owner";
  const food99Quote = useFood99QuoteAvailability(tenantId, !tenantMismatch && (isOwner || currentUser?.role === "admin"));
  const partner = useIFoodPartnerDeliveries(tenantId, canReadPartner);
  const integration = useQuery({
    queryKey: ["tenant", tenantId, "ifood-integration"],
    queryFn: () => api.get<{ environment?: string; connection_status?: string }>("/api/admin/store/integrations/ifood"),
    enabled: canReadPartner && (isOwner || currentUser?.role === "admin"),
    staleTime: 60_000,
    retry: false,
  });
  const shipped = isOwner && tenantId !== null && !tenantMismatch ? (ordersQuery.data ?? []).filter((order) => order.ifood_on_demand) : [];
  const shipments = useQueries({
    queries: shipped.map(({ id }) => ({ ...ifoodShipmentQuery(tenantId, id), refetchInterval: 30_000 })),
  });
  const shipmentStatuses = new Map(shipped.map(({ id }, index) => [id, shipments[index]?.data?.shipment?.status]));

  const startDeliveryMutation = useMutation({
    mutationFn: (orderId: number) => api.patch(`/api/orders/${orderId}/start-delivery`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["tenant-delivery-orders", tenantId] }),
  });

  const completeDeliveryMutation = useMutation({
    mutationFn: (orderId: number) => api.patch(`/api/orders/${orderId}/complete-delivery`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["tenant-delivery-orders", tenantId] }),
  });

  if (meLoading || ordersQuery.isLoading) {
    return <LoadingExperience label="Preparando as entregas" />;
  }

  if (tenantId === null) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-600">
        Não foi possível identificar a loja.
      </div>
    );
  }

  if (tenantMismatch) {
    return <AccessDenied />;
  }

  if (isForbiddenError(ordersQuery.error)) return <AccessDenied />;

  if (ordersQuery.isError || !ordersQuery.data) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-600">
        {ordersQuery.error instanceof ApiError
          ? ordersQuery.error.message
          : "Não foi possível carregar os pedidos de entrega."}
      </div>
    );
  }

  const deliveries = partner.data?.deliveries ?? [];
  const nativeOrders = ordersQuery.data;
  const nativeRows = nativeOrders.map((order) => {
    const state = order.ifood_on_demand ? shipmentStatuses.get(order.id)?.toUpperCase() ?? "" : order.status.toUpperCase();
    return {
      order,
      delivery: null,
      food99Delivery: null,
      stage: order.entrega99_delivery === "canceled" ? "cancelled"
        : order.entrega99_delivery === "closed" ? "problem"
        : order.entrega99_delivery && !["delivering", "completed"].includes(order.entrega99_delivery) ? "waiting"
        : logisticsStage(state, !order.ifood_on_demand),
      provider: order.entrega99_delivery ? "99food" : order.ifood_on_demand ? "ifood" : "own",
      query: searchText([order.daily_order_number ?? order.id, order.cliente_nome, formatAddress(order), order.assigned_delivery_user_name].join(" ")),
      created: Date.parse(order.created_at ?? order.ready_at ?? ""),
      ready: Date.parse(order.ready_at ?? ""),
    };
  });
  const partnerRows = deliveries.map((delivery) => ({
    order: null,
    delivery,
    food99Delivery: null,
    stage: logisticsStage(delivery.state, false),
    provider: "ifood",
    query: searchText(delivery.display_id),
    created: Number.NaN,
    ready: Number.NaN,
  }));
  // Marketplace orders and Fomizero orders use separate IDs and may share display numbers.
  const food99Rows = (food99.data ?? []).map((delivery) => ({
    order: null,
    delivery: null,
    food99Delivery: delivery,
    stage: logisticsStage(delivery.status.toUpperCase(), true),
    provider: delivery.delivery_type === 2 ? "own" : "99food",
    query: searchText([delivery.daily_order_number, delivery.food99_order_id, delivery.delivery_address, "99Food pedido de teste"].join(" ")),
    created: Date.parse(delivery.created_at ?? ""),
    ready: Number.NaN,
  }));
  const rows = [...nativeRows, ...partnerRows, ...food99Rows];
  const count = (value: DeliveryStage) => rows.filter((row) => row.stage === value).length;
  const completedCount = count("completed");
  const activeCount = rows.length - completedCount - count("cancelled");
  const matchesView = (value: DeliveryStage) =>
    view === "all" || (view === "completed" ? value === "completed" : value !== "completed" && value !== "cancelled");
  const filtered = rows.filter((row) =>
    matchesView(row.stage)
    && (provider === "all" || row.provider === provider || (provider === "99food" && row.food99Delivery !== null))
    && (!stage || row.stage === stage) && row.query.includes(searchText(search)),
  ).sort((first, second) => {
    if (sort === "priority" && first.stage !== second.stage) return priority[first.stage] - priority[second.stage];
    const left = sort === "priority" ? first.ready || first.created : first.created;
    const right = sort === "priority" ? second.ready || second.created : second.created;
    if (!Number.isFinite(left) || !Number.isFinite(right)) {
      return Number(Number.isFinite(right)) - Number(Number.isFinite(left));
    }
    return sort === "recent" ? right - left : left - right;
  });
  const refreshing = food99.isFetching || ordersQuery.isFetching || partner.isFetching || integration.isFetching || shipments.some((shipment) => shipment.isFetching);
  const connectionStatus = integration.data?.connection_status ?? "";
  const ifoodConnected = ["linked", "configured"].includes(connectionStatus);
  const canQuoteIFood = !["unlinked", "configuration_required", "expired"].includes(connectionStatus);
  const ifoodRows = rows.filter((row) => row.provider === "ifood");

  function renderOrder(order: DeliveryOrder, storeId: number) {
    const fromFomizeroMenu = ["own_store", "public_menu"].includes(order.channel?.trim().toLowerCase() ?? "");
    const normalizedStatus = (order.status || "").toUpperCase();
    const statusLabel = STATUS_LABEL[normalizedStatus] ?? "Status indisponível";
    const shipmentState = order.ifood_on_demand ? shipmentStatuses.get(order.id)?.toUpperCase() : undefined;
    const shipmentStage = shipmentState ? logisticsStage(shipmentState, false) : null;
    const badgeLabel = order.entrega99_delivery
      ? normalizedStatus === "DELIVERED" ? "Entregue" : isOrderOutForDelivery(order.status) ? "Em rota" : "Entrega pela 99"
      : order.ifood_on_demand
      ? shipmentStage ? stages[shipmentStage] : "Entrega iFood"
      : statusLabel;
    const isReady = normalizedStatus === "READY" || normalizedStatus === "PRONTO";
    const isOutForDelivery = isOrderOutForDelivery(order.status);
    const formattedAddress = formatAddress(order);
    const waitTimeBadge = getTimeBadge(order, nowMs);
    const phoneDigits = (order.cliente_telefone || "").replace(/\D/g, "");
    const startPending = startDeliveryMutation.isPending && startDeliveryMutation.variables === order.id;
    const completePending = completeDeliveryMutation.isPending && completeDeliveryMutation.variables === order.id;
    const actionError = startDeliveryMutation.isError && startDeliveryMutation.variables === order.id
      ? startDeliveryMutation.error
      : completeDeliveryMutation.isError && completeDeliveryMutation.variables === order.id
        ? completeDeliveryMutation.error
        : null;

    const renderDispatch = (partnerPending: boolean) => <Button
      type="button" className="h-auto min-h-10 w-full gap-2 whitespace-normal bg-red-600 px-2 py-2 font-semibold leading-tight text-white hover:bg-red-700"
      onClick={() => startDeliveryMutation.mutate(order.id)}
      disabled={Boolean(order.dispatch_reserved || order.delmatch_dispatch) || startDeliveryMutation.isPending || partnerPending}
    >
      <Bike size={16} className="shrink-0" aria-hidden="true" />
      {startPending ? "Iniciando…" : "Iniciar entrega"}
      {!startPending && <ArrowRight size={15} className="shrink-0" aria-hidden="true" />}
    </Button>;

    return (
      <Card key={order.id} className="flex min-w-0 flex-col overflow-hidden rounded-2xl border-slate-200/80 shadow-sm transition-shadow hover:shadow-md">
        <div className={`h-0.5 w-full ${order.ifood_on_demand ? "bg-red-500" : isOutForDelivery ? "bg-violet-500" : "bg-amber-500"}`} aria-hidden="true" />
        <CardHeader className="space-y-0 p-5 pb-4">
          <DeliveryCardHeader
            number={order.daily_order_number ?? order.id}
            mode={order.delmatch_dispatch || order.ifood_on_demand || order.entrega99_delivery ? "Entrega da plataforma" : "Entrega própria"}
            status={badgeLabel}
            tone={shipmentStage === "completed" ? "bg-emerald-50 text-emerald-800"
              : shipmentStage === "problem" || shipmentStage === "cancelled" ? "bg-red-50 text-red-800"
              : isOutForDelivery || shipmentStage === "route" ? "bg-violet-50 text-violet-800"
              : "bg-amber-50 text-amber-800"}
            brand={fromFomizeroMenu ? (
              <img src="/brand/fomizero-simbolo.svg" width={40} height={40} className="size-10 shrink-0 object-contain" alt="Pedido do cardápio Fomizero" />
            ) : order.ifood_on_demand && <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-red-600">
              <img src="/brand/ifood.svg" width={23} height={13} className="brightness-0 invert" alt="iFood" />
            </span>}
          />
          {order.ifood_on_demand && <p className="mt-2 text-xs text-slate-600">Status do pedido: {statusLabel}</p>}
          {!order.ifood_on_demand && waitTimeBadge && <span className={`mt-3 inline-flex w-fit items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${waitTimeBadge.className}`}>
            <Clock3 className="h-3.5 w-3.5" aria-hidden="true" />
            {waitTimeBadge.label}
          </span>}
        </CardHeader>
        <CardContent className="flex flex-1 flex-col gap-4 px-5 pb-5 pt-0">
          {!order.ifood_on_demand && !order.entrega99_delivery && isOutForDelivery && <DeliveryEtaBadge orderId={order.id} />}

          <div className="grid gap-3 min-[480px]:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
          <div className="flex min-w-0 items-start gap-2">
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-600"><UserRound className="h-4 w-4" aria-hidden="true" /></span>
            <div className="min-w-0">
              <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Cliente</p>
              <p className="truncate text-sm font-semibold text-slate-900" title={order.cliente_nome || undefined}>{order.cliente_nome || "Cliente"}</p>
              {phoneDigits ? <a href={`tel:${phoneDigits}`} className="mt-0.5 inline-flex items-center gap-1 text-xs text-slate-600 underline-offset-2 hover:text-red-700 hover:underline">
                <Phone className="h-3 w-3" aria-hidden="true" />{order.cliente_telefone}
              </a> : <p className="mt-0.5 text-xs text-slate-500">Telefone não informado</p>}
            </div>
          </div>

          <div className="flex min-w-0 items-start gap-3">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-600"><MapPin className="h-4 w-4" aria-hidden="true" /></span>
            <div className="min-w-0">
              <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Endereço de entrega</p>
              <p className="mt-0.5 break-words text-sm leading-5 text-slate-800">{formattedAddress}</p>
            </div>
          </div>

          </div>

          {!order.ifood_on_demand && !order.entrega99_delivery && isOutForDelivery && (
            <div className="flex items-center gap-3 rounded-xl border border-slate-100 bg-slate-50 px-3 py-2.5">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-white text-red-600 shadow-sm"><Bike className="h-4 w-4" aria-hidden="true" /></span>
              <div className="min-w-0">
                <p className="text-[10px] font-bold uppercase tracking-wider text-slate-500">Entregador</p>
                <p className="truncate text-sm font-semibold text-slate-900">{order.assigned_delivery_user_name || (order.assigned_delivery_user_id ? `#${order.assigned_delivery_user_id}` : "Aguardando atribuição")}</p>
              </div>
            </div>
          )}

          {!order.dispatch_reserved && !order.delmatch_dispatch && !order.ifood_on_demand && !order.entrega99_delivery && isReady && <div className="flex items-center gap-2 rounded-xl bg-amber-50 px-3 py-2.5 text-sm font-medium text-amber-900">
            <Package size={16} className="shrink-0" aria-hidden="true" />Aguardando despacho
          </div>}
          <div className="mt-auto space-y-3 border-t border-slate-100 pt-4">
            {order.entrega99_delivery ? (
              <Food99BookedDelivery orderId={order.id} status={order.entrega99_delivery} />
            ) : isOwner && (order.ifood_on_demand || (canQuoteIFood && isReady && !order.assigned_delivery_user_id)) ? (
              <IFoodOnDemandAction dispatchBlocked={Boolean(order.dispatch_reserved || order.delmatch_dispatch)} orderId={order.id} tenantId={storeId} hasShipment={Boolean(order.ifood_on_demand)}
                managedStatus ownDispatchPending={startPending}
                ownDispatch={order.ifood_on_demand ? undefined : renderDispatch}
                refresh={() => { void ordersQuery.refetch(); }} />
            ) : isReady && !order.ifood_on_demand ? renderDispatch(false) : null}
            {order.dispatch_reserved && !order.delmatch_dispatch && (
              <p className="text-sm text-amber-900">Este pedido já tem um despacho reservado.</p>
            )}
            <DelMatchDispatchStatus state={order.delmatch_dispatch} reference={order.delmatch_reference} />
            {food99Quote.data?.enabled && isReady && !order.entrega99_delivery && !order.ifood_on_demand && !order.assigned_delivery_user_id && !order.start_delivery_at && (
              <Food99QuoteAction orderId={order.id} dispatchBlocked={Boolean(order.dispatch_reserved || order.delmatch_dispatch)} />
            )}
            {isOwner && isReady && isDelMatchDispatchCandidate(order) && !startDeliveryMutation.isPending && (
                <DelMatchPreview key={`${storeId}:${order.id}`} orderId={order.id} tenantId={storeId} />
              )}
            {!order.ifood_on_demand && !order.entrega99_delivery && isOutForDelivery && <div className="flex flex-col gap-2">
              {order.tracking_token && <Button asChild className="h-11 w-full min-w-0 justify-center gap-2 bg-red-600 px-3 font-semibold text-white hover:bg-red-700">
                <Link href={`/pedido/${encodeURIComponent(order.tracking_token)}`}>
                  <Navigation2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>Acompanhar no mapa</span>
                </Link>
              </Button>}
              <Button
                className="h-11 w-full border-slate-200 px-3 font-semibold text-slate-700 hover:bg-slate-50"
                variant="outline"
                onClick={() => completeDeliveryMutation.mutate(order.id)}
                disabled={completeDeliveryMutation.isPending}
              >
                {completePending ? "Concluindo..." : "Marcar entregue"}
              </Button>
            </div>}
            {actionError && <p role="alert" className="mt-2 text-xs text-red-700">{actionError instanceof ApiError ? actionError.message : "Não foi possível atualizar o pedido. Tente novamente."}</p>}
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="min-w-0 space-y-4 pb-8 text-slate-950">
      <header className="space-y-3">
        <p className="flex items-center gap-2 text-sm text-slate-600">Operação <ChevronRight size={14} aria-hidden="true" /> <span className="font-medium text-slate-950">Entregas</span></p>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-red-100 text-red-700"><Bike size={25} aria-hidden="true" /></span>
            <div><h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Entregas</h1>
              <p className="mt-0.5 text-sm text-slate-600">Gerencie e acompanhe as entregas do seu restaurante em um só lugar.</p></div>
          </div>
          <div className="flex flex-wrap gap-2" aria-label="Resumo das entregas carregadas">
            <span className="inline-flex items-center gap-2 rounded-full bg-violet-100 px-3 py-1.5 text-sm font-semibold text-violet-900"><Navigation2 size={16} aria-hidden="true" />{count("route")} em rota</span>
            <span className="inline-flex items-center gap-2 rounded-full bg-amber-100 px-3 py-1.5 text-sm font-semibold text-amber-900"><Package size={16} aria-hidden="true" />{count("ready")} prontas</span>
          </div>
        </div>
      </header>

      {canReadPartner && (
        <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-red-100 bg-gradient-to-r from-white via-rose-50 to-rose-100 p-4 shadow-sm sm:p-5" aria-labelledby="partner-delivery-title">
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <span className="grid size-14 shrink-0 place-items-center rounded-2xl bg-red-600 shadow-sm sm:size-16">
              <img src="/brand/ifood.svg" width={43} height={23} className="brightness-0 invert" alt="" />
            </span>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 id="partner-delivery-title" className="text-base font-bold sm:text-lg">Entregas parceiras iFood</h2>
                {ifoodConnected && <span className="rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-semibold text-emerald-900">Conectado</span>}
                {integration.data?.environment === "test" && <span className="rounded-full bg-white px-2.5 py-1 text-xs font-medium text-slate-700">Ambiente de teste</span>}
              </div>
              <p className="mt-1 text-sm text-slate-700">{partner.data?.enabled || ifoodConnected
                ? "Acompanhe as entregas realizadas pelo iFood."
                : partner.isPending ? "Consultando a integração…" : "Consulte a configuração em Integração iFood."}</p>
            </div>
          </div>
          <div className="flex w-full flex-wrap items-center gap-2 lg:w-auto">
            {(partner.data?.enabled || ifoodRows.length > 0) && (
              <dl className="flex flex-wrap gap-2" aria-label="Resumo das entregas iFood carregadas">
                {[
                  { label: "Em andamento", value: ifoodRows.filter((row) => row.stage === "ready" || row.stage === "route" || row.stage === "waiting").length },
                  { label: "Em rota", value: ifoodRows.filter((row) => row.stage === "route").length },
                  { label: "Concluídas listadas", value: ifoodRows.filter((row) => row.stage === "completed").length },
                ].map(({ label, value }) => <div key={label} className="flex flex-col-reverse rounded-xl border border-white/70 bg-white/80 px-3 py-1.5 shadow-sm">
                  <dt className="text-xs text-slate-700">{label}</dt><dd className="font-bold tabular-nums">{value}</dd>
                </div>)}
              </dl>
            )}
            <Button asChild variant="outline" size="sm"><Link href="/minha-loja/integracoes/ifood">Integração iFood</Link></Button>
          </div>
        </section>
      )}
      {partner.isError && <RequestErrorState error={partner.error} />}

      {food99.isError && <p role="alert" className="text-sm text-red-700">Não foi possível consultar as entregas da 99Food.</p>}

      <nav aria-label="Visão das entregas" className="flex flex-wrap gap-x-3 border-b border-slate-200 sm:gap-x-6">
        {views.map(({ id, icon: Icon, label }) => (
          <button key={id} type="button" aria-pressed={view === id} onClick={() => { setView(id); setStage(""); }}
            className={`flex min-h-11 items-center gap-2 border-b-2 px-1.5 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-600 sm:px-3 ${view === id ? "border-red-600 text-red-700" : "border-transparent text-slate-600 hover:text-slate-950"}`}>
            <Icon size={17} aria-hidden="true" />{label}
            <span className="rounded-full bg-slate-100 px-1.5 text-xs tabular-nums text-slate-700">{id === "completed" ? completedCount : id === "active" ? activeCount : rows.length}</span>
          </button>
        ))}
      </nav>

      <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-[minmax(14rem,1.7fr)_repeat(3,minmax(0,1fr))_auto]" aria-label="Filtros de entregas">
        <label className="relative min-w-0 sm:col-span-2 xl:col-span-1">
          <span className="sr-only">Buscar entregas</span>
          <Search size={17} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" aria-hidden="true" />
          <input type="search" placeholder="Pedido, cliente, endereço ou entregador" className={filterClass + " w-full pl-9"} value={search} onChange={(event) => setSearch(event.target.value)} />
        </label>
        <select aria-label="Modalidade logística" className={filterClass} value={provider} onChange={(event) => setProvider(event.target.value)}>
          <option value="all">Todas as modalidades</option><option value="own">Entrega própria</option><option value="ifood">Parceira iFood</option><option value="99food">99Food e 99Entrega</option>
        </select>
        <select aria-label="Status da entrega" className={filterClass} value={stage} onChange={(event) => setStage(event.target.value)}>
          <option value="">Todos os status</option>
          {(Object.keys(stages) as DeliveryStage[]).filter(matchesView)
            .map((key) => <option key={key} value={key}>{stages[key]}</option>)}
        </select>
        <select aria-label="Ordenação das entregas" className={filterClass} value={sort} onChange={(event) => setSort(event.target.value)}>
          <option value="priority">Prioridade operacional</option><option value="recent">Mais recentes</option><option value="oldest">Mais antigas</option>
        </select>
        <Button type="button" variant="outline" disabled={refreshing} className="min-h-10 gap-2"
          onClick={() => {
            void ordersQuery.refetch();
            void queryClient.invalidateQueries({ queryKey: ["food99-deliveries", tenantId] });
            if (canReadPartner) void partner.refetch();
            if (canReadPartner && (isOwner || currentUser?.role === "admin")) void integration.refetch();
            void queryClient.invalidateQueries({ queryKey: ["ifood-on-demand", tenantId] });
          }}>
          <RefreshCw size={16} className={refreshing ? "motion-safe:animate-spin" : undefined} aria-hidden="true" />{refreshing ? "Atualizando…" : "Atualizar"}
        </Button>
      </div>

      {view === "completed" && <p className="text-sm text-slate-600">
        Conclusões disponíveis nesta central. <Link href="/orders" className="font-semibold text-red-700 underline underline-offset-2">Consultar histórico de pedidos</Link>
      </p>}
      {filtered.length === 0 ? (
        <div role="status" className="rounded-2xl border border-dashed border-slate-300 bg-white p-8 text-center">
          <Bike size={24} className="mx-auto mb-2 text-slate-500" aria-hidden="true" />
          <p className="font-semibold">Nenhuma entrega nesta visão</p>
          {(search || provider !== "all" || stage) && <Button variant="ghost" onClick={() => { setSearch(""); setProvider("all"); setStage(""); }}>Limpar filtros</Button>}
        </div>
      ) : (
        <div className="grid min-w-0 items-start gap-4 md:grid-cols-2 xl:grid-cols-3">
          {filtered.map((row) => row.order ? renderOrder(row.order, tenantId)
            : row.food99Delivery ? <Food99DeliveryCard key={`99food-${row.food99Delivery.food99_order_id}`} order={row.food99Delivery} />
            : row.delivery && <PartnerDeliveryCard key={row.delivery.order_id} tenantId={tenantId} delivery={row.delivery} />)}
        </div>
      )}
    </div>
  );
}
