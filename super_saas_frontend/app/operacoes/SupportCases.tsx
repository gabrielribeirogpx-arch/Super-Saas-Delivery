"use client";

import { Headset, RefreshCw } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ApiError, api } from "@/lib/api";

import { OperationsEmpty, OperationsHeading, OperationsSkeleton } from "./OperationsUI";

const base = "/api/platform/operations";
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
type CaseSummary = {
  id: number;
  subject: string;
  status: Status;
  tenant_id: number;
  store_name: string;
  order_reference: string | null;
  assignee_name: string | null;
};
type CaseDetail = {
  id: number;
  subject: string;
  order_reference: string | null;
  merchant_visible?: boolean;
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

const selectStyle = "h-10 rounded-md border border-slate-200 bg-white px-3 text-sm";
const textAreaStyle = "min-h-24 w-full rounded-md border border-slate-200 px-3 py-2 text-sm";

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
      <CardHeader><CardTitle>Chamados da loja</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        {create.data && <p role="status">Chamado #{create.data.id} aberto. Acompanhe em Fila de chamados.</p>}
        {open ? (
          <form className="space-y-3" onSubmit={(event) => {
            event.preventDefault();
            if (subject.trim() && note.trim() && !create.isPending) create.mutate();
          }}>
            <label className="block text-sm">Assunto
              <Input value={subject} onChange={(event) => setSubject(event.target.value)} required maxLength={160} />
            </label>
            <label className="block text-sm">ID do pedido (opcional)
              <Input value={reference} onChange={(event) => setReference(event.target.value)} maxLength={64} />
            </label>
            <label className="block text-sm">Descrição do atendimento
              <textarea className={textAreaStyle} value={note} onChange={(event) => setNote(event.target.value)} required maxLength={2000} />
            </label>
            <div className="flex flex-wrap gap-2">
              <Button type="submit" disabled={create.isPending || !subject.trim() || !note.trim()}>Criar chamado</Button>
              <Button type="button" variant="outline" disabled={create.isPending} onClick={() => setOpen(false)}>Cancelar</Button>
            </div>
            <ErrorText error={create.error} />
          </form>
        ) : <Button variant="outline" onClick={() => { create.reset(); setOpen(true); }}>Abrir chamado</Button>}
      </CardContent>
    </Card>
  );
}

