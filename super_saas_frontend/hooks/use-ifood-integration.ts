import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";
import type { AdminUser } from "@/lib/auth";
import { normalizeRole } from "@/lib/authorization";

export const integrationsPath = "/minha-loja/integracoes";
export const ifoodPath = `${integrationsPath}/ifood`;
export const ifoodEndpoint = "/api/admin/store/integrations/ifood";

export interface IFoodIntegrationStatus {
  last_event: { code: string; received_at: string } | null;
  production_available?: boolean;
  auto_accept_enabled?: boolean | null;
  connection_status?: "linked" | "expired" | "configured" | "configuration_required" | "unlinked" | null;
  environment?: "test" | "production" | null;
  merchant_id?: string | null;
  merchant_name?: string | null;
}

export function canViewIntegrations(user: AdminUser | undefined) {
  const role = normalizeRole(user?.role);
  return Boolean(user?.active && user.tenant_id && (role === "owner" || role === "admin"));
}

export function hasIFoodConnection(status?: IFoodIntegrationStatus) {
  return Boolean(status?.merchant_id && (
    status.connection_status === "linked" || status.connection_status === "configured"
  ));
}

export function useIFoodIntegration(user?: AdminUser, enabled = true) {
  const tenantId = user?.tenant_id;
  return useQuery({
    queryKey: ["tenant", tenantId, "ifood-integration", user?.id, user?.role],
    queryFn: () => api.get<IFoodIntegrationStatus>(`${ifoodEndpoint}?tenant_id=${tenantId}`),
    enabled: enabled && canViewIntegrations(user),
    retry: false,
    staleTime: 30_000,
  });
}
