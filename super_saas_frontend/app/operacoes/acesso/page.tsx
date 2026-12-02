"use client";

import { QueryClient, QueryClientProvider, useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { ArrowLeft, ArrowRight, Eye, EyeOff, Headset, LockKeyhole, Mail } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";

import { ScopedSupportContext, SupportQueue } from "../SupportCases";

const fieldClass = "grid gap-2 text-sm font-semibold text-slate-800";
const headers = { "X-Platform-Support": "1" };
const path = (suffix: string) => window.location.origin + "/api/platform/team/session" + suffix;

export default function OperatorAccessPage() {
  const [cache] = useState(() => new QueryClient());
  return <QueryClientProvider client={cache}><OperatorAccess cache={cache} /></QueryClientProvider>;
}

function OperatorAccess({ cache }: { cache: QueryClient }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [confirmation, setConfirmation] = useState("");
  const [recovering, setRecovering] = useState(false);
  const [token, setToken] = useState("");
  const session = useQuery({
    queryKey: ["team-session"], retry: false,
    queryFn: () => api.get<{ name: string; role: string; has_stores?: boolean }>(path("")),
  });
  const request = useMutation({ mutationFn: () => api.post(path("/link"), { email }, headers) });
  async function refreshSession() {
    setPassword("");
    setShowPassword(false);
    setConfirmation("");
    await cache.cancelQueries();
    cache.removeQueries({ queryKey: ["platform-operations"] });
    await session.refetch();
    setToken("");
  }
  const login = useMutation({
    mutationFn: () => api.post(path("/login"), { email, password }, headers),
    onSuccess: refreshSession,
  });
  const exchange = useMutation({
    mutationFn: () => api.post(path("/exchange"), { token, password }, headers),
    onSuccess: refreshSession,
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

  const accessError = exchange.error ?? login.error ?? request.error;
  const signedIn = session.isSuccess && !token;
  const title = token ? "Defina sua senha" : recovering ? "Recupere seu acesso" : "Entre na Central de Operações";
  return <main className={signedIn
    ? "mx-auto max-w-6xl space-y-5 p-4 sm:p-6"
    : "grid min-h-dvh place-items-center bg-[radial-gradient(ellipse_at_top,_#ffecef,_#f7f8fb_65%)] px-4 py-8 sm:py-12"}>
    {signedIn && <header className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="text-xl font-bold text-slate-950">Central de Operações</h1>
        <p className="text-sm text-slate-600">{signedIn ? `${session.data.name} · ${session.data.role === "support" ? "Atendimento" : "Consulta"}` : "Acesso de operador convidado"}</p></div>
      {signedIn && <Button variant="outline" onClick={() => logout.mutate()} disabled={logout.isPending}>Sair</Button>}
    </header>}
    {signedIn && logout.isError && <p role="alert" className="text-sm text-red-700">Não foi possível sair. Tente novamente.</p>}
    {signedIn && (session.data.has_stores === false
      ? <section className="rounded-xl border bg-white p-4">
          <h2 className="font-semibold text-slate-950">Você já está na Central</h2>
          <p className="mt-1 text-sm text-slate-600">Os chamados ficam disponíveis quando o dono da plataforma autorizar uma loja para sua conta.</p>
        </section>
      : <ScopedSupportContext.Provider value><SupportQueue active /></ScopedSupportContext.Provider>)}
    {!signedIn && <section aria-labelledby="operator-access-title" className="w-full max-w-[29rem] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-[0_16px_45px_-25px_rgba(15,23,42,.30)]">
      <header className="border-b border-slate-100 bg-gradient-to-br from-white via-white to-rose-50/80 p-5 sm:p-8">
        <Image src="/brand/fomizero-horizontal.svg" width={130} height={38} alt="Fomizero" priority />
        <div className="mt-6 flex items-start gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-rose-100 text-rose-700"><Headset className="size-5" aria-hidden="true" /></span>
          <div>
            <h1 id="operator-access-title" className="text-xl font-bold leading-tight tracking-tight text-slate-950 sm:text-2xl">{title}</h1>
            <p className="mt-1 text-sm leading-snug text-slate-600">{token ? "Crie a senha que você usará nos próximos acessos." : recovering ? "Solicite um link para criar ou redefinir sua senha." : "Acesso da equipe Fomizero"}</p>
          </div>
        </div>
      </header>
      <div className="space-y-4 p-5 sm:p-8">
        {token ? (
          <form className="space-y-4" onSubmit={(event) => {
            event.preventDefault();
            if (password === confirmation && !exchange.isPending) exchange.mutate();
          }}>
            <label className={fieldClass}>Nova senha
              <Input type="password" required minLength={8} maxLength={72} autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} />
            </label>
            <label className={fieldClass}>Confirme a senha
              <Input type="password" required minLength={8} maxLength={72} autoComplete="new-password" value={confirmation} onChange={(event) => setConfirmation(event.target.value)} />
            </label>
            <p className="text-xs text-slate-600">Use pelo menos 8 caracteres.</p>
            {confirmation && confirmation !== password && <p role="status" className="text-sm text-red-700">As senhas precisam ser iguais.</p>}
            <Button type="submit" className="h-11 w-full" disabled={exchange.isPending || password.length < 8 || password !== confirmation}>{exchange.isPending ? "Salvando…" : "Salvar senha e entrar"}</Button>
          </form>
        ) : (
          <form className="space-y-4" onSubmit={(event) => {
            event.preventDefault();
            if (recovering) request.mutate(); else login.mutate();
          }}>
            <label className={fieldClass}>E-mail de operador
              <span className="relative">
                <Mail className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" aria-hidden="true" />
                <Input type="email" className="h-11 pl-9" required autoComplete={recovering ? "email" : "username"} value={email} onChange={(event) => setEmail(event.target.value)} />
              </span>
            </label>
            {!recovering && <div className={fieldClass}>
              <label htmlFor="operator-password">Senha</label>
              <span className="relative">
                <LockKeyhole className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" aria-hidden="true" />
                <Input id="operator-password" type={showPassword ? "text" : "password"} className="h-11 pl-9 pr-12" required maxLength={72} autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />
                <button type="button" aria-label={showPassword ? "Ocultar senha" : "Mostrar senha"} onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-0 top-0 grid size-11 place-items-center rounded-md text-slate-600 hover:text-slate-950 focus-visible:outline focus-visible:outline-2 focus-visible:outline-red-600">
                  {showPassword ? <EyeOff className="size-4" aria-hidden="true" /> : <Eye className="size-4" aria-hidden="true" />}
                </button>
              </span>
            </div>}
            <div className="grid gap-2">
              <Button type="submit" className="h-11 w-full gap-2" disabled={request.isPending || login.isPending}>
                {recovering ? (request.isPending ? "Enviando…" : "Enviar link de recuperação") : (login.isPending ? "Entrando…" : "Entrar")}
                <ArrowRight className="size-4" aria-hidden="true" />
              </Button>
              <Button type="button" variant="ghost" className="justify-self-center text-slate-700" disabled={request.isPending || login.isPending} onClick={() => {
                setRecovering(!recovering);
                setPassword("");
                setShowPassword(false);
                request.reset();
                login.reset();
              }}>{recovering ? "Voltar ao login" : "Criar ou recuperar senha"}</Button>
            </div>
            {recovering && request.isSuccess && <p role="status" className="text-sm text-slate-700">Se houver uma conta ativa para este e-mail, enviaremos um link para definir a senha.</p>}
          </form>
        )}
        {accessError && <p role="alert" className="text-sm text-red-700">
          {accessError instanceof ApiError ? accessError.message : "Não foi possível concluir a ação."}
        </p>}
        {exchange.error instanceof ApiError && exchange.error.status === 401 && <Button variant="outline" onClick={() => {
          setToken(""); setPassword(""); setConfirmation(""); setRecovering(true); exchange.reset();
        }}>Solicitar recuperação</Button>}
        <div className="border-t border-slate-100 pt-4">
          <Link className="inline-flex items-center gap-2 rounded text-sm font-medium text-slate-600 hover:text-slate-950 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-red-600" href="/operacoes">
            <ArrowLeft className="size-4" aria-hidden="true" />Voltar à Central
          </Link>
        </div>
      </div>
    </section>}
  </main>;
}
