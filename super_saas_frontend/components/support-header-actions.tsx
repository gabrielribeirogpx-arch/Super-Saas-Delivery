"use client";

import { useQuery } from "@tanstack/react-query";
import { Bell, LifeBuoy } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import type { AdminUser } from "@/lib/auth";

export const supportNotificationsKey = ["merchant-support", "notifications"];

type Notifications = {
  notifications: { case_id: number; subject: string; created_at: string }[];
  has_more: boolean;
};

export function SupportHeaderActions({ user }: { user: Pick<AdminUser, "id" | "tenant_id"> }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const feed = useQuery({
    queryKey: [...supportNotificationsKey, user.tenant_id, user.id],
    queryFn: () => api.get<Notifications>("/api/admin/support/notifications"),
    staleTime: 30_000,
    gcTime: 0,
    retry: false,
  });

  useEffect(() => {
    if (!open) return;
    function closeOutside(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    }
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [open]);

  const count = feed.data?.notifications.length ?? 0;
  const badge = feed.data?.has_more ? "20+" : count.toString();

  return (
    <div className="flex shrink-0 items-center gap-2">
      <Link href="/ajuda" aria-label="Ajuda"
        className="inline-flex h-11 items-center justify-center gap-2 rounded-xl border border-slate-200 bg-white px-3 text-sm font-semibold text-slate-700 hover:bg-slate-50">
        <LifeBuoy className="size-5" aria-hidden="true" />
        <span className="hidden sm:inline">Ajuda</span>
      </Link>
      <div className="relative" ref={root}>
        <button ref={button} type="button" aria-expanded={open}
          aria-label={count ? `Notificações de suporte, ${badge} não lidas` : "Notificações de suporte"}
          className="relative grid size-11 place-items-center rounded-xl border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
          onClick={() => {
            if (!open) void feed.refetch();
            setOpen(!open);
          }}>
          <Bell className="size-5" aria-hidden="true" />
          {count > 0 && <span aria-hidden="true" className="absolute -right-1 -top-1 rounded-full bg-red-600 px-1.5 text-[11px] font-semibold leading-5 text-white">{badge}</span>}
        </button>
        {open && (
          <section aria-label="Respostas do suporte"
            className="absolute -right-12 top-full z-30 mt-2 w-[min(20rem,calc(100vw-2rem))] rounded-xl border border-slate-200 bg-white p-3 text-sm shadow-lg lg:right-0">
            <h2 className="font-semibold text-slate-900">Notificações</h2>
            {feed.isFetching && !feed.data && <p role="status" className="mt-2 text-slate-600">Carregando…</p>}
            {feed.isError && <p role="alert" className="mt-2 text-slate-600">Não foi possível atualizar as notificações.</p>}
            {!feed.isError && feed.data && count === 0 && <p className="mt-2 text-slate-600">Nenhuma resposta nova do suporte.</p>}
            {count > 0 && (
              <ul className="mt-2 max-h-[50dvh] divide-y overflow-y-auto">
                {feed.data?.notifications.map((notification) => (
                  <li key={notification.case_id}>
                    <Link href={`/ajuda?chamado=${notification.case_id}`} onClick={() => setOpen(false)}
                      className="block break-words rounded-lg px-2 py-2 hover:bg-slate-50">
                      <span className="block font-medium">#{notification.case_id} · {notification.subject}</span>
                      <span className="text-xs text-slate-600">Nova resposta do suporte</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </div>
    </div>
  );
}
