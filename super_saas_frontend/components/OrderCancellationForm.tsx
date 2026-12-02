"use client";

import { useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";

export function OrderCancellationForm({
  reasons, refusal, pending, loading, error, notice, onConfirm, onClose,
}: {
  reasons: ReadonlyArray<{ code: string; description: string }>;
  refusal: boolean;
  pending: boolean;
  loading?: boolean;
  error?: string;
  notice?: ReactNode;
  onConfirm: (reason: string) => void;
  onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  const valid = reasons.some(({ code }) => code === reason);
  return (
    <form className="space-y-2 rounded-lg border border-red-100 p-3" onSubmit={(event) => {
      event.preventDefault();
      if (valid && !pending && !loading) onConfirm(reason);
    }}>
      {notice}
      {reasons.length > 0 && (
        <label className="block text-sm font-medium">
          Motivo
          <select required value={reason} onChange={(event) => setReason(event.target.value)}
            disabled={pending || loading} className="mt-1 block w-full rounded-md border border-slate-300 bg-white p-2">
            <option value="">Selecione um motivo</option>
            {reasons.map(({ code, description }) => <option key={code} value={code}>{description}</option>)}
          </select>
        </label>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" disabled={pending} onClick={onClose}>Voltar</Button>
        {reasons.length > 0 && <Button type="submit" variant="destructive" disabled={!valid || pending || loading}>
          {pending ? "Enviando…" : refusal ? "Confirmar recusa" : "Confirmar cancelamento"}
        </Button>}
      </div>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    </form>
  );
}
