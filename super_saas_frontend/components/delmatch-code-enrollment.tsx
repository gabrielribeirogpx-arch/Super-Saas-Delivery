"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

const endpoint = "/api/admin/delmatch/enrollment";
type Status = { saved: boolean; revision: string };

export function DelMatchCodeEnrollment({ owner }: { owner: boolean }) {
  const [status, setStatus] = useState<Status>();
  const [loading, setLoading] = useState(owner);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const saving = useRef(false);

  useEffect(() => {
    if (!owner) return;
    let active = true;
    void api.get<Status>(endpoint).then(
      (result) => { if (active) setStatus(result); },
      () => { if (active) setStatus(undefined); },
    ).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [owner]);

  async function mutate(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    if (!status || saving.current) return;
    const code = input.current?.value ?? "";
    if (input.current) input.current.value = "";
    saving.current = true;
    setBusy(true);
    setFailed(false);
    const headers = { "If-Match": `"${status.revision}"` };
    try {
      setStatus(await (event
        ? api.put<Status>(endpoint, { code }, headers)
        : api.delete<Status>(endpoint, headers)));
    } catch {
      setFailed(true);
      setStatus(await api.get<Status>(endpoint).catch(() => undefined));
    } finally {
      saving.current = false;
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="del-match-connection-title" className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5">
      <h1 id="del-match-connection-title" className="text-lg font-semibold text-slate-950">Conectar Del Match</h1>
      <p className="text-sm text-slate-700">Peça o código de produção da sua unidade por chamado à Del Match ou ao franqueado da sua cidade. Cole o código apenas neste painel.</p>
      <p className="text-sm text-slate-700">O envio em produção está indisponível. Salvar, trocar ou remover o código não autoriza nem solicita uma entrega.</p>
      <p role="status" className="text-sm font-medium">
        {loading ? "Consultando cadastro…" : status?.saved ? "Código salvo, aguardando validação"
          : status ? "Nenhum código cadastrado" : "Cadastro indisponível"}
      </p>
      {failed && <p role="alert" className="text-sm">Não foi possível concluir. Confira o estado e tente novamente.</p>}
      {owner && status && (
        <form onSubmit={mutate} autoComplete="off" className="space-y-3">
          <label htmlFor="del-match-code" className="block text-sm font-medium">Código da Del Match</label>
          <input ref={input} id="del-match-code" type="password" autoComplete="new-password"
            required maxLength={2048} spellCheck={false} className="block w-full rounded-md border px-3 py-2" />
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={busy}>{status.saved ? "Trocar código" : "Salvar código"}</Button>
            {status.saved && <Button type="button" variant="outline" disabled={busy}
              onClick={() => { void mutate(); }}>Remover código</Button>}
          </div>
        </form>
      )}
    </section>
  );
}
