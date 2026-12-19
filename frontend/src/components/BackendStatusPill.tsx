"use client";

import React from "react";
import { RefreshCw } from "lucide-react";
import { BackendState } from "@/lib/types";

type Props = {
  state: BackendState;
  onRetry: () => void;
};

export function BackendStatusPill({ state, onRetry }: Props) {
  const styles: Record<BackendState, string> = {
    online: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
    checking: "bg-slate-500/10 text-slate-700 dark:text-slate-300 border-slate-500/30",
    waking: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/30",
    offline: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border-rose-500/30",
  };

  const labels: Record<BackendState, string> = {
    online: "Server Ready",
    checking: "Checking Server…",
    waking: "Waking Server…",
    offline: "Server Offline (Local Tools Active)",
  };

  const dotColors: Record<BackendState, string> = {
    online: "bg-emerald-500",
    checking: "bg-slate-400 animate-pulse",
    waking: "bg-amber-500 animate-pulse",
    offline: "bg-rose-500",
  };

  return (
    <div className="flex items-center gap-2">
      <span
        role="status"
        aria-live="polite"
        className={`inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-medium border ${styles[state]}`}
      >
        <span className={`w-2 h-2 rounded-full ${dotColors[state]}`} aria-hidden="true" />
        {labels[state]}
      </span>
      {(state === "offline" || state === "waking") && (
        <button
          type="button"
          onClick={onRetry}
          aria-label="Retry server connection"
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-medium border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
        >
          <RefreshCw className="w-3 h-3" aria-hidden="true" />
          Retry
        </button>
      )}
    </div>
  );
}
