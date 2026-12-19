"use client";

import React, { useCallback, useEffect, useState } from "react";
import { FileText, History, Moon, Scissors, ShieldCheck, Sun } from "lucide-react";
import { BackendStatusPill } from "@/components/BackendStatusPill";
import { ConverterWorkspace } from "@/components/ConverterWorkspace";
import { HistoryPanel } from "@/components/HistoryPanel";
import { PdfToolkit } from "@/components/PdfToolkit";
import { useHistory } from "@/features/history/useHistory";
import { fetchBackendState } from "@/lib/api";
import { BackendState, Registry, ToolTab } from "@/lib/types";

const RETRY_DELAYS_MS = [2000, 4000, 8000, 12000, 15000];

export default function HomePage() {
  const [dark, setDark] = useState(true);
  const [tab, setTab] = useState<ToolTab>("convert");
  const [backendState, setBackendState] = useState<BackendState>("checking");
  const [registry, setRegistry] = useState<Registry>({ ffmpeg_available: false, formats: {} });
  const [checkNonce, setCheckNonce] = useState(0);

  const { history, persistEnabled, togglePersist, pushHistory, clearHistory } = useHistory();

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  // Sync tab with URL hash for deep-linking (L06)
  useEffect(() => {
    const hash = window.location.hash.replace("#", "");
    if (hash === "convert" || hash === "pdf" || hash === "history") {
      queueMicrotask(() => setTab(hash));
    }
  }, []);

  const selectTab = (next: ToolTab) => {
    setTab(next);
    if (typeof window !== "undefined") {
      window.history.replaceState(null, "", `#${next}`);
    }
  };

  // Bounded readiness & capability check with backoff (M28)
  useEffect(() => {
    const controller = new AbortController();
    let timerId: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;

    const probe = async () => {
      try {
        const { ready, registry: reg } = await fetchBackendState(controller.signal);
        if (controller.signal.aborted) return;
        if (reg) setRegistry(reg);
        if (ready) {
          setBackendState("online");
          return;
        }
      } catch {
        if (controller.signal.aborted) return;
      }

      if (attempt < RETRY_DELAYS_MS.length) {
        setBackendState("waking");
        const delay = RETRY_DELAYS_MS[attempt++];
        timerId = setTimeout(probe, delay);
      } else {
        setBackendState("offline");
      }
    };

    probe();

    return () => {
      controller.abort();
      if (timerId) clearTimeout(timerId);
    };
  }, [checkNonce]);

  const handleRetryBackend = useCallback(() => {
    setBackendState("checking");
    setCheckNonce((n) => n + 1);
  }, []);

  return (
    <div className="min-h-screen flex flex-col">
      <header className="sticky top-0 z-20 border-b border-slate-200 dark:border-slate-800 bg-white/85 dark:bg-[#0b1120]/85 backdrop-blur">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-blue-600 text-white flex items-center justify-center font-bold text-sm">
              UC
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-slate-900 dark:text-slate-100">
                UniConvert Studio
              </h1>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 hidden sm:block">
                Local-first image &amp; PDF tools · Ephemeral server conversion
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <BackendStatusPill state={backendState} onRetry={handleRetryBackend} />
            <button
              type="button"
              onClick={() => setDark((d) => !d)}
              aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
              className="p-2 rounded-lg border border-slate-200 dark:border-slate-800 hover:bg-slate-100 dark:hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              {dark ? <Sun className="w-4 h-4" aria-hidden="true" /> : <Moon className="w-4 h-4" aria-hidden="true" />}
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-5xl w-full mx-auto px-4 sm:px-6 py-6 sm:py-8 space-y-6">
        <nav aria-label="Tool categories">
          <div
            role="tablist"
            className="inline-flex p-1 rounded-xl bg-slate-200/70 dark:bg-slate-900 border border-slate-200 dark:border-slate-800"
          >
            {(
              [
                { id: "convert", label: "Converter", icon: FileText },
                { id: "pdf", label: "PDF Toolkit", icon: Scissors },
                { id: "history", label: `History (${history.length})`, icon: History },
              ] as const
            ).map(({ id, label, icon: Icon }) => {
              const selected = tab === id;
              return (
                <button
                  key={id}
                  role="tab"
                  type="button"
                  aria-selected={selected}
                  onClick={() => selectTab(id)}
                  className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-colors focus:outline-none focus:ring-2 focus:ring-blue-500 ${
                    selected
                      ? "bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 shadow-sm"
                      : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100"
                  }`}
                >
                  <Icon className="w-4 h-4" aria-hidden="true" />
                  {label}
                </button>
              );
            })}
          </div>
        </nav>

        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-5 sm:p-7 shadow-sm">
          {tab === "convert" && (
            <ConverterWorkspace
              registry={registry}
              backendState={backendState}
              onRecordHistory={pushHistory}
            />
          )}
          {tab === "pdf" && (
            <PdfToolkit
              registry={registry}
              backendState={backendState}
              onRecordHistory={pushHistory}
            />
          )}
          {tab === "history" && (
            <HistoryPanel
              history={history}
              persistEnabled={persistEnabled}
              onTogglePersist={togglePersist}
              onClear={clearHistory}
            />
          )}
        </div>

        <footer className="rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-100/70 dark:bg-slate-900/40 px-4 py-3 text-xs text-slate-600 dark:text-slate-400 flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5">
            <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" aria-hidden="true" />
            Images (PNG/JPG/WebP) and PDF Merge/Split run on your device. Server jobs use temporary isolated workspaces cleaned after delivery.
          </span>
          <span>Profile: {registry.profile || "local"}</span>
        </footer>
      </main>
    </div>
  );
}