export function SupportQueue({ active }: { active: boolean }) {
  const [status, setStatus] = useState<Status | "">("");
  const [storeInput, setStoreInput] = useState("");
  const [store, setStore] = useState("");
  const [pages, setPages] = useState<number[]>([]);
  const [selected, setSelected] = useState<CaseSummary | null>(null);
  const list = useQuery({
    queryKey: [...queueKey, status, store, pages.at(-1)],
    enabled: active,
    queryFn: () => {
      const query = new URLSearchParams();
      if (status) query.set("status", status);
      if (store) query.set("store_id", store);
      const before = pages.at(-1);
      if (before) query.set("before", String(before));
      return api.get<{ cases: CaseSummary[]; next_before: number | null }>(`${base}/support-cases?${query}`);
    },
    retry: false,
    refetchOnWindowFocus: false,
  });
  const next = list.data?.next_before;
  return (
    <Card className="rounded-2xl shadow-sm">
      <CardHeader><OperationsHeading icon={Headset} title="Fila de chamados" /></CardHeader>
      <CardContent className="space-y-4">
        <form className="flex flex-wrap items-end gap-3 rounded-xl bg-slate-50 p-3" onSubmit={(event) => {
          event.preventDefault();
          setStore(storeInput.trim());
          setPages([]);
          setSelected(null);
        }}>
          <label className="block text-sm">ID da loja
            <Input placeholder="Todas as lojas" value={storeInput} inputMode="numeric" pattern="[1-9][0-9]*" maxLength={10}
              onChange={(event) => setStoreInput(event.target.value)} />
          </label>
          <label className="block text-sm">Situação
            <select className={`block ${selectStyle}`} value={status} onChange={(event) => {
              setStatus(event.target.value as Status | "");
              setPages([]);
              setSelected(null);
            }}>
              <option value="">Todas</option>
              {Object.entries(statuses).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <Button type="submit">Filtrar</Button>
          <Button type="button" variant="outline" disabled={list.isFetching} onClick={() => void list.refetch()}>
            <RefreshCw className="mr-2 size-4" aria-hidden="true" /> Atualizar
          </Button>
        </form>
        {list.isLoading && <OperationsSkeleton label="Carregando chamados" />}
        <ErrorText error={list.error} />
        {list.data?.cases.length === 0 && <OperationsEmpty>Nenhum chamado encontrado.</OperationsEmpty>}
        {selected && <SupportCase key={selected.id} caseId={selected.id} onClose={() => setSelected(null)} />}
        <ul className="divide-y">
          {list.data?.cases.map((item) => (
            <li key={item.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
              <div className="min-w-0 break-words">
                <strong>#{item.id} · {item.subject}</strong>
                <p className="mt-0.5 text-slate-600">{item.store_name} #{item.tenant_id} · {item.assignee_name ?? "Sem responsável"}</p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span className={`rounded-full px-2.5 py-1 text-xs font-semibold ${item.status === "resolved" ? "bg-emerald-50 text-emerald-800" : item.status.startsWith("waiting") ? "bg-amber-50 text-amber-900" : "bg-sky-50 text-sky-800"}`}>{statuses[item.status]}</span>
                <Button size="sm" variant="outline" onClick={() => setSelected(item)}>Ver chamado</Button>
              </div>
            </li>
          ))}
        </ul>
        <div className="flex gap-2">
          {pages.length > 0 && <Button variant="outline" onClick={() => setPages(pages.slice(0, -1))}>Mais recentes</Button>}
          {next && <Button variant="outline" onClick={() => setPages([...pages, next])}>Mais antigos</Button>}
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

export function SupportCase({ caseId, onClose }: { caseId: number; onClose: () => void }) {
  const [pages, setPages] = useState<number[]>([]);
  const [editing, setEditing] = useState(false);
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    panel.current?.focus();
  }, []);
  const before = pages.at(-1);
  const detail = useQuery({
    queryKey: [...queueKey, "detail", caseId, before],
    queryFn: () => api.get<CaseDetail>(`${base}/support-cases/${caseId}${before ? `?before=${before}` : ""}`),
    retry: false,
    refetchOnWindowFocus: false,
  });
  const next = detail.data?.next_before;
  return (
    <section ref={panel} tabIndex={-1} className="space-y-4 rounded-xl border p-4" aria-label="Detalhes do chamado">
      <div className="flex flex-wrap justify-between gap-2">
        <h3 className="font-semibold break-words">#{caseId} · {detail.data?.subject ?? "Chamado"}</h3>
        <Button size="sm" variant="outline" onClick={onClose}>Fechar chamado</Button>
      </div>
      {detail.data?.order_reference && <p className="break-words text-sm">Pedido {detail.data.order_reference}</p>}
      {detail.data?.food99 && (
        <div className="space-y-2 rounded-md bg-slate-50 p-3 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="font-semibold">Integração 99Food em teste</h4>
            <Button size="sm" variant="outline" disabled={detail.isFetching} onClick={() => void detail.refetch()}>
              Atualizar situação
            </Button>
          </div>
          <p>{food99Status[detail.data.food99.state]}</p>
          {detail.data.food99.failed_at && (
            <p>{detail.data.food99.event_type} · Falha registrada em {supportDate(detail.data.food99.failed_at)}</p>
          )}
          {detail.data.food99.processed_at && (
            <p>Processado em {supportDate(detail.data.food99.processed_at)}</p>
          )}
        </div>
      )}
      {detail.isFetching && <p role="status">Carregando andamento…</p>}
      <ErrorText error={detail.error} />
      {detail.data && (
        <>
          <p className="text-sm font-medium">{statuses[detail.data.status]}</p>
          {editing ? (
            <UpdateSupportCase key={detail.data.version} detail={detail.data} onSaved={() => {
              setEditing(false);
              setPages([]);
            }} />
          ) : <Button variant="outline" size="sm" onClick={() => setEditing(true)}>Registrar andamento</Button>}
          {detail.data.merchant_visible && <PublicReply caseId={caseId} onSent={() => setPages([])} />}
          <ol className="divide-y">
            {detail.data.events.map((event) => (
              <li key={event.id} className="py-2 text-sm">
                <p><strong>{event.operator_name}</strong> · {statuses[event.status]} · {event.assignee_name ?? "Sem responsável"}</p>
                {detail.data?.merchant_visible && (
                  <p className="text-xs text-slate-600">
                    {event.visibility === "merchant" ? "Mensagem do restaurante" : event.visibility === "support" ? "Resposta ao restaurante" : "Nota interna"}
                  </p>
                )}
                <time className="text-slate-600" dateTime={event.created_at}>
                  {supportDate(event.created_at)}
                </time>
                <p className="whitespace-pre-wrap break-words">{event.note}</p>
              </li>
            ))}
          </ol>
          <div className="flex flex-wrap gap-2">
            {pages.length > 0 && <Button variant="outline" onClick={() => setPages(pages.slice(0, -1))}>Eventos mais recentes</Button>}
            {next && <Button variant="outline" onClick={() => setPages([...pages, next])}>Eventos mais antigos</Button>}
          </div>
        </>
      )}
    </section>
  );
}

function UpdateSupportCase({ detail, onSaved }: { detail: CaseDetail; onSaved: () => void }) {
  const [status, setStatus] = useState(detail.status);
  const [assignee, setAssignee] = useState(detail.assignee_id ? String(detail.assignee_id) : "");
  const [note, setNote] = useState("");
  const client = useQueryClient();
  const operators = useQuery({
    queryKey: ["platform-operations", "support-assignees"],
    queryFn: () => api.get<{ id: number; name: string }[]>(`${base}/support-assignees`),
    retry: false,
  });
  const update = useMutation({
    mutationFn: () => api.patch(`${base}/support-cases/${detail.id}`, {
      status, assignee_id: assignee ? Number(assignee) : null, note, version: detail.version,
    }, headers),
    onSuccess: () => {
      onSaved();
      void client.invalidateQueries({ queryKey: queueKey });
      void client.invalidateQueries({ queryKey: ["platform-operations", "overview"] });
    },
  });
  const missingAssignee = assignee && !operators.data?.some((operator) => String(operator.id) === assignee);
  return (
    <form className="space-y-3" onSubmit={(event) => {
      event.preventDefault();
      if (note.trim() && !update.isPending) update.mutate();
    }}>
      <label className="block text-sm">Situação
        <select className={`block ${selectStyle}`} value={status} onChange={(event) => setStatus(event.target.value as Status)}>
          {Object.entries(statuses).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      <label className="block text-sm">Responsável
        <select className={`block ${selectStyle}`} value={assignee} onChange={(event) => setAssignee(event.target.value)}>
          <option value="">Sem responsável</option>
          {missingAssignee && <option value={assignee}>Operador #{assignee}</option>}
          {operators.data?.map((operator) => <option key={operator.id} value={operator.id}>{operator.name}</option>)}
        </select>
      </label>
      <label className="block text-sm">Andamento ou próximo passo
        <textarea className={textAreaStyle} value={note} onChange={(event) => setNote(event.target.value)} required maxLength={2000} />
      </label>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={update.isPending || !note.trim()}>Salvar andamento</Button>
        <Button type="button" variant="outline" disabled={update.isPending} onClick={onSaved}>Cancelar</Button>
        {update.error instanceof ApiError && update.error.status === 409 && (
          <Button type="button" variant="outline" onClick={() => void client.invalidateQueries({ queryKey: queueKey })}>
            Recarregar chamado
          </Button>
        )}
      </div>
      <ErrorText error={operators.error} />
      <ErrorText error={update.error} />
    </form>
  );
}

function PublicReply({ caseId, onSent }: { caseId: number; onSent: () => void }) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const client = useQueryClient();
  const reply = useMutation({
    mutationFn: () => api.post(`${base}/support-cases/${caseId}/public-replies`, { note }, headers),
    onSuccess: () => {
      setNote("");
      setOpen(false);
      onSent();
      void client.invalidateQueries({ queryKey: [...queueKey, "detail", caseId] });
    },
  });

  if (!open) return (
    <div className="space-y-2">
      <Button variant="outline" size="sm" onClick={() => { reply.reset(); setOpen(true); }}>Responder ao restaurante</Button>
      {reply.isSuccess && <p role="status" className="text-sm">Resposta publicada.</p>}
    </div>
  );

  return (
    <form className="space-y-2 rounded-md border p-3" onSubmit={(event) => {
      event.preventDefault();
      if (note.trim() && !reply.isPending) reply.mutate();
    }}>
      <label className="block text-sm">Resposta visível ao restaurante
        <textarea className={textAreaStyle} value={note} maxLength={2000} required onChange={(event) => setNote(event.target.value)} />
      </label>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!note.trim() || reply.isPending}>Publicar resposta</Button>
        <Button type="button" variant="outline" disabled={reply.isPending} onClick={() => setOpen(false)}>Cancelar</Button>
      </div>
      <ErrorText error={reply.error} />
    </form>
  );
}
