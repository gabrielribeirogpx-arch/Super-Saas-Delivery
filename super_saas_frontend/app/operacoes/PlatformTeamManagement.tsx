"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { UserRoundPlus } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";

import { confirmSensitiveAction } from "./confirmSensitiveAction";
import { operationTime, Panel } from "./Overview";

const base = "/api/platform/team";
const headers = { "X-Platform-Support": "1" };
const key = ["platform-team"];
type Role = "support" | "viewer";
type Member = { id: number; name: string; email: string; role: Role; stores: number[]; state: string };
type Action = "invited" | "access_changed" | "revoked" | "signed_in";
const roles: Record<Role, string> = { support: "Atendimento", viewer: "Consulta" };
const states: Record<string, string> = { invited: "Convite pendente", active: "Ativo", expired: "Convite expirado", revoked: "Revogado" };
const actions: Record<Action, string> = { invited: "Convite enviado", access_changed: "Permissões alteradas", revoked: "Acesso revogado", signed_in: "Acesso confirmado" };

export function PlatformTeamManagement() {
  const client = useQueryClient();
  const [after, setAfter] = useState(0);
  const [auditBefore, setAuditBefore] = useState<number | null>(null);
  const [showAudit, setShowAudit] = useState(false);
  const [form, setForm] = useState<{ mode: "invite" | "edit"; member?: Member } | null>(null);
  const [confirmation, setConfirmation] = useState<Member | null>(null);
  const [feedback, setFeedback] = useState("");
  const list = useQuery({
    retry: false, queryKey: [...key, "members", after],
    queryFn: () => api.get<{ members: Member[]; next_after: number | null }>(`${base}/members?after=${after}`),
  });
  const audit = useQuery({
    enabled: showAudit && list.isSuccess, retry: false, queryKey: [...key, "audit", auditBefore],
    queryFn: () => api.get<{ events: { id: number; name: string; action: Action; actor_id: number; created_at: string }[]; next_before: number | null }>(
      `${base}/audit${auditBefore ? `?before=${auditBefore}` : ""}`,
    ),
  });
  const revoke = useMutation({
    mutationFn: (id: number) => confirmSensitiveAction(() => api.post(`${base}/members/${id}/revoke`, undefined, headers)),
    onSuccess: () => { setConfirmation(null); setFeedback("Acesso revogado."); void client.invalidateQueries({ queryKey: key }); },
  });
  if (list.error instanceof ApiError && list.error.status === 403) return null;
  return <Panel icon={UserRoundPlus} title="Gestão de operadores">
    {list.isPending && <p role="status" className="text-sm">Carregando operadores…</p>}
    {list.isError && <p role="alert" className="text-sm text-red-700">Não foi possível carregar a equipe.</p>}
    {list.isSuccess && <>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => { setForm({ mode: "invite" }); setFeedback(""); }}>Convidar operador</Button>
        <Button variant="outline" aria-expanded={showAudit} onClick={() => { setShowAudit(!showAudit); setAuditBefore(null); }}>Auditoria da equipe</Button>
      </div>
      {feedback && <p role="status" className="mt-3 text-sm text-emerald-800">{feedback}</p>}
      {form && <MemberForm key={`${form.mode}-${form.member?.id}`} member={form.member} mode={form.mode} onClose={() => setForm(null)} onSaved={(message) => {
        setForm(null); setFeedback(message); void client.invalidateQueries({ queryKey: key });
      }} />}
      <ul className="mt-3 divide-y">
        {list.data.members.map((member) => <li key={member.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
          <div className="min-w-0 break-words">
            <p className="font-semibold">{member.name} · {states[member.state]}</p>
            <p className="text-slate-600">{member.email}</p>
            <p className="text-slate-600">{roles[member.role]} · {member.stores.length ? `Lojas ${member.stores.join(", ")}` : "Sem lojas autorizadas"}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {member.state !== "revoked" && <Button size="sm" variant="outline" onClick={() => setForm({ mode: "edit", member })}>Editar acesso</Button>}
            {member.state !== "active" && <Button size="sm" variant="outline" onClick={() => setForm({ mode: "invite", member })}>Enviar convite</Button>}
            {member.state !== "revoked" && <Button size="sm" variant="outline" onClick={() => { revoke.reset(); setConfirmation(member); }}>Revogar</Button>}
          </div>
        </li>)}
      </ul>
      {list.data.members.length === 0 && <p className="mt-3 text-sm text-slate-600">Nenhum operador convidado.</p>}
      <div className="flex gap-2">
        {after > 0 && <Button size="sm" variant="outline" onClick={() => setAfter(0)}>Primeira página</Button>}
        {list.data.next_after && <Button size="sm" variant="outline" onClick={() => setAfter(list.data.next_after!)}>Próxima página</Button>}
      </div>
      {confirmation && <div role="group" aria-label="Confirmar revogação" className="mt-3 space-y-2 rounded-lg border border-red-200 p-3">
        <p className="text-sm">Revogar o acesso de {confirmation.name} à Central?</p>
        <div className="flex flex-wrap gap-2">
          <Button variant="destructive" disabled={revoke.isPending} onClick={() => revoke.mutate(confirmation.id)}>Confirmar revogação</Button>
          <Button variant="outline" disabled={revoke.isPending} onClick={() => setConfirmation(null)}>Cancelar</Button>
        </div>
        {revoke.isError && <p role="alert" className="text-sm text-red-700">Não foi possível revogar o acesso.</p>}
      </div>}
      {showAudit && <div className="mt-4 border-t pt-3">
        <h3 className="font-semibold">Auditoria da equipe</h3>
        {audit.isPending && <p className="text-sm">Carregando auditoria…</p>}
        {audit.isError && <p role="alert" className="text-sm text-red-700">Não foi possível carregar a auditoria.</p>}
        <ul className="divide-y">{audit.data?.events.map((event) => <li className="py-2 text-sm" key={event.id}>
          <strong>{actions[event.action]}</strong> · {event.name} · {operationTime(event.created_at)}
          {event.actor_id > 0 && <span className="text-slate-600"> · Operador #{event.actor_id}</span>}
        </li>)}</ul>
        {audit.data?.events.length === 0 && <p className="text-sm text-slate-600">Nenhum evento registrado.</p>}
        {auditBefore && <Button size="sm" variant="outline" onClick={() => setAuditBefore(null)}>Mais recentes</Button>}
        {audit.data?.next_before && <Button size="sm" variant="outline" onClick={() => setAuditBefore(audit.data!.next_before)}>Mais antigos</Button>}
      </div>}
    </>}
  </Panel>;
}

function MemberForm({ mode, member, onClose, onSaved }: {
  mode: "invite" | "edit"; member?: Member; onClose: () => void; onSaved: (message: string) => void;
}) {
  const [name, setName] = useState(member?.name ?? "");
  const [email, setEmail] = useState(member?.email ?? "");
  const [role, setRole] = useState<Role>(member?.role ?? "support");
  const [stores, setStores] = useState(member?.stores.join(", ") ?? "");
  const ids = stores.trim() ? stores.split(",").map((value) => Number(value.trim())) : [];
  const valid = ids.length <= 100 && ids.every((id) => Number.isInteger(id) && id > 0 && id <= 2147483647) && (!stores.trim() || /^[\d,\s]+$/.test(stores));
  const save = useMutation({
    mutationFn: () => confirmSensitiveAction(() => mode === "edit" && member
      ? api.put(`${base}/members/${member.id}`, { role, stores: ids }, headers)
      : api.post(`${base}/members`, { name, email, role, stores: ids }, headers)),
    onSuccess: () => onSaved(mode === "invite" ? "Convite enviado por e-mail." : "Permissões atualizadas."),
  });
  return <form className="mt-4 grid gap-3 rounded-xl border bg-slate-50 p-4" onSubmit={(event) => {
    event.preventDefault(); if (valid && !save.isPending) save.mutate();
  }}>
    {mode === "invite" && <>
      <label className="text-sm font-medium">Nome<Input value={name} onChange={(event) => setName(event.target.value)} maxLength={120} required /></label>
      <label className="text-sm font-medium">E-mail<Input type="email" value={email} onChange={(event) => setEmail(event.target.value)} maxLength={254} required /></label>
    </>}
    <label className="grid gap-1 text-sm font-medium">Perfil
      <select className="h-10 rounded-md border bg-white px-3" value={role} onChange={(event) => setRole(event.target.value as Role)}>
        <option value="support">{roles.support}</option><option value="viewer">{roles.viewer}</option>
      </select>
    </label>
    <label className="text-sm font-medium">IDs das lojas autorizadas (opcional)
      <Input placeholder="Ex.: 21, 29" value={stores} onChange={(event) => setStores(event.target.value)} maxLength={1200} />
      <span className="text-xs font-normal text-slate-600">O operador pode entrar sem lojas. Informe IDs separados por vírgula para liberar a consulta aos chamados.</span>
    </label>
    <div className="flex flex-wrap gap-2">
      <Button type="submit" disabled={!valid || save.isPending}>{mode === "invite" ? "Enviar convite" : "Salvar permissões"}</Button>
      <Button type="button" variant="outline" disabled={save.isPending} onClick={onClose}>Cancelar</Button>
    </div>
    {save.error && <p role="alert" className="text-sm text-red-700">{save.error instanceof ApiError ? save.error.message : "Não foi possível salvar."}</p>}
  </form>;
}
