"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useId, useState, type FormEvent } from "react";
import { ArrowUpRight, ChevronRight, BookOpen, CircleAlert, CircleCheck, LayoutGrid, Link2, MessageSquare, RefreshCw, ShoppingBag, Store, Truck } from "lucide-react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { RequestErrorState } from "@/components/request-error-state";
import { IFoodReviewPanel } from "@/components/ifood-review-panel";
import { IFoodCatalogPanel } from "@/components/ifood-catalog-panel";
import { IFoodMerchantPanel } from "@/components/ifood-merchant-panel";
import { Card, CardContent } from "@/components/ui/card";
import { LoadingExperience } from "@/components/ui/loading-experience";
import { useSession } from "@/hooks/use-session";
import { api, ApiError } from "@/lib/api";

interface IFoodIntegrationStatus {
  last_event: { code: string; received_at: string } | null;
  production_available?: boolean;
  auto_accept_enabled?: boolean | null;
  connection_status?: "linked" | "expired" | "configured" | "configuration_required" | "unlinked" | null;
  environment?: "test" | "production" | null;
  merchant_id?: string | null;
  merchant_name?: string | null;
}

const dateTime = new Intl.DateTimeFormat("pt-BR", {
  dateStyle: "short",
  timeStyle: "short",
});

const integrationEndpoint = "/api/admin/store/integrations/ifood";

function ConnectIFood({ integration, refresh }: { integration: IFoodIntegrationStatus; refresh: () => void }) {
  const [code, setCode] = useState("");
  const [merchant, setMerchant] = useState(integration.merchant_id ?? "");
  const authorize = useMutation({
    mutationFn: () => api.post<{ url: string; challenge: string }>(`${integrationEndpoint}/authorize`),
  });
  const connect = useMutation({
    mutationFn: (payload: { challenge: string; authorization_code: string; merchant_id: string }) =>
      api.post(`${integrationEndpoint}/connect`, payload),
    onSuccess: () => {
      setCode("");
      authorize.reset();
      refresh();
    },
  });

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (authorize.data) {
      connect.mutate({ challenge: authorize.data.challenge, authorization_code: code.trim(), merchant_id: merchant.trim() });
    }
  };
  const error = connect.error ?? authorize.error;
  return (
    <div className="space-y-3 border-t border-slate-200 pt-4">
      <Button type="button" variant={integration.merchant_id ? "outline" : "default"} disabled={authorize.isPending || connect.isPending}
        onClick={() => { connect.reset(); setCode(""); authorize.mutate(); }}>
        <Link2 className="mr-2 h-4 w-4" aria-hidden="true" />
        {authorize.isPending ? "Gerando link…" : integration.merchant_id ? "Renovar autorização" : "Conectar ao iFood"}
      </Button>
      {authorize.data && (
        <form className="max-w-lg space-y-4 rounded-xl border border-slate-200 bg-slate-50 p-4" onSubmit={submit}>
          <div className="space-y-2">
            <p className="text-sm font-semibold text-slate-950">Autorize o Fomizero no iFood</p>
            <p className="text-sm text-slate-600">Abra o Portal do Parceiro, selecione sua loja e permita a integração. Volte com o código que o iFood mostrar.</p>
            <Button asChild variant="outline" size="sm">
              <a href={authorize.data.url} target="_blank" rel="noopener noreferrer">
                Abrir autorização <ArrowUpRight className="ml-1 h-4 w-4" aria-hidden="true" />
              </a>
            </Button>
          </div>
          <label className="block space-y-1 text-sm">
            <span>Código de autorização do Portal do Parceiro</span>
            <input className="block w-full rounded-md border border-slate-300 p-2" required maxLength={128}
              value={code} onChange={(event) => setCode(event.target.value)} />
          </label>
          <label className="block space-y-1 text-sm">
            <span>UUID da loja iFood</span>
            <input className="block w-full rounded-md border border-slate-300 p-2" required maxLength={36}
              readOnly={Boolean(integration.merchant_id)} value={merchant} onChange={(event) => setMerchant(event.target.value)} />
          </label>
          <Button type="submit" size="sm" disabled={connect.isPending}>{connect.isPending ? "Conectando…" : "Vincular loja"}</Button>
        </form>
      )}
      {error && <p role="alert" className="text-sm text-red-700">{error instanceof ApiError ? error.message : "Não foi possível conectar ao iFood."}</p>}
    </div>
  );
}

