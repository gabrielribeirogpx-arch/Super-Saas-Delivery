"use client";

import { IFoodPilotOrders } from "@/components/ifood-pilot-orders";
import { WazzaOrderReviews } from "@/components/wazza-order-reviews";
import { AdminOrderSheet } from "@/components/admin-order-sheet";
import { AccessDenied } from "@/components/access-denied";
import { isForbiddenError } from "@/components/request-error-state";
import { orderHistoryQuery, orderOverviewQuery, type OrderHistoryOverview } from "@/lib/orderHistory";

import { paymentMethodLabel } from "@/lib/manualPayments";

import { MouseEvent, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import Image from "next/image";
import {
  AlertCircle,
  Bike,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Copy,
  CreditCard,
  FileText,
  Filter,
  MapPin,
    MoreVertical,
  PackageCheck,
  PackageOpen,
  Phone,
  Printer,
  RefreshCw,
  Search,
  ShoppingBag,
  Timer,
  Truck,
  UserRound,
  X,
  XCircle,
} from "lucide-react";
import { useMutation, useQuery, useQueryClient, type UseMutationResult } from "@tanstack/react-query";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { LoadingExperience } from "@/components/ui/loading-experience";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { WhatsAppIcon } from "@/components/icons/WhatsAppIcon";
import { useSession } from "@/hooks/use-session";
import { api } from "@/lib/api";
import { buildOrderWhatsAppUrl, normalizeWhatsAppPhone, openOrderWhatsApp } from "@/lib/orderWhatsApp";
import { cn } from "@/lib/utils";

interface Order {
  id: number;
  tenant_id: number;
  daily_order_number?: number | null;
  channel?: string | null;
  tracking_token?: string | null;
  cliente_nome: string;
  cliente_telefone: string;
  customer_name?: string | null;
  customer_phone?: string | null;
  itens: string | null;
  items_json?: unknown;
  endereco: string;
  observacao?: string;
  tipo_entrega: string;
  forma_pagamento: string;
  order_type?: string | null;
  valor_total: number;
  subtotal?: number | null;
  delivery_fee?: number | null;
  total_cents?: number;
  status: string;
  payment_status?: string | null;
  change_for?: number | null;
  troco_para?: number | null;
  complemento?: string | null;
  bairro?: string | null;
  cidade?: string | null;
  referencia?: string | null;
  assigned_delivery_user_id?: number | null;
  assigned_delivery_user_name?: string | null;
  delivery_status?: string | null;
  confirmed_at?: string | null;
  preparing_at?: string | null;
  ready_at?: string | null;
  start_delivery_at?: string | null;
  delivered_at?: string | null;
  cancelled_at?: string | null;
  created_at: string;
}

interface OrderItem {
  id: number;
  name: string;
  quantity: number;
  unit_price_cents: number;
  subtotal_cents: number;
  notes?: string | null;
  modifiers?: Array<{ name: string; price_cents?: number }>;
  production_area?: string;
}

type StatusTone = "info" | "neutral" | "warning" | "assigned" | "inTransit" | "success" | "danger";
type UpdateStatusMutation = UseMutationResult<unknown, Error, { orderId: number; status: string }, unknown>;

interface StatusPresentation {
  label: string;
  color: string;
  tone: StatusTone;
  icon: typeof Clock3;
}

const statusToneClasses: Record<StatusTone, string> = {
  info: "border-blue-200 bg-blue-50 text-blue-700",
  neutral: "border-slate-200 bg-slate-100 text-slate-700",
  warning: "border-slate-200 bg-slate-50 text-slate-700",
  assigned: "border-slate-400 bg-slate-50 text-slate-700",
  inTransit: "border-brand-400 bg-brand-50 text-brand-700",
  success: "border-emerald-200 bg-emerald-50 text-emerald-700",
  danger: "border-red-200 bg-red-50 text-red-700",
};

const statusPresentations: Record<string, StatusPresentation> = {
  PENDING: { label: "Recebido", color: "blue", tone: "info", icon: Clock3 },
  RECEBIDO: { label: "Recebido", color: "blue", tone: "info", icon: Clock3 },
  CONFIRMADO: { label: "Confirmado", color: "blue", tone: "info", icon: CheckCircle2 },
  CONFIRMED: { label: "Confirmado", color: "blue", tone: "info", icon: CheckCircle2 },
  EM_PREPARO: { label: "Em preparo", color: "red", tone: "warning", icon: Timer },
  PREPARANDO: { label: "Em preparo", color: "red", tone: "warning", icon: Timer },
  PREPARING: { label: "Em preparo", color: "red", tone: "warning", icon: Timer },
  PRONTO: { label: "Pronto para entrega", color: "green", tone: "success", icon: PackageCheck },
  READY: { label: "Pronto para entrega", color: "green", tone: "success", icon: PackageCheck },
  READY_FOR_DELIVERY: { label: "Pronto para entrega", color: "green", tone: "success", icon: PackageCheck },
  DRIVER_ASSIGNED: { label: "Entregador atribuído", color: "slate", tone: "assigned", icon: Bike },
  ASSIGNED: { label: "Entregador atribuído", color: "slate", tone: "assigned", icon: Bike },
  SAIU_PARA_ENTREGA: { label: "Saiu para entrega", color: "red", tone: "inTransit", icon: Truck },
  OUT_FOR_DELIVERY: { label: "Saiu para entrega", color: "red", tone: "inTransit", icon: Truck },
  IN_TRANSIT: { label: "Saiu para entrega", color: "red", tone: "inTransit", icon: Truck },
  ENTREGUE: { label: "Entregue", color: "green", tone: "success", icon: CheckCircle2 },
  DELIVERED: { label: "Entregue", color: "green", tone: "success", icon: CheckCircle2 },
  CANCELADO: { label: "Cancelado", color: "red", tone: "danger", icon: XCircle },
  CANCELLED: { label: "Cancelado", color: "red", tone: "danger", icon: XCircle },
  FAILED: { label: "Falha na entrega", color: "red", tone: "danger", icon: AlertCircle },
};

const statusFilterOptions = ["PENDING", "CONFIRMADO", "EM_PREPARO", "PRONTO", "DRIVER_ASSIGNED", "SAIU_PARA_ENTREGA", "ENTREGUE", "CANCELADO", "FAILED"];
const statusOptions = ["RECEBIDO", "CONFIRMADO", "EM_PREPARO", "PRONTO", "SAIU_PARA_ENTREGA", "ENTREGUE", "CANCELADO"];
const ORDERS_PER_PAGE = 8;

function getOrderStatusPresentation(status?: string | null): StatusPresentation {
  const key = (status || "").trim().toUpperCase();
  return statusPresentations[key] ?? { label: status || "Sem status", color: "gray", tone: "neutral", icon: Clock3 };
}

function getOrderNumber(order: Order) {
  return order.daily_order_number ?? order.id;
}

function OrderNumber({ order, label = "" }: { order: Order; label?: string }) {
  const number = `${label}#${getOrderNumber(order)}`;
  if (order.channel !== "public_menu" && order.channel !== "own_store") return <span>{number}</span>;

  return (
    // Match the iFood slot (6ch + gap), including its extra CardContent padding and border.
    <div className="inline-grid max-w-full grid-cols-[minmax(0,auto)_auto] items-center gap-x-2 tabular-nums lg:grid-cols-[calc(6ch+25px)_auto]">
      <span className="break-all">{number}</span>
      <Badge variant="outline" className="justify-center justify-self-start border-red-200 bg-red-50 px-2 py-0.5">
        <Image src="/brand/fomizero-simbolo.svg" width={28} height={15}
          className="h-[15px] w-7 shrink-0 object-contain" alt="Cardápio público" title="Cardápio público" />
      </Badge>
    </div>
  );
}

function getCustomerName(order: Order) {
  return order.customer_name || order.cliente_nome || "Cliente não informado";
}

function getCustomerPhone(order: Order) {
  return order.customer_phone || order.cliente_telefone || "";
}

function moneyFromCents(cents?: number | null) {
  if (typeof cents !== "number" || !Number.isFinite(cents)) return "—";
  return new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(cents / 100);
}

function formatOrderTotal(order: Order) {
  const cents = typeof order.total_cents === "number" ? order.total_cents : order.valor_total;
  return moneyFromCents(cents);
}

function formatDateTime(date?: string | null) {
  if (!date) return "—";
  return new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" }).format(new Date(date));
}

function OrderStatusBadge({ status }: { status?: string | null }) {
  const presentation = getOrderStatusPresentation(status);
  const Icon = presentation.icon;
  return (
    <Badge variant="outline" className={cn("gap-1.5 border px-2.5 py-1 font-medium", statusToneClasses[presentation.tone])}>
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      {presentation.label}
    </Badge>
  );
}

function OrdersPageHeader({ onRefresh, isRefreshing }: { onRefresh: () => void; isRefreshing: boolean }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <div>
        <p className="hidden text-sm font-medium text-brand-600 lg:block">Fomizero</p>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-950">Pedidos</h1>
        <p className="mt-1 text-sm text-slate-500">Acompanhe e gerencie os pedidos da sua loja.</p>
      </div>
      <Button type="button" variant="outline" onClick={onRefresh} disabled={isRefreshing} className="gap-2 self-start">
        <RefreshCw className={cn("h-4 w-4", isRefreshing && "animate-spin")} />
        Atualizar
      </Button>
    </div>
  );
}

