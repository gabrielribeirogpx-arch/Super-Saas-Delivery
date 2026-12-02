"use client";

import { Activity, ArrowUpRight, Building2, Headset, Search, Store as StoreIcon, Workflow, X } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { AccessDenied } from "@/components/access-denied";
import { isForbiddenError } from "@/components/request-error-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError, api } from "@/lib/api";

import { UserRecovery } from "./UserRecovery";
import { BillingSupport } from "./BillingSupport";
import { Food99Pending } from "./Food99Pending";
import { IntegrationHealth } from "./IntegrationHealth";
import { NewSupportCase, SupportQueue } from "./SupportCases";
import { OperationsEmpty, OperationsHeading, OperationsSkeleton } from "./OperationsUI";
import { StoreSupport } from "./StoreSupport";

interface Store {
  id: number;
  business_name: string;
  slug: string;
  custom_domain: string | null;
  is_active: boolean;
}

interface StoreList {
  stores: Store[];
  next_after: number | null;
}

interface StoreDetail {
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
  { id: "stores", label: "Lojas", icon: StoreIcon },
  { id: "cases", label: "Chamados", icon: Headset },
  { id: "pending", label: "Pendências 99Food", icon: Activity },
] as const;

const storeSections = [
  ["store-overview", "Visão geral"],
  ["store-billing", "Cobrança"],
  ["store-cases", "Chamados"],
  ["store-integrations", "Integrações"],
  ["store-support", "Diagnóstico e histórico"],
];

export default function OperationsPage() {
  const [workspace, setWorkspace] = useState<(typeof workspaces)[number]["id"]>("stores");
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

  const stores = useQuery({
    ...queryOptions,
    queryKey: ["platform-operations", "stores", search, storePages.at(-1)],
    queryFn: () => api.get<StoreList>(
      "/api/platform/operations/stores?" + new URLSearchParams({
        q: search,
        after: String(storePages.at(-1)),
      }),
    ),
  });
  const detail = useQuery({
    ...queryOptions,
    queryKey: ["platform-operations", "detail", selection?.id, selection?.userPages.at(-1)],
    enabled: selection !== null,
    queryFn: () => api.get<StoreDetail>(
      `/api/platform/operations/stores/${selection?.id}?users_after=${selection?.userPages.at(-1)}`,
    ),
  });

  const ifood = detail.data?.ifood;
  const nextStorePage = stores.data?.next_after;
  const nextUserPage = detail.data?.next_users_after;

  if (stores.error instanceof ApiError && stores.error.status === 401) {
    return (
      <main className="mx-auto max-w-6xl space-y-4 p-6">
        <h1 className="text-2xl font-bold">Central de Operações</h1>
        <Button asChild><Link href="/login?redirect=%2Foperacoes">Entrar no Fomizero</Link></Button>
      </main>
    );
  }

  if (isForbiddenError(stores.error) || isForbiddenError(detail.error)) return <AccessDenied />;

  return (
    <main className="mx-auto max-w-7xl space-y-5 px-4 py-5 md:px-8 md:py-8">
      <header className="flex items-start gap-4 rounded-3xl bg-gradient-to-br from-[#231923] via-[#48222d] to-[#701e31] px-6 py-7 text-white shadow-sm sm:px-8 sm:py-8">
        <span className="grid size-12 shrink-0 place-items-center rounded-2xl border border-white/20 bg-white/10"><Workflow className="size-6" aria-hidden="true" /></span>
        <div>
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Central de Operações</h1>
          <p className="mt-1.5 text-sm text-rose-50">Consulte lojas, acompanhe chamados e trate pendências de integração.</p>
        </div>
      </header>
      <nav aria-label="Áreas da Central de Operações" className="flex flex-wrap gap-2 rounded-2xl border border-slate-200 bg-white p-2 shadow-sm">
        {workspaces.map(({ id, label, icon: Icon }) => (
          <button type="button" key={id} aria-pressed={workspace === id} onClick={() => setWorkspace(id)}
            className={`inline-flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm font-semibold focus-visible:outline-red-600 sm:px-4 ${workspace === id ? "bg-red-50 text-red-800 ring-1 ring-inset ring-red-100" : "text-slate-600 hover:bg-slate-100"}`}>
            <Icon className="size-4" aria-hidden="true" />{label}
          </button>
        ))}
      </nav>
      <div hidden={workspace !== "cases"}><SupportQueue active={workspace === "cases"} /></div>
      <div hidden={workspace !== "pending"}>
        <Food99Pending active={workspace === "pending"} onDiagnose={(id, diagnosticOrderId) => setSelection({ id, userPages: [0], diagnosticOrderId })} />
      </div>
      <div hidden={workspace !== "stores"}>
        <Card className="rounded-2xl shadow-sm">
          <CardHeader><OperationsHeading icon={StoreIcon} title="Lojas" /></CardHeader>
          <CardContent className="space-y-4">
            <form className="flex flex-wrap gap-2 rounded-xl bg-slate-50 p-3" onSubmit={(event) => {
              event.preventDefault();
              setSearch(searchInput.trim());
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
              <Button type="submit">Buscar</Button>
            </form>
            {stores.isLoading && <OperationsSkeleton label="Carregando lojas" />}
            {stores.isError && <p role="alert">Não foi possível carregar as lojas.</p>}
            {stores.data?.stores.length === 0 && <OperationsEmpty>Nenhuma loja encontrada.</OperationsEmpty>}
            {!!stores.data?.stores.length && (
              <Table mobileCards>
                <TableHeader>
                  <TableRow><TableHead>Loja</TableHead><TableHead>Domínio</TableHead><TableHead>Situação</TableHead><TableHead>Ações</TableHead></TableRow>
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
            {detail.isSuccess && <section id="store-billing" tabIndex={-1} className="scroll-mt-32"><BillingSupport key={selection.id} storeId={selection.id} /></section>}
            {detail.isSuccess && <section id="store-cases" tabIndex={-1} className="scroll-mt-32"><NewSupportCase key={selection.id} storeId={selection.id} /></section>}
            {detail.isSuccess && <section id="store-integrations" tabIndex={-1} className="scroll-mt-32"><IntegrationHealth key={selection.id} storeId={selection.id} /></section>}
            {detail.isSuccess && <section id="store-support" tabIndex={-1} className="scroll-mt-32"><StoreSupport key={selection.id} storeId={selection.id} initialFood99OrderId={selection.diagnosticOrderId} /></section>}
          </div>
        </dialog>
      )}
    </main>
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
