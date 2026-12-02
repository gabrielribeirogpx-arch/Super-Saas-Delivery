"use client";

import { ArrowLeft, ChevronRight, Headset, Inbox, LoaderCircle, MessageCircle, Plus, RefreshCw, Send } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { AccessDenied } from "@/components/access-denied";
import { SupportAgentIcon } from "@/components/support-agent-icon";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { supportNotificationsKey } from "@/components/support-header-actions";
import { useSession } from "@/hooks/use-session";
import { ApiError, api } from "@/lib/api";

import { IconAction, Skeleton, SupportModal, SupportToast } from "./SupportUI";

const base = "/api/admin/support/cases";
const headers = { "X-Platform-Support": "1" };
const key = ["merchant-support"];
const options = { retry: false, refetchOnWindowFocus: false, gcTime: 0 };
const textarea = "mt-2 block min-h-28 w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm focus-visible:outline-red-600";
const statuses: Record<string, string> = {
  open: "Aberto",
  in_progress: "Em atendimento",
  waiting_customer: "Aguardando sua resposta",
  waiting_partner: "Aguardando parceiro",
  resolved: "Resolvido",
};

const statusStyles: Record<string, string> = {
  open: "bg-sky-50 text-sky-800",
  in_progress: "bg-indigo-50 text-indigo-800",
  waiting_customer: "bg-amber-50 text-amber-900",
  waiting_partner: "bg-violet-50 text-violet-800",
  resolved: "bg-emerald-50 text-emerald-800",
};

function StatusBadge({ status }: { status: string }) {
  return <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ${statusStyles[status] ?? "bg-slate-100 text-slate-700"}`}>
    <span aria-hidden="true" className="size-1.5 rounded-full bg-current" />{statuses[status] ?? status}
  </span>;
}

type Case = {
  id: number;
  subject: string;
  status: string;
  order_reference: string | null;
};

function ErrorMessage({ error }: { error: unknown }) {
  return error ? <p role="alert" className="text-sm text-red-700">
    {error instanceof ApiError && error.status === 409 ? error.message : "Não foi possível concluir a ação."}
  </p> : null;
}

function Pages({ pages, next, onChange }: { pages: number[]; next?: number | null; onChange: (pages: number[]) => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      {pages.length > 0 && <Button size="sm" variant="outline" onClick={() => onChange(pages.slice(0, -1))}>Mais recentes</Button>}
      {next && <Button size="sm" variant="outline" onClick={() => onChange([...pages, next])}>Mais antigos</Button>}
    </div>
  );
}

export default function HelpPage() {
  const [pages, setPages] = useState<number[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const [toast, setToast] = useState("");
  const dismissToast = useCallback(() => setToast(""), []);
  const { data: session } = useSession();
  const linkedCase = useSearchParams().get("chamado");
  useEffect(() => {
    if (linkedCase && /^[1-9]\d{0,9}$/.test(linkedCase) && Number(linkedCase) <= 2147483647) {
      setCreating(false);
      setSelected(Number(linkedCase));
    }
  }, [linkedCase]);
  const before = pages.at(-1);
  const list = useQuery({
    ...options,
    queryKey: [...key, "list", session?.tenant_id, before],
    enabled: Boolean(session),
    queryFn: () => api.get<{ cases: Case[]; next_before: number | null }>(`${base}${before ? `?before=${before}` : ""}`),
  });
  if (list.error instanceof ApiError && list.error.status === 403) return <AccessDenied />;

  const cases = list.data?.cases ?? [];
  return (
    <div className="min-w-0 space-y-6 pb-6">
      <header className="flex flex-wrap items-center justify-between gap-5 rounded-3xl bg-gradient-to-br from-[#801821] via-[#a21e2b] to-[#6b1723] px-6 py-7 text-white shadow-sm sm:px-8">
        <div className="flex items-start gap-4">
          <span className="grid size-12 shrink-0 place-items-center rounded-2xl border border-white/25 bg-white/10"><Headset className="size-6" aria-hidden="true" /></span>
          <div><h1 className="text-3xl font-bold tracking-tight">Central de Ajuda</h1>
            <p className="mt-2 text-sm text-red-50">Abra um chamado e acompanhe as respostas da equipe Fomizero.</p></div>
        </div>
        <Button className="gap-2 bg-white text-red-800 hover:bg-red-50" onClick={() => setCreating(true)}>
          <Plus className="size-5" aria-hidden="true" /> Abrir chamado
        </Button>
      </header>
      <div className="grid items-start gap-5 lg:grid-cols-[clamp(18rem,32%,29rem)_minmax(0,1fr)]">
        <section aria-label="Chamados da loja" className={`min-w-0 rounded-2xl border border-slate-200 bg-white shadow-sm ${selected !== null ? "hidden lg:block" : ""}`}>
          <header className="flex items-center justify-between gap-3 border-b border-slate-100 px-5 py-4">
            <h2 className="flex items-center gap-2 font-semibold"><Inbox className="size-5 text-red-700" aria-hidden="true" /> Chamados da loja</h2>
            <IconAction label="Atualizar lista" disabled={list.isFetching} onClick={() => void list.refetch()}><RefreshCw className="size-4" aria-hidden="true" /></IconAction>
          </header>
          {list.isLoading && <div className="px-5"><Skeleton label="Carregando chamados" /></div>}
          {list.isError && <div className="p-5"><ErrorMessage error={list.error} /></div>}
          {!list.isError && list.data && cases.length === 0 && (
            <div className="px-5 py-10 text-center">
              <span className="mx-auto grid size-12 place-items-center rounded-2xl bg-red-50 text-red-700"><Inbox className="size-6" aria-hidden="true" /></span>
              <p className="mt-4 font-semibold">Nenhum chamado por aqui</p>
              <p className="mt-1 text-sm text-slate-600">Os chamados da sua loja aparecerão aqui.</p>
            </div>
          )}
          <ul className="divide-y divide-slate-100">
            {cases.map((item) => <li key={item.id}>
              <button type="button" aria-pressed={selected === item.id} onClick={() => setSelected(item.id)}
                className={`flex w-full items-center gap-3 px-5 py-4 text-left outline-offset-[-3px] hover:bg-slate-50 ${selected === item.id ? "bg-red-50/60" : ""}`}>
                <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-slate-100"><MessageCircle className="size-4" aria-hidden="true" /></span>
                <span className="min-w-0 flex-1"><span className="block text-xs text-slate-600">#{item.id}</span>
                  <span className="mb-2 block break-words text-sm font-semibold">{item.subject}</span><StatusBadge status={item.status} /></span>
                <ChevronRight className="size-4 shrink-0 text-slate-500" aria-hidden="true" />
              </button>
            </li>)}
          </ul>
          {(pages.length > 0 || list.data?.next_before) && <div className="border-t border-slate-100 p-4"><Pages pages={pages} next={list.data?.next_before} onChange={setPages} /></div>}
        </section>
        {selected !== null ? (
          <CaseConversation caseId={selected} key={selected} onToast={setToast}
            onClose={() => { setSelected(null); if (linkedCase) window.history.replaceState(null, "", "/ajuda"); }} />
        ) : (
          <section className="hidden min-h-64 flex-col items-center justify-center rounded-2xl border border-dashed border-slate-300 bg-white/60 p-8 text-center lg:flex">
            <span className="grid size-14 place-items-center rounded-2xl bg-red-50 text-red-700"><MessageCircle className="size-7" aria-hidden="true" /></span>
            <p className="mt-4 font-semibold">{cases.length ? "Selecione um chamado" : "Conversa com o suporte"}</p>
            <p className="mt-1 text-sm text-slate-600">As mensagens do chamado aparecem aqui.</p>
          </section>
        )}
      </div>
      {creating && <CreateCase onClose={() => setCreating(false)} onCreated={(id) => {
        setCreating(false);
        setPages([]);
        setSelected(id);
        setToast(`Chamado #${id} enviado.`);
      }} />}
      {toast && <SupportToast message={toast} dismiss={dismissToast} />}
    </div>
  );
}

