import { startAuthentication, type PublicKeyCredentialRequestOptionsJSON } from "@simplewebauthn/browser";

import { ApiError, api } from "@/lib/api";

const ownerSession = "/api/platform/owner-session";
const headers = { "X-Platform-Support": "1" };

export async function confirmSensitiveAction<T>(execute: () => Promise<T>): Promise<T> {
  try {
    return await execute();
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 403) throw error;
    const payload = error.data as { detail?: { code?: string } } | undefined;
    if (payload?.detail?.code !== "platform_passkey_confirmation_required") throw error;
  }

  const { attempt, options } = await api.post<{ attempt: string; options: PublicKeyCredentialRequestOptionsJSON }>(
    ownerSession + "/confirm", undefined, headers,
  );
  const credential = await startAuthentication({ optionsJSON: options });
  await api.post(ownerSession + "/passkey", { attempt, credential }, headers);
  return execute();
}
