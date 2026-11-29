"use client";

import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, CalendarClock, ChevronDown, CirclePause, Plus, RefreshCw, Store } from "lucide-react";

import { RequestErrorState } from "@/components/request-error-state";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

const endpoint = "/api/admin/store/integrations/ifood/merchants";
const field = "w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-500";
const card = "min-w-0 space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5";
const sections = [
  { key: "overview", label: "Visão geral", Icon: Store },
  { key: "pauses", label: "Pausas", Icon: CirclePause },
  { key: "hours", label: "Horários", Icon: CalendarClock },
] as const;
const days = [
  ["MONDAY", "Segunda-feira"], ["TUESDAY", "Terça-feira"], ["WEDNESDAY", "Quarta-feira"],
  ["THURSDAY", "Quinta-feira"], ["FRIDAY", "Sexta-feira"], ["SATURDAY", "Sábado"], ["SUNDAY", "Domingo"],
];
const labels: Record<string, string> = {
  id: "Identificador", name: "Nome", corporateName: "Razão social", address: "Endereço",
  street: "Rua", number: "Número", complement: "Complemento", district: "Bairro", city: "Cidade",
  state: "Estado", postalCode: "CEP", zipCode: "CEP", country: "País",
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
    return <dl className="space-y-2 text-slate-700">{Object.entries(value).map(([key, item]) => (
      <div className="break-words" key={key}>
        <dt className="inline font-medium text-slate-900">{labels[key] ?? key} </dt>
        <dd className={item && typeof item === "object" ? "ml-3" : "inline"}><Details value={item} /></dd>
      </div>
    ))}</dl>;
  }
  return typeof value === "boolean" ? (value ? "Sim" : "Não") : String(value ?? "—");
}