function CreateCase({ onClose, onCreated }: { onClose: () => void; onCreated: (id: number) => void }) {
  const [subject, setSubject] = useState("");
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const client = useQueryClient();
  const create = useMutation({
    mutationFn: () => api.post<{ id: number }>(base, { subject, order_reference: reference || null, note }, headers),
    onSuccess: ({ id }) => {
      onCreated(id);
      void client.invalidateQueries({ queryKey: [...key, "list"] });
    },
  });

  return (
    <SupportModal onClose={onClose} busy={create.isPending}>
      <form className="space-y-4 p-5" onSubmit={(event) => {
        event.preventDefault();
        if (subject.trim() && note.trim() && !create.isPending) create.mutate();
      }}>
        <label className="block text-sm">Assunto
          <Input className="mt-2" placeholder="Ex.: Pedido não apareceu na cozinha" value={subject} required maxLength={160} onChange={(event) => setSubject(event.target.value)} />
        </label>
        <label className="block text-sm">ID do pedido (opcional)
          <Input className="mt-2" value={reference} maxLength={64} onChange={(event) => setReference(event.target.value)} />
        </label>
        <label className="block text-sm">Como podemos ajudar?
          <textarea className={textarea} value={note} required maxLength={2000} onChange={(event) => setNote(event.target.value)} />
        </label>
        <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-4">
          <Button type="submit" disabled={!subject.trim() || !note.trim() || create.isPending} className="gap-2">
            {create.isPending ? <LoaderCircle className="size-4 motion-safe:animate-spin" aria-hidden="true" /> : <Send className="size-4" aria-hidden="true" />}
            {create.isPending ? "Enviando…" : "Enviar chamado"}</Button>
          <Button type="button" variant="outline" disabled={create.isPending} onClick={onClose}>Cancelar</Button>
        </div>
        <ErrorMessage error={create.error} />
      </form>
    </SupportModal>
  );
}

