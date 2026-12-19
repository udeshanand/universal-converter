"use client";

import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { ArrowRight, Laptop, Server, X, XCircle } from "lucide-react";
import { FileDropzone } from "./FileDropzone";
import { canConvertImageLocally, convertImageLocally } from "@/features/local/localImage";
import { ApiClientError, postFormDownload } from "@/lib/api";
import { triggerDownload } from "@/lib/downloads";
import { DEFAULT_LIMITS, extractFilename, fmtSize, getExt, validateSelectionClientSide } from "@/lib/files";
import { BackendState, HistoryItem, Registry, StatusMessage } from "@/lib/types";

type Props = {
  registry: Registry;
  backendState: BackendState;
  onRecordHistory: (item: Omit<HistoryItem, "id" | "createdAt" | "expiresAt">) => void;
};

const IMAGE_EXTS = new Set(["png", "jpg", "jpeg", "webp", "bmp", "gif", "tiff", "tif", "ico", "heic", "heif", "avif"]);

function FileThumbnail({ file }: { file: File }) {
  const imgRef = useRef<HTMLImageElement>(null);
  const isPreviewable = file.type.startsWith("image/") && file.size <= 5 * 1024 * 1024;

  useEffect(() => {
    if (!isPreviewable || !imgRef.current) return;
    const url = URL.createObjectURL(file);
    imgRef.current.src = url;
    return () => {
      URL.revokeObjectURL(url);
    };
  }, [file, isPreviewable]);

  if (!isPreviewable) {
    return (
      <div className="w-10 h-10 rounded-lg bg-slate-100 dark:bg-slate-800 flex items-center justify-center text-xs font-bold uppercase text-slate-600 dark:text-slate-300 shrink-0">
        {getExt(file.name) || "?"}
      </div>
    );
  }

  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      ref={imgRef}
      alt=""
      className="w-10 h-10 rounded-lg object-cover border border-slate-200 dark:border-slate-700 shrink-0"
    />
  );
}
const LOCAL_FALLBACK_FORMATS: Record<string, { category: string; targets: string[] }> = {
  png: { category: "image", targets: ["jpg", "webp"] },
  jpg: { category: "image", targets: ["png", "webp"] },
  jpeg: { category: "image", targets: ["png", "webp"] },
  webp: { category: "image", targets: ["png", "jpg"] },
  bmp: { category: "image", targets: ["png", "jpg", "webp"] },
  gif: { category: "image", targets: ["png", "jpg", "webp"] },
};

