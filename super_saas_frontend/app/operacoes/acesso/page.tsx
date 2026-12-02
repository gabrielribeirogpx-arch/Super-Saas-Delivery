"use client";

import { QueryClient, QueryClientProvider, useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";

import { ScopedSupportContext, SupportQueue } from "../SupportCases";

const headers = { "X-Platform-Support": "1" };
const path = (suffix: string) => window.location.origin + "/api/platform/team/session" + suffix;

export default function OperatorAccessPage() {
  const [cache] = useState(() => new QueryClient());
  return <QueryClientProvider client={cache}><OperatorAccess cache={cache} /></QueryClientProvider>;
}

function OperatorAccess({ cache }: { cache: QueryClient }) {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const session = useQuery({
    queryKey: ["team-session"], retry: false,
    queryFn: () => api.get<{ name: string; role: string; has_stores?: boolean }>(path("")),
  });
  const request = useMutation({ mutationFn: () => api.post(path("/link"), { email }, headers) });
  const exchange = useMutation({
    mutationFn: () => api.post(path("/exchange"), { token }, headers),
    onSuccess: async () => {
      await cache.cancelQueries();
      cache.removeQueries({ queryKey: ["platform-operations"] });
      await session.refetch();
      setToken("");
    },
  });
  const logout = useMutation({
    mutationFn: () => api.post(path("/logout"), undefined, headers),
    onSuccess: () => { cache.removeQueries({ queryKey: ["platform-operations"] }); void session.refetch(); },
  });
  useEffect(() => {
    const value = window.location.hash.slice(1);
    if (/^[A-Za-z0-9_-]{43}$/.test(value)) setToken(value);
    if (value) window.history.replaceState(null, "", window.location.pathname);
  }, []);

  const signedIn = session.isSuccess && !token;
  return <main className={`mx-auto space-y-5 p-4 sm:p-6 ${signedIn ? "max-w-6xl" : "max-w-lg"}`}>
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="text-xl font-bold text-slate-950">Central de Operações</h1>
        <p className="text-sm text-slate-600">{signedIn ? `${session.data.name} · ${session.data.role === "support" ? "Atendimento" : "Consulta"}` : "Acesso de operador convidado"}</p></div>
      {signedIn && <Button variant="outline" onClick={() => logout.mutate()} disabled={logout.isPending}>Sair</Button>}
    </header>
    {signedIn && logout.isError && <p role="alert" className="text-sm text-red-700">Não foi possível sair. Tente novamente.</p>}
    {signedIn && (session.data.has_stores === false
      ? <section className="rounded-xl border bg-white p-4">
          <h2 className="font-semibold text-slate-950">Você já está na Central</h2>
          <p className="mt-1 text-sm text-slate-600">Os chamados ficam disponíveis quando o dono da plataforma autorizar uma loja para sua conta.</p>
        </section>
      : <ScopedSupportContext.Provider value><SupportQueue active /></ScopedSupportContext.Provider>)}
    {!signedIn && <section className="space-y-4 rounded-xl border bg-white p-4">
      {token ? <Button onClick={() => exchange.mutate()} disabled={exchange.isPending}>Confirmar acesso</Button> :
        <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); request.mutate(); }}>
          <label className="block text-sm font-medium">E-mail de operador
            <Input type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} />
          </label>
          <Button type="submit" disabled={request.isPending}>Enviar link de acesso</Button>
          {request.isSuccess && <p role="status" className="text-sm text-slate-700">Se houver uma conta ativa para este e-mail, enviaremos um link de acesso.</p>}
        </form>}
      {(request.error || exchange.error) && <p role="alert" className="text-sm text-red-700">
        {exchange.error instanceof ApiError ? exchange.error.message : "Não foi possível concluir a ação."}
      </p>}
      {exchange.isError && <Button variant="outline" onClick={() => { setToken(""); exchange.reset(); }}>Solicitar novo link</Button>}
      <div><Link className="text-sm underline" href="/operacoes">Voltar à Central</Link></div>
    </section>}
  </main>;
}
