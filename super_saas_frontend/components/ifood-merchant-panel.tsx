"use client";

import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { RequestErrorState } from "@/components/request-error-state";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

const endpoint = "/api/admin/store/integrations/ifood/merchants";
const field = "min-w-0 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm";
const days = [
  ["MONDAY", "Segunda-feira"], ["TUESDAY", "Terça-feira"], ["WEDNESDAY", "Quarta-feira"],
  ["THURSDAY", "Quinta-feira"], ["FRIDAY", "Sexta-feira"], ["SATURDAY", "Sábado"], ["SUNDAY", "Domingo"],
];
const labels: Record<string, string> = {
  id: "Identificador", name: "Nome", corporateName: "Razão social", address: "Endereço",
  street: "Rua", number: "Número", complement: "Complemento", district: "Bairro", city: "Cidade",
  state: "Estado ou situação", postalCode: "CEP", zipCode: "CEP", country: "País",
  operations: "Operações", available: "Disponível", validations: "Validações",
  message: "Mensagem", reopenable: "Pode reabrir", salesChannel: "Canal de vendas",
};

type Merchant = { id: string; name: string; corporateName?: string };
type Interruption = { id: string; description: string; start: string; end: string };
type Shift = { dayOfWeek: string; start: string; duration: number };
type ShiftGroup = { shifts: Shift[] };
type Hours = ShiftGroup | (Shift | ShiftGroup)[];

function Details({ value }: { value: unknown }) {
  if (Array.isArray(value)) {
    return value.length ? <ul className="space-y-2">{value.map((item, index) => <li key={index}><Details value={item} /></li>)}</ul> : "—";
  }
  if (value && typeof value === "object") {
    return <dl className="space-y-1">{Object.entries(value).map(([key, item]) => (
      <div className="break-words" key={key}>
        <dt className="inline font-medium">{labels[key] ?? key} </dt>
        <dd className={item && typeof item === "object" ? "ml-3" : "inline"}><Details value={item} /></dd>
      </div>
    ))}</dl>;
  }
  return typeof value === "boolean" ? (value ? "Sim" : "Não") : String(value ?? "—");
}

function PauseManager({ path }: { path: string }) {
  const url = path + "/interruptions";
  const pauses = useQuery({ queryKey: [url], queryFn: () => api.get<Interruption[]>(url) });
  const [notice, setNotice] = useState("");
  const action = useMutation({
    mutationFn: (data: { description: string; start: string; end: string } | string) =>
      typeof data === "string" ? api.delete(url + "/" + encodeURIComponent(data)) : api.post(url, data),
    onSuccess: async (_, data) => {
      await pauses.refetch();
      setNotice(typeof data === "string" ? "Pausa removida no iFood." : "Pausa cadastrada no iFood.");
    },
  });

  function createPause(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setNotice("");
    const form = new FormData(event.currentTarget);
    action.mutate({
      description: String(form.get("description")),
      start: new Date(String(form.get("start"))).toISOString(),
      end: new Date(String(form.get("end"))).toISOString(),
    });
  }

  return <section className="space-y-3 rounded-lg border p-4">
    <h4 className="font-semibold">Pausas da loja</h4>
    <form onSubmit={createPause} className="flex flex-wrap items-end gap-3">
      <label className="grid gap-1">Motivo<input className={field} name="description" required maxLength={255} /></label>
      <label className="grid gap-1">Início (hora local)<input className={field} name="start" type="datetime-local" required /></label>
      <label className="grid gap-1">Fim (hora local)<input className={field} name="end" type="datetime-local" required /></label>
      <Button type="submit" disabled={action.isPending}>Cadastrar pausa</Button>
    </form>
    {action.isError && <RequestErrorState error={action.error} />}
    {notice && <p role="status">{notice}</p>}
    {pauses.isPending && <p>Consultando pausas…</p>}
    {pauses.isError && <RequestErrorState error={pauses.error} />}
    {pauses.data?.length === 0 && <p>Nenhuma pausa ativa ou agendada.</p>}
    {pauses.data?.map((pause) => <div key={pause.id} className="flex flex-wrap items-center justify-between gap-2 border-t pt-2">
      <div><p className="font-medium">{pause.description}</p>
        <p>{new Date(pause.start).toLocaleString("pt-BR")} – {new Date(pause.end).toLocaleString("pt-BR")}</p>
      </div>
      <Button variant="outline" size="sm" disabled={action.isPending} onClick={() => { setNotice(""); action.mutate(pause.id); }}>
        Remover pausa
      </Button>
    </div>)}
  </section>;
}

