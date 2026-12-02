"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { AccessDenied } from "@/components/access-denied";
import { isForbiddenError } from "@/components/request-error-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiError, api } from "@/lib/api";

import { UserRecovery } from "./UserRecovery";
import { BillingSupport } from "./BillingSupport";
import { Food99Pending } from "./Food99Pending";
import { IntegrationHealth } from "./IntegrationHealth";
import { NewSupportCase, SupportQueue } from "./SupportCases";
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

export default function OperationsPage() {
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
    <main className="mx-auto max-w-6xl space-y-5 p-4 md:p-6">
      <h1 className="text-2xl font-bold">Central de Operações</h1>
      <SupportQueue />
      <Food99Pending onDiagnose={(id, diagnosticOrderId) => setSelection({ id, userPages: [0], diagnosticOrderId })} />
      <Card>
        <CardHeader><CardTitle>Lojas</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <form className="flex flex-wrap gap-2" onSubmit={(event) => {
            event.preventDefault();
            setSearch(searchInput.trim());
            setStorePages([0]);
            setSelection(null);
          }}>
            <Input
              className="max-w-md"
              aria-label="Buscar loja"
              placeholder="Nome, domínio ou e-mail do responsável"
              maxLength={120}
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
            />
            <Button type="submit">Buscar</Button>
          </form>
          {stores.isLoading && <p role="status">Carregando lojas…</p>}
          {stores.isError && <p role="alert">Não foi possível carregar as lojas.</p>}
          {stores.data?.stores.length === 0 && <p>Nenhuma loja encontrada.</p>}
          {!!stores.data?.stores.length && (
            <Table mobileCards>
              <TableHeader>
                <TableRow><TableHead>Loja</TableHead><TableHead>Domínio</TableHead><TableHead>Situação</TableHead><TableHead>Ações</TableHead></TableRow>
              </TableHeader>
              <TableBody>
                {stores.data.stores.map((store) => (
                  <TableRow key={store.id}>
                    <TableCell mobileLabel="Loja">{store.business_name} · #{store.id}</TableCell>
                    <TableCell mobileLabel="Domínio">{store.custom_domain || store.slug}</TableCell>
                    <TableCell mobileLabel="Situação">{store.is_active ? "Ativa" : "Inativa"}</TableCell>
                    <TableCell mobileLabel="Ações">
                      <Button variant="outline" size="sm" aria-haspopup="dialog" onClick={() => setSelection({ id: store.id, userPages: [0] })}>
                        Ver ficha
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
      {selection && (
        <dialog
          ref={storeDialog}
          aria-labelledby="store-dialog-title"
          onCancel={(event) => {
            event.preventDefault();
            closeStoreDialog();
          }}
          className="fixed inset-0 m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-5xl overflow-y-auto overscroll-contain rounded-2xl border border-slate-200 bg-slate-50 p-0 text-slate-950 shadow-xl backdrop:bg-slate-950/40"
        >
          <div className="sticky top-0 z-10 flex items-center justify-between gap-4 border-b bg-white px-4 py-3 sm:px-6">
            <h2 id="store-dialog-title" className="min-w-0 break-words text-lg font-semibold">
              {detail.data?.store.business_name ?? "Ficha da loja"}
            </h2>
            <Button variant="outline" size="sm" onClick={closeStoreDialog}>Fechar</Button>
          </div>
          <div className="space-y-4 p-4 sm:p-6">
            <Card>
              <CardContent className="space-y-4 pt-4" aria-live="polite">
                {detail.isLoading && <p>Carregando ficha…</p>}
                {detail.isError && <p role="alert">Não foi possível carregar a ficha da loja.</p>}
                {detail.data && (
                  <>
                    <dl className="grid gap-3 sm:grid-cols-2">
                      <div>
                        <dt className="font-semibold">Assinatura</dt>
                        <dd>{detail.data.subscription
                          ? `${detail.data.subscription.plan_name} · ${subscriptionLabels[detail.data.subscription.status] ?? detail.data.subscription.status}`
                          : "Sem assinatura registrada"}</dd>
                      </div>
                      <div>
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
            {detail.isSuccess && <BillingSupport key={selection.id} storeId={selection.id} />}
            {detail.isSuccess && <NewSupportCase key={selection.id} storeId={selection.id} />}
            {detail.isSuccess && <IntegrationHealth key={selection.id} storeId={selection.id} />}
            {detail.isSuccess && <StoreSupport key={selection.id} storeId={selection.id} initialFood99OrderId={selection.diagnosticOrderId} />}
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
