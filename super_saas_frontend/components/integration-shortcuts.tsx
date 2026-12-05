"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { canViewIntegrations, hasIFoodConnection, ifoodPath, useIFoodIntegration } from "@/hooks/use-ifood-integration";
import { useSession } from "@/hooks/use-session";
import { cn } from "@/lib/utils";

export function IntegrationShortcuts({ enabled = true, onNavigate }: { enabled?: boolean; onNavigate?: () => void }) {
  const { data: user } = useSession();
  const integration = useIFoodIntegration(user, enabled);
  const pathname = usePathname();
  if (!enabled || !canViewIntegrations(user) || !integration.isSuccess || !hasIFoodConnection(integration.data)) return null;
  const active = pathname === ifoodPath;

  return (
    <section aria-label="Integrações da loja" className="border-t border-slate-200/80 pt-3">
      <h3 className="px-3 text-xs font-semibold text-slate-500">Integrações da loja</h3>
      <Link href={ifoodPath} aria-current={active ? "page" : undefined} onClick={onNavigate}
        className={cn("mt-1 flex min-h-11 items-center gap-2 rounded-lg px-3 text-sm font-medium",
          active ? "bg-brand-50 text-brand-700" : "text-slate-700 hover:bg-slate-50")}>
        <img src="/brand/ifood.svg" alt="" width={22} height={16} className="w-[22px] object-contain" />
        iFood
      </Link>
    </section>
  );
}
