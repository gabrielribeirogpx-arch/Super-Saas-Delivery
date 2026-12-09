"use client";

import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

type Connection = {
  status: "unavailable" | "pending" | "verifying" | "verified" | "suspended";
  authorization_url?: string | null;
};

const labels: Record<Connection["status"], string> = {
  unavailable: "Conexão assistida indisponível para esta loja.",
  pending: "Aguardando autorização e verificação da loja.",
  verifying: "Aguardando a operação verificar o vínculo da loja.",
  verified: "Vínculo da loja verificado.",
  suspended: "Vínculo suspenso. Fale com a operação para revisar a autorização.",
};

export function Food99AssistedConnection({ tenantId, userId }: { tenantId: number; userId: number }) {
  const query = useQuery({
    queryKey: ["food99-assisted-connection", tenantId, userId],
    queryFn: () => api.get<Connection>("/api/admin/99food/connection"),
    retry: false,
    gcTime: 0,
  });
  const connection = query.isSuccess && !query.isFetching ? query.data : undefined;

  return (
    <section aria-label="Conexão assistida 99Food" className="space-y-3 rounded-xl border bg-white p-4">
      <p role="status" className="text-sm text-slate-700">
        {query.isFetching ? "Consultando autorização…" : connection
          ? labels[connection.status]
          : "Não foi possível consultar a autorização."}
      </p>
      <p className="text-sm text-slate-700">O superadmin escolhe a unidade na 99Food. Autorizar é o primeiro passo. A conexão só aparece como verificada após conferência pela operação. Esta etapa não ativa pedidos.</p>
      {connection?.status === "pending" && (
        connection.authorization_url ? (
          <Button asChild>
            <a href={connection.authorization_url} target="_blank" rel="noopener noreferrer">Autorizar na 99Food</a>
          </Button>
        ) : <p className="text-sm text-slate-700">A operação ainda precisa fornecer o link de autorização.</p>
      )}
      <Button type="button" variant="outline" disabled={query.isFetching} onClick={() => { void query.refetch(); }}>
        Atualizar situação
      </Button>
    </section>
  );
}
