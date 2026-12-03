"use client";

import { Activity, ArrowUpRight, Bell, Building2, ChartNoAxesColumn, CreditCard, Headset, LayoutGrid, Plug, Search, Store as StoreIcon, Users, Wallet, X } from "lucide-react";
import { useMutation, useQuery } from "@tanstack/react-query";
import Image from "next/image";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { AccessDenied } from "@/components/access-denied";
import { isForbiddenError } from "@/components/request-error-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError, api } from "@/lib/api";
import { isOperationsHost } from "@/lib/platformDomains";

import { UserRecovery } from "./UserRecovery";
import { BillingSupport } from "./BillingSupport";
import { Food99Pending } from "./Food99Pending";
import { IntegrationHealth } from "./IntegrationHealth";
import { StoreServiceHealth, type ServiceHealth } from "./ServiceHealth";
import { NewSupportCase, SupportQueue } from "./SupportCases";
import { OperationsEmpty, OperationsHeading, OperationsSkeleton } from "./OperationsUI";
import { StoreSupport } from "./StoreSupport";
import { CommercialWorkspace, FinanceWorkspace, TeamWorkspace } from "./CommercialWorkspace";
import { HealthPanel, Overview, OverviewSkeleton, RegistrationChart, operationTime } from "./Overview";
import type { CommercialFilter, OverviewData, Workspace } from "./Overview";

interface Store {
  id: number;
  business_name: string;
  slug: string;
  custom_domain: string | null;
  is_active: boolean;
  plan_name?: string | null;
  subscription_status?: string | null;
  created_at?: string | null;
}

interface StoreList {
  stores: Store[];
  next_after: number | null;
}

interface StoreDetail {
  service_health?: ServiceHealth;
  can_request_recovery?: boolean;
  store: Store;
  users: { id: number; name: string; email: string; role: string; active: boolean | null }[];
  next_users_after: number | null;
  subscription: {
    plan_name: string;
    status: string;
    current_period_end: string | null;
    trial_end: string | null;
  } | null;
  ifood: {
    environment?: "test" | "production";
    connection_status?: "configured" | "expired" | "configuration_required" | "registered";
    merchant_name: string | null;
  } | null;
}

const subscriptionLabels: Record<string, string> = {
  inactive: "Inativa",
  trialing: "Em teste",
  active: "Ativa",
  past_due: "Em atraso",
  canceled: "Cancelada",
  expired: "Expirada",
};

const ifoodLabels = {
  configured: "Conectado",
  expired: "Token de teste expirado",
  configuration_required: "Configuração incompleta",
  registered: "Vínculo registrado",
};

const queryOptions = {
  retry: false,
  staleTime: 30_000,
  refetchOnWindowFocus: false,
};

const workspaces = [
  { id: "overview", label: "Visão geral", icon: LayoutGrid },
  { id: "stores", label: "Lojas e clientes", icon: StoreIcon },
  { id: "commercial", label: "Assinaturas e planos", icon: CreditCard },
  { id: "finance", label: "Financeiro", icon: Wallet },
  { id: "cases", label: "Chamados", icon: Headset },
  { id: "integrations", label: "Integrações", icon: Plug },
  { id: "monitoring", label: "Monitoramento", icon: Activity },
  { id: "reports", label: "Relatórios", icon: ChartNoAxesColumn },
  { id: "team", label: "Equipe e permissões", icon: Users },
] as const;

const storeSections = [
  ["store-overview", "Visão geral"],
  ["store-billing", "Cobrança"],
  ["store-cases", "Chamados"],
  ["store-integrations", "Integrações"],
  ["store-support", "Diagnóstico e histórico"],
];

