"use client";

import { ArrowRight, CheckCircle2, ClipboardList, Headset, LockKeyhole, MessageSquare, Plus, Receipt, RefreshCw, Send, SlidersHorizontal, Store, UserRound, X } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useId, useRef, useState } from "react";

import { SupportAgentIcon } from "@/components/support-agent-icon";
import { SupportTicketMeta, type SupportTiming } from "@/components/support-ticket-meta";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ApiError, api } from "@/lib/api";

import { OperationsEmpty, OperationsHeading, OperationsSkeleton } from "./OperationsUI";

const base = "/api/platform/operations";
export const ScopedSupportContext = createContext(false);

function useSupportBase() {
  const scoped = useContext(ScopedSupportContext);
  return scoped && typeof window !== "undefined" ? window.location.origin + "/api/platform/team" : base;
}
const queueKey = ["platform-operations", "support-cases"];
const headers = { "X-Platform-Support": "1" };
const statuses = {
  open: "Aberto",
  in_progress: "Em atendimento",
  waiting_customer: "Aguardando cliente",
  waiting_partner: "Aguardando parceiro",
  resolved: "Resolvido",
};
type Status = keyof typeof statuses;
type CaseSummary = SupportTiming & {
  subject: string;
  status: Status;
  tenant_id: number;
  store_name: string;
  order_reference: string | null;
  assignee_name: string | null;
  assignee_id?: number | null;
  waiting_since?: string | null;
};
type CaseDetail = SupportTiming & {
  subject: string;
  order_reference: string | null;
  merchant_visible?: boolean;
  can_write?: boolean;
  status: Status;
  version: number;
  assignee_id: number | null;
  next_before: number | null;
  food99?: {
    state: "pending" | "processed" | "order_recorded" | "order_without_card" | "record_unavailable";
    event_type?: string;
    failed_at?: string;
    processed_at?: string | null;
  } | null;
  events: {
    id: number;
    note: string;
    status: Status;
    created_at: string;
    operator_name: string;
    visibility?: "internal" | "merchant" | "support";
    assignee_name: string | null;
  }[];
};

const selectStyle = "h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-red-600";
const fieldStyle = "grid min-w-0 gap-1.5 text-sm font-medium text-slate-800";
const editorStyle = "space-y-4 rounded-xl border border-slate-200 bg-white p-3 sm:p-4";
const textAreaStyle = "min-h-24 w-full resize-y rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-normal focus-visible:outline focus-visible:outline-2 focus-visible:outline-red-600";

const statusColors: Record<Status, string> = {
  open: "bg-sky-50 text-sky-800 ring-sky-100",
  in_progress: "bg-indigo-50 text-indigo-800 ring-indigo-100",
  waiting_customer: "bg-amber-50 text-amber-900 ring-amber-100",
  waiting_partner: "bg-orange-50 text-orange-900 ring-orange-100",
  resolved: "bg-emerald-50 text-emerald-800 ring-emerald-100",
};

function StatusBadge({ status }: { status: Status }) {
  return <span className={`inline-flex w-fit items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset ${statusColors[status]}`}>
    <span className="size-1.5 rounded-full bg-current" aria-hidden="true" />{statuses[status]}
  </span>;
}

function NoteField({ label, note, onChange, placeholder, autoFocus }: {
  label: string; note: string; onChange: (value: string) => void; placeholder: string; autoFocus?: boolean;
}) {
  return <label className={fieldStyle}>
    {label}
    <textarea className={textAreaStyle} value={note} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} required maxLength={2000} autoFocus={autoFocus} />
    <span className="justify-self-end text-xs font-normal tabular-nums text-slate-600" aria-hidden="true">{note.length}/2000</span>
  </label>;
}

function ErrorText({ error }: { error: unknown }) {
  return error ? <p role="alert" className="text-sm text-red-700">
    {error instanceof ApiError && [403, 404, 409].includes(error.status)
      ? error.message : "Não foi possível concluir a ação."}
  </p> : null;
}

