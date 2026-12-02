"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ApiError, api } from "@/lib/api";

import { failureReasons } from "./IntegrationHealth";

type Source = "fomizero" | "ifood" | "99food";
type Diagnostic = {
  status: string | null;
  events: { label: string; at: string }[];
  truncated?: boolean;
  food99_failure_reason?: string;
};
type NotePage = {
  notes: { id: number; note: string; operator_name: string; created_at: string }[];
  next_before: number | null;
};

function asDate(value: string) {
  const withZone = /Z$|[+-]\d{2}:?\d{2}$/.test(value) ? value : value + "Z";
  return new Date(withZone);
}

export function StoreSupport({ storeId, initialFood99OrderId }: { storeId: number; initialFood99OrderId?: string }) {
  const base = `/api/platform/operations/stores/${storeId}`;
  const queryClient = useQueryClient();
  const [source, setSource] = useState<Source>(initialFood99OrderId ? "99food" : "fomizero");
  const [reference, setReference] = useState(initialFood99OrderId ?? "");
  const [lookup, setLookup] = useState<{ source: Source; reference: string } | null>(
    initialFood99OrderId ? { source: "99food", reference: initialFood99OrderId } : null,
  );
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (initialFood99OrderId) heading.current?.focus();
  }, [initialFood99OrderId]);
  const [showHistory, setShowHistory] = useState(false);
  const [pages, setPages] = useState<number[]>([]);
  const [note, setNote] = useState("");
  const options = { retry: false, refetchOnWindowFocus: false, staleTime: 30_000 };
  const noteKey = ["platform-operations", "support-notes", storeId];
  const diagnostic = useQuery({
    ...options,
    queryKey: ["platform-operations", "order-diagnostic", storeId, lookup],
    enabled: lookup !== null,
    queryFn: () => api.get<Diagnostic>(`${base}/order-diagnostic?${new URLSearchParams(lookup!)}`),
  });
  const history = useQuery({
    ...options,
    queryKey: [...noteKey, pages.at(-1)],
    enabled: showHistory,
    queryFn: () => api.get<NotePage>(`${base}/support-notes${pages.length ? `?before=${pages.at(-1)}` : ""}`),
  });
  const save = useMutation({
    mutationFn: (text: string) => api.post(`${base}/support-notes`, { note: text }, { "X-Platform-Support": "1" }),
    onSuccess: async () => {
      setNote("");
      setPages([]);
      await queryClient.invalidateQueries({ queryKey: noteKey });
    },
  });
  const nextPage = history.data?.next_before;
  const events = [...(diagnostic.data?.events ?? [])].sort(
    (first, second) => asDate(second.at).getTime() - asDate(first.at).getTime(),
  );

  return (
    <div className="grid items-start gap-5 lg:grid-cols-2">
      <Card>
        <CardHeader><h2 ref={heading} tabIndex={-1} className="text-lg font-semibold">Diagnóstico de pedido</h2></CardHeader>
        <CardContent className="space-y-4">
          <form className="space-y-3" onSubmit={(event) => {
            event.preventDefault();
            const value = reference.trim();
            if (value) setLookup({ source, reference: value });
          }}>
            <label className="block text-sm font-medium">
              Origem
              <select className="mt-1 block h-10 w-full rounded-md border bg-white px-3" value={source} onChange={(event) => setSource(event.target.value as Source)}>
                <option value="fomizero">Fomizero</option>
                <option value="ifood">iFood</option>
                <option value="99food">99Food · pedidos de teste</option>
              </select>
            </label>
            <label className="block text-sm font-medium">
              {source === "fomizero" ? "ID interno do pedido" : "ID completo no marketplace"}
              <Input className="mt-1" value={reference} maxLength={64} required onChange={(event) => setReference(event.target.value)} />
            </label>
            <Button type="submit" disabled={diagnostic.isFetching}>Consultar pedido</Button>
          </form>
          {diagnostic.isFetching && <p role="status">Consultando registros…</p>}
          {diagnostic.isError && (
            <p role="alert" className="text-sm text-red-700">
              {diagnostic.error instanceof ApiError && [404, 422].includes(diagnostic.error.status)
                ? diagnostic.error.message : "Não foi possível consultar o pedido."}
            </p>
          )}
          {diagnostic.data && (
            <div className="space-y-2 text-sm">
              {diagnostic.data.food99_failure_reason && <p>{failureReasons[diagnostic.data.food99_failure_reason] ?? "Falha de processamento"}</p>}
              {diagnostic.data.status && <p><strong>Status registrado</strong> {diagnostic.data.status}</p>}
              {diagnostic.data.events.length === 0 && <p>Nenhum marco com horário registrado.</p>}
              <ul className="divide-y">
                {events.map((event, index) => (
                  <li key={index} className="py-2">
                    <div>{event.label}</div>
                    <time dateTime={event.at} className="text-slate-600">{asDate(event.at).toLocaleString("pt-BR")}</time>
                  </li>
                ))}
              </ul>
              {diagnostic.data.truncated && <p>Exibindo apenas os 25 eventos iFood mais recentes.</p>}
            </div>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Histórico de atendimento</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          {!showHistory ? <Button variant="outline" onClick={() => setShowHistory(true)}>Abrir histórico</Button> : (
            <>
              <form className="space-y-3" onSubmit={(event) => {
                event.preventDefault();
                if (note.trim() && !save.isPending) save.mutate(note.trim());
              }}>
                <label className="block text-sm font-medium">
                  Nota interna
                  <textarea
                    className="mt-1 block min-h-24 w-full rounded-md border px-3 py-2"
                    placeholder="Registre o relato do cliente e o que foi feito."
                    value={note} maxLength={2000} required disabled={save.isPending}
                    onChange={(event) => setNote(event.target.value)}
                  />
                </label>
                <Button type="submit" disabled={!note.trim() || save.isPending}>Registrar atendimento</Button>
                {save.isError && <p role="alert" className="text-sm text-red-700">
                  {save.error instanceof ApiError && save.error.status === 403
                    ? save.error.message : "Não foi possível registrar a nota."}
                </p>}
              </form>
              {history.isFetching && <p role="status">Carregando histórico…</p>}
              {history.isError && <p role="alert">Não foi possível carregar o histórico.</p>}
              {history.data?.notes.length === 0 && <p>Nenhum atendimento registrado.</p>}
              <ol className="divide-y">
                {history.data?.notes.map((item) => (
                  <li key={item.id} className="space-y-1 py-3 text-sm">
                    <div className="flex flex-wrap justify-between gap-2">
                      <strong>{item.operator_name}</strong>
                      <time dateTime={item.created_at}>{asDate(item.created_at).toLocaleString("pt-BR")}</time>
                    </div>
                    <p className="whitespace-pre-wrap break-words">{item.note}</p>
                  </li>
                ))}
              </ol>
              <div className="flex flex-wrap gap-2">
                {pages.length > 0 && <Button variant="outline" onClick={() => setPages(pages.slice(0, -1))}>Mais recentes</Button>}
                {nextPage && <Button variant="outline" onClick={() => setPages([...pages, nextPage])}>Mais antigos</Button>}
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
