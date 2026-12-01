"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Activity, ArrowUpRight, BookOpen, CheckCircle2, Clock3, Layers3, Lightbulb, ShoppingBag, Store, Truck, type LucideIcon } from "lucide-react";

import { api } from "@/lib/api";

const storeEndpoint = "/api/admin/store/integrations/ifood";
const ordersEndpoint = "/api/admin/ifood-orders";
const date = new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" });
const surface = "min-w-0 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5";
const shortcut = "flex min-h-10 items-center justify-between gap-2 rounded-lg border border-slate-200 px-3 text-sm font-medium hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-600";

type OverviewProps = {
  tenantId?: number;
  merchantId?: string | null;
  owner: boolean;
  connected: boolean;
  statusLabel: string;
  statusDescription: string;
  event: { label: string; at: string } | null;
  autoAccept?: boolean | null;
};

function PanelTitle({ icon: Icon, title, description }: { icon: LucideIcon; title: string; description?: string }) {
  return <div className="flex items-start gap-3">
    <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-red-50 text-red-700"><Icon size={18} aria-hidden="true" /></span>
    <div><h3 className="text-base font-semibold tracking-tight text-slate-950">{title}</h3>
      {description && <p className="mt-1 text-sm text-slate-600">{description}</p>}</div>
  </div>;
}

