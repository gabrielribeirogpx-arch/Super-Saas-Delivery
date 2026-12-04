"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";

import { confirmSensitiveAction } from "./confirmSensitiveAction";

const messages: Record<string, string> = {
  accepted: "E-mail aceito para envio. Peça ao usuário para conferir a caixa de entrada e o spam.",
  cooldown: "Já houve uma solicitação recente. Aguarde um minuto antes de tentar novamente.",
  unavailable: "O serviço de recuperação está temporariamente indisponível.",
};

export function UserRecovery({ storeId, userId, email }: { storeId: number; userId: number; email: string }) {
  const [confirming, setConfirming] = useState(false);
  const client = useQueryClient();
  const recovery = useMutation({
    mutationFn: () => confirmSensitiveAction(() => api.post<{ delivery: string }>(
      `/api/platform/operations/stores/${storeId}/users/${userId}/recovery`,
      undefined,
      { "X-Platform-Support": "1" },
    )),
    onSuccess: () => {
      setConfirming(false);
      return client.invalidateQueries({ queryKey: ["platform-operations", "support-notes", storeId] });
    },
  });

  return (
    <div className="mt-2 space-y-2">
      {confirming ? (
        <>
          <p>Enviar o link de recuperação para <strong>{email}</strong>?</p>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={recovery.isPending} onClick={() => recovery.mutate()}>
              {recovery.isPending ? "Solicitando…" : "Confirmar envio"}
            </Button>
            <Button size="sm" variant="outline" disabled={recovery.isPending} onClick={() => setConfirming(false)}>
              Cancelar
            </Button>
          </div>
        </>
      ) : (
        <Button size="sm" variant="outline" disabled={recovery.isPending} onClick={() => {
          recovery.reset();
          setConfirming(true);
        }}>
          Enviar recuperação de acesso
        </Button>
      )}
      {recovery.data && (
        <p role="status">{messages[recovery.data.delivery] ?? "O provedor não confirmou o envio do e-mail."}</p>
      )}
      {recovery.isError && (
        <p role="alert" className="text-red-700">
          {recovery.error instanceof ApiError && [403, 404].includes(recovery.error.status)
            ? recovery.error.message : "Não foi possível confirmar a solicitação."}
        </p>
      )}
    </div>
  );
}