function IFoodAutoAcceptSetting({ enabled, refresh }: { enabled: boolean; refresh: () => Promise<unknown> }) {
  const descriptionId = useId();
  const update = useMutation({
    mutationFn: (next: boolean) => api.patch(`${integrationEndpoint}/auto-accept`, { enabled: next }),
    onSuccess: refresh,
  });
  return (
    <div className="max-w-full">
      <button type="button" role="switch" aria-checked={enabled} aria-describedby={descriptionId}
        disabled={update.isPending} onClick={() => update.mutate(!enabled)}
        className="flex min-h-9 items-center gap-2.5 rounded-lg border border-red-100 bg-white/80 px-3 py-1.5 text-left text-xs font-semibold text-slate-800 shadow-sm hover:bg-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-600 disabled:opacity-60">
        Aceitar pedidos automaticamente
        <span aria-hidden="true" className={`relative h-5 w-9 shrink-0 rounded-full motion-safe:transition-colors ${enabled ? "bg-emerald-600" : "bg-slate-400"}`}>
          <span className={`absolute top-0.5 size-4 rounded-full bg-white shadow-sm ${enabled ? "right-0.5" : "left-0.5"}`} />
        </span>
      </button>
      <p id={descriptionId} className="sr-only">Quando ativo, novos pedidos do iFood são aceitos automaticamente após cerca de cinco segundos no KDS.</p>
      {update.isPending && <p role="status" className="mt-1 text-xs text-slate-600">Salvando preferência…</p>}
      {update.error && <p role="alert" className="mt-1 text-xs text-red-700">
        {update.error instanceof ApiError ? update.error.message : "Não foi possível salvar a preferência."}
      </p>}
    </div>
  );
}

const integrationPath = "/minha-loja/integracoes";
const sections = [
  { id: "visao-geral", label: "Visão geral", icon: LayoutGrid },
  { id: "loja", label: "Operação da loja", icon: Store, detail: "Consulte a disponibilidade e ajuste pausas e horários." },
  { id: "cardapio", label: "Cardápio", icon: BookOpen, detail: "Gerencie categorias, produtos, complementos e preços no iFood." },
  { id: "avaliacoes", label: "Avaliações", icon: MessageSquare, detail: "Consulte o feedback dos clientes e responda pelo Fomizero." },
] as const;

type Area = typeof sections[number]["id"];

function IFoodModules({ area, tenantId, merchantId }: { area: Area; tenantId: number; merchantId: string }) {
  const [visited, setVisited] = useState<ReadonlySet<Area>>(() => new Set([area]));
  useEffect(() => {
    setVisited((current) => current.has(area) ? current : new Set([...current, area]));
  }, [area]);

  return sections.slice(1).map((section) => {
    if (!("detail" in section) || (section.id !== area && !visited.has(section.id))) return null;
    const Panel = {
      loja: IFoodMerchantPanel,
      cardapio: IFoodCatalogPanel,
      avaliacoes: IFoodReviewPanel,
    }[section.id];
    return (
      <section key={section.id} hidden={section.id !== area} aria-labelledby={`ifood-area-${section.id}`}>
        <div className="mb-5 flex items-start gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-red-50 text-red-700">
            <section.icon className="size-5" aria-hidden="true" />
          </span>
          <div>
            <h2 id={`ifood-area-${section.id}`} className="text-xl font-semibold tracking-tight text-slate-950">
              {section.id === "cardapio" ? "Cardápio do iFood" : section.label + " iFood"}
            </h2>
            <p className="mt-1 text-sm text-slate-600">{section.detail}</p>
          </div>
        </div>
        <Panel tenantId={tenantId} merchantId={merchantId} />
      </section>
    );
  });
}