function CaseConversation({ caseId, onClose, onToast }: { caseId: number; onClose: () => void; onToast: (message: string) => void }) {
  const panel = useRef<HTMLElement>(null);
  useEffect(() => { panel.current?.focus(); }, []);
  const [pages, setPages] = useState<number[]>([]);
  const [note, setNote] = useState("");
  const client = useQueryClient();
  const before = pages.at(-1);
  const caseKey = [...key, "case", caseId];
  const detail = useQuery({
    ...options,
    queryKey: [...caseKey, before],
    queryFn: () => api.get<Case & {
      messages: { id: number; note: string; visibility: "merchant" | "support"; created_at: string }[];
      next_before: number | null;
    }>(`${base}/${caseId}${before ? `?before=${before}` : ""}`),
  });
  const reply = useMutation({
    mutationFn: () => api.post(`${base}/${caseId}/replies`, { note }, headers),
    onSuccess: () => {
      setNote("");
      setPages([]);
      onToast("Resposta enviada.");
      void client.invalidateQueries({ queryKey: caseKey });
      void client.invalidateQueries({ queryKey: [...key, "list"] });
    },
  });
  const data = detail.data;
  const lastSeen = useRef(0);
  useEffect(() => {
    const latest = data?.messages.find((message) => message.visibility === "support")?.id ?? 0;
    if (latest <= lastSeen.current) return;
    lastSeen.current = latest;
    void api.post(`${base}/${caseId}/read/${latest}`, undefined, headers).then(
      () => client.invalidateQueries({ queryKey: supportNotificationsKey }),
      () => { if (lastSeen.current === latest) lastSeen.current = 0; },
    );
  }, [caseId, client, data]);

  return (
    <section ref={panel} tabIndex={-1} className="min-w-0 space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-6" aria-label="Conversa do chamado">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0"><p className="text-sm text-slate-600">Chamado #{caseId}</p><h2 className="mt-1 break-words text-xl font-semibold">{data?.subject ?? "Chamado"}</h2></div>
        <div className="flex flex-wrap gap-2">
          <IconAction label="Atualizar conversa" disabled={detail.isFetching} onClick={() => void detail.refetch()}><RefreshCw className="size-4" aria-hidden="true" /></IconAction>
          <IconAction label="Voltar à lista" onClick={onClose}><ArrowLeft className="size-4" aria-hidden="true" /></IconAction>
        </div>
      </div>
      {detail.isLoading && <Skeleton label="Carregando conversa" />}
      <ErrorMessage error={detail.error} />
      {data && (
        <>
          <div className="flex flex-wrap items-center gap-3 text-sm text-slate-600"><StatusBadge status={data.status} />{data.order_reference && <span className="break-all">Pedido {data.order_reference}</span>}</div>
          <ol className="space-y-3 rounded-xl bg-slate-50 p-3 sm:p-4">
            {[...data.messages].reverse().map((message) => {
              const timestamp = /Z$|[+-]\d{2}:?\d{2}$/.test(message.created_at) ? message.created_at : message.created_at + "Z";
              return (
                <li key={message.id} className={`max-w-[95%] space-y-2 rounded-xl border px-4 py-3 text-sm sm:max-w-[88%] ${message.visibility === "support" ? "border-slate-200 bg-white" : "ml-auto border-red-100 bg-red-50/70"}`}>
                  <div className="flex flex-wrap justify-between gap-2">
                    <strong className="inline-flex items-center gap-1.5">
                      {message.visibility === "support" ? <><SupportAgentIcon />Suporte Fomizero</> : "Restaurante"}
                    </strong>
                    <time className="text-xs text-slate-600" dateTime={timestamp}>{new Date(timestamp).toLocaleString("pt-BR")}</time>
                  </div>
                  <p className="whitespace-pre-wrap break-words">{message.note}</p>
                </li>
              );
            })}
          </ol>
          <Pages pages={pages} next={data.next_before} onChange={setPages} />
          {data.status !== "resolved" && (
            <form className="space-y-2" onSubmit={(event) => {
              event.preventDefault();
              if (note.trim() && !reply.isPending) reply.mutate();
            }}>
              <label className="block text-sm">Sua resposta
                <textarea className={textarea} value={note} required maxLength={2000} onChange={(event) => setNote(event.target.value)} />
              </label>
              <Button type="submit" className="gap-2" disabled={!note.trim() || reply.isPending}><Send className="size-4" aria-hidden="true" />{reply.isPending ? "Enviando…" : "Enviar resposta"}</Button>
              <ErrorMessage error={reply.error} />
            </form>
          )}
        </>
      )}
    </section>
  );
}
