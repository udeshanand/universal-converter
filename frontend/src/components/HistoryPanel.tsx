"use client";

import React from "react";
import { Clock, Laptop, Server, Trash2 } from "lucide-react";
import { fmtSize } from "@/lib/files";
import { HistoryItem } from "@/lib/types";

type Props = {
  history: HistoryItem[];
  persistEnabled: boolean;
  onTogglePersist: (enabled: boolean) => void;
  onClear: () => void;
};

export function HistoryPanel({ history, persistEnabled, onTogglePersist, onClear }: Props) {
  return (
    <section aria-labelledby="history-heading" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="history-heading" className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Session History
          </h2>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Stored in memory for this tab by default. Opt in below to retain metadata for 24 hours in this browser.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 dark:text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={persistEnabled}
              onChange={(e) => onTogglePersist(e.target.checked)}
              className="rounded border-slate-300 dark:border-slate-700 text-blue-600 focus:ring-blue-500"
            />
            Remember for 24h
          </label>
          {history.length > 0 && (
            <button
              type="button"
              onClick={onClear}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
              Clear
            </button>
          )}
        </div>
      </div>

      {history.length === 0 ? (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-8 text-center text-sm text-slate-500 dark:text-slate-400">
          No conversions recorded in this session yet.
        </div>
      ) : (
        <ul className="divide-y divide-slate-200 dark:divide-slate-800 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60">
          {history.map((item) => (
            <li key={item.id} className="p-3.5 flex flex-wrap items-center justify-between gap-2 text-sm">
              <div className="min-w-0">
                <p className="font-medium text-slate-900 dark:text-slate-100 truncate">
                  {item.inputName} → {item.outputName}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400 flex items-center gap-2 mt-0.5">
                  <span className="inline-flex items-center gap-1">
                    {item.mode === "local" ? (
                      <Laptop className="w-3 h-3 text-emerald-500" aria-hidden="true" />
                    ) : (
                      <Server className="w-3 h-3 text-blue-500" aria-hidden="true" />
                    )}
                    {item.mode === "local" ? "On device" : "Server"}
                  </span>
                  <span>·</span>
                  <span>{item.action}</span>
                  <span>·</span>
                  <span>
                    {fmtSize(item.beforeBytes)} → {fmtSize(item.afterBytes)}
                  </span>
                </p>
              </div>
              <span className="inline-flex items-center gap-1 text-xs text-slate-500 dark:text-slate-400">
                <Clock className="w-3 h-3" aria-hidden="true" />
                {item.createdAt}
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