export default function OperationsPage() {
  const [workspace, setWorkspace] = useState<Workspace>("overview");
  const [storeFilter, setStoreFilter] = useState("");
  const [planInput, setPlanInput] = useState("");
  const [planFilter, setPlanFilter] = useState("");
  const [commercialFilter, setCommercialFilter] = useState<CommercialFilter>("");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [storePages, setStorePages] = useState([0]);
  const [selection, setSelection] = useState<{ id: number; userPages: number[]; diagnosticOrderId?: string } | null>(null);
  const storeDialog = useRef<HTMLDialogElement>(null);
  const hasSelection = selection !== null;

  useEffect(() => {
    const dialog = storeDialog.current;
    if (!hasSelection || !dialog) return;

    dialog.showModal();
    return () => {
      if (dialog.open) dialog.close();
    };
  }, [hasSelection]);

  function closeStoreDialog() {
    storeDialog.current?.close();
    setSelection(null);
  }

  const overview = useQuery({
    ...queryOptions,
    queryKey: ["platform-operations", "overview"],
    queryFn: () => api.get<OverviewData>("/api/platform/operations/overview"),
  });
  const stores = useQuery({
    ...queryOptions,
    enabled: overview.isSuccess && workspace === "stores",
    queryKey: ["platform-operations", "stores", search, storeFilter, planFilter, storePages.at(-1)],
    queryFn: () => {
      const params = new URLSearchParams({ q: search, after: String(storePages.at(-1)) });
      if (storeFilter) params.set("active", storeFilter);
      if (planFilter) params.set("plan", planFilter);
      return api.get<StoreList>("/api/platform/operations/stores?" + params);
    },
  });

  function openStore(id: number) {
    setSelection({ id, userPages: [0] });
  }

  function navigate(area: Workspace, filter?: CommercialFilter | "store_active" | "store_inactive") {
    if (area === "stores") {
      setSearch("");
      setSearchInput("");
      setPlanInput("");
      setPlanFilter("");
      setStorePages([0]);
      setStoreFilter(filter === "store_active" ? "true" : filter === "store_inactive" ? "false" : "");
    }
    if (area === "commercial") {
      setCommercialFilter(filter && filter !== "store_active" && filter !== "store_inactive" ? filter : "");
    }
    setWorkspace(area);
  }

  const ownerLogout = useMutation({
    mutationFn: () => api.post("/api/platform/owner-session/logout", undefined, { "X-Platform-Support": "1" }),
    onSuccess: () => window.location.replace("/acesso"),
  });

  const detail = useQuery({
    ...queryOptions,
    queryKey: ["platform-operations", "detail", selection?.id, selection?.userPages.at(-1)],
    enabled: selection !== null,
    queryFn: () => api.get<StoreDetail>(
      `/api/platform/operations/stores/${selection?.id}?users_after=${selection?.userPages.at(-1)}`,
    ),
  });

  function browsePlan(code: string) {
    navigate("stores");
    setPlanInput(code);
    setPlanFilter(code);
  }

  const ifood = detail.data?.ifood;
  const nextStorePage = stores.data?.next_after;
  const nextUserPage = detail.data?.next_users_after;

  if (overview.error instanceof ApiError && overview.error.status === 401) {
    return (
      <main className="mx-auto max-w-6xl space-y-4 p-6">
        <h1 className="text-2xl font-bold">Central de Operações</h1>
        {isOperationsHost() ? <Button asChild><Link href="/operacoes/acesso">Entrar na Central</Link></Button> : <>
          <Button asChild><Link href="/login?redirect=%2Foperacoes">Entrar no Fomizero</Link></Button>
          <Button asChild variant="outline"><Link href="/operacoes/acesso">Acesso de operador convidado</Link></Button>
        </>}
      </main>
    );
  }

  if (isForbiddenError(overview.error) || isForbiddenError(stores.error) || isForbiddenError(detail.error)) return <><AccessDenied /><div className="text-center"><Link className="text-sm underline" href="/operacoes/acesso">Acesso de operador convidado</Link></div></>;

  if (overview.isError) return <main className="mx-auto max-w-xl space-y-4 p-6">
    <h1 className="text-2xl font-bold">Central de Operações</h1>
    <p role="alert">Não foi possível carregar a Central de Operações.</p>
    <Button onClick={() => void overview.refetch()}>Tentar novamente</Button>
  </main>;

  const data = overview.data;
  const initials = data?.operator.name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
  const alertCount = data ? data.subscriptions.past_due + data.pending_food99 + data.subscriptions.trial_ending : 0;

  return (
    <div className="min-h-dvh bg-[#f7f8fb] text-slate-950 lg:grid [--ops-gutter:clamp(0.75rem,1.65vw,1.65rem)] lg:grid-cols-[clamp(11.75rem,15vw,13.25rem)_minmax(0,1fr)]">
      <aside className="border-b border-slate-200 bg-white lg:sticky lg:top-0 lg:h-dvh lg:overflow-y-auto lg:border-b-0 lg:border-r">
        <div className="flex items-center gap-2.5 px-4 py-4 lg:py-5">
          <Image src="/brand/fomizero-horizontal.svg" alt="Fomizero" width={118} height={34} priority />
          <span className="rounded-full bg-red-50 px-2 py-1 text-xs font-bold text-red-800">SaaS</span>
        </div>
        <nav aria-label="Áreas da Central de Operações" className="flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-col lg:overflow-x-visible">
          {workspaces.map(({ id, label, icon: Icon }) => (
            <button type="button" key={id} aria-current={workspace === id ? "page" : undefined} disabled={!data}
              onClick={() => navigate(id)}
              className={`flex shrink-0 items-center gap-2 rounded-xl px-2.5 py-2.5 text-left max-lg:whitespace-nowrap text-sm font-semibold focus-visible:outline-red-700 ${workspace === id ? "bg-red-600 text-white shadow-sm" : "text-slate-700 hover:bg-slate-100"}`}>
              <Icon className="size-4 shrink-0" aria-hidden="true" />{label}
              {id === "cases" && !!data?.open_cases && <span className={`ml-auto rounded-full px-1.5 text-xs ${workspace === id ? "bg-white text-red-800" : "bg-red-50 text-red-800"}`}>{data.open_cases}</span>}
            </button>
          ))}
        </nav>
      </aside>
      <main className="min-w-0 space-y-4 px-[var(--ops-gutter)] pb-8">
        <header className="relative mx-[calc(-1*var(--ops-gutter))] flex flex-wrap items-center justify-between gap-3 border-b border-rose-100/70 bg-[radial-gradient(ellipse_at_top_right,_#ffe4e8,_white_68%)] px-[var(--ops-gutter)] py-[clamp(0.75rem,1.2vw,1.25rem)]">
          <div>
            <h1 className="text-[clamp(1.35rem,1.9vw,1.7rem)] font-semibold leading-tight tracking-[-0.02em] text-slate-800">{workspace === "overview" ? "Central de Operações" : workspaces.find(({ id }) => id === workspace)?.label}</h1>
            {workspace === "overview" && <p className="mt-1 text-sm text-slate-600">Visão geral e controle completo da plataforma Fomizero.</p>}
          </div>
          {data && <div className="flex items-center gap-3">
            <details className="relative">
              <summary aria-label="Alertas e pendências" title="Alertas e pendências" className="relative grid size-10 cursor-pointer list-none place-items-center rounded-xl border bg-white hover:bg-rose-50 [&::-webkit-details-marker]:hidden">
                <Bell className="size-5" aria-hidden="true" />
                {!!alertCount && <span className="absolute right-2 top-2 size-2 rounded-full bg-red-600 ring-2 ring-white" />}
              </summary>
              <div className="absolute left-0 z-20 mt-2 w-64 space-y-2 rounded-xl border bg-white p-3 text-sm shadow-lg sm:left-auto sm:right-0">
                <p className="font-semibold">Alertas e pendências</p>
                {data.subscriptions.past_due > 0 && <Button variant="ghost" className="w-full justify-start" onClick={(e) => { e.currentTarget.closest("details")?.removeAttribute("open"); navigate("commercial", "past_due"); }}>{data.subscriptions.past_due} assinaturas em atraso</Button>}
                {data.pending_food99 > 0 && <Button variant="ghost" className="w-full justify-start" onClick={(e) => { e.currentTarget.closest("details")?.removeAttribute("open"); navigate("integrations"); }}>{data.pending_food99} pendências 99Food</Button>}
                {data.subscriptions.trial_ending > 0 && <Button variant="ghost" className="w-full justify-start" onClick={(e) => { e.currentTarget.closest("details")?.removeAttribute("open"); navigate("commercial", "trial_ending"); }}>{data.subscriptions.trial_ending} testes próximos do fim</Button>}
                {!alertCount && <p className="text-slate-600">Nenhum alerta nas fontes consultadas.</p>}
              </div>
            </details>
            <span className="grid size-10 shrink-0 place-items-center rounded-full bg-red-600 text-sm font-bold text-white" aria-hidden="true">{initials || "FO"}</span>
            <div><p className="text-sm font-bold">{data.operator.name}</p><p className="text-xs text-slate-600">Operador da plataforma</p></div>
            {isOperationsHost() && <Button variant="outline" onClick={() => ownerLogout.mutate()} disabled={ownerLogout.isPending}>Sair</Button>}
          </div>}
        </header>
        {ownerLogout.isError && <p role="alert" className="text-sm text-red-700">Não foi possível sair. Tente novamente.</p>}
        {!data && <OverviewSkeleton />}
        {data && workspace === "overview" && <Overview data={data} navigate={navigate} openStore={openStore} />}
        {data && workspace === "commercial" && <CommercialWorkspace filter={commercialFilter} onFilter={setCommercialFilter} openStore={openStore} browsePlan={browsePlan} />}
        {data && workspace === "finance" && <FinanceWorkspace openStore={openStore} />}
        {data && workspace === "team" && <TeamWorkspace />}
        {data && workspace === "reports" && <RegistrationChart data={data.registrations} />}
        {data && workspace === "monitoring" && <div className="space-y-4">
          <Button variant="outline" disabled={overview.isFetching} onClick={() => void overview.refetch()}>Atualizar verificação</Button>
          <HealthPanel checkedAt={data.checked_at} flows={data.service_health} probe={data.menu_probe} />
        </div>}
        {data && <div hidden={workspace !== "cases"}><SupportQueue active={workspace === "cases"} /></div>}
        {data && <div hidden={workspace !== "integrations"} className="space-y-4">
          <Card className="rounded-2xl"><CardHeader><OperationsHeading icon={Plug} title="Integrações por loja" /></CardHeader>
            <CardContent><p className="mb-3 text-sm text-slate-600">Consulte o vínculo e os eventos do iFood e da 99Food na ficha da loja.</p>
              <Button variant="outline" onClick={() => navigate("stores")}>Encontrar loja</Button></CardContent>
          </Card>
          <Food99Pending active={workspace === "integrations"} onDiagnose={(id, diagnosticOrderId) => setSelection({ id, userPages: [0], diagnosticOrderId })} />
        </div>}
      <div hidden={workspace !== "stores"}>
        <Card className="rounded-2xl shadow-sm">
          <CardHeader><OperationsHeading icon={StoreIcon} title="Lojas e clientes" /></CardHeader>
          <CardContent className="space-y-4">
            <form className="flex flex-wrap gap-2 rounded-xl bg-slate-50 p-3" onSubmit={(event) => {
              event.preventDefault();
              setSearch(searchInput.trim());
              setPlanFilter(planInput.trim());
              setStorePages([0]);
              setSelection(null);
            }}>
              <div className="relative w-full sm:max-w-md">
                <Search className="pointer-events-none absolute left-3 top-3 size-4 text-slate-500" aria-hidden="true" />
                <Input
                  className="pl-9"
                  aria-label="Buscar loja"
                  placeholder="Nome, domínio ou e-mail do responsável"
                  maxLength={120}
                  value={searchInput}
                  onChange={(event) => setSearchInput(event.target.value)}
                />
              </div>
              <select aria-label="Situação da loja" className="min-h-10 rounded-md border bg-white px-3 text-sm" value={storeFilter}
                onChange={(event) => { setStoreFilter(event.target.value); setStorePages([0]); }}>
                <option value="">Todas as situações</option><option value="true">Ativas</option><option value="false">Inativas</option>
              </select>
              <Input aria-label="Código do plano" placeholder="Código do plano" className="w-40" maxLength={50} value={planInput}
                onChange={(event) => setPlanInput(event.target.value)} />
              <Button type="submit">Buscar</Button>
            </form>
            {stores.isLoading && <OperationsSkeleton label="Carregando lojas" />}
            {stores.isError && <p role="alert">Não foi possível carregar as lojas.</p>}
            {stores.data?.stores.length === 0 && <OperationsEmpty>Nenhuma loja encontrada.</OperationsEmpty>}
            {!!stores.data?.stores.length && (
              <Table mobileCards>
                <TableHeader>
                  <TableRow><TableHead>Loja</TableHead><TableHead>Domínio</TableHead><TableHead>Situação</TableHead><TableHead>Plano e assinatura</TableHead><TableHead>Cadastro</TableHead><TableHead>Ações</TableHead></TableRow>
                </TableHeader>
                <TableBody>
                  {stores.data.stores.map((store) => (
                    <TableRow key={store.id}>
                      <TableCell mobileLabel="Loja">
                        <div className="flex items-center gap-3">
                          <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-600"><StoreIcon className="size-4" aria-hidden="true" /></span>
                          <div className="min-w-0"><strong className="block break-words">{store.business_name}</strong><span className="text-xs text-slate-500">#{store.id}</span></div>
                        </div>
                      </TableCell>
                      <TableCell mobileLabel="Domínio">{store.custom_domain || store.slug}</TableCell>
                      <TableCell mobileLabel="Situação">
                        <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${store.is_active ? "bg-emerald-50 text-emerald-800" : "bg-slate-100 text-slate-700"}`}>
                          <span aria-hidden="true" className="size-1.5 rounded-full bg-current" />{store.is_active ? "Ativa" : "Inativa"}
                        </span>
                      </TableCell>
                      <TableCell mobileLabel="Plano e assinatura">{store.plan_name || "Sem plano"}
                        {store.subscription_status && <span className="block text-xs text-slate-600">{subscriptionLabels[store.subscription_status] ?? store.subscription_status}</span>}
                      </TableCell>
                      <TableCell mobileLabel="Cadastro">{store.created_at ? operationTime(store.created_at, true) : "—"}</TableCell>
                      <TableCell mobileLabel="Ações">
                        <Button variant="outline" size="sm" aria-haspopup="dialog" onClick={() => setSelection({ id: store.id, userPages: [0] })}>
                          Ver ficha <ArrowUpRight className="ml-1 size-4" aria-hidden="true" />
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
            <Pagination
              previous={storePages.length > 1 ? () => setStorePages(storePages.slice(0, -1)) : undefined}
              next={nextStorePage ? () => setStorePages([...storePages, nextStorePage]) : undefined}
            />
          </CardContent>
        </Card>
      </div>
      {selection && (
        <dialog
          ref={storeDialog}
          aria-labelledby="store-dialog-title"
          onCancel={(event) => {
            event.preventDefault();
            closeStoreDialog();
          }}
          className="fixed inset-0 m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-6xl overflow-y-auto overscroll-contain rounded-2xl border border-slate-200 bg-slate-50 p-0 text-slate-950 shadow-xl backdrop:bg-slate-950/40"
        >
          <header className="sticky top-0 z-10 border-b border-slate-200 bg-white">
            <div className="flex items-center justify-between gap-4 px-4 py-3 sm:px-6">
              <div className="flex min-w-0 items-center gap-3">
                <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-red-50 text-red-700"><Building2 className="size-5" aria-hidden="true" /></span>
                <div className="min-w-0">
                  <p className="text-xs font-medium text-slate-600">Loja #{selection.id}</p>
                  <h2 id="store-dialog-title" className="break-words text-lg font-semibold">
                    {detail.data?.store.business_name ?? "Ficha da loja"}
                  </h2>
                </div>
              </div>
              <Button variant="outline" size="sm" onClick={closeStoreDialog}><X className="mr-1 size-4" aria-hidden="true" /> Fechar</Button>
            </div>
            {detail.isSuccess && (
              <nav aria-label="Seções da ficha" className="flex gap-2 overflow-x-auto px-4 pb-3 sm:px-6">
                {storeSections.map(([id, label]) => (
                  <button key={id} type="button" className="whitespace-nowrap rounded-lg bg-slate-100 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-red-50 hover:text-red-800"
                    onClick={() => {
                      const section = storeDialog.current?.querySelector<HTMLElement>(`#${id}`);
                      section?.focus({ preventScroll: true });
                      section?.scrollIntoView({ block: "start" });
                    }}>{label}</button>
                ))}
              </nav>
            )}
          </header>
          <div className="space-y-4 p-4 sm:p-6">
            <Card id="store-overview" tabIndex={-1} className="scroll-mt-32 rounded-2xl">
              <CardContent className="space-y-4 pt-4" aria-live="polite">
                {detail.isLoading && <OperationsSkeleton label="Carregando ficha" />}
                {detail.isError && <p role="alert">Não foi possível carregar a ficha da loja.</p>}
                {detail.data && (
                  <>
                    <dl className="grid gap-3 sm:grid-cols-2">
                      <div className="rounded-xl bg-slate-50 p-4">
                        <dt className="font-semibold">Assinatura</dt>
                        <dd>{detail.data.subscription
                          ? `${detail.data.subscription.plan_name} · ${subscriptionLabels[detail.data.subscription.status] ?? detail.data.subscription.status}`
                          : "Sem assinatura registrada"}</dd>
                      </div>
                      <div className="rounded-xl bg-slate-50 p-4">
                        <dt className="font-semibold">iFood</dt>
                        <dd>
                          {ifood?.connection_status
                            ? ifoodLabels[ifood.connection_status]
                            : ifood?.merchant_name ?? "Sem conexão registrada"}
                          {ifood?.environment === "test" && " · Ambiente de teste"}
                          {ifood?.connection_status && ifood.merchant_name && ` · ${ifood.merchant_name}`}
                        </dd>
                      </div>
                    </dl>
                    <h2 className="font-semibold">Usuários da loja</h2>
                    {detail.data.users.length === 0 && <p>Nenhum usuário nesta página.</p>}
                    <ul className="divide-y">
                      {detail.data.users.map((user) => (
                        <li className="break-words py-2 text-sm" key={user.id}>
                          <strong>{user.name}</strong> · {user.email} · {user.role} · {user.active ? "Ativo" : "Inativo"}
                          {detail.data?.can_request_recovery && user.active && (
                            <UserRecovery storeId={selection.id} userId={user.id} email={user.email} />
                          )}
                        </li>
                      ))}
                    </ul>
                  </>
                )}
                <Pagination
                  previous={selection.userPages.length > 1
                    ? () => setSelection({ ...selection, userPages: selection.userPages.slice(0, -1) })
                    : undefined}
                  next={nextUserPage
                    ? () => setSelection({ ...selection, userPages: [...selection.userPages, nextUserPage] })
                    : undefined}
                />
              </CardContent>
            </Card>
            {detail.data?.service_health && <StoreServiceHealth flows={detail.data.service_health} />}
            {detail.isSuccess && <section id="store-billing" tabIndex={-1} className="scroll-mt-32"><BillingSupport key={selection.id} storeId={selection.id} /></section>}
            {detail.isSuccess && <section id="store-cases" tabIndex={-1} className="scroll-mt-32"><NewSupportCase key={selection.id} storeId={selection.id} /></section>}
            {detail.isSuccess && <section id="store-integrations" tabIndex={-1} className="scroll-mt-32"><IntegrationHealth key={selection.id} storeId={selection.id} /></section>}
            {detail.isSuccess && <section id="store-support" tabIndex={-1} className="scroll-mt-32"><StoreSupport key={selection.id} storeId={selection.id} initialFood99OrderId={selection.diagnosticOrderId} /></section>}
          </div>
        </dialog>
      )}
      </main>
    </div>
  );
}

function Pagination({ previous, next }: { previous?: () => void; next?: () => void }) {
  if (!previous && !next) return null;

  return (
    <div className="flex gap-2">
      <Button variant="outline" onClick={previous} disabled={!previous}>Anterior</Button>
      <Button variant="outline" onClick={next} disabled={!next}>Próxima</Button>
    </div>
  );
}