function HoursEditor({ initial, save, pending }: { initial: Shift[]; save: (shifts: Shift[]) => void; pending: boolean }) {
  const [shifts, setShifts] = useState(initial);
  function edit(index: number, patch: Partial<Shift>) {
    setShifts((current) => current.map((shift, row) => row === index ? { ...shift, ...patch } : shift));
  }
  return <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); save(shifts); }}>
    <p>Use o horário local da loja. Ao salvar, estes intervalos substituem a programação semanal do iFood.</p>
    {shifts.map((shift, index) => {
      const [hour, minute] = shift.start.split(":").map(Number);
      const end = hour * 60 + minute + shift.duration;
      const endLabel = String(Math.floor(end / 60) % 24).padStart(2, "0") + ":" + String(end % 60).padStart(2, "0");
      return <div key={index} className="flex flex-wrap items-end gap-3 border-t pt-3">
        <label className="grid gap-1">Dia<select className={field} value={shift.dayOfWeek} onChange={(event) => edit(index, { dayOfWeek: event.target.value })}>
          {days.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <label className="grid gap-1">Abertura<input className={field} required type="time" step={1} value={shift.start}
          onChange={(event) => edit(index, { start: event.target.value.length === 5 ? event.target.value + ":00" : event.target.value })} /></label>
        <label className="grid gap-1">Duração em minutos<input className={field} required type="number" min={1} max={1440} value={shift.duration || ""}
          onChange={(event) => edit(index, { duration: Number(event.target.value) })} /></label>
        <span className="py-2">Fecha às {endLabel}{end >= 1440 && " (dia seguinte)"}</span>
        <Button type="button" variant="outline" size="sm" onClick={() => setShifts((current) => current.filter((_, row) => row !== index))}>Remover intervalo</Button>
      </div>;
    })}
    <div className="flex flex-wrap gap-2">
      <Button type="button" variant="outline" onClick={() => setShifts((current) => [...current, { dayOfWeek: "MONDAY", start: "09:00:00", duration: 60 }])}>Adicionar intervalo</Button>
      <Button type="submit" disabled={pending || !shifts.length}>Salvar horários no iFood</Button>
    </div>
  </form>;
}

function OpeningHours({ path }: { path: string }) {
  const url = path + "/opening-hours";
  const [notice, setNotice] = useState("");
  const query = useQuery({
    queryKey: [url],
    queryFn: async () => {
      const data = await api.get<Hours>(url);
      return Array.isArray(data) ? data.flatMap((item) => "shifts" in item ? item.shifts : [item]) : data.shifts;
    },
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });
  const save = useMutation({
    mutationFn: (shifts: Shift[]) => api.put(url, { shifts }),
    onSuccess: async () => {
      const result = await query.refetch();
      setNotice(result.isSuccess ? "Horários salvos e consultados no iFood." : "Horários salvos. A consulta ao iFood falhou.");
    },
  });
  return <section className="space-y-3 rounded-lg border p-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="font-semibold">Horário de funcionamento</h4>
      {query.isError && <Button variant="outline" size="sm" onClick={() => void query.refetch()}>Consultar horários</Button>}
    </div>
    {query.isPending && <p>Consultando horários…</p>}
    {query.isError && <RequestErrorState error={query.error} />}
    {query.data && <HoursEditor key={JSON.stringify(query.data)} initial={query.data} pending={save.isPending}
      save={(shifts) => { setNotice(""); save.mutate(shifts); }} />}
    {save.isError && <RequestErrorState error={save.error} />}
    {notice && <p role="status">{notice}</p>}
  </section>;
}

function MerchantStore({ path }: { path: string }) {
  const details = useQuery({ queryKey: [path], queryFn: () => api.get<unknown>(path) });
  const statusPath = path + "/status";
  const status = useQuery({ queryKey: [statusPath], queryFn: () => api.get<unknown>(statusPath), staleTime: 30_000 });
  return <div className="space-y-3">
    <div className="grid gap-3 lg:grid-cols-2">
      <section className="space-y-2 rounded-lg border p-4">
        <h4 className="font-semibold">Detalhes da loja</h4>
        {details.isPending && <p>Consultando detalhes…</p>}
        {details.isError && <RequestErrorState error={details.error} />}
        {details.isSuccess && <Details value={details.data} />}
      </section>
      <section className="space-y-2 rounded-lg border p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 className="font-semibold">Disponibilidade</h4>
          <Button variant="outline" size="sm" disabled={status.isFetching} onClick={() => void status.refetch()}>Consultar disponibilidade</Button>
        </div>
        {status.isPending && <p>Consultando disponibilidade…</p>}
        {status.isError && <RequestErrorState error={status.error} />}
        {status.isSuccess && <Details value={status.data} />}
      </section>
    </div>
    <PauseManager path={path} />
    <OpeningHours path={path} />
  </div>;
}

export function IFoodMerchantPanel({ tenantId, merchantId }: { tenantId: number; merchantId: string }) {
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState("");
  const stores = useQuery({ queryKey: ["ifood-merchants", tenantId, merchantId], enabled: open, queryFn: () => api.get<Merchant[]>(endpoint) });
  const store = stores.data?.find((item) => item.id === selected);
  return <section className="space-y-3 border-t pt-4 text-sm">
    <Button variant="outline" aria-expanded={open} onClick={() => setOpen(!open)}>Gerenciar lojas iFood</Button>
    {open && <>
      {stores.isPending && <p>Consultando lojas vinculadas…</p>}
      {stores.isError && <div className="space-y-2"><RequestErrorState error={stores.error} />
        <Button variant="outline" size="sm" onClick={() => void stores.refetch()}>Consultar novamente</Button></div>}
      {stores.data?.length === 0 && <p>O iFood não retornou nenhuma loja vinculada a este restaurante.</p>}
      {!!stores.data?.length && <label className="grid max-w-lg gap-1">
        Loja vinculada
        <select className={field} value={selected} onChange={(event) => setSelected(event.target.value)}>
          <option value="">Selecione uma loja</option>
          {stores.data.map((item) => <option key={item.id} value={item.id}>{item.name || item.corporateName || item.id}</option>)}
        </select>
      </label>}
      {store && <MerchantStore key={store.id} path={endpoint + "/" + store.id} />}
    </>}
  </section>;
}