function OrdersSummaryCards({ summary }: { summary: OrderHistoryOverview["summary"] }) {
  const stats = [
    { label: "Pedidos hoje", value: summary.today, icon: ShoppingBag },
    { label: "Pendentes", value: summary.pending, icon: Clock3 },
    { label: "Em preparo", value: summary.preparing, icon: Timer },
    { label: "Em entrega", value: summary.delivering, icon: Truck },
    { label: "Concluídos", value: summary.completed, icon: CheckCircle2 },
  ];

  return (
    <div className="admin-summary-strip grid gap-3 sm:grid-cols-2 xl:grid-cols-5 xl:gap-4">
      {stats.map((stat) => {
        const Icon = stat.icon;
        return (
          <Card key={stat.label} className="min-w-0 border-slate-200 bg-white/90 shadow-sm">
            <CardContent className="flex min-w-0 items-center justify-between gap-2 p-3 sm:gap-3 sm:p-4">
              <div className="min-w-0">
                <p className="min-h-8 text-xs font-medium leading-4 text-slate-500">{stat.label}</p>
                <p className="mt-1 text-2xl font-semibold text-slate-950">{stat.value}</p>
              </div>
              <div className="shrink-0 rounded-2xl bg-brand-50 p-2.5 text-brand-600"><Icon className="h-5 w-5" /></div>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}

interface Filters { order: string; customer: string; status: string; payment: string; delivery: string; date: string; }

function OrdersFilters({ filters, setFilters, payments, deliveries }: { filters: Filters; setFilters: (filters: Filters) => void; payments: string[]; deliveries: string[] }) {
  const detailsRef = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 1024px)");
    const sync = () => { if (detailsRef.current) detailsRef.current.open = desktop.matches; };
    sync();
    desktop.addEventListener("change", sync);
    return () => desktop.removeEventListener("change", sync);
  }, []);
  const clearFilters = () => setFilters({ order: "", customer: "", status: "", payment: "", delivery: "", date: "" });

  return (
    <Card className="border-slate-200 shadow-sm">
      <CardContent className="space-y-3 p-4">
        <details ref={detailsRef} className="admin-orders-filters">
        <summary className="flex min-h-11 items-center justify-between gap-2 text-sm font-semibold text-slate-800"><span className="flex items-center gap-2"><Filter className="h-4 w-4" /> Buscar e filtrar</span><span className="text-xs font-medium text-brand-600">{Object.values(filters).filter(Boolean).length ? `${Object.values(filters).filter(Boolean).length} ativos` : "Abrir filtros"}</span></summary>
        <div className="flex flex-col gap-3 md:flex-row md:flex-wrap">
          <div className="relative min-w-0 md:min-w-[220px] md:flex-[2_1_260px]"><Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><Input className="pl-9" placeholder="Buscar pedido" value={filters.order} onChange={(e) => setFilters({ ...filters, order: e.target.value })} /></div>
          <div className="relative min-w-0 md:min-w-[220px] md:flex-[2_1_260px]"><UserRound className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><Input className="pl-9" placeholder="Buscar cliente" value={filters.customer} onChange={(e) => setFilters({ ...filters, customer: e.target.value })} /></div>
          <Select className="md:min-w-[150px] md:flex-1" value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}><option value="">Todos status</option>{statusFilterOptions.map((status) => <option key={status} value={status}>{getOrderStatusPresentation(status).label}</option>)}</Select>
          <Select className="md:min-w-[150px] md:flex-1" value={filters.payment} onChange={(e) => setFilters({ ...filters, payment: e.target.value })}><option value="">Pagamento</option>{payments.map((payment) => <option key={payment} value={payment}>{payment}</option>)}</Select>
          <Select className="md:min-w-[150px] md:flex-1" value={filters.delivery} onChange={(e) => setFilters({ ...filters, delivery: e.target.value })}><option value="">Entrega</option>{deliveries.map((delivery) => <option key={delivery} value={delivery}>{delivery}</option>)}</Select>
          <Input className="md:w-[160px] md:flex-none" type="date" value={filters.date} onChange={(e) => setFilters({ ...filters, date: e.target.value })} />
          <Button type="button" variant="ghost" onClick={clearFilters} className="gap-2 self-start md:flex-none"><X className="h-4 w-4" /> Limpar</Button>
        </div>
        </details>
      </CardContent>
    </Card>
  );
}

function OrdersEmptyState({ filtered }: { filtered?: boolean }) {
  return (
    <div className="flex min-h-[280px] flex-col items-center justify-center rounded-2xl border border-dashed border-slate-200 bg-slate-50/70 p-8 text-center">
      <div className="rounded-3xl bg-white p-4 text-brand-600 shadow-sm"><PackageOpen className="h-8 w-8" /></div>
      <h2 className="mt-4 text-base font-semibold text-slate-950">{filtered ? "Nenhum resultado para os filtros" : "Nenhum pedido encontrado"}</h2>
      <p className="mt-1 max-w-sm text-sm text-slate-500">{filtered ? "Ajuste ou limpe os filtros para visualizar outros pedidos." : "Quando novos pedidos chegarem, eles aparecerão aqui."}</p>
    </div>
  );
}

function OrderActionsMenu({ order, onDetails, onWhatsApp, canWhatsApp }: { order: Order; onDetails: () => void; onWhatsApp: (event: MouseEvent<HTMLButtonElement>) => void; canWhatsApp: boolean }) {
  const [menuPosition, setMenuPosition] = useState<{ top?: number; bottom?: number; right: number } | null>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const copy = (value: string) => navigator.clipboard?.writeText(value);

  useEffect(() => {
    if (!menuPosition) return;
    const close = () => setMenuPosition(null);
    window.addEventListener("resize", close);
    window.addEventListener("scroll", close, true);
    return () => {
      window.removeEventListener("resize", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [menuPosition]);

  const toggleMenu = (event: MouseEvent<HTMLButtonElement>) => {
    event.stopPropagation();
    if (menuPosition) {
      setMenuPosition(null);
      return;
    }
    const rect = triggerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const opensUpward = window.innerHeight - rect.bottom < 220;
    setMenuPosition({
      ...(opensUpward ? { bottom: window.innerHeight - rect.top + 8 } : { top: rect.bottom + 8 }),
      right: Math.max(12, window.innerWidth - rect.right),
    });
  };

  return (
    <div onClick={(event) => event.stopPropagation()}>
      <button ref={triggerRef} type="button" aria-label="Abrir ações do pedido" aria-expanded={Boolean(menuPosition)} className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-slate-200 bg-white hover:bg-slate-50" onClick={toggleMenu}><MoreVertical className="h-4 w-4" /></button>
      {menuPosition && createPortal(
        <div className="fixed z-50 w-56 rounded-xl border border-slate-200 bg-white p-1 text-sm shadow-xl" style={menuPosition} onClick={(event) => event.stopPropagation()}>
          <button className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left hover:bg-slate-50" onClick={() => { setMenuPosition(null); onDetails(); }}><ChevronRight className="h-4 w-4" /> Ver detalhes</button>
          <a href={`/api/orders/${order.id}/ticket`} target="_blank" rel="noopener" onClick={() => setMenuPosition(null)} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left hover:bg-slate-50">
            <Printer className="h-4 w-4" /> Etiqueta (PDF)
          </a>
          <button className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left hover:bg-slate-50 disabled:text-slate-400" disabled={!canWhatsApp} onClick={(event) => { setMenuPosition(null); onWhatsApp(event); }}><WhatsAppIcon className="h-4 w-4" /> WhatsApp</button>
          <button className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left hover:bg-slate-50" onClick={() => { copy(getCustomerPhone(order)); setMenuPosition(null); }}><Phone className="h-4 w-4" /> Copiar telefone</button>
          <button className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left hover:bg-slate-50" onClick={() => { copy(String(getOrderNumber(order))); setMenuPosition(null); }}><Copy className="h-4 w-4" /> Copiar número</button>
        </div>,
        document.body
      )}
    </div>
  );
}

function OrdersTable({ orders, selectedOrderId, onSelect, onWhatsApp }: { orders: Order[]; selectedOrderId: number | null; onSelect: (order: Order) => void; onWhatsApp: (event: MouseEvent<HTMLButtonElement>, order: Order) => void }) {
  return (
    <div className="hidden min-w-0 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm lg:block">
      <Table className="min-w-[1040px] table-fixed" containerClassName="max-w-full overflow-x-auto">
        <colgroup>
          <col className="w-[max(9%,10rem)]" />
          <col className="w-[19%]" />
          <col className="w-[14%]" />
          <col className="w-[11%]" />
          <col className="w-[16%]" />
          <col className="w-[10%]" />
          <col className="w-[11%]" />
          <col className="w-[104px]" />
        </colgroup>
        <TableHeader className="sticky top-0 z-10 border-b border-slate-200 bg-slate-50 shadow-[0_1px_0_0_rgb(226_232_240)]">
          <TableRow className="border-slate-200">
            <TableHead>Pedido</TableHead><TableHead>Cliente</TableHead><TableHead>Data</TableHead><TableHead>Total</TableHead><TableHead>Status</TableHead><TableHead>Entrega</TableHead><TableHead>Pagamento</TableHead><TableHead className="px-2.5 text-right">Ações</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {orders.map((order) => {
            const phone = getCustomerPhone(order);
            const canWhatsApp = Boolean(normalizeWhatsAppPhone(phone) && buildOrderWhatsAppUrl(order));
            const selected = selectedOrderId === order.id;
            return (
              <TableRow key={order.id} onClick={() => onSelect(order)} className={cn("cursor-pointer border-slate-100 transition-colors hover:bg-brand-50/40", selected && "bg-brand-50/70 ring-1 ring-inset ring-brand-200")}>
                <TableCell className="py-4"><div className="font-semibold text-slate-950"><OrderNumber order={order} /></div><div className="text-xs text-slate-500">ID {order.id}</div></TableCell>
                <TableCell className="py-4"><div className="flex items-center gap-3"><div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-100 text-sm font-semibold text-slate-700">{getCustomerName(order).charAt(0).toUpperCase()}</div><div className="min-w-0"><p className="break-words font-medium leading-5 text-slate-900">{getCustomerName(order)}</p><p className="mt-0.5 text-xs text-slate-500">{phone || "Telefone não informado"}</p></div></div></TableCell>
                <TableCell className="py-4 whitespace-nowrap text-sm text-slate-600">{formatDateTime(order.created_at)}</TableCell>
                <TableCell className="py-4 whitespace-nowrap font-semibold text-slate-950">{formatOrderTotal(order)}</TableCell>
                <TableCell className="py-4"><OrderStatusBadge status={order.status} /></TableCell>
                <TableCell className="break-words py-4 text-sm leading-5 text-slate-600">{order.tipo_entrega || order.order_type || "—"}</TableCell>
                <TableCell className="break-words py-4 text-sm leading-5 text-slate-600">
                  <span title={paymentMethodLabel(order.forma_pagamento)}>
                    {paymentMethodLabel(order.forma_pagamento, { compact: true })}
                  </span>
                </TableCell>
                <TableCell className="px-2.5 py-4 text-right">
                  <div className="flex items-center justify-end gap-1.5">
                    <Button
                      type="button"
                      variant="outline"
                      size="icon"
                      disabled={!canWhatsApp}
                      title="Enviar mensagem pelo WhatsApp"
                      aria-label="Enviar mensagem pelo WhatsApp"
                      onClick={(event) => onWhatsApp(event, order)}
                      className="h-10 w-10 shrink-0 rounded-lg border-emerald-200 bg-emerald-50 text-emerald-700 hover:border-emerald-300 hover:bg-emerald-100"
                    >
                      <WhatsAppIcon className="h-5 w-5 shrink-0" />
                    </Button>
                    <OrderActionsMenu order={order} canWhatsApp={canWhatsApp} onDetails={() => onSelect(order)} onWhatsApp={(event) => onWhatsApp(event, order)} />
                  </div>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}

function OrdersPagination({ page, totalItems, onPageChange }: { page: number; totalItems: number; onPageChange: (page: number) => void }) {
  const totalPages = Math.max(1, Math.ceil(totalItems / ORDERS_PER_PAGE));
  const firstItem = (page - 1) * ORDERS_PER_PAGE + 1;
  const lastItem = Math.min(page * ORDERS_PER_PAGE, totalItems);
  const pageNumbers = Array.from(new Set([1, totalPages, page - 1, page, page + 1]))
    .filter((value) => value >= 1 && value <= totalPages).sort((a, b) => a - b);

  return (
    <nav aria-label="Paginação de pedidos" className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm sm:flex-row sm:items-center sm:justify-between">
      <p className="text-center text-sm text-slate-500 sm:text-left">
        Exibindo <span className="font-medium text-slate-700">{firstItem}–{lastItem}</span> de <span className="font-medium text-slate-700">{totalItems}</span> pedidos
      </p>
      <div className="flex items-center justify-center gap-1">
        <Button type="button" variant="outline" size="sm" className="gap-1 px-2 sm:px-3" disabled={page === 1} onClick={() => onPageChange(page - 1)} aria-label="Página anterior">
          <ChevronLeft className="h-4 w-4" /><span className="hidden sm:inline">Anterior</span>
        </Button>
        <div className="hidden items-center gap-1 sm:flex">
          {pageNumbers.map((pageNumber, index) => (
            <span key={pageNumber} className="contents">
              {index > 0 && pageNumber - pageNumbers[index - 1] > 1 && <span className="px-1 text-slate-400">…</span>}
              <button type="button" onClick={() => onPageChange(pageNumber)} aria-label={`Ir para a página ${pageNumber}`} aria-current={pageNumber === page ? "page" : undefined} className={cn("h-9 min-w-9 rounded-md px-2 text-sm font-medium transition-colors", pageNumber === page ? "bg-brand-600 text-white shadow-sm hover:bg-brand-700" : "text-slate-600 hover:bg-brand-50 hover:text-brand-700")}>{pageNumber}</button>
            </span>
          ))}
        </div>
        <span className="min-w-16 text-center text-sm font-medium text-slate-600 sm:hidden">{page} / {totalPages}</span>
        <Button type="button" variant="outline" size="sm" className="gap-1 px-2 sm:px-3" disabled={page === totalPages} onClick={() => onPageChange(page + 1)} aria-label="Próxima página">
          <span className="hidden sm:inline">Próxima</span><ChevronRight className="h-4 w-4" />
        </Button>
      </div>
    </nav>
  );
}

function OrdersMobileCards({ orders, onSelect, onWhatsApp }: { orders: Order[]; onSelect: (order: Order) => void; onWhatsApp: (event: MouseEvent<HTMLButtonElement>, order: Order) => void }) {
  return <div className="space-y-3 lg:hidden">{orders.map((order) => { const phone = getCustomerPhone(order); const canWhatsApp = Boolean(normalizeWhatsAppPhone(phone)); return <Card key={order.id} className="border-slate-200 shadow-sm"><CardContent className="space-y-3 p-4"><div className="flex items-start justify-between gap-3"><div className="min-w-0"><div className="font-semibold text-slate-950"><OrderNumber order={order} label="Pedido " /></div><p className="break-words text-sm text-slate-600">{getCustomerName(order)}</p><p className="text-xs text-slate-500">{phone || "Telefone não informado"}</p></div><OrderStatusBadge status={order.status} /></div><div className="grid grid-cols-2 gap-3 text-sm"><div><p className="text-xs text-slate-500">Total</p><p className="font-semibold">{formatOrderTotal(order)}</p></div><div><p className="text-xs text-slate-500">Entrega</p><p>{order.tipo_entrega || order.order_type || "—"}</p></div></div><div className="flex gap-2"><Button type="button" variant="outline" className="flex-1 gap-2" onClick={() => onSelect(order)}>Detalhes</Button><Button type="button" variant="outline" size="icon" disabled={!canWhatsApp} title="Enviar mensagem pelo WhatsApp" aria-label="Enviar mensagem pelo WhatsApp" onClick={(event) => onWhatsApp(event, order)} className="border-emerald-200 text-emerald-700"><WhatsAppIcon className="h-4 w-4" /></Button></div></CardContent></Card>; })}</div>;
}

function OrderTimeline({ order }: { order: Order }) {
  const current = getOrderStatusPresentation(order.status).label;
  const steps = [
    { label: "Recebido", at: order.created_at, active: true },
    { label: "Confirmado", at: order.confirmed_at, active: ["Confirmado", "Em preparo", "Pronto para entrega", "Entregador atribuído", "Saiu para entrega", "Entregue"].includes(current) },
    { label: "Em preparo", at: order.preparing_at, active: ["Em preparo", "Pronto para entrega", "Entregador atribuído", "Saiu para entrega", "Entregue"].includes(current) },
    { label: "Pronto", at: order.ready_at, active: ["Pronto para entrega", "Entregador atribuído", "Saiu para entrega", "Entregue"].includes(current) },
    { label: "Saiu para entrega", at: order.start_delivery_at, active: ["Saiu para entrega", "Entregue"].includes(current) },
    { label: "Entregue", at: order.delivered_at, active: current === "Entregue" },
  ];
  return <div className="space-y-3">{steps.map((step) => <div key={step.label} className="flex gap-3"><div className={cn("mt-1 h-3 w-3 rounded-full border", step.active ? "border-brand-600 bg-brand-600" : "border-slate-300 bg-white")} /><div><p className={cn("text-sm font-medium", step.active ? "text-slate-900" : "text-slate-400")}>{step.label}</p>{step.at && <p className="text-xs text-slate-500">{formatDateTime(step.at)}</p>}</div></div>)}</div>;
}

function OrderItemsList({ items, isLoading }: { items?: OrderItem[]; isLoading: boolean }) {
  if (isLoading) return <LoadingExperience label="Buscando itens do pedido" compact />;
  if (!items?.length) return <p className="rounded-xl bg-slate-50 p-3 text-sm text-slate-500">Nenhum item detalhado disponível para este pedido.</p>;
  return <ul className="space-y-2">{items.map((item) => <li key={item.id} className="rounded-xl border border-slate-200 p-3"><div className="flex items-start justify-between gap-3"><div><p className="text-sm font-medium text-slate-900">{item.quantity}x {item.name}</p>{Boolean(item.modifiers?.length) && <p className="mt-1 text-xs text-slate-500">Adicionais: {item.modifiers?.map((mod) => mod.name).join(", ")}</p>}{item.notes && <p className="mt-1 text-xs text-slate-500">Obs: {item.notes}</p>}</div><p className="whitespace-nowrap text-sm font-semibold">{moneyFromCents(item.subtotal_cents)}</p></div></li>)}</ul>;
}

function OrderDetailsPanel({ order, items, isItemsLoading, onClose, onWhatsApp, updateStatus, isMobile }: { order?: Order; items?: OrderItem[]; isItemsLoading: boolean; onClose: () => void; onWhatsApp: (event: MouseEvent<HTMLButtonElement>, order: Order) => void; updateStatus: UpdateStatusMutation; isMobile?: boolean }) {
  if (!order) return <aside className="hidden min-w-0 rounded-2xl border border-slate-200 bg-white p-6 shadow-sm min-[1680px]:block min-[1680px]:w-full min-[1680px]:max-w-[320px]"><div className="flex min-h-[320px] flex-col items-center justify-center text-center min-[1680px]:min-h-[520px]"><div className="rounded-3xl bg-brand-50 p-4 text-brand-600"><FileText className="h-9 w-9" /></div><h2 className="mt-4 text-base font-semibold text-slate-950">Selecione um pedido</h2><p className="mt-1 max-w-xs text-sm text-slate-500">Os detalhes do cliente, entrega, pagamento, itens e timeline aparecerão aqui.</p></div></aside>;
  const phone = getCustomerPhone(order); const hasWhatsApp = Boolean(normalizeWhatsAppPhone(phone));
  const panel = <aside className={cn("min-w-0 rounded-2xl border border-slate-200 bg-white shadow-sm", isMobile ? "fixed inset-x-0 bottom-0 z-40 max-h-[92dvh] overflow-y-auto overscroll-contain rounded-t-3xl rounded-b-none p-4 pb-[max(24px,env(safe-area-inset-bottom))] shadow-2xl min-[1680px]:hidden" : "hidden max-h-[calc(100vh-2rem)] overflow-y-auto p-5 min-[1680px]:block min-[1680px]:w-full min-[1680px]:max-w-[320px]")}><div className="space-y-5"><div className="flex items-start justify-between gap-3"><div><p className="text-xs font-medium text-slate-500">Pedido</p><h2 className="text-xl font-semibold text-slate-950">#{getOrderNumber(order)}</h2><p className="text-xs text-slate-500">{formatDateTime(order.created_at)}</p></div><div className="flex items-center gap-2"><OrderStatusBadge status={order.status} /><Button type="button" variant="ghost" size="icon" onClick={onClose} aria-label="Fechar detalhes"><X className="h-4 w-4" /></Button></div></div><section className="rounded-2xl bg-slate-50 p-4"><h3 className="mb-3 flex items-center gap-2 text-sm font-semibold"><UserRound className="h-4 w-4" /> Cliente</h3><p className="font-medium">{getCustomerName(order)}</p><p className="text-sm text-slate-500">{phone || "Telefone não informado"}</p><Button type="button" className="mt-3 w-full gap-2 bg-emerald-600 hover:bg-emerald-700" disabled={!hasWhatsApp} onClick={(event) => onWhatsApp(event, order)}><WhatsAppIcon className="h-4 w-4" fill="white" /> Enviar atualização no WhatsApp</Button></section><section className="space-y-2"><h3 className="flex items-center gap-2 text-sm font-semibold"><MapPin className="h-4 w-4" /> Entrega</h3><div className="rounded-xl border border-slate-200 p-3 text-sm text-slate-600"><p><strong>Tipo:</strong> {order.tipo_entrega || order.order_type || "—"}</p><p><strong>Endereço:</strong> {order.endereco || "—"}</p>{order.complemento && <p><strong>Complemento:</strong> {order.complemento}</p>}{order.bairro && <p><strong>Bairro:</strong> {order.bairro}</p>}{order.cidade && <p><strong>Cidade:</strong> {order.cidade}</p>}{order.referencia && <p><strong>Referência:</strong> {order.referencia}</p>}<p><strong>Entregador:</strong> {order.assigned_delivery_user_name || order.assigned_delivery_user_id || "—"}</p><p><strong>Status entrega:</strong> {order.delivery_status ? getOrderStatusPresentation(order.delivery_status).label : getOrderStatusPresentation(order.status).label}</p></div></section><section className="space-y-2"><h3 className="flex items-center gap-2 text-sm font-semibold"><CreditCard className="h-4 w-4" /> Pagamento</h3><div className="grid grid-cols-2 gap-2 text-sm"><div className="rounded-xl bg-slate-50 p-3"><p className="text-xs text-slate-500">Forma</p><p className="font-medium">{paymentMethodLabel(order.forma_pagamento)}</p></div><div className="rounded-xl bg-slate-50 p-3"><p className="text-xs text-slate-500">Valor</p><p className="font-medium">{formatOrderTotal(order)}</p></div>{(order.change_for || order.troco_para) && <div className="rounded-xl bg-slate-50 p-3"><p className="text-xs text-slate-500">Troco para</p><p className="font-medium">{moneyFromCents(order.change_for || order.troco_para)}</p></div>}{order.payment_status && <div className="rounded-xl bg-slate-50 p-3"><p className="text-xs text-slate-500">Status</p><p className="font-medium">{order.payment_status}</p></div>}</div></section><section className="space-y-2"><h3 className="text-sm font-semibold">Itens</h3><OrderItemsList items={items} isLoading={isItemsLoading} /><div className="rounded-xl bg-slate-950 p-3 text-sm text-white"><div className="flex justify-between"><span>Subtotal</span><span>{moneyFromCents(order.subtotal ?? undefined)}</span></div><div className="flex justify-between text-slate-300"><span>Taxa</span><span>{moneyFromCents(order.delivery_fee ?? undefined)}</span></div><div className="mt-2 flex justify-between text-base font-semibold"><span>Total</span><span>{formatOrderTotal(order)}</span></div></div></section>{order.observacao && <section className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm text-slate-800"><strong>Observação:</strong> {order.observacao}</section>}<section className="space-y-2"><h3 className="text-sm font-semibold">Timeline</h3><OrderTimeline order={order} /></section><section className="space-y-2"><p className="text-sm font-semibold text-slate-700">Ações rápidas</p><Button asChild variant="outline" size="sm"><a href={`/api/orders/${order.id}/ticket`} target="_blank" rel="noopener"><Printer className="mr-2 h-4 w-4" /> Etiqueta (PDF)</a></Button><div className="flex flex-wrap gap-2">{statusOptions.map((status) => <Button key={status} variant="outline" size="sm" onClick={() => updateStatus.mutate({ orderId: order.id, status })}>{getOrderStatusPresentation(status).label}</Button>)}</div>{updateStatus.isError && <p className="text-xs text-red-600">Erro ao atualizar status.</p>}</section></div></aside>;
  return isMobile ? <AdminOrderSheet onClose={onClose}>{panel}</AdminOrderSheet> : panel;
}

export default function OrdersPage() {
  const queryClient = useQueryClient();
  const [selectedOrderId, setSelectedOrderId] = useState<number | null>(null);
  const [whatsAppError, setWhatsAppError] = useState<string | null>(null);
  const [filters, setFilters] = useState<Filters>({ order: "", customer: "", status: "", payment: "", delivery: "", date: "" });
  const [page, setPage] = useState(1);
  const { data: session, isLoading: isSessionLoading } = useSession();
  const tenantId = session?.tenant_id;

  const [searchFilters, setSearchFilters] = useState(filters);
  useEffect(() => {
    const timer = window.setTimeout(() => setSearchFilters(filters), 250);
    return () => window.clearTimeout(timer);
  }, [filters]);
  const overviewParams = orderOverviewQuery();
  const overviewQuery = useQuery({ queryKey: ["orders-overview", tenantId, overviewParams], queryFn: () => api.get<OrderHistoryOverview>(`/api/orders/${tenantId}/overview?${overviewParams}`), enabled: Boolean(tenantId), staleTime: 30_000 });
  const { data: history, isLoading, isError, isFetching, refetch, error } = useQuery({ queryKey: ["orders", tenantId, searchFilters, page], queryFn: () => api.get<{ items: Order[]; total: number }>(`/api/orders/${tenantId}/search?${orderHistoryQuery(searchFilters, page, ORDERS_PER_PAGE)}`), enabled: Boolean(tenantId), placeholderData: (previous, previousQuery) => previousQuery?.queryKey[1] === tenantId ? previous : undefined });
  const orders = history?.items;
  function refreshHistory() { void refetch(); void overviewQuery.refetch(); }
  const orderItemsQuery = useQuery({ queryKey: ["order-items", selectedOrderId], queryFn: () => api.get<OrderItem[]>(`/api/orders/${selectedOrderId}/items`), enabled: Boolean(selectedOrderId) });
  const updateStatus = useMutation({ mutationFn: ({ orderId, status }: { orderId: number; status: string }) => api.patch(`/api/orders/${orderId}/status`, { status }), onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["orders"] }); queryClient.invalidateQueries({ queryKey: ["orders-overview"] }); if (selectedOrderId) queryClient.invalidateQueries({ queryKey: ["order-items", selectedOrderId] }); } });

  const selectedOrder = useMemo(() => orders?.find((order) => order.id === selectedOrderId), [orders, selectedOrderId]);
  const totalPages = history ? Math.max(1, Math.ceil(history.total / ORDERS_PER_PAGE)) : page;
  useEffect(() => {
    if (history) setPage((currentPage) => Math.min(currentPage, totalPages));
  }, [history, totalPages]);

  function handleFiltersChange(nextFilters: Filters) { setFilters(nextFilters); setPage(1); setSelectedOrderId(null); }

  function handleSelect(order: Order) { setSelectedOrderId(order.id); }
  function handleWhatsAppClick(event: MouseEvent<HTMLButtonElement>, order: Order) { event.stopPropagation(); setWhatsAppError(null); const opened = openOrderWhatsApp(order); if (!opened) setWhatsAppError("Este cliente não possui um telefone válido para WhatsApp."); }

  if (isSessionLoading || isLoading || overviewQuery.isLoading) return <LoadingExperience label="Organizando seus pedidos" />;
  if (isForbiddenError(error) || isForbiddenError(overviewQuery.error)) return <AccessDenied />;
  if (!tenantId || isError || overviewQuery.isError || !orders || !overviewQuery.data) return <div className="rounded-2xl border border-red-200 bg-red-50 p-6 text-sm text-red-700"><p className="font-semibold">Não foi possível carregar pedidos.</p><p className="mt-1">Verifique sua sessão e tente novamente.</p><Button type="button" variant="outline" className="mt-4" onClick={refreshHistory}>Tentar novamente</Button></div>;

  return <div className="min-w-0 space-y-5"><OrdersPageHeader onRefresh={refreshHistory} isRefreshing={isFetching || overviewQuery.isFetching} /><OrdersSummaryCards summary={overviewQuery.data.summary} /><IFoodPilotOrders key={`ifood-${tenantId}`} tenantId={tenantId} /><WazzaOrderReviews key={tenantId} tenantId={tenantId} onDecision={refreshHistory} />{whatsAppError && <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm text-slate-700">{whatsAppError}</div>}<OrdersFilters filters={filters} setFilters={handleFiltersChange} payments={overviewQuery.data.payments} deliveries={overviewQuery.data.deliveries} /><div className="grid min-w-0 gap-5 min-[1680px]:grid-cols-[minmax(0,1fr)_minmax(280px,320px)]"><main className="min-w-0 space-y-3">{history?.total === 0 ? <OrdersEmptyState filtered={overviewQuery.data.total > 0} /> : <><OrdersTable orders={orders} selectedOrderId={selectedOrderId} onSelect={handleSelect} onWhatsApp={handleWhatsAppClick} /><OrdersMobileCards orders={orders} onSelect={handleSelect} onWhatsApp={handleWhatsAppClick} /><OrdersPagination page={page} totalItems={history?.total ?? 0} onPageChange={setPage} /></>}</main><OrderDetailsPanel order={selectedOrder} items={orderItemsQuery.data} isItemsLoading={orderItemsQuery.isLoading} onClose={() => setSelectedOrderId(null)} onWhatsApp={handleWhatsAppClick} updateStatus={updateStatus} />{selectedOrder && <OrderDetailsPanel order={selectedOrder} items={orderItemsQuery.data} isItemsLoading={orderItemsQuery.isLoading} onClose={() => setSelectedOrderId(null)} onWhatsApp={handleWhatsAppClick} updateStatus={updateStatus} isMobile />}</div></div>;
}

