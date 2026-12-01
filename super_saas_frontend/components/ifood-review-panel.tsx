"use client";

import { useState, type FormEvent } from "react";
import { CalendarRange, MessageSquare, Star } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { RequestErrorState } from "@/components/request-error-state";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

const endpoint = "/api/admin/store/integrations/ifood/review";
const labels: Record<string, string> = {
  CREATED: "Recebida", NOT_REPLIED: "Aguardando resposta", REPLIED: "Respondida",
  PUBLISHED: "Publicada", DISCARDED: "Descartada",
  PUBLIC: "Pública", PRIVATE: "Privada", MERCHANT: "Restaurante", CUSTOMER: "Cliente",
};
const inputClass = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm";

type Review = {
  id: string; status: string; visibility?: string; version?: number; score?: number;
  createdAt?: string; comment?: string; text?: string;
  replies?: { id?: string; from?: string; text?: string; comment?: string }[];
};
type ReviewList = { reviews: Review[]; total?: number; pageCount?: number };
type Summary = { score?: number; totalReviewsCount?: number; validReviewsCount?: number };

function ReviewDetails({ review, scope }: { review: Review; scope: readonly unknown[] }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const client = useQueryClient();
  const path = endpoint + "/reviews/" + encodeURIComponent(review.id);
  const result = useQuery({ queryKey: [...scope, "detail", review.id], enabled: open, queryFn: () => api.get<Review>(path) });
  const reply = useMutation({
    mutationFn: () => api.post(path + "/answers", { text: text.trim() }),
    onSuccess: async () => {
      setText("");
      await client.invalidateQueries({ queryKey: scope });
    },
  });
  const value = result.data;
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (value?.status === "NOT_REPLIED" && text.trim().length >= 10 && text.trim().length <= 300) reply.mutate();
  };
  return (
    <details className="rounded-xl border border-slate-200 bg-white p-4" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer rounded text-sm font-medium text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-red-500">
        {review.score != null ? `Nota ${review.score} · ` : ""}
        {labels[review.status] ?? review.status}
        {review.visibility && ` · ${labels[review.visibility] ?? review.visibility}`}
        {review.createdAt && ` · ${new Date(review.createdAt).toLocaleDateString("pt-BR")}`}
      </summary>
      {open && <div className="mt-3 space-y-3 text-sm">
        {result.isPending && <p role="status">Carregando avaliação…</p>}
        {result.isError && <RequestErrorState error={result.error} />}
        {value && <>
          <p className="whitespace-pre-wrap break-words">{value.comment || value.text || "Avaliação sem comentário."}</p>
          <p className="text-slate-600">
            {labels[value.status] ?? value.status}
            {value.visibility && ` · ${labels[value.visibility] ?? value.visibility}`}
            {value.version != null && ` · Versão ${value.version}`}
          </p>
          {value.replies?.map((item, index) => (
            <div key={item.id ?? index} className="rounded-lg bg-slate-50 p-3">
              <p className="font-medium">{item.from ? labels[item.from] ?? item.from : "Resposta"}</p>
              <p className="whitespace-pre-wrap break-words">{item.text ?? item.comment}</p>
            </div>
          ))}
          {value.status === "NOT_REPLIED" && !reply.isSuccess && (
            <form className="space-y-2" onSubmit={submit}>
              <label htmlFor={`review-${review.id}`} className="block font-medium">Resposta do restaurante</label>
              <textarea id={`review-${review.id}`} className={inputClass} rows={3} value={text}
                minLength={10} maxLength={300} required onChange={(event) => setText(event.target.value)} />
              <p className="text-xs text-slate-600">10 a 300 caracteres · {text.length}/300</p>
              <Button size="sm" disabled={reply.isPending || text.trim().length < 10}>
                {reply.isPending ? "Enviando…" : "Enviar resposta ao iFood"}
              </Button>
            </form>
          )}
          {reply.isError && <RequestErrorState error={reply.error} />}
          {reply.isSuccess && <p role="status">Resposta enviada ao iFood.</p>}
        </>}
      </div>}
    </details>
  );
}

export function IFoodReviewPanel({ tenantId, merchantId }: { tenantId: number; merchantId: string }) {
  const [page, setPage] = useState(1);
  const [dates, setDates] = useState({ start: "", end: "" });
  const scope = ["ifood-review", tenantId, merchantId] as const;
  const result = useQuery({
    queryKey: [...scope, "list", page, dates],
    queryFn: () => {
      const params = new URLSearchParams({ page: String(page) });
      if (dates.start) params.set("date_from", dates.start);
      if (dates.end) params.set("date_to", dates.end);
      return api.get<ReviewList>(endpoint + "/reviews?" + params);
    },
  });
  const summary = useQuery({ queryKey: [...scope, "summary"], queryFn: () => api.get<Summary>(endpoint + "/summary") });
  const data = result.data;
  return (
    <div className="space-y-4">
      {summary.data?.score != null && <div className="grid gap-3 sm:grid-cols-2">
        <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <span className="grid size-10 place-items-center rounded-xl bg-amber-50 text-amber-700"><Star className="size-5" aria-hidden="true" /></span>
          <div><p className="text-xs text-slate-600">Nota da loja</p><p className="text-xl font-semibold">{summary.data.score.toLocaleString("pt-BR")}</p></div>
        </div>
        {summary.data.validReviewsCount != null && <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <span className="grid size-10 place-items-center rounded-xl bg-red-50 text-red-700"><MessageSquare className="size-5" aria-hidden="true" /></span>
          <div><p className="text-xs text-slate-600">Avaliações válidas</p><p className="text-xl font-semibold">{summary.data.validReviewsCount}</p></div>
        </div>}
      </div>}
      <form className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4" onSubmit={(event) => {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        setPage(1);
        setDates({ start: String(fields.get("start") ?? ""), end: String(fields.get("end") ?? "") });
      }}>
        <label className="text-xs">Data inicial<input name="start" type="date" className={inputClass} /></label>
        <label className="text-xs">Data final<input name="end" type="date" className={inputClass} /></label>
        <Button size="sm" variant="outline"><CalendarRange className="mr-2 size-4" aria-hidden="true" />Filtrar avaliações</Button>
      </form>
      {result.isPending && <p role="status" className="text-sm">Carregando avaliações…</p>}
      {result.isError && <RequestErrorState error={result.error} />}
      {data && <>
        {!data.reviews.length && <p role="status" className="rounded-xl border border-dashed border-slate-300 px-5 py-10 text-center text-sm text-slate-600">Nenhuma avaliação encontrada para o período.</p>}
        {data.reviews.map((review) => <ReviewDetails key={review.id} review={review} scope={scope} />)}
        {(page > 1 || (data.pageCount ?? 0) > 1) && <div className="flex flex-wrap items-center gap-2 text-sm">
          <Button size="sm" variant="outline" disabled={page === 1} onClick={() => setPage(page - 1)}>Anterior</Button>
          <span>Página {page} de {data.pageCount ?? page}{data.total != null && ` · ${data.total} avaliações`}</span>
          <Button size="sm" variant="outline" disabled={page >= (data.pageCount ?? 1)} onClick={() => setPage(page + 1)}>Próxima</Button>
        </div>}
      </>}
    </div>
  );
}