export function ConverterWorkspace({ registry, backendState, onRecordHistory }: Props) {
  const limits = registry.limits || DEFAULT_LIMITS;
  const activeFormats = Object.keys(registry.formats).length > 0 ? registry.formats : LOCAL_FALLBACK_FORMATS;

  const [files, setFiles] = useState<File[]>([]);
  const [selectedTarget, setSelectedTarget] = useState<string>("");
  const [quality, setQuality] = useState(90);
  const [width, setWidth] = useState("");
  const [height, setHeight] = useState("");
  const [keepAspect, setKeepAspect] = useState(true);
  const [dpi, setDpi] = useState("150");
  const [mergeImagesPdf, setMergeImagesPdf] = useState(true);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<StatusMessage | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const opIdRef = useRef(0);

  const targetId = useId();
  const qualityId = useId();
  const widthId = useId();
  const heightId = useId();
  const dpiId = useId();

  const commonTargets = useMemo(() => {
    if (!files.length) return [];
    const lists = files.map((f) => activeFormats[getExt(f.name)]?.targets || []);
    if (lists.some((l) => l.length === 0)) return [];
    return lists[0].filter((t) => lists.every((l) => l.includes(t)));
  }, [files, activeFormats]);

  const target = commonTargets.includes(selectedTarget) ? selectedTarget : (commonTargets[0] ?? "");

  const srcExts = useMemo(() => files.map((f) => getExt(f.name)), [files]);
  const allImages = files.length > 0 && srcExts.every((e) => IMAGE_EXTS.has(e));
  const isLocalCapable = Boolean(
    target && canConvertImageLocally(srcExts, target) && !(mergeImagesPdf && target === "pdf")
  );
  const isImageTarget = target !== "" && (IMAGE_EXTS.has(target) || target === "pdf");

  const handleAddFiles = (incoming: File[]) => {
    if (busy) return;
    const merged = [...files, ...incoming];
    const err = validateSelectionClientSide(merged, limits);
    if (err) {
      setStatus({ type: "error", text: err });
      return;
    }
    setFiles(merged);
    setStatus(null);
  };

  const handleRemoveFile = (idx: number) => {
    if (busy) return;
    setFiles((prev) => prev.filter((_, i) => i !== idx));
    setStatus(null);
  };

  const handleCancel = () => {
    abortRef.current?.abort();
    opIdRef.current += 1;
    setBusy(false);
    setStatus({ type: "info", text: "Conversion cancelled." });
  };

  const handleConvert = async () => {
    if (!files.length || !target) return;
    const clientErr = validateSelectionClientSide(files, limits);
    if (clientErr) {
      setStatus({ type: "error", text: clientErr });
      return;
    }

    const parsedW = width ? parseInt(width, 10) : undefined;
    const parsedH = height ? parseInt(height, 10) : undefined;
    if ((width && (!parsedW || parsedW < 1)) || (height && (!parsedH || parsedH < 1))) {
      setStatus({ type: "error", text: "Width and height must be positive whole numbers." });
      return;
    }

    const opId = ++opIdRef.current;
    setBusy(true);
    setStatus({
      type: "info",
      text: isLocalCapable
        ? "Converting locally in your browser…"
        : "Uploading and converting on server…",
    });

    const beforeBytes = files.reduce((sum, f) => sum + f.size, 0);

    if (isLocalCapable) {
      try {
        let totalOutBytes = 0;
        for (const f of files) {
          if (opIdRef.current !== opId) return;
          const res = await convertImageLocally(f, target, {
            quality,
            width: parsedW,
            height: parsedH,
            keepAspect,
          });
          totalOutBytes += res.blob.size;
          triggerDownload(res.blob, res.filename);
          onRecordHistory({
            action: `${getExt(f.name).toUpperCase()} → ${target.toUpperCase()}`,
            mode: "local",
            inputName: f.name,
            outputName: res.filename,
            beforeBytes: f.size,
            afterBytes: res.blob.size,
          });
        }
        if (opIdRef.current === opId) {
          setStatus({
            type: "success",
            text: `Converted ${files.length} file(s) locally (${fmtSize(totalOutBytes)}).`,
          });
        }
      } catch (err) {
        if (opIdRef.current === opId) {
          setStatus({
            type: "error",
            text: err instanceof Error ? err.message : "Local conversion failed.",
          });
        }
      } finally {
        if (opIdRef.current === opId) setBusy(false);
      }
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const fd = new FormData();
      files.forEach((f) => fd.append("files", f));
      fd.append("target_format", target);
      fd.append("quality", String(quality));
      if (parsedW) fd.append("width", String(parsedW));
      if (parsedH) fd.append("height", String(parsedH));
      fd.append("keep_aspect", String(keepAspect));
      fd.append("dpi", dpi);
      fd.append("merge_images_pdf", String(mergeImagesPdf));

      const res = await postFormDownload("/api/convert", fd, controller.signal);
      const blob = await res.blob();
      if (opIdRef.current !== opId) return;

      const fallbackName =
        files.length === 1
          ? `${files[0].name.replace(/\.[^.]+$/, "")}.${target}`
          : `converted_${target}.zip`;
      const outName = extractFilename(res, fallbackName);
      triggerDownload(blob, outName);

      onRecordHistory({
        action: `Convert → ${target.toUpperCase()}`,
        mode: "server",
        inputName: files.length === 1 ? files[0].name : `${files.length} files`,
        outputName: outName,
        beforeBytes,
        afterBytes: blob.size,
      });

      setStatus({
        type: "success",
        text: `Downloaded ${outName} (${fmtSize(blob.size)}).`,
        requestId: res.headers.get("X-Request-Id") || undefined,
      });
    } catch (err) {
      if (opIdRef.current !== opId) return;
      if (err instanceof DOMException && err.name === "AbortError") {
        setStatus({ type: "info", text: "Conversion cancelled." });
      } else if (err instanceof ApiClientError) {
        setStatus({ type: "error", text: err.message, requestId: err.requestId });
      } else {
        setStatus({
          type: "error",
          text: err instanceof Error ? err.message : "Server conversion failed.",
        });
      }
    } finally {
      if (opIdRef.current === opId) {
        abortRef.current = null;
        setBusy(false);
      }
    }
  };

  const serverBlocked = !isLocalCapable && backendState === "offline";

  return (
    <section aria-labelledby="convert-heading" className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 id="convert-heading" className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            File &amp; Photo Converter
          </h2>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Max {limits.max_files} files · {limits.max_file_size_mb} MB/file · {limits.max_total_size_mb} MB total
          </p>
        </div>

        {files.length > 0 && target && (
          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border ${
              isLocalCapable
                ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
                : "bg-blue-500/10 text-blue-700 dark:text-blue-300 border-blue-500/30"
            }`}
          >
            {isLocalCapable ? (
              <>
                <Laptop className="w-3.5 h-3.5" aria-hidden="true" />
                On your device (No upload)
              </>
            ) : (
              <>
                <Server className="w-3.5 h-3.5" aria-hidden="true" />
                Server processing (Auto-deleted)
              </>
            )}
          </span>
        )}
      </div>

      <FileDropzone
        disabled={busy}
        title="Drop files here or choose from your device"
        subtitle="Images (PNG, JPG, WebP) convert locally; PDFs, DOCX, data &amp; audio use temporary server jobs."
        onFilesSelected={handleAddFiles}
      />

      {files.length > 0 && (
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-slate-800 dark:text-slate-200">
              Selected files ({files.length})
            </h3>
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setFiles([]);
                setStatus(null);
              }}
              className="text-xs text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 underline disabled:opacity-50"
            >
              Clear all
            </button>
          </div>

          <ul className="divide-y divide-slate-200 dark:divide-slate-800 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/50">
            {files.map((f, idx) => (
                <li key={`${f.name}-${f.size}-${idx}`} className="p-3 flex items-center justify-between gap-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <FileThumbnail file={f} />
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-slate-900 dark:text-slate-100 truncate">{f.name}</p>
                      <p className="text-xs text-slate-500 dark:text-slate-400">{fmtSize(f.size)}</p>
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleRemoveFile(idx)}
                    aria-label={`Remove ${f.name}`}
                    className="p-1.5 rounded-lg text-slate-500 hover:text-rose-600 hover:bg-slate-100 dark:hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-40"
                  >
                    <X className="w-4 h-4" aria-hidden="true" />
                  </button>
                </li>
              ))}
          </ul>
        </div>
      )}

      {files.length > 0 && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/40">
          <div>
            <label htmlFor={targetId} className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Target format
            </label>
            <select
              id={targetId}
              disabled={busy || commonTargets.length === 0}
              value={target}
              onChange={(e) => setSelectedTarget(e.target.value)}
              className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
            >
              {commonTargets.length === 0 ? (
                <option value="">No common target format</option>
              ) : (
                commonTargets.map((t) => (
                  <option key={t} value={t}>
                    {t.toUpperCase()}
                  </option>
                ))
              )}
            </select>
          </div>

          {isImageTarget && (
            <>
              <div>
                <label htmlFor={qualityId} className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Quality ({quality}%)
                </label>
                <input
                  id={qualityId}
                  type="range"
                  min={10}
                  max={100}
                  disabled={busy}
                  value={quality}
                  onChange={(e) => setQuality(Number(e.target.value))}
                  className="w-full mt-2 accent-blue-600"
                />
              </div>

              <div>
                <label htmlFor={widthId} className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Max width (px)
                </label>
                <input
                  id={widthId}
                  type="number"
                  min={1}
                  max={limits.max_image_dimension || 4096}
                  placeholder="Original"
                  disabled={busy}
                  value={width}
                  onChange={(e) => setWidth(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
                />
              </div>

              <div>
                <label htmlFor={heightId} className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                  Max height (px)
                </label>
                <input
                  id={heightId}
                  type="number"
                  min={1}
                  max={limits.max_image_dimension || 4096}
                  placeholder="Original"
                  disabled={busy}
                  value={height}
                  onChange={(e) => setHeight(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
                />
              </div>
            </>
          )}

          {srcExts.includes("pdf") && (target === "png" || target === "jpg") && (
            <div>
              <label htmlFor={dpiId} className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Render DPI (50–{limits.max_pdf_dpi || 150})
              </label>
              <input
                id={dpiId}
                type="number"
                min={50}
                max={limits.max_pdf_dpi || 150}
                disabled={busy}
                value={dpi}
                onChange={(e) => setDpi(e.target.value)}
                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
              />
            </div>
          )}

          {allImages && files.length > 1 && target === "pdf" && (
            <div className="sm:col-span-2 flex items-center">
              <label className="inline-flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={mergeImagesPdf}
                  onChange={(e) => setMergeImagesPdf(e.target.checked)}
                  className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                />
                Combine all images into a single multi-page PDF
              </label>
            </div>
          )}

          {isImageTarget && (width || height) && (
            <div className="sm:col-span-2 flex items-center">
              <label className="inline-flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={keepAspect}
                  onChange={(e) => setKeepAspect(e.target.checked)}
                  className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                />
                Preserve aspect ratio
              </label>
            </div>
          )}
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
          {status.requestId && (
            <p className="text-xs opacity-75 mt-0.5">Request ID: {status.requestId}</p>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={busy || !files.length || !target || serverBlocked}
          onClick={handleConvert}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:opacity-50"
        >
          {busy ? "Processing…" : `Convert ${files.length || ""} ${files.length === 1 ? "file" : "files"}`}
          <ArrowRight className="w-4 h-4" aria-hidden="true" />
        </button>

        {busy && !isLocalCapable && (
          <button
            type="button"
            onClick={handleCancel}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl border border-slate-300 dark:border-slate-700 text-sm font-medium hover:bg-slate-100 dark:hover:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
          >
            <XCircle className="w-4 h-4" aria-hidden="true" />
            Cancel
          </button>
        )}
      </div>
    </section>
  );
}