export function IFoodOverview({ tenantId, merchantId, owner, connected, statusLabel, statusDescription, event, autoAccept }: OverviewProps) {
  const baseKey = ["ifood-overview", tenantId, merchantId];
  const canRead = Boolean(tenantId && merchantId && connected);
  const catalog = useQuery({
    queryKey: [...baseKey, "categories"],
    enabled: canRead && owner,
    queryFn: async () => {
      const catalogs = await api.get<{ catalogId: string; context?: string[] }[]>(storeEndpoint + "/catalog/catalogs");
      const preferred = catalogs.find((item) => item.context?.includes("DEFAULT")) ?? catalogs[0];
      return preferred
        ? (await api.get<unknown[]>(storeEndpoint + "/catalog/catalogs/" + encodeURIComponent(preferred.catalogId) + "/categories")).length
        : null;
    },
  });
  const operation = useQuery({
    queryKey: [...baseKey, "operation"],
    enabled: canRead && owner,
    staleTime: 30_000,
    queryFn: () => api.get<{ available?: boolean } | { available?: boolean }[]>(storeEndpoint + "/merchants/" + encodeURIComponent(merchantId ?? "") + "/status"),
  });
  const orders = useQuery({
    queryKey: [...baseKey, "orders"],
    enabled: canRead,
    staleTime: 30_000,
    queryFn: () => api.get<{ enabled: boolean; orders: unknown[] }>(ordersEndpoint),
  });
  const deliveries = useQuery({
    queryKey: [...baseKey, "deliveries"],
    enabled: canRead,
    staleTime: 30_000,
    queryFn: () => api.get<{ enabled: boolean; deliveries: { state: string }[] }>(ordersEndpoint + "/deliveries"),
  });
  const operations = Array.isArray(operation.data) ? operation.data : operation.data ? [operation.data] : [];
  const availability = operations.some((row) => row?.available === true) ? "Disponível"
    : operations.length > 0 && operations.every((row) => row?.available === false) ? "Indisponível"
    : operation.isFetching ? "Consultando…" : "Sem informação";
  const deliveryHref = `/admin/${tenantId}/delivery`;
  const metrics = [
    { icon: CheckCircle2, color: connected ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-800", title: "Conexão iFood", value: statusLabel },
    ...(owner && merchantId ? [
      { icon: Layers3, color: "bg-blue-50 text-blue-800", title: "Categorias do catálogo principal", value: catalog.data },
      { icon: Store, color: "bg-indigo-50 text-indigo-800", title: "Operação da loja", value: availability },
    ] : []),
    ...(merchantId ? [
      { icon: ShoppingBag, color: "bg-orange-50 text-orange-800", title: "Pedidos recentes · até 20", value: orders.data?.enabled ? orders.data.orders.length : null },
      { icon: Truck, color: "bg-red-50 text-red-700", title: "Em rota · entregas listadas", value: deliveries.data?.enabled
        ? deliveries.data.deliveries.filter(({ state }) => state === "DISPATCHED").length : null },
    ] : []),
  ];
  const statusRows = [
    { label: "Conexão com o iFood", value: statusDescription, ok: connected },
    ...(owner && merchantId ? [
      { label: "Aceite automático de pedidos", value: autoAccept == null ? "Sem informação" : autoAccept ? "Ativado" : "Desativado", ok: autoAccept === true },
      { label: "Cardápio", value: catalog.isError ? "Consulta indisponível" : catalog.data != null ? "Catálogo consultado" : catalog.isFetching ? "Consultando…" : "Sem catálogo consultado", ok: catalog.data != null },
      { label: "Operação da loja", value: availability, ok: availability === "Disponível" },
    ] : []),
  ];

  return <div className="space-y-4">
    <dl className="grid grid-cols-1 gap-3 min-[480px]:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
      {metrics.map(({ icon: Icon, color, title, value }) => (
        <div key={title} className="flex min-w-0 items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <span className={`grid size-10 shrink-0 place-items-center rounded-full ${color}`}><Icon size={20} aria-hidden="true" /></span>
          <div className="min-w-0">
            <dt className="text-xs leading-snug text-slate-600">{title}</dt>
            <dd className="mt-0.5 break-words text-base font-semibold leading-snug tabular-nums text-slate-950">{value ?? "—"}</dd>
          </div>
        </div>
      ))}
    </dl>
    <div className="grid items-stretch gap-4 lg:grid-cols-2 xl:grid-cols-[1.25fr_1fr_1fr]">
      <section className={surface}>
        <PanelTitle icon={Activity} title="Status da integração" description="Conexão e operação da loja." />
        <dl className="mt-4 divide-y divide-slate-100 border-t border-slate-100">
          {statusRows.map(({ label, value, ok }) => (
            <div key={label} className="flex items-start gap-3 py-3">
              <span className={`mt-0.5 grid size-7 shrink-0 place-items-center rounded-full ${ok ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-600"}`}>
                {ok ? <CheckCircle2 size={16} aria-hidden="true" /> : <Activity size={16} aria-hidden="true" />}
              </span>
              <div><dt className="text-sm font-semibold text-slate-950">{label}</dt><dd className="mt-0.5 text-sm text-slate-600">{value}</dd></div>
            </div>
          ))}
        </dl>
      </section>
      <section className={surface + " flex flex-col"}>
        <PanelTitle icon={Clock3} title="Última atividade" description="Evento mais recente recebido do iFood." />
        <div className="mt-4 flex-1 border-t border-slate-100 py-4 text-sm">
          {event ? <div className="flex items-start gap-3">
            <Clock3 className="mt-0.5 size-4 shrink-0 text-slate-500" aria-hidden="true" />
            <div><p className="font-semibold">{event.label}</p><time className="mt-1 block text-slate-600" dateTime={event.at}>{date.format(new Date(event.at))}</time></div>
          </div> : <p className="text-slate-600">Nenhuma atividade recebida ainda.</p>}
        </div>
        {(merchantId || event) && <Link className={shortcut} href="/orders">Ver pedidos <ArrowUpRight size={16} aria-hidden="true" /></Link>}
      </section>
      {merchantId && <aside className="grid content-start gap-4 lg:col-span-2 lg:grid-cols-2 xl:col-span-1 xl:grid-cols-1">
        <section className="rounded-2xl border border-red-100 bg-gradient-to-br from-white to-red-50 p-4 shadow-sm sm:p-5">
          <PanelTitle icon={Store} title="Sua loja no iFood" />
          <div className="mt-3 space-y-2">
            {owner && <Link className={shortcut} href="?area=cardapio">Gerenciar cardápio <BookOpen size={16} aria-hidden="true" /></Link>}
            <Link className={shortcut} href={deliveryHref}>Acompanhar entregas <Truck size={16} aria-hidden="true" /></Link>
          </div>
        </section>
        {owner && <section className={surface}>
          <PanelTitle icon={Lightbulb} title="Dicas de operação" />
          <ul className="mt-3 space-y-2 text-sm text-slate-700">
            {["Confira preços e disponibilidade no cardápio.", "Revise os horários e pausas antes de abrir a loja."].map((tip) => (
              <li key={tip} className="flex gap-2"><CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-700" aria-hidden="true" />{tip}</li>
            ))}
          </ul>
        </section>}
      </aside>}
    </div>
  </div>;
}
