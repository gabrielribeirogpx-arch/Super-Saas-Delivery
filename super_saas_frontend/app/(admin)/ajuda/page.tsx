"use client";

import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { AccessDenied } from "@/components/access-denied";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { supportNotificationsKey } from "@/components/support-header-actions";
import { useSession } from "@/hooks/use-session";
import { ApiError, api } from "@/lib/api";

const base = "/api/admin/support/cases";
const headers = { "X-Platform-Support": "1" };
const key = ["merchant-support"];
const options = { retry: false, refetchOnWindowFocus: false, gcTime: 0 };
const textarea = "mt-1 block min-h-24 w-full rounded-md border border-slate-200 px-3 py-2";
const statuses: Record<string, string> = {
  open: "Aberto",
  in_progress: "Em atendimento",
  waiting_customer: "Aguardando sua resposta",
  waiting_partner: "Aguardando parceiro",
  resolved: "Resolvido",
};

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

  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <h1 className="text-2xl font-semibold">Ajuda</h1>
      <Card>
        <CardHeader><CardTitle>Suporte Fomizero</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          {creating ? <CreateCase onClose={() => setCreating(false)} onCreated={(id) => {
            setCreating(false);
            setPages([]);
            setSelected(id);
          }} /> : <Button onClick={() => { setCreating(true); setSelected(null); }}>Abrir chamado</Button>}
          {selected !== null && <CaseConversation caseId={selected} key={selected} onClose={() => { setSelected(null); if (linkedCase) window.history.replaceState(null, "", "/ajuda"); }} />}
          <h2 className="font-semibold">Chamados da loja</h2>
          {list.isLoading && <p role="status">Carregando chamados…</p>}
          <ErrorMessage error={list.error} />
          {list.data?.cases.length === 0 && <p>Nenhum chamado aberto pelo restaurante.</p>}
          <ul className="divide-y">
            {list.data?.cases.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="min-w-0 break-words">
                  <strong>#{item.id} · {item.subject}</strong>
                  <p className="text-sm">{statuses[item.status] ?? item.status}</p>
                </div>
                <Button size="sm" variant="outline" onClick={() => { setCreating(false); setSelected(item.id); }}>
                  Ver chamado
                </Button>
              </li>
            ))}
          </ul>
          <Pages pages={pages} next={list.data?.next_before} onChange={setPages} />
        </CardContent>
      </Card>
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
    <form className="space-y-3 rounded-xl border p-4" onSubmit={(event) => {
      event.preventDefault();
      if (subject.trim() && note.trim() && !create.isPending) create.mutate();
    }}>
      <label className="block text-sm">Assunto
        <Input value={subject} required maxLength={160} onChange={(event) => setSubject(event.target.value)} />
      </label>
      <label className="block text-sm">ID do pedido (opcional)
        <Input value={reference} maxLength={64} onChange={(event) => setReference(event.target.value)} />
      </label>
      <label className="block text-sm">Como podemos ajudar?
        <textarea className={textarea} value={note} required maxLength={2000} onChange={(event) => setNote(event.target.value)} />
      </label>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!subject.trim() || !note.trim() || create.isPending}>Enviar chamado</Button>
        <Button type="button" variant="outline" disabled={create.isPending} onClick={onClose}>Cancelar</Button>
      </div>
      <ErrorMessage error={create.error} />
    </form>
  );
}

function CaseConversation({ caseId, onClose }: { caseId: number; onClose: () => void }) {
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
    <section ref={panel} tabIndex={-1} className="space-y-4 rounded-xl border p-4" aria-label="Conversa do chamado">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h2 className="break-words font-semibold">#{caseId} · {data?.subject ?? "Chamado"}</h2>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" disabled={detail.isFetching} onClick={() => void detail.refetch()}>Atualizar</Button>
          <Button size="sm" variant="outline" onClick={onClose}>Voltar à lista</Button>
        </div>
      </div>
      {detail.isLoading && <p role="status">Carregando conversa…</p>}
      <ErrorMessage error={detail.error} />
      {data && (
        <>
          <p>{statuses[data.status] ?? data.status}{data.order_reference && ` · Pedido ${data.order_reference}`}</p>
          <ol className="divide-y">
            {data.messages.map((message) => {
              const timestamp = /Z$|[+-]\d{2}:?\d{2}$/.test(message.created_at) ? message.created_at : message.created_at + "Z";
              return (
                <li key={message.id} className="space-y-1 py-3 text-sm">
                  <div className="flex flex-wrap justify-between gap-2">
                    <strong>{message.visibility === "support" ? "Suporte Fomizero" : "Restaurante"}</strong>
                    <time dateTime={timestamp}>{new Date(timestamp).toLocaleString("pt-BR")}</time>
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
              <Button type="submit" disabled={!note.trim() || reply.isPending}>Enviar resposta</Button>
              <ErrorMessage error={reply.error} />
            </form>
          )}
        </>
      )}
    </section>
  );
}
