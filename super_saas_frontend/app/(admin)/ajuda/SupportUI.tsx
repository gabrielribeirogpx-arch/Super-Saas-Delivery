"use client";

import { Check, X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";

export function Skeleton({ label }: { label: string }) {
  return <div role="status" className="space-y-3 py-3">
    <span className="sr-only">{label}</span>
    {[1, 2, 3].map((row) => <div key={row} aria-hidden="true" className="flex gap-3 rounded-xl border border-slate-100 p-3 motion-safe:animate-pulse">
      <div className="size-9 rounded-lg bg-slate-100" />
      <div className="flex-1 space-y-2 py-1"><div className="h-2.5 w-2/3 rounded bg-slate-200" /><div className="h-2 w-1/3 rounded bg-slate-100" /></div>
    </div>)}
  </div>;
}

export function IconAction({ label, children, onClick, disabled }: { label: string; children: ReactNode; onClick: () => void; disabled?: boolean }) {
  return <span className="group relative inline-flex">
    <button type="button" aria-label={label} onClick={onClick} disabled={disabled}
      className="grid size-10 place-items-center rounded-xl border border-slate-200 bg-white text-slate-700 hover:bg-slate-100 focus-visible:outline-red-600 disabled:opacity-50">{children}</button>
    <span aria-hidden="true" className="pointer-events-none absolute right-0 top-full z-20 mt-2 hidden whitespace-nowrap rounded bg-slate-900 px-2 py-1 text-xs text-white group-hover:block group-focus-within:block">{label}</span>
  </span>;
}

export function SupportModal({ children, onClose, busy }: { children: ReactNode; onClose: () => void; busy: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => { if (element?.open) element.close(); };
  }, []);
  return <dialog ref={dialog} aria-labelledby="support-form-title"
    onCancel={(event) => { event.preventDefault(); if (!busy) { dialog.current?.close(); onClose(); } }}
    className="fixed inset-0 m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white p-0 shadow-2xl backdrop:bg-slate-950/50">
    <header className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
      <h2 id="support-form-title" className="text-lg font-semibold">Novo chamado</h2>
      <IconAction label="Fechar formulário" disabled={busy} onClick={() => { dialog.current?.close(); onClose(); }}>
        <X className="size-5" aria-hidden="true" />
      </IconAction>
    </header>
    {children}
  </dialog>;
}

export function SupportToast({ message, dismiss }: { message: string; dismiss: () => void }) {
  useEffect(() => {
    const timeout = window.setTimeout(dismiss, 5000);
    return () => window.clearTimeout(timeout);
  }, [message, dismiss]);
  return <div role="status" className="fixed inset-x-4 bottom-24 z-50 mx-auto flex max-w-sm items-center gap-3 rounded-xl border border-emerald-100 bg-white p-3 text-sm font-medium shadow-xl sm:left-auto sm:right-8 lg:bottom-8">
    <span className="grid size-8 shrink-0 place-items-center rounded-full bg-emerald-100 text-emerald-800"><Check className="size-4" aria-hidden="true" /></span>
    <span className="flex-1">{message}</span>
    <button type="button" aria-label="Dispensar confirmação" onClick={dismiss} className="grid size-8 place-items-center rounded-lg hover:bg-slate-100"><X className="size-4" aria-hidden="true" /></button>
  </div>;
}