function IntegrationsContent() {
  const searchParams = useSearchParams();
  const { data: session } = useSession();
  const integration = useQuery({
    queryKey: ["tenant", session?.tenant_id, "ifood-integration"],
    queryFn: () => api.get<IFoodIntegrationStatus>(integrationEndpoint),
    enabled: Boolean(session?.tenant_id),
  });
  const status = integration.data?.connection_status ?? "unlinked";
  const environment = integration.data?.environment;
  const event = integration.data?.last_event;
  const connected = status === "linked" || status === "configured";
  const needsAttention = status === "expired" || status === "configuration_required";
  const StatusIcon = connected ? CircleCheck : needsAttention ? CircleAlert : Link2;
  const statusLabel = {
    linked: "Loja conectada",
    configured: "Piloto configurado",
    expired: "Autorização precisa de atenção",
    configuration_required: "Piloto precisa de configuração",
    unlinked: "Loja ainda não vinculada",
  }[status];
  const statusDescription = {
    linked: "A autorização desta loja está válida para a integração de pedidos.",
    configured: "Use um pedido de teste para verificar o recebimento no Fomizero.",
    expired: environment === "test"
      ? "Renove o token de teste para o piloto voltar a receber pedidos."
      : "Se a autorização continuar indisponível, renove a conexão pelo Portal do Parceiro.",
    configuration_required: "Finalize a configuração do piloto para habilitar o recebimento de pedidos de teste.",
    unlinked: integration.data?.production_available
      ? "Autorize o Fomizero no iFood para começar a receber pedidos desta loja."
      : "A conexão com o iFood ainda não está disponível para esta loja.",
  }[status];
  const merchantId = integration.data?.merchant_id;
  const owner = session?.role === "owner";
  const requestedArea = searchParams.get("area");
  const area = owner && merchantId
    ? sections.find((section) => section.id === requestedArea)?.id ?? "visao-geral"
    : "visao-geral";
  const eventLabels: Record<string, string> = {
    PLACED: "Pedido recebido", CONFIRMED: "Pedido confirmado",
    PREPARATION_STARTED: "Preparo iniciado", READY_TO_PICKUP: "Pronto para coleta",
    ASSIGN_DRIVER: "Entregador atribuído", DISPATCHED: "Saiu para entrega",
    DELIVERED: "Pedido entregue", CONCLUDED: "Pedido concluído",
    CANCELLED: "Pedido cancelado", CANCELLATION_REQUEST_FAILED: "Cancelamento recusado",
  };

  return (
    <div className="min-w-0 space-y-4 py-4 text-slate-950 lg:py-6">
      <header className="space-y-4">
        <nav aria-label="Caminho da página" className="flex items-center gap-2 text-sm text-slate-600">
          <Link href={integrationPath} className="rounded hover:text-red-700 focus-visible:outline-2 focus-visible:outline-red-500">Integrações</Link>
          <ChevronRight className="size-3.5" aria-hidden="true" /><span>iFood</span>
        </nav>
        <div className="flex items-start gap-3">
          <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-red-100 text-red-700">
            <Link2 className="size-5" aria-hidden="true" />
          </span>
          <div>
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Integração com iFood</h1>
            <p className="mt-0.5 text-sm text-slate-600">Gerencie a conexão, o cardápio e a operação da sua loja.</p>
          </div>
        </div>
      </header>
      <Card className="overflow-hidden rounded-2xl border-slate-200 bg-slate-50/80 shadow-sm">
        <div className="flex flex-wrap items-center gap-x-5 gap-y-4 border-b border-red-100 px-4 py-5 sm:px-7 sm:py-6"
          style={{ background: "radial-gradient(ellipse at 100% 0%, #ffd5de 0%, #fff1f3 36%, #fff 74%)" }}>
          <span className="grid size-16 shrink-0 place-items-center rounded-2xl bg-[#ea1d2c] shadow-md shadow-red-200">
            <img src="/brand/ifood.svg" className="brightness-0 invert" alt="" width={48} height={26} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-semibold tracking-tight text-slate-950">iFood</h2>
              {integration.isSuccess && (
                <Badge variant="outline" className={connected ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-slate-200 bg-white text-slate-700"}>
                  <StatusIcon className="mr-1 size-3.5" aria-hidden="true" />{statusLabel}
                </Badge>
              )}
            </div>
            {merchantId && <p className="break-words text-sm text-slate-600">{integration.data?.merchant_name || "Loja de teste iFood"}</p>}
            {environment && (
            <Badge variant="outline" className="mt-1 border-slate-200 bg-white text-slate-700">
                {environment === "test" ? "Ambiente de teste" : "Produção"}
            </Badge>
          )}
          </div>
          {owner && session && typeof integration.data?.auto_accept_enabled === "boolean" && (
            <IFoodAutoAcceptSetting key={`${session.tenant_id}-${merchantId}`}
              enabled={integration.data.auto_accept_enabled} refresh={() => integration.refetch()} />
          )}
          {(merchantId || event) && (
            <div className="flex w-full flex-wrap gap-2 sm:w-auto">
              <Button asChild variant="outline" size="sm">
                <Link href="/orders"><ShoppingBag className="mr-2 size-4" aria-hidden="true" />Pedidos</Link>
              </Button>
              <Button asChild variant="outline" size="sm">
                <Link href={`/admin/${session?.tenant_id}/delivery`}><Truck className="mr-2 size-4" aria-hidden="true" />Entregas</Link>
              </Button>
              <Button type="button" variant="outline" size="sm" disabled={integration.isFetching} onClick={() => { void integration.refetch(); }}>
                <RefreshCw className="mr-2 size-4" aria-hidden="true" />Atualizar status
              </Button>
            </div>
          )}
        </div>
        {owner && merchantId && (
          <nav aria-label="Áreas da integração iFood" className="grid grid-cols-2 gap-x-2 border-b border-slate-200 bg-white px-3 sm:flex sm:flex-wrap sm:px-6">
            {sections.map(({ id, label, icon: Icon }) => (
              <Link key={id} href={id === "visao-geral" ? integrationPath : `${integrationPath}?area=${id}`}
                scroll={false} aria-current={id === area ? "page" : undefined}
                className={`flex min-h-11 min-w-0 items-center gap-2 border-b-2 px-2.5 py-2 text-sm font-medium motion-safe:transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-500 sm:px-4 ${
                  id === area
                    ? "border-red-600 text-red-700"
                    : "border-transparent text-slate-600 hover:bg-slate-50 hover:text-slate-950"
                }`}>
                <Icon className="size-4 shrink-0" aria-hidden="true" />
                {label}
              </Link>
            ))}
          </nav>
        )}
        <CardContent className="space-y-5 p-5 sm:p-6">
          {integration.isPending ? (
            <LoadingExperience label="Consultando a integração do iFood" compact />
          ) : integration.isError ? (
            <RequestErrorState error={integration.error} />
          ) : (
            <>
              {area === "visao-geral" && <div className="space-y-5">
                <div role="status" className={`flex items-start gap-3 rounded-xl border p-4 ${
                  connected ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                    : needsAttention ? "border-amber-200 bg-amber-50 text-amber-950"
                    : "border-slate-200 bg-slate-50 text-slate-800"
                }`}>
                  <StatusIcon className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
                  <div>
                    <p className="font-semibold">{statusLabel}</p>
                    <p className="mt-1 text-sm">{statusDescription}</p>
                  </div>
                </div>
                {(integration.data?.merchant_id || event) && (
                  <dl className="grid gap-4 text-sm sm:grid-cols-2">
                    {integration.data?.merchant_id && (
                      <div className="min-w-0 rounded-xl border border-slate-200 bg-white p-4">
                        <dt className="font-medium text-slate-600">Loja vinculada</dt>
                        <dd className="mt-1 font-semibold text-slate-950">
                          {integration.data.merchant_name || "Loja de teste iFood"}
                        </dd>
                        <dd className="mt-1 break-all text-xs text-slate-500">{integration.data.merchant_id}</dd>
                      </div>
                    )}
                    <div className="rounded-xl border border-slate-200 bg-white p-4">
                      <dt className="font-medium text-slate-600">Última atividade recebida</dt>
                      {event ? (
                        <>
                          <dd className="mt-1 font-semibold text-slate-950">{eventLabels[event.code] ?? "Atualização do iFood"}</dd>
                          <dd className="mt-1 text-xs text-slate-500">
                            <time dateTime={event.received_at}>{dateTime.format(new Date(event.received_at))}</time>
                          </dd>
                        </>
                      ) : <dd className="mt-1 text-slate-600">Nenhuma atividade recebida ainda.</dd>}
                    </div>
                  </dl>
                )}
                {session?.role === "owner" && integration.data?.production_available && (
                  <ConnectIFood key={`${session.tenant_id}-${integration.data.merchant_id ?? ""}`}
                    integration={integration.data} refresh={() => { void integration.refetch(); }} />
                )}
                <div className="flex flex-wrap gap-2 border-t border-slate-200 pt-4">
                  {session?.role === "owner" && (
                    <Button asChild variant="outline" size="sm">
                      <a href="https://portal.ifood.com.br/services" target="_blank" rel="noopener noreferrer">
                        Opções de entrega no iFood <ArrowUpRight className="ml-1 h-4 w-4" aria-hidden="true" />
                      </a>
                    </Button>
                  )}
                  {!(merchantId || event) && <Button type="button" variant="ghost" size="sm" disabled={integration.isFetching} onClick={() => { void integration.refetch(); }}>
                    <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />Atualizar status
                  </Button>}
                </div>
              </div>}
              {owner && session && merchantId && (
                <IFoodModules key={`${session.tenant_id}-${merchantId}`} area={area}
                  tenantId={session.tenant_id} merchantId={merchantId} />
              )}
            </>
          )}
        </CardContent>
      </Card>
      {owner && (
        <Card className="rounded-2xl border-slate-200 shadow-sm">
          <CardContent className="flex items-start gap-3 p-5 sm:p-6">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-red-50 text-red-700">
              <Truck className="size-5" aria-hidden="true" />
            </span>
            <div className="min-w-0 space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-semibold tracking-tight text-slate-950">Del Match</h2>
                <Badge variant="outline" className="border-amber-200 bg-amber-50 text-amber-900">Em homologação</Badge>
              </div>
              <p className="text-sm text-slate-600">Envio de entregas ainda não disponível</p>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

export default function IntegrationsPage() {
  return (
    <Suspense fallback={<LoadingExperience label="Carregando integrações" compact />}>
      <IntegrationsContent />
    </Suspense>
  );
}
