"use client";

import {
  startAuthentication, startRegistration,
  type PublicKeyCredentialCreationOptionsJSON, type PublicKeyCredentialRequestOptionsJSON,
} from "@simplewebauthn/browser";
import { QueryClient, QueryClientProvider, useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import { ArrowLeft, ArrowRight, Eye, EyeOff, LockKeyhole, LogOut, Mail, Store } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import { isOperationsHost } from "@/lib/platformDomains";

import { ScopedSupportContext, SupportQueue } from "../SupportCases";

const fieldClass = "grid gap-2 text-sm font-semibold text-slate-800";
const ownerPath = "/api/platform/owner-session";
const headers = { "X-Platform-Support": "1" };
const path = (suffix: string) => window.location.origin + "/api/platform/team/session" + suffix;

type PasskeyChallenge =
  | { authenticated: false; attempt: string; ceremony: "register"; options: PublicKeyCredentialCreationOptionsJSON }
  | { authenticated: false; attempt: string; ceremony: "authenticate"; options: PublicKeyCredentialRequestOptionsJSON };
type AccessResult = { authenticated: true } | { authenticated: false; enrollment_required: true } | PasskeyChallenge;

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
  const [challenge, setChallenge] = useState<PasskeyChallenge | null>(null);
  const [needsEnrollment, setNeedsEnrollment] = useState(false);
  const [onOperationsHost, setOnOperationsHost] = useState(false);
  const [ownerAccess, setOwnerAccess] = useState(false);
  const [showOwnerCode, setShowOwnerCode] = useState(false);
  const [ownerCode, setOwnerCode] = useState("");
  const [recoveryCode, setRecoveryCode] = useState("");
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
    setChallenge(null);
    setNeedsEnrollment(false);
  }
  async function continueAccess(result: AccessResult) {
    if (result.authenticated) {
      await refreshSession();
      return;
    }
    setPassword("");
    setConfirmation("");
    setToken("");
    if ("enrollment_required" in result) {
      setNeedsEnrollment(true);
      setRecovering(true);
    } else {
      setChallenge(result);
    }
  }
  const login = useMutation({
    mutationFn: () => api.post<AccessResult>(path("/login"), { email, password }, headers),
    onSuccess: continueAccess,
  });
  const ownerLogin = useMutation({
    mutationFn: () => api.post<PasskeyChallenge | { enrollment_required: true } | undefined>(
      ownerPath + "/login", { email, password, ...(showOwnerCode ? { code: ownerCode.trim() } : {}) }, headers,
    ),
    onSuccess: (result) => {
      if (!result) {
        window.location.assign("/operacoes");
      } else if ("enrollment_required" in result) {
        setShowOwnerCode(true);
      } else {
        setOwnerCode("");
        setPassword("");
        setShowPassword(false);
        setChallenge(result);
      }
    },
  });
  const exchange = useMutation({
    mutationFn: () => api.post<AccessResult>(path("/exchange"), { token, password }, headers),
    onSuccess: continueAccess,
  });
  const passkey = useMutation({
    mutationFn: async (step: PasskeyChallenge) => {
      const credential = step.ceremony === "register"
        ? await startRegistration({ optionsJSON: step.options })
        : await startAuthentication({ optionsJSON: step.options });
      return api.post<{ recovery_code: string } | undefined>(
        ownerAccess ? ownerPath + "/passkey" : path("/passkey"), { attempt: step.attempt, credential }, headers,
      );
    },
    onSuccess: (result) => {
      if (ownerAccess) {
        if (result?.recovery_code) {
          setRecoveryCode(result.recovery_code);
          setChallenge(null);
        } else {
          window.location.assign("/operacoes");
        }
        return;
      }
      return refreshSession();
    },
  });
  const logout = useMutation({
    mutationFn: () => api.post(path("/logout"), undefined, headers),
    onSuccess: () => { cache.removeQueries({ queryKey: ["platform-operations"] }); void session.refetch(); },
  });
  useEffect(() => {
    setOnOperationsHost(isOperationsHost());
    const value = window.location.hash.slice(1);
    if (/^[A-Za-z0-9_-]{43}$/.test(value)) setToken(value);
    if (value) window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }, []);

  const accessError = ownerAccess ? passkey.error ?? ownerLogin.error : passkey.error ?? exchange.error ?? login.error ?? request.error;
  const submitting = request.isPending || login.isPending || ownerLogin.isPending;
  function switchAccess(owner: boolean) {
    setOwnerAccess(owner);
    setOwnerCode("");
    setShowOwnerCode(false);
    passkey.reset();
    setPassword("");
    setShowPassword(false);
    setRecovering(false);
    setNeedsEnrollment(false);
    request.reset();
    login.reset();
    ownerLogin.reset();
  }
  const signedIn = session.isSuccess && !ownerAccess && !token && !challenge;
  const title = recoveryCode ? "Guarde seu código de recuperação" : challenge ? (challenge.ceremony === "register" ? "Cadastre sua passkey" : "Confirme sua passkey") : token ? "Defina sua senha" : recovering ? "Recupere seu acesso" : "Central de Operações";
  if (signedIn) {
    const { name, role, has_stores: hasStores } = session.data;
    return (
      <main className="min-h-dvh bg-slate-50">
        <header className="border-b border-slate-200/80 bg-white">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-8">
            <Image src="/brand/fomizero-horizontal.svg" width={126} height={36} alt="Fomizero" priority />
            <Button variant="outline" onClick={() => logout.mutate()} disabled={logout.isPending}>
              <LogOut className="mr-2 size-4" aria-hidden="true" />
              {logout.isPending ? "Saindo…" : "Sair"}
            </Button>
          </div>
        </header>

        <div className="mx-auto max-w-6xl space-y-5 px-4 py-6 sm:px-8 sm:py-9">
          <section aria-labelledby="operator-workspace-title" className="rounded-2xl border border-slate-200 bg-gradient-to-br from-white via-white to-rose-50/70 p-5 shadow-sm sm:p-7">
            <h1 id="operator-workspace-title" className="text-xl font-semibold tracking-tight text-slate-950 sm:text-2xl">
              Central de Operações
            </h1>
            <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
              <p className="min-w-0 break-words text-sm font-medium text-slate-700">{name}</p>
              <span className="rounded-full border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-600">
                {role === "support" ? "Atendimento" : "Consulta"}
              </span>
            </div>
          </section>

          {logout.isError && <p role="alert" className="text-sm text-red-700">Não foi possível sair. Tente novamente.</p>}

          {hasStores === false ? (
            <section aria-labelledby="operator-no-stores" className="grid min-h-56 place-items-center rounded-2xl border border-slate-200 bg-white px-5 py-8 text-center shadow-sm sm:px-8">
              <div className="max-w-md">
                <div className="mx-auto mb-4 grid size-12 place-items-center rounded-2xl border border-rose-100 bg-rose-50 text-red-700">
                  <Store className="size-5" aria-hidden="true" />
                </div>
                <h2 id="operator-no-stores" className="text-lg font-semibold text-slate-950">Nenhuma loja vinculada</h2>
                <p className="mt-2 text-sm leading-relaxed text-slate-600">
                  Os chamados das lojas autorizadas aparecem aqui. Se você precisa de acesso a uma loja, fale com o administrador da Central.
                </p>
              </div>
            </section>
          ) : <ScopedSupportContext.Provider value><SupportQueue active /></ScopedSupportContext.Provider>}
        </div>
      </main>
    );
  }

  return <main className="grid min-h-dvh place-items-center bg-[radial-gradient(ellipse_at_top,_#ffecef,_#f7f8fb_65%)] px-4 py-8 sm:py-12">
    <section aria-labelledby="operator-access-title" className="w-full max-w-[29rem] overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-[0_16px_45px_-25px_rgba(15,23,42,.30)]">
      <header className="border-b border-slate-100 bg-gradient-to-b from-white to-rose-50/40 px-5 pb-5 pt-6 text-center sm:px-8 sm:pb-6 sm:pt-8">
        <Image className="mx-auto" src="/brand/fomizero-horizontal.svg" width={130} height={38} alt="Fomizero" priority />
        <h1 id="operator-access-title" className="mt-5 text-lg font-semibold leading-snug text-slate-800 sm:text-xl">{title}</h1>
        <p className="mt-1 text-sm leading-snug text-slate-600">{recoveryCode ? "Você precisará deste código e da sua senha para cadastrar uma nova passkey se perder o acesso ao dispositivo." : challenge ? "Use a biometria, o PIN do dispositivo ou uma chave de segurança." : token ? "Crie a senha que você usará nos próximos acessos." : recovering ? "Solicite um link para criar ou redefinir sua senha." : ownerAccess ? "Acesso de super admin" : "Acesso de operador convidado"}</p>
      </header>
      <div className="space-y-4 p-5 sm:p-8">
        {onOperationsHost && !recoveryCode && !token && !challenge && !recovering && (
          <div className="grid grid-cols-2 gap-2" role="group" aria-label="Tipo de acesso">
            <Button type="button" variant={ownerAccess ? "outline" : "secondary"} aria-pressed={!ownerAccess}
              disabled={submitting} onClick={() => switchAccess(false)}>Operador convidado</Button>
            <Button type="button" variant={ownerAccess ? "secondary" : "outline"} aria-pressed={ownerAccess}
              disabled={submitting} onClick={() => switchAccess(true)}>Super admin</Button>
          </div>
        )}
        {recoveryCode ? (
          <div className="grid gap-4">
            <code className="break-all rounded-lg bg-slate-100 p-3 text-sm text-slate-900">{recoveryCode}</code>
            <p className="text-sm text-slate-600">O código é de uso único. Guarde-o em um gerenciador de senhas ou em outro local seguro.</p>
            <Button type="button" className="h-11 w-full" onClick={() => { setRecoveryCode(""); window.location.replace("/operacoes"); }}>
              Guardei o código
            </Button>
          </div>
        ) : challenge ? (
          <div className="grid gap-2">
            <Button type="button" className="h-11 w-full" disabled={passkey.isPending} onClick={() => passkey.mutate(challenge)}>
              {passkey.isPending ? "Aguardando confirmação…" : challenge.ceremony === "register" ? "Cadastrar passkey" : "Continuar com passkey"}
            </Button>
            <Button type="button" variant="ghost" disabled={passkey.isPending} onClick={() => {
              setRecovering(!ownerAccess && challenge.ceremony === "register");
              setChallenge(null);
              passkey.reset();
              void session.refetch();
            }}>Voltar</Button>
          </div>
        ) : token ? (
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
            if (submitting) return;
            if (ownerAccess) ownerLogin.mutate();
            else if (recovering) request.mutate();
            else login.mutate();
          }}>
            <label className={fieldClass}>{ownerAccess ? "E-mail de super admin" : "E-mail de operador"}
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
            {ownerAccess && showOwnerCode && (
              <label className={fieldClass}>Código de ativação ou recuperação
                <Input type="password" required maxLength={128} autoComplete="off" value={ownerCode}
                  onChange={(event) => setOwnerCode(event.target.value)} />
              </label>
            )}
            <div className="grid gap-2">
              <Button type="submit" className="h-11 w-full gap-2" disabled={submitting}>
                {recovering ? (request.isPending ? "Enviando…" : "Enviar link de recuperação") : (submitting ? "Entrando…" : "Entrar")}
                <ArrowRight className="size-4" aria-hidden="true" />
              </Button>
              {ownerAccess && (
                <Button type="button" variant="ghost" disabled={submitting} onClick={() => {
                  setShowOwnerCode(!showOwnerCode);
                  setOwnerCode("");
                  ownerLogin.reset();
                }}>{showOwnerCode ? "Voltar ao login" : "Usar código de ativação ou recuperação"}</Button>
              )}
              {!ownerAccess && <Button type="button" variant="ghost" className="justify-self-center text-slate-700" disabled={submitting} onClick={() => {
                setRecovering(!recovering);
                setNeedsEnrollment(false);
                setPassword("");
                setShowPassword(false);
                request.reset();
                login.reset();
              }}>{recovering ? "Voltar ao login" : "Criar ou recuperar senha"}</Button>}
            </div>
            {recovering && needsEnrollment && <p role="status" className="text-sm text-slate-700">Solicite um link para confirmar seu e-mail e cadastrar a passkey.</p>}
            {recovering && request.isSuccess && <p role="status" className="text-sm text-slate-700">Se houver uma conta ativa para este e-mail, enviaremos um link para definir a senha.</p>}
          </form>
        )}
        {accessError && <p role="alert" className="text-sm text-red-700">
          {accessError instanceof ApiError ? accessError.message : challenge ? "Não foi possível confirmar a passkey. Tente novamente ou reinicie o acesso." : "Não foi possível concluir a ação."}
        </p>}
        {exchange.error instanceof ApiError && exchange.error.status === 401 && <Button variant="outline" onClick={() => {
          setToken(""); setPassword(""); setConfirmation(""); setRecovering(true); exchange.reset();
        }}>Solicitar recuperação</Button>}
        {!recoveryCode && <div className="border-t border-slate-100 pt-4">
          <Link className="inline-flex items-center gap-2 rounded text-sm font-medium text-slate-600 hover:text-slate-950 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-red-600" href="/operacoes">
            <ArrowLeft className="size-4" aria-hidden="true" />Voltar à Central
          </Link>
        </div>}
      </div>
    </section>
  </main>;
}