function PauseManager({ path }: { path: string }) {
  const url = path + "/interruptions";
  const queryClient = useQueryClient();
  const queryKey = [url];
  const removedPauses = useRef(new Set<string>());
  const pauses = useQuery({
    queryKey,
    queryFn: async () => {
      const interruptions = await api.get<Interruption[]>(url);
      return interruptions.filter((pause) => !removedPauses.current.has(pause.id));
    },
  });
  const [notice, setNotice] = useState("");
  const action = useMutation({
    mutationFn: (data: { description: string; start: string; end: string } | string) =>
      typeof data === "string" ? api.delete(url + "/" + encodeURIComponent(data)) : api.post(url, data),
    onSuccess: async (_, data) => {
      if (typeof data === "string") {
        removedPauses.current.add(data);
        await queryClient.cancelQueries({ queryKey, exact: true });
        queryClient.setQueryData<Interruption[]>(queryKey, (current) =>
          current?.filter((pause) => pause.id !== data),
        );
        setNotice("Pausa removida no iFood.");
      } else {
        setNotice("Pausa cadastrada no iFood.");
      }
      await queryClient.invalidateQueries({ queryKey, exact: true });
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

  return <section className={card}>
    <h4 className="text-base font-semibold text-slate-950">Pausas no recebimento</h4>
    <form onSubmit={createPause} className="grid gap-3 rounded-xl bg-slate-50 p-3 sm:grid-cols-2 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_auto] lg:items-end">
      <label className="grid gap-1">Motivo<input className={field} name="description" required maxLength={255} /></label>
      <label className="grid gap-1">Início (hora local)<input className={field} name="start" type="datetime-local" required /></label>
      <label className="grid gap-1">Fim (hora local)<input className={field} name="end" type="datetime-local" required /></label>
      <Button type="submit" disabled={action.isPending}><Plus className="size-4" aria-hidden="true" /> Cadastrar pausa</Button>
    </form>
    {action.isError && <RequestErrorState error={action.error} />}
    {notice && <p role="status" className="rounded-lg bg-slate-100 px-3 py-2 text-slate-800">{notice}</p>}
    {pauses.isPending && <p>Consultando pausas…</p>}
    {pauses.isError && <RequestErrorState error={pauses.error} />}
    {pauses.data?.length === 0 && <p className="rounded-lg border border-dashed border-slate-200 px-4 py-5 text-slate-600">Nenhuma pausa ativa ou agendada.</p>}
    {pauses.data?.map((pause) => <div key={pause.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 p-3">
      <div><p className="font-medium">{pause.description}</p>
        <p>{new Date(pause.start).toLocaleString("pt-BR")} – {new Date(pause.end).toLocaleString("pt-BR")}</p>
      </div>
      <Button variant="outline" size="sm" disabled={action.isPending} onClick={() => { setNotice(""); action.mutate(pause.id); }}>
        Remover pausa
      </Button>
    </div>)}
  </section>;
}

type EditableShift = Omit<Shift, "duration"> & { end: string };

const secondsPerDay = 24 * 60 * 60;

function timeInSeconds(value: string) {
  const [hours, minutes, seconds = 0] = value.split(":").map(Number);
  return hours * 3600 + minutes * 60 + seconds;
}

function formatTime(seconds: number) {
  const time = seconds % secondsPerDay;
  const parts = [Math.floor(time / 3600), Math.floor(time / 60) % 60, time % 60];
  return parts.map((part) => String(part).padStart(2, "0")).join(":");
}

function HoursEditor({ initial, save, pending }: { initial: Shift[]; save: (shifts: Shift[]) => void; pending: boolean }) {
  const [shifts, setShifts] = useState<EditableShift[]>(() => initial.map(({ dayOfWeek, start, duration }) => ({
    dayOfWeek, start, end: formatTime(timeInSeconds(start) + duration * 60),
  })));
  const [validation, setValidation] = useState("");

  function edit(index: number, patch: Partial<EditableShift>) {
    setValidation("");
    setShifts((current) => current.map((shift, row) => row === index ? { ...shift, ...patch } : shift));
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const schedule = shifts.map(({ dayOfWeek, start, end }) => {
      const startSeconds = timeInSeconds(start);
      const difference = timeInSeconds(end) - startSeconds;
      const duration = (difference > 0 ? difference : difference + secondsPerDay) / 60;
      return { dayOfWeek, start: formatTime(startSeconds), duration };
    });
    if (schedule.some(({ duration }) => !Number.isInteger(duration))) {
      setValidation("Use o mesmo valor de segundos na abertura e no fechamento de cada intervalo.");
      return;
    }
    setValidation("");
    save(schedule);
  }

  return <form className="space-y-3" onSubmit={submit}>
    <p className="text-slate-600">Use o horário local da loja. Ao salvar, estes intervalos substituem a programação semanal do iFood.</p>
    {shifts.map((shift, index) => {
      const opening = timeInSeconds(shift.start);
      const closing = timeInSeconds(shift.end);
      const withSeconds = Boolean(opening % 60 || closing % 60);
      return <div key={index} className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-slate-50 p-3">
        <label className="grid gap-1">Dia<select className={field} value={shift.dayOfWeek} onChange={(event) => edit(index, { dayOfWeek: event.target.value })}>
          {days.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <label className="grid gap-1">Abertura<input className={field} required type="time" step={withSeconds ? 1 : 60}
          value={withSeconds ? shift.start : shift.start.slice(0, 5)} onChange={(event) => edit(index, { start: event.target.value })} /></label>
        <label className="grid gap-1">Fechamento<input className={field} required type="time" step={withSeconds ? 1 : 60}
          value={withSeconds ? shift.end : shift.end.slice(0, 5)} onChange={(event) => edit(index, { end: event.target.value })} /></label>
        {shift.start && shift.end && closing <= opening && <span className="py-2 text-slate-700">
          {closing === opening ? "Aberto por 24 horas" : "Fecha no dia seguinte"}
        </span>}
        <Button type="button" variant="outline" size="sm" onClick={() => {
          setValidation("");
          setShifts((current) => current.filter((_, row) => row !== index));
        }}>Remover intervalo</Button>
      </div>;
    })}
    {validation && <p role="alert" className="text-red-700">{validation}</p>}
    <div className="flex flex-wrap gap-2">
      <Button type="button" variant="outline" onClick={() => setShifts((current) => [...current, { dayOfWeek: "MONDAY", start: "09:00", end: "10:00" }])}>Adicionar intervalo</Button>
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
  return <section className={card}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="text-base font-semibold text-slate-950">Horário de funcionamento</h4>
      {query.isError && <Button variant="outline" size="sm" onClick={() => void query.refetch()}>Consultar horários</Button>}
    </div>
    {query.isPending && <p>Consultando horários…</p>}
    {query.isError && <RequestErrorState error={query.error} />}
    {query.data && <HoursEditor key={JSON.stringify(query.data)} initial={query.data} pending={save.isPending}
      save={(shifts) => { setNotice(""); save.mutate(shifts); }} />}
    {save.isError && <RequestErrorState error={save.error} />}
    {notice && <p role="status" className="rounded-lg bg-slate-100 px-3 py-2 text-slate-800">{notice}</p>}
  </section>;
}

function ExpandableDetails({ label, children }: { label: string; children: ReactNode }) {
  return <details className="group border-t border-slate-200 pt-3">
    <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded-sm font-medium text-slate-700 hover:text-slate-950 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-500 [&::-webkit-details-marker]:hidden">
      {label}
      <ChevronDown className="size-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
    </summary>
    <div className="mt-3">{children}</div>
  </details>;
}

type Availability = { available?: boolean };

function MerchantStore({ path, name }: { path: string; name: string }) {
  const [section, setSection] = useState<(typeof sections)[number]["key"]>("overview");
  const details = useQuery({ queryKey: [path], queryFn: () => api.get<unknown>(path) });
  const statusPath = path + "/status";
  const status = useQuery({ queryKey: [statusPath], queryFn: () => api.get<Availability | Availability[]>(statusPath), staleTime: 30_000 });
  const operations = Array.isArray(status.data) ? status.data : [status.data];
  const available = operations.some((operation) => operation?.available === true);
  const allUnavailable = operations.length > 0 && operations.every((operation) => operation?.available === false);
  return <div className="space-y-4">
    <nav aria-label="Operação da loja iFood" className="grid grid-cols-3 gap-1 rounded-xl border border-slate-200 bg-slate-100 p-1">
      {sections.map(({ key, label, Icon }) => <button type="button" key={key} aria-pressed={section === key}
        onClick={() => setSection(key)}
        className={`flex min-h-10 flex-wrap items-center justify-center gap-x-2 gap-y-0.5 rounded-lg px-1 py-2 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-500 sm:text-sm ${section === key ? "bg-white text-red-700 shadow-sm" : "text-slate-600 hover:bg-white/70 hover:text-slate-950"}`}>
        <Icon className="size-4" aria-hidden="true" />{label}
      </button>)}
    </nav>
    <div hidden={section !== "overview"}>
      <div className="grid items-start gap-3 lg:grid-cols-2">
        <section className={card}>
          <h4 className="text-base font-semibold text-slate-950">Detalhes da loja</h4>
          <p className="break-words font-medium text-slate-700">{name}</p>
          {details.isPending && <p>Consultando detalhes…</p>}
          {details.isError && <RequestErrorState error={details.error} />}
          {details.isSuccess && <ExpandableDetails label="Ver dados completos da loja">
            <Details value={details.data} />
          </ExpandableDetails>}
        </section>
        <section className={card}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="flex items-center gap-2 text-base font-semibold text-slate-950"><Activity className="size-4 text-red-600" aria-hidden="true" /> Disponibilidade</h4>
            <Button variant="outline" size="sm" disabled={status.isFetching} onClick={() => void status.refetch()}><RefreshCw className="size-4" aria-hidden="true" /> Consultar</Button>
          </div>
          {status.isPending && <p>Consultando disponibilidade…</p>}
          {status.isError && <RequestErrorState error={status.error} />}
          {status.isSuccess && <>
            <p role="status" className={`w-fit rounded-full px-3 py-1 text-xs font-semibold ${available ? "bg-emerald-50 text-emerald-800" : "bg-slate-100 text-slate-700"}`}>
              {available ? "Disponível no iFood" : allUnavailable ? "Indisponível no iFood" : "Disponibilidade não informada"}
            </p>
            <ExpandableDetails label="Ver detalhes da disponibilidade">
              <Details value={status.data} />
            </ExpandableDetails>
          </>}
        </section>
      </div>
    </div>
    <div hidden={section !== "pauses"}><PauseManager path={path} /></div>
    <div hidden={section !== "hours"}><OpeningHours path={path} /></div>
  </div>;
}

export function IFoodMerchantPanel({ tenantId, merchantId }: { tenantId: number; merchantId: string }) {
  const panelId = useId();
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState("");
  const stores = useQuery({ queryKey: ["ifood-merchants", tenantId, merchantId], enabled: open, queryFn: () => api.get<Merchant[]>(endpoint) });
  const store = stores.data?.find((item) => item.id === selected) ?? (stores.data?.length === 1 ? stores.data[0] : undefined);
  return <section className="overflow-hidden rounded-2xl border border-slate-200 bg-slate-50 text-sm">
    <button type="button" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen(!open)}
      className="flex w-full items-center gap-3 p-4 text-left transition-colors hover:bg-red-50/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-red-500 sm:p-5">
      <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-red-100 text-red-700">
        <Store className="size-5" aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-base font-semibold text-slate-950">Gerenciar lojas iFood</span>
        <span className="block text-slate-600">Disponibilidade, pausas e horários</span>
      </span>
      <ChevronDown className={`size-5 shrink-0 text-slate-500 transition-transform ${open ? "rotate-180" : ""}`} aria-hidden="true" />
    </button>
    <div id={panelId} hidden={!open}>
      {open && <div className="space-y-4 border-t border-slate-200 p-3 sm:p-5">
        {stores.isPending && <p role="status">Consultando lojas vinculadas…</p>}
        {stores.isError && <div className="space-y-2"><RequestErrorState error={stores.error} />
          <Button variant="outline" size="sm" onClick={() => void stores.refetch()}>Consultar novamente</Button></div>}
        {stores.data?.length === 0 && <p>O iFood não retornou nenhuma loja vinculada a este restaurante.</p>}
        {!!stores.data?.length && <label className="grid max-w-lg gap-1.5 font-medium text-slate-700">
          Loja vinculada
          <select className={field} value={store?.id ?? ""} onChange={(event) => setSelected(event.target.value)}>
            {!store && <option value="" disabled>Selecione uma loja</option>}
            {stores.data.map((item) => <option key={item.id} value={item.id}>{item.name || item.corporateName || item.id}</option>)}
          </select>
        </label>}
        {store && <MerchantStore key={store.id} path={endpoint + "/" + store.id} name={store.name || store.corporateName || store.id} />}
      </div>}
    </div>
  </section>;
}
