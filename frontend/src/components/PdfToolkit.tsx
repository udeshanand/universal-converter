"use client";

import React, { useId, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Layers, Laptop, Minimize2, Scissors, Server, X, XCircle } from "lucide-react";
import { FileDropzone } from "./FileDropzone";
import { ApiClientError, postFormDownload } from "@/lib/api";
import { triggerDownload } from "@/lib/downloads";
import { DEFAULT_LIMITS, extractFilename, fmtSize, validateSelectionClientSide } from "@/lib/files";
import { BackendState, HistoryItem, PdfMode, Registry, StatusMessage } from "@/lib/types";

type Props = {
  registry: Registry;
  backendState: BackendState;
  onRecordHistory: (item: Omit<HistoryItem, "id" | "createdAt" | "expiresAt">) => void;
};

export function PdfToolkit({ registry, backendState, onRecordHistory }: Props) {
  const limits = registry.limits || DEFAULT_LIMITS;
  const [mode, setMode] = useState<PdfMode>("merge");
  const [files, setFiles] = useState<File[]>([]);
  const [splitPages, setSplitPages] = useState("1");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<StatusMessage | null>(null);
  const [savings, setSavings] = useState<{ before: number; after: number; name: string } | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const pagesInputId = useId();
  const isLocal = mode === "merge" || mode === "split";

  const handleSelectFiles = (incoming: File[]) => {
    if (busy) return;
    const next = mode === "merge" ? [...files, ...incoming] : [incoming[0]];
    const err = validateSelectionClientSide(next, limits, {
      minFiles: 1,
      maxFiles: mode === "merge" ? limits.max_files : 1,
      allowedExts: new Set(["pdf"]),
    });
    if (err) {
      setStatus({ type: "error", text: err });
      return;
    }
    setFiles(next);
    setStatus(null);
    setSavings(null);
  };

  const moveFile = (idx: number, delta: -1 | 1) => {
    if (busy) return;
    const target = idx + delta;
    if (target < 0 || target >= files.length) return;
    setFiles((prev) => {
      const copy = [...prev];
      [copy[idx], copy[target]] = [copy[target], copy[idx]];
      return copy;
    });
  };

  const handleCancel = () => {
    abortRef.current?.abort();
    setBusy(false);
    setStatus({ type: "info", text: "PDF operation cancelled." });
  };

  const handleRun = async () => {
    const minFiles = mode === "merge" ? 2 : 1;
    const maxFiles = mode === "merge" ? limits.max_files : 1;
    const err = validateSelectionClientSide(files, limits, {
      minFiles,
      maxFiles,
      allowedExts: new Set(["pdf"]),
    });
    if (err) {
      setStatus({ type: "error", text: err });
      return;
    }

    setBusy(true);
    setSavings(null);
    setStatus({
      type: "info",
      text: isLocal ? "Processing PDF locally in your browser…" : "Compressing PDF on server…",
    });

    const beforeBytes = files.reduce((s, f) => s + f.size, 0);

    if (mode === "merge") {
      try {
        const { mergePdfsLocally } = await import("@/features/local/localPdf");
        const blob = await mergePdfsLocally(files);
        triggerDownload(blob, "merged.pdf");
        onRecordHistory({
          action: "PDF Merge",
          mode: "local",
          inputName: `${files.length} PDFs`,
          outputName: "merged.pdf",
          beforeBytes,
          afterBytes: blob.size,
        });
        setStatus({ type: "success", text: `Merged ${files.length} PDFs locally (${fmtSize(blob.size)}).` });
      } catch (e) {
        setStatus({ type: "error", text: e instanceof Error ? e.message : "Local PDF merge failed." });
      } finally {
        setBusy(false);
      }
      return;
    }

    if (mode === "split") {
      try {
        const { splitPdfLocally } = await import("@/features/local/localPdf");
        const blob = await splitPdfLocally(files[0], splitPages);
        const outName = `${files[0].name.replace(/\.pdf$/i, "")}_split.pdf`;
        triggerDownload(blob, outName);
        onRecordHistory({
          action: `PDF Split (${splitPages})`,
          mode: "local",
          inputName: files[0].name,
          outputName: outName,
          beforeBytes,
          afterBytes: blob.size,
        });
        setStatus({ type: "success", text: `Extracted pages locally into ${outName} (${fmtSize(blob.size)}).` });
      } catch (e) {
        setStatus({ type: "error", text: e instanceof Error ? e.message : "Local PDF split failed." });
      } finally {
        setBusy(false);
      }
      return;
    }

    // Compress on server
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const fd = new FormData();
      fd.append("file", files[0]);
      const res = await postFormDownload("/api/pdf/compress", fd, controller.signal);
      const blob = await res.blob();
      const outName = extractFilename(res, `${files[0].name.replace(/\.pdf$/i, "")}_compressed.pdf`);
      triggerDownload(blob, outName);
      setSavings({ before: beforeBytes, after: blob.size, name: outName });
      onRecordHistory({
        action: "PDF Compress",
        mode: "server",
        inputName: files[0].name,
        outputName: outName,
        beforeBytes,
        afterBytes: blob.size,
      });
      setStatus({
        type: "success",
        text: `Downloaded ${outName} (${fmtSize(blob.size)}).`,
        requestId: res.headers.get("X-Request-Id") || undefined,
      });
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") {
        setStatus({ type: "info", text: "Compression cancelled." });
      } else if (e instanceof ApiClientError) {
        setStatus({ type: "error", text: e.message, requestId: e.requestId });
      } else {
        setStatus({ type: "error", text: e instanceof Error ? e.message : "Compression failed." });
      }
    } finally {
      abortRef.current = null;
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="pdf-heading" className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 id="pdf-heading" className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            PDF Toolkit
          </h2>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Merge &amp; split run locally in your browser; structural compression runs on the server.
          </p>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border ${
            isLocal
              ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
              : "bg-blue-500/10 text-blue-700 dark:text-blue-300 border-blue-500/30"
          }`}
        >
          {isLocal ? <Laptop className="w-3.5 h-3.5" aria-hidden="true" /> : <Server className="w-3.5 h-3.5" aria-hidden="true" />}
          {isLocal ? "On your device" : "Server processing"}
        </span>
      </div>

      <div className="flex flex-wrap gap-2" role="group" aria-label="PDF tool mode">
        {(
          [
            { id: "merge", label: "Merge PDFs", icon: Layers },
            { id: "split", label: "Split / Extract", icon: Scissors },
            { id: "compress", label: "Compress PDF", icon: Minimize2 },
          ] as const
        ).map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            disabled={busy}
            aria-pressed={mode === id}
            onClick={() => {
              setMode(id);
              setFiles([]);
              setStatus(null);
              setSavings(null);
            }}
            className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-sm font-medium border transition-colors focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50 ${
              mode === id
                ? "bg-blue-600 text-white border-blue-600"
                : "bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 border-slate-300 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
            }`}
          >
            <Icon className="w-4 h-4" aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>

      <FileDropzone
        accept=".pdf,application/pdf"
        multiple={mode === "merge"}
        disabled={busy}
        title={mode === "merge" ? "Drop 2 or more PDFs to merge" : "Drop a PDF file"}
        subtitle={`PDF only · max ${limits.max_file_size_mb} MB/file`}
        onFilesSelected={handleSelectFiles}
      />

      {files.length > 0 && (
        <ul className="divide-y divide-slate-200 dark:divide-slate-800 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/50">
          {files.map((f, idx) => (
            <li key={`${f.name}-${idx}`} className="p-3 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="text-sm font-medium text-slate-900 dark:text-slate-100 truncate">
                  {idx + 1}. {f.name}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400">{fmtSize(f.size)}</p>
              </div>
              <div className="flex items-center gap-1">
                {mode === "merge" && (
                  <>
                    <button
                      type="button"
                      disabled={busy || idx === 0}
                      onClick={() => moveFile(idx, -1)}
                      aria-label={`Move ${f.name} up`}
                      className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-30"
                    >
                      <ArrowUp className="w-4 h-4" aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      disabled={busy || idx === files.length - 1}
                      onClick={() => moveFile(idx, 1)}
                      aria-label={`Move ${f.name} down`}
                      className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-30"
                    >
                      <ArrowDown className="w-4 h-4" aria-hidden="true" />
                    </button>
                  </>
                )}
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setFiles((prev) => prev.filter((_, i) => i !== idx))}
                  aria-label={`Remove ${f.name}`}
                  className="p-1.5 rounded-lg text-slate-500 hover:text-rose-600 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-30"
                >
                  <X className="w-4 h-4" aria-hidden="true" />
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {mode === "split" && (
        <div className="max-w-sm">
          <label htmlFor={pagesInputId} className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
            Pages to extract (1-based, e.g. 1-3, 5)
          </label>
          <input
            id={pagesInputId}
            type="text"
            disabled={busy}
            value={splitPages}
            onChange={(e) => setSplitPages(e.target.value)}
            placeholder="1-3, 5"
            className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
          />
        </div>
      )}

      {savings && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 p-3.5 text-sm bg-slate-50 dark:bg-slate-900/50">
          <span className="font-medium">{savings.name}:</span> {fmtSize(savings.before)} → {fmtSize(savings.after)}{" "}
          {savings.after < savings.before
            ? `(${Math.round(((savings.before - savings.after) / savings.before) * 100)}% smaller)`
            : "(already optimal)"}
        </div>
      )}

      {status && (
        <div
          role="status"
          aria-live="polite"
          className={`rounded-xl px-4 py-3 text-sm border ${
            status.type === "error"
              ? "bg-rose-500/10 border-rose-500/30 text-rose-700 dark:text-rose-300"
              : status.type === "success"
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
              : "bg-blue-500/10 border-blue-500/30 text-blue-700 dark:text-blue-300"
          }`}
        >
          <p>{status.text}</p>
          {status.requestId && <p className="text-xs opacity-75 mt-0.5">Request ID: {status.requestId}</p>}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={busy || files.length === 0 || (!isLocal && backendState === "offline")}
          onClick={handleRun}
          className="px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
        >
          {busy
            ? "Processing…"
            : mode === "merge"
            ? "Merge PDFs"
            : mode === "split"
            ? "Extract Pages"
            : "Compress PDF"}
        </button>

        {busy && !isLocal && (
          <button
            type="button"
            onClick={handleCancel}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 text-sm font-medium hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <XCircle className="w-4 h-4" aria-hidden="true" />
            Cancel
          </button>
        )}
      </div>
    </section>
  );
}