export function NewSupportCase({ storeId }: { storeId: number }) {
  const [open, setOpen] = useState(false);
  const [subject, setSubject] = useState("");
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const client = useQueryClient();
  const create = useMutation({
    mutationFn: () => api.post<{ id: number }>(`${base}/stores/${storeId}/support-cases`, {
      subject, note, order_reference: reference || null,
    }, headers),
    onSuccess: () => {
      setSubject("");
      setReference("");
      setNote("");
      setOpen(false);
      void client.invalidateQueries({ queryKey: queueKey });
      void client.invalidateQueries({ queryKey: ["platform-operations", "overview"] });
    },
  });
  return (
    <Card>
      <CardHeader><OperationsHeading icon={Headset} title="Chamados da loja" /></CardHeader>
      <CardContent className="space-y-3">
        {create.data && <p role="status" className="flex items-center gap-2 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800"><CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />Chamado #{create.data.id} aberto. Acompanhe em Fila de chamados.</p>}
        {open ? (
          <form className={editorStyle} onSubmit={(event) => {
            event.preventDefault();
            if (subject.trim() && note.trim() && !create.isPending) create.mutate();
          }}>
            <div className="grid gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
              <label className={fieldStyle}>Assunto
                <Input value={subject} onChange={(event) => setSubject(event.target.value)} placeholder="Resuma o problema" autoFocus required maxLength={160} />
              </label>
              <label className={fieldStyle}>ID do pedido (opcional)
                <Input value={reference} onChange={(event) => setReference(event.target.value)} maxLength={64} />
              </label>
            </div>
            <NoteField label="Descrição do atendimento" note={note} onChange={setNote} placeholder="Descreva o que aconteceu e o que já foi verificado." />
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={create.isPending || !subject.trim() || !note.trim()}>{create.isPending ? "Criando…" : "Criar chamado"}</Button>
              <Button type="button" variant="outline" disabled={create.isPending} onClick={() => setOpen(false)}>Cancelar</Button>
            </div>
            <ErrorText error={create.error} />
          </form>
        ) : <Button variant="outline" onClick={() => { create.reset(); setOpen(true); }}><Plus className="mr-2 size-4" aria-hidden="true" />Abrir chamado</Button>}
      </CardContent>
    </Card>
  );
}

export function SupportQueue({ active }: { active: boolean }) {
  const base = useSupportBase();
  const client = useQueryClient();
  const [attention, setAttention] = useState(false);
  const [status, setStatus] = useState<Status | "">("");
  const [storeInput, setStoreInput] = useState("");
  const [store, setStore] = useState("");
  const [pages, setPages] = useState<{ id: number; at?: string | null }[]>([]);
  const [selected, setSelected] = useState<CaseSummary | null>(null);
  const list = useQuery({
    queryKey: [...queueKey, attention, status, store, pages.at(-1)],
    enabled: active,
    queryFn: () => {
      const query = new URLSearchParams();
      if (status) query.set("status", status);
      if (store) query.set("store_id", store);
      const before = pages.at(-1);
      if (attention) query.set("attention", "true");
      if (before) query.set("before", String(before.id));
      if (before?.at) query.set("before_at", before.at);
      return api.get<{ cases: CaseSummary[]; next_before: number | null; next_before_at?: string | null; can_claim?: boolean }>(`${base}/support-cases?${query}`);
    },
    retry: false,
    refetchOnWindowFocus: false,
  });
  const claim = useMutation({
    mutationFn: (id: number) => api.post(`${base}/support-cases/${id}/claim`, undefined, headers),
    onSettled: () => void client.invalidateQueries({ queryKey: queueKey }),
  });
  const next = list.data?.next_before;
  return (
    <Card className="rounded-2xl shadow-sm">
      <CardHeader className="p-4 pb-0 sm:p-5 sm:pb-0"><OperationsHeading icon={Headset} title="Fila de chamados" /></CardHeader>
      <CardContent className="space-y-4 p-4 sm:p-5">
        <div aria-label="Visualização da fila" className="flex flex-wrap gap-2">
          {([["Todos", false], ["Precisa de atenção", true]] as const).map(([label, value]) => (
            <Button key={label} type="button" variant={attention === value ? "default" : "outline"}
              aria-pressed={attention === value} onClick={() => { setAttention(value); setPages([]); setStatus(""); }}>
              {label}
            </Button>
          ))}
        </div>
        <form className="flex flex-wrap items-end gap-x-3 gap-y-2 rounded-xl border border-slate-200/80 bg-slate-50/80 p-3" onSubmit={(event) => {
          event.preventDefault();
          setStore(storeInput.trim());
          setPages([]);
          setSelected(null);
        }}>
          <label className={`${fieldStyle} grow basis-36 sm:max-w-48`}>ID da loja
            <Input placeholder="Todas as lojas" value={storeInput} inputMode="numeric" pattern="[1-9][0-9]*" maxLength={10}
              onChange={(event) => setStoreInput(event.target.value)} />
          </label>
          <label className={`${fieldStyle} grow basis-40 sm:max-w-52`}>Situação
            <select className={`block ${selectStyle}`} value={status} onChange={(event) => {
              setStatus(event.target.value as Status | "");
              setPages([]);
              setSelected(null);
            }}>
              <option value="">Todas</option>
              {Object.entries(statuses).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <Button type="submit"><SlidersHorizontal className="mr-2 size-4" aria-hidden="true" />Filtrar</Button>
          <Button type="button" variant="outline" disabled={list.isFetching} onClick={() => void list.refetch()}>
            <RefreshCw className="mr-2 size-4" aria-hidden="true" /> Atualizar
          </Button>
        </form>
        {list.isLoading && <OperationsSkeleton label="Carregando chamados" />}
        <ErrorText error={list.error} />
        <ErrorText error={claim.error} />
        {claim.isSuccess && <p role="status" className="text-sm text-emerald-800">Chamado assumido.</p>}
        {list.data?.cases.length === 0 && <OperationsEmpty>Nenhum chamado encontrado.</OperationsEmpty>}
        {active && selected && <SupportCase key={selected.id} caseId={selected.id} summary={selected} onClose={() => setSelected(null)} />}
        {!!list.data?.cases.length && <ul className="grid gap-3">
          {list.data.cases.map((item) => (
            <li key={item.id} className="rounded-2xl border border-slate-200/90 bg-white shadow-[0_2px_8px_rgba(15,23,42,.035)] transition-shadow hover:shadow-sm">
              <button type="button" aria-haspopup="dialog" aria-label={`Ver chamado #${item.id}: ${item.subject}`} onClick={() => setSelected(item)}
                className="group grid w-full grid-cols-[auto_minmax(0,1fr)] items-start gap-x-3 gap-y-2 rounded-2xl p-3.5 text-left transition-colors hover:bg-slate-50/70 focus-visible:outline focus-visible:outline-2 focus-visible:outline-red-600 sm:grid-cols-[auto_minmax(0,1fr)_auto] sm:gap-x-4 sm:p-4">
                <span className={`grid size-9 place-items-center rounded-xl ring-1 ring-inset sm:size-10 ${statusColors[item.status]}`} aria-hidden="true"><MessageSquare className="size-[17px]" /></span>
                <span className="min-w-0">
                  <span className="block break-words text-[0.9375rem] font-semibold leading-snug text-slate-900">{item.subject}</span>
                  <span className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
                    <span className="inline-flex min-w-0 items-start gap-1.5"><Store className="size-3.5 shrink-0" aria-hidden="true" /><span className="min-w-0 break-words">{item.store_name} #{item.tenant_id}</span></span>
                    <span className="inline-flex min-w-0 items-start gap-1.5"><UserRound className="size-3.5 shrink-0" aria-hidden="true" /><span className="min-w-0 break-words">{item.assignee_name ?? "Sem responsável"}</span></span>
                    {item.order_reference && <span className="inline-flex min-w-0 items-start gap-1.5"><Receipt className="size-3.5 shrink-0" aria-hidden="true" /><span className="min-w-0 break-words">Pedido {item.order_reference}</span></span>}
                  </span>
                  <SupportTicketMeta ticket={item} compact className="mt-2.5 w-fit max-w-full rounded-lg bg-slate-50 px-2.5 py-1.5 sm:flex sm:flex-wrap sm:gap-x-4" />
                  {item.waiting_since && <span className="mt-1.5 block text-xs font-medium text-amber-800">Na fila desde {supportDate(item.waiting_since)}</span>}
                </span>
                <span className="col-start-2 flex flex-wrap items-center justify-between gap-2 pt-0.5 sm:col-start-3 sm:justify-end">
                  <StatusBadge status={item.status} />
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-600 group-hover:text-red-700" aria-hidden="true">
                    Ver chamado <ArrowRight className="size-3.5 shrink-0" />
                  </span>
                </span>
              </button>
              {list.data?.can_claim && item.assignee_id === null && item.status !== "resolved" && (
                <div className="flex justify-end rounded-b-2xl border-t border-slate-100 bg-slate-50/60 px-3.5 py-1.5 sm:px-4">
                  <Button size="sm" variant="ghost" className="h-8 text-xs text-slate-700 hover:bg-white" disabled={claim.isPending}
                    aria-label={`Assumir chamado #${item.id}`} onClick={() => claim.mutate(item.id)}>
                    <UserRound className="mr-1.5 size-3.5" aria-hidden="true" />Assumir
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>}
        <div className="flex gap-2">
          {pages.length > 0 && <Button variant="outline" onClick={() => setPages(pages.slice(0, -1))}>{attention ? "Página anterior" : "Mais recentes"}</Button>}
          {next && <Button variant="outline" onClick={() => setPages([...pages, { id: next, at: list.data?.next_before_at }])}>{attention ? "Próxima página" : "Mais antigos"}</Button>}
        </div>
      </CardContent>
    </Card>
  );
}

const food99Status = {
  pending: "Falha ainda pendente",
  processed: "Evento processado",
  order_recorded: "Pedido registrado no Fomizero",
  order_without_card: "Pedido registrado sem ficha na cozinha",
  record_unavailable: "Registro da falha indisponível",
};

function supportDate(value: string) {
  const timestamp = /Z$|[+-]\d{2}:?\d{2}$/.test(value) ? value : value + "Z";
  return new Date(timestamp).toLocaleString("pt-BR");
}

export function SupportCase({ caseId, summary, onClose }: { caseId: number; summary?: CaseSummary; onClose: () => void }) {
  const base = useSupportBase();
  const [pages, setPages] = useState<number[]>([]);
  const [editor, setEditor] = useState<"internal" | "public" | null>(null);
  const [feedback, setFeedback] = useState("");
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    return () => { if (dialog?.open) dialog.close(); };
  }, []);

  const before = pages.at(-1);
  const detail = useQuery({
    queryKey: [...queueKey, "detail", caseId, before],
    queryFn: () => api.get<CaseDetail>(`${base}/support-cases/${caseId}${before ? `?before=${before}` : ""}`),
    retry: false,
    refetchOnWindowFocus: false,
    placeholderData: (previous) => previous,
  });
  const ticket = detail.data;
  const timing = ticket ?? summary;
  const next = ticket?.next_before;
  const status = ticket?.status ?? summary?.status;
  const reference = ticket?.order_reference ?? summary?.order_reference;

  function close() {
    dialogRef.current?.close();
    onClose();
  }

  function saved(message: string) {
    setEditor(null);
    setPages([]);
    setFeedback(message);
  }

  return (
    <dialog ref={dialogRef} aria-labelledby={titleId}
      onCancel={(event) => { event.preventDefault(); close(); }}
      className="fixed inset-0 m-auto w-[calc(100%-1.5rem)] max-w-[58rem] overflow-hidden rounded-2xl border border-slate-200 bg-white p-0 text-slate-950 shadow-2xl backdrop:bg-slate-950/45">
      <div className="flex max-h-[calc(100dvh-1.5rem)] min-h-0 flex-col">
        <header className="flex shrink-0 items-start justify-between gap-3 border-b border-slate-200 bg-slate-50 px-4 py-3 sm:px-5">
          <div className="min-w-0">
            <div className="mb-1.5 flex flex-wrap items-center gap-2 text-xs font-semibold text-slate-600">
              Chamado #{caseId}{status && <StatusBadge status={status} />}
            </div>
            <h2 id={titleId} className="break-words text-lg font-bold leading-tight sm:text-xl">{ticket?.subject ?? summary?.subject ?? "Detalhes do chamado"}</h2>
            {(summary || reference) && <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
              {summary && <span className="flex min-w-0 items-center gap-1.5 break-all"><Store className="size-3.5 shrink-0" aria-hidden="true" />{summary.store_name} #{summary.tenant_id}</span>}
              {reference && <span className="flex min-w-0 items-center gap-1.5 break-all"><Receipt className="size-3.5 shrink-0" aria-hidden="true" />Pedido {reference}</span>}
            </div>}
          </div>
          <Button size="icon" variant="outline" className="size-9 shrink-0" aria-label="Fechar detalhes do chamado" title="Fechar detalhes" onClick={close}>
            <X className="size-4" aria-hidden="true" />
          </Button>
        </header>
        <div className="min-h-0 space-y-4 overflow-y-auto overscroll-contain p-4 sm:p-5">
          {timing && <SupportTicketMeta ticket={timing} />}
          {detail.isLoading && <OperationsSkeleton label="Carregando chamado" />}
          <ErrorText error={detail.error} />
          {ticket?.food99 && (
            <div className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold">Integração 99Food em teste</h3>
                <Button size="sm" variant="outline" disabled={detail.isFetching} onClick={() => void detail.refetch()}>Atualizar situação</Button>
              </div>
              <p>{food99Status[ticket.food99.state]}</p>
              {ticket.food99.failed_at && <p>{ticket.food99.event_type} · Falha registrada em {supportDate(ticket.food99.failed_at)}</p>}
              {ticket.food99.processed_at && <p>Processado em {supportDate(ticket.food99.processed_at)}</p>}
            </div>
          )}
          {ticket && <>
            {feedback && <p role="status" className="flex items-center gap-2 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800"><CheckCircle2 className="size-4" aria-hidden="true" />{feedback}</p>}
            {!editor && ticket.can_write !== false && <div className="flex flex-wrap gap-2 rounded-xl border border-slate-200 bg-slate-50 p-3">
              <Button variant="outline" onClick={() => { setFeedback(""); setEditor("internal"); }}><LockKeyhole className="mr-2 size-4" aria-hidden="true" />Registrar andamento</Button>
              {ticket.merchant_visible && <Button onClick={() => { setFeedback(""); setEditor("public"); }}><Send className="mr-2 size-4" aria-hidden="true" />Responder ao restaurante</Button>}
            </div>}
            {editor === "internal" && <UpdateSupportCase detail={ticket} onCancel={() => setEditor(null)} onSaved={() => saved("Andamento registrado.")} />}
            {editor === "public" && ticket.merchant_visible && <PublicReply caseId={caseId} onCancel={() => setEditor(null)} onSent={() => saved("Resposta publicada.")} />}
            <section aria-label="Histórico do chamado" aria-busy={detail.isFetching} className="space-y-3">
              <h3 className="flex items-center gap-2 text-sm font-bold"><ClipboardList className="size-4 text-slate-600" aria-hidden="true" />Histórico do chamado</h3>
              {!ticket.events.length && <OperationsEmpty>Nenhum evento registrado.</OperationsEmpty>}
              <ol className="space-y-2">
                {ticket.events.map((event) => {
                  const internal = event.visibility !== "merchant" && event.visibility !== "support";
                  const Icon = internal ? LockKeyhole : event.visibility === "support" ? Send : Store;
                  return <li key={event.id} className={`rounded-xl border p-3 text-sm sm:p-4 ${internal ? "border-slate-200 bg-slate-50" : event.visibility === "support" ? "border-rose-100 bg-rose-50/50" : "border-sky-100 bg-sky-50/50"}`}>
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="flex items-center gap-1.5 break-all text-xs font-semibold text-slate-700"><Icon className="size-3.5 shrink-0" aria-hidden="true" />{internal ? "Nota interna" : event.visibility === "support" ? "Resposta ao restaurante" : "Mensagem do restaurante"}</p>
                        <p className="mt-1 flex min-w-0 items-center gap-1.5 font-semibold">
                          {event.visibility === "support" && (
                            <SupportAgentIcon />
                          )}
                          <span className="min-w-0 break-words">{event.operator_name}</span>
                        </p>
                      </div>
                      <time className="text-xs tabular-nums text-slate-600" dateTime={event.created_at}>{supportDate(event.created_at)}</time>
                    </div>
                    <p className="mt-2 whitespace-pre-wrap break-words leading-relaxed">{event.note}</p>
                    {internal && <p className="mt-2 break-words text-xs text-slate-600">{statuses[event.status]} · {event.assignee_name ?? "Sem responsável"}</p>}
                  </li>;
                })}
              </ol>
              {(pages.length > 0 || next) && <div className="flex flex-wrap gap-2">
                {pages.length > 0 && <Button size="sm" variant="outline" disabled={detail.isFetching} onClick={() => setPages(pages.slice(0, -1))}>Eventos mais recentes</Button>}
                {next && <Button size="sm" variant="outline" disabled={detail.isFetching} onClick={() => setPages([...pages, next])}>Eventos mais antigos</Button>}
              </div>}
            </section>
          </>}
        </div>
      </div>
    </dialog>
  );
}

function UpdateSupportCase({ detail, onSaved, onCancel }: { detail: CaseDetail; onSaved: () => void; onCancel: () => void }) {
  const base = useSupportBase();
  const scoped = useContext(ScopedSupportContext);
  const [status, setStatus] = useState(detail.status);
  const [assignee, setAssignee] = useState(detail.assignee_id ? String(detail.assignee_id) : "");
  const [note, setNote] = useState("");
  const [version, setVersion] = useState(detail.version);
  const client = useQueryClient();
  const operators = useQuery({
    queryKey: ["platform-operations", "support-assignees"],
    enabled: !scoped,
    queryFn: () => api.get<{ id: number; name: string }[]>(`${base}/support-assignees`),
    retry: false,
  });
  const update = useMutation({
    mutationFn: () => api.patch(`${base}/support-cases/${detail.id}`, {
      status, assignee_id: assignee ? Number(assignee) : null, note, version,
    }, headers),
    onSuccess: () => {
      onSaved();
      void client.invalidateQueries({ queryKey: queueKey });
      void client.invalidateQueries({ queryKey: ["platform-operations", "overview"] });
    },
  });
  const missingAssignee = assignee && !operators.data?.some((operator) => String(operator.id) === assignee);
  return (
    <form className={editorStyle} onSubmit={(event) => {
      event.preventDefault();
      if (note.trim() && !update.isPending && version === detail.version) update.mutate();
    }}>
      <div>
        <h3 className="flex items-center gap-2 font-semibold"><LockKeyhole className="size-4 text-slate-600" aria-hidden="true" />Registrar andamento</h3>
        <p className="mt-1 text-sm text-slate-600">Visível apenas para a equipe do Fomizero.</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className={fieldStyle}>Situação
          <select className={`block ${selectStyle}`} value={status} onChange={(event) => setStatus(event.target.value as Status)}>
            {Object.entries(statuses).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label className={fieldStyle}>Responsável
          <select className={`block ${selectStyle}`} value={assignee} disabled={scoped} onChange={(event) => setAssignee(event.target.value)}>
            <option value="">Sem responsável</option>
            {missingAssignee && <option value={assignee}>Operador #{assignee}</option>}
            {operators.data?.map((operator) => <option key={operator.id} value={operator.id}>{operator.name}</option>)}
          </select>
        </label>
      </div>
      <NoteField autoFocus label="Andamento ou próximo passo" note={note} onChange={setNote} placeholder="Registre o que foi feito ou o próximo passo." />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={update.isPending || !note.trim() || version !== detail.version}>{update.isPending ? "Salvando…" : "Salvar andamento"}</Button>
        <Button type="button" variant="outline" disabled={update.isPending} onClick={onCancel}>Cancelar</Button>
        {update.error instanceof ApiError && update.error.status === 409 && (
          <Button type="button" variant="outline" onClick={() => void client.invalidateQueries({ queryKey: queueKey })}>Recarregar chamado</Button>
        )}
      </div>
      {version !== detail.version && <div className="flex flex-wrap items-center gap-2 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
        O chamado foi atualizado. Revise a situação e o responsável antes de salvar.
        <Button type="button" size="sm" variant="outline" onClick={() => {
          setVersion(detail.version);
          setStatus(detail.status);
          setAssignee(detail.assignee_id ? String(detail.assignee_id) : "");
          update.reset();
        }}>Usar dados atualizados</Button>
      </div>}
      <ErrorText error={operators.error} />
      <ErrorText error={update.error} />
    </form>
  );
}

function PublicReply({ caseId, onSent, onCancel }: { caseId: number; onSent: () => void; onCancel: () => void }) {
  const base = useSupportBase();
  const [note, setNote] = useState("");
  const client = useQueryClient();
  const reply = useMutation({
    mutationFn: () => api.post(`${base}/support-cases/${caseId}/public-replies`, { note }, headers),
    onSuccess: () => {
      onSent();
      void client.invalidateQueries({ queryKey: [...queueKey, "detail", caseId] });
    },
  });

  return (
    <form className={`${editorStyle} border-rose-200 bg-rose-50/40`} onSubmit={(event) => {
      event.preventDefault();
      if (note.trim() && !reply.isPending) reply.mutate();
    }}>
      <div>
        <h3 className="flex items-center gap-2 font-semibold"><Send className="size-4 text-red-700" aria-hidden="true" />Responder ao restaurante</h3>
        <p className="mt-1 text-sm text-slate-600">A mensagem ficará visível para o restaurante na Central de Ajuda.</p>
      </div>
      <NoteField autoFocus label="Resposta ao restaurante" note={note} onChange={setNote} placeholder="Escreva a orientação ou informe o próximo passo." />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!note.trim() || reply.isPending}>{reply.isPending ? "Publicando…" : "Publicar resposta"}</Button>
        <Button type="button" variant="outline" disabled={reply.isPending} onClick={onCancel}>Cancelar</Button>
      </div>
      <ErrorText error={reply.error} />
    </form>
  );
}
