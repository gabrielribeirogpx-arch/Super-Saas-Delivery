"use client";

import Link from "next/link";
import { Store } from "lucide-react";

import { AccessDenied } from "@/components/access-denied";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { canViewIntegrations, hasIFoodConnection, ifoodPath, integrationsPath, useIFoodIntegration } from "@/hooks/use-ifood-integration";
import { useSession } from "@/hooks/use-session";
import { normalizeRole } from "@/lib/authorization";

export const providerInfo = {
  ifood: { name: "iFood", logo: "/brand/ifood.svg", description: "Receba pedidos e gerencie a operação da loja no iFood." },
  "99food": { name: "99Food", logo: "/brand/99food.png", description: "Acompanhe os pedidos do marketplace nos fluxos existentes do Fomizero." },
  "del-match": { name: "Del Match", logo: "/brand/delmatch.jpg", description: "Envio de entregas ainda não disponível." },
  rappi: { name: "Rappi", logo: "/brand/rappi.png", description: "Integração de pedidos em preparação." },
} as const;

const delMatchPath = `${integrationsPath}/del-match`;

const unavailableStatus = {
  "99food": "Sem configuração pelo painel",
  "del-match": "Em homologação",
} as const;

function ProviderCard({ provider, status, action }: {
  provider: keyof typeof providerInfo;
  status: string;
  action?: React.ReactNode;
}) {
  const { name, logo, description } = providerInfo[provider];
  return (
    <Card className="h-full min-w-0 rounded-2xl border-slate-200 shadow-sm">
      <CardContent className="flex h-full flex-col items-start gap-3 p-5">
        <span className="grid size-12 shrink-0 place-items-center overflow-hidden rounded-xl bg-slate-50">
          {logo ? (
            <img src={logo} alt="" width={48} height={48} className="size-12 object-contain" />
          ) : <Store aria-hidden="true" className="size-6 text-slate-500" />}
        </span>
        <h2 className="text-lg font-semibold text-slate-950">{name}</h2>
        <p className="flex-1 text-sm text-slate-600">{description}</p>
        <Badge variant="outline" className="max-w-full whitespace-normal border-slate-300 bg-slate-50 text-slate-800">{status}</Badge>
        {action}
      </CardContent>
    </Card>
  );
}

export function IntegrationCatalog() {
  const { data: user } = useSession();
  const integration = useIFoodIntegration(user);
  if (!canViewIntegrations(user)) return <AccessDenied />;
  const connection = integration.isSuccess ? integration.data : undefined;
  const owner = normalizeRole(user?.role) === "owner";
  const status = connection?.connection_status;
  const connected = hasIFoodConnection(connection);
  const action = connected ? "Gerenciar iFood"
    : status === "expired" ? (owner && connection?.production_available ? "Renovar autorização" : "Ver conexão iFood")
    : owner && connection?.production_available ? "Conectar ao iFood"
    : undefined;

  const label = integration.isPending ? "Consultando conexão…"
    : integration.isError ? "Não foi possível consultar"
    : connected ? (status === "configured" ? "Piloto configurado" : "Conectado")
    : status === "expired" ? "Reautorização necessária"
    : status === "configuration_required" ? "Configuração necessária"
    : connection?.production_available ? "Não conectado" : "Indisponível";

  return (
    <div className="space-y-5 py-4 lg:py-6">
      <h1 className="text-2xl font-semibold tracking-tight text-slate-950 sm:text-3xl">Integrações</h1>
      <div className="grid items-stretch gap-4 md:grid-cols-2 xl:grid-cols-4">
        <ProviderCard provider="ifood" status={label} action={action ? (
          <Button asChild><Link href={ifoodPath}>{action}</Link></Button>
        ) : integration.isError ? (
          <Button variant="outline" type="button" onClick={() => { void integration.refetch(); }}>Tentar novamente</Button>
        ) : undefined} />
        <ProviderCard provider="del-match" status={unavailableStatus["del-match"]} action={
          <Button asChild variant="outline"><Link href={delMatchPath}>Ver conexão Del Match</Link></Button>
        } />
        <ProviderCard provider="99food" status={unavailableStatus["99food"]} />
        <ProviderCard provider="rappi" status="Em breve" />
      </div>
    </div>
  );
}

export function UnavailableIntegration({ provider }: { provider: keyof typeof unavailableStatus }) {
  const { data: user } = useSession();
  if (!canViewIntegrations(user)) return <AccessDenied />;
  return (
    <div className="max-w-lg space-y-4 py-4">
      <Link href={integrationsPath} className="text-sm font-medium text-brand-700 underline">Voltar às integrações</Link>
      <ProviderCard provider={provider} status={unavailableStatus[provider]} />
      {provider === "del-match" && (
        <section aria-labelledby="del-match-connection-title" className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
          <h1 id="del-match-connection-title" className="text-lg font-semibold text-slate-950">Conectar Del Match</h1>
          <p className="text-sm font-medium text-slate-900">Conexão indisponível</p>
          <p id="del-match-connection-reason" className="text-sm text-slate-700">
            Aguardando um método da Del Match para verificar a credencial e identificar a unidade sem cadastrar uma entrega.
          </p>
          <Button type="button" disabled aria-describedby="del-match-connection-reason">Conectar</Button>
        </section>
      )}
      {provider === "99food" && (
        <p className="text-sm text-slate-700">Os pedidos de teste da 99Food continuam nos fluxos existentes de Cozinha e Entregas. A 99Entrega tem operação própria em Entregas.</p>
      )}
    </div>
  );
}
