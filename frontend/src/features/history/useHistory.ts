"use client";

import { useCallback, useEffect, useState } from "react";
import { HistoryItem } from "@/lib/types";

const STORAGE_KEY = "uniconvert_history_v2";
const PERSIST_PREF_KEY = "uniconvert_persist_history";
const TTL_MS = 24 * 60 * 60 * 1000; // 24 hours

function isValidHistoryItem(val: unknown): val is HistoryItem {
  if (!val || typeof val !== "object") return false;
  const item = val as Record<string, unknown>;
  return (
    typeof item.id === "string" &&
    typeof item.action === "string" &&
    (item.mode === "local" || item.mode === "server") &&
    typeof item.inputName === "string" &&
    typeof item.outputName === "string" &&
    typeof item.beforeBytes === "number" &&
    typeof item.afterBytes === "number" &&
    typeof item.createdAt === "string"
  );
}

export function useHistory() {
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [persistEnabled, setPersistEnabled] = useState(false);

  useEffect(() => {
    queueMicrotask(() => {
      try {
        const pref = localStorage.getItem(PERSIST_PREF_KEY) === "true";
        setPersistEnabled(pref);
        if (!pref) {
          localStorage.removeItem(STORAGE_KEY);
          return;
        }
        const raw = localStorage.getItem(STORAGE_KEY);
        if (!raw) return;
        const parsed = JSON.parse(raw);
        if (!Array.isArray(parsed)) {
          localStorage.removeItem(STORAGE_KEY);
          return;
        }
        const now = Date.now();
        const valid = parsed.filter(
          (item): item is HistoryItem =>
            isValidHistoryItem(item) && (!item.expiresAt || item.expiresAt > now)
        );
        setHistory(valid.slice(0, 20));
      } catch {
        try {
          localStorage.removeItem(STORAGE_KEY);
        } catch {
          // ignore
        }
      }
    });
  }, []);

  const pushHistory = useCallback(
    (entry: Omit<HistoryItem, "id" | "createdAt" | "expiresAt">) => {
      const item: HistoryItem = {
        ...entry,
        id: crypto.randomUUID(),
        createdAt: new Date().toLocaleTimeString(),
        expiresAt: Date.now() + TTL_MS,
      };
      setHistory((prev) => {
        const next = [item, ...prev].slice(0, 20);
        if (persistEnabled) {
          try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
          } catch {
            // ignore storage quota errors
          }
        }
        return next;
      });
    },
    [persistEnabled]
  );

  const togglePersist = useCallback(
    (enabled: boolean) => {
      setPersistEnabled(enabled);
      try {
        localStorage.setItem(PERSIST_PREF_KEY, String(enabled));
        if (enabled) {
          localStorage.setItem(STORAGE_KEY, JSON.stringify(history));
        } else {
          localStorage.removeItem(STORAGE_KEY);
        }
      } catch {
        // ignore
      }
    },
    [history]
  );

  const clearHistory = useCallback(() => {
    setHistory([]);
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore
    }
  }, []);

  return { history, persistEnabled, togglePersist, pushHistory, clearHistory };
}
