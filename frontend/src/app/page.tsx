"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  FileText,
  History,
  Layers,
  Minimize2,
  Moon,
  Scissors,
  ShieldCheck,
  Sparkles,
  Sun,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";

type FormatInfo = { category: string; targets: string[] };
type Registry = {
  ffmpeg_available: boolean;
  formats: Record<string, FormatInfo>;
  limits?: { max_file_size_mb: number; max_total_size_mb: number; max_files: number };
};

type HistoryItem = {
  id: string;
  action: string;
  inputName: string;
  outputName: string;
  beforeBytes: number;
  afterBytes: number;
  createdAt: string;
};

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

function getExt(name: string) {
  const i = name.lastIndexOf(".");
  return i >= 0 ? name.slice(i + 1).toLowerCase() : "";
}

function fmtSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function extractFilename(res: Response, fallback: string) {
  const disp = res.headers.get("Content-Disposition");
  if (disp) {
    const m = disp.match(/filename\*?=(?:UTF-8'')?["']?([^"';]+)["']?/i);
    if (m?.[1]) return decodeURIComponent(m[1]);
  }
  return fallback;
}

function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export default function HomePage() {
  const [dark, setDark] = useState(true);
  const [tab, setTab] = useState<"convert" | "pdf" | "history">("convert");
  const [backendStatus, setBackendStatus] = useState<"checking" | "online" | "waking">("checking");
  const [registry, setRegistry] = useState<Registry>({ ffmpeg_available: false, formats: {} });

  // Universal Converter state
  const [files, setFiles] = useState<File[]>([]);
  const [target, setTarget] = useState<string>("");
  const [quality, setQuality] = useState(90);
  const [width, setWidth] = useState("");
  const [height, setHeight] = useState("");
  const [keepAspect, setKeepAspect] = useState(true);
  const [dpi, setDpi] = useState("150");
  const [mergeImagesPdf, setMergeImagesPdf] = useState(true);
  const [busy, setBusy] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [status, setStatus] = useState<{ type: "info" | "success" | "error"; text: string } | null>(null);
  const [lastSavings, setLastSavings] = useState<{ before: number; after: number; name: string } | null>(null);

  // PDF Toolkit state
  const [pdfMode, setPdfMode] = useState<"merge" | "split" | "compress">("merge");
  const [pdfFiles, setPdfFiles] = useState<File[]>([]);
  const [splitPages, setSplitPages] = useState("1");

  // History state
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const pdfInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  useEffect(() => {
    try {
      const saved = localStorage.getItem("uniconvert_history");
      if (saved) setHistory(JSON.parse(saved));
    } catch {
      // ignore storage errors
    }
  }, []);

  const pushHistory = useCallback((item: Omit<HistoryItem, "id" | "createdAt">) => {
    setHistory((prev) => {
      const next: HistoryItem[] = [
        { ...item, id: crypto.randomUUID(), createdAt: new Date().toLocaleTimeString() },
        ...prev,
      ].slice(0, 20);
      try {
        localStorage.setItem("uniconvert_history", JSON.stringify(next));
      } catch {
        // ignore
      }
      return next;
    });
  }, []);

  // Auto wake-up ping + load formats
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      if (active) setBackendStatus((s) => (s === "checking" ? "waking" : s));
    }, 2500);

    Promise.all([
      fetch(`${API_BASE}/health`).then((r) => r.ok),
      fetch(`${API_BASE}/api/formats`).then((r) => r.json()),
    ])
      .then(([ok, fmtData]) => {
        if (!active) return;
        clearTimeout(timer);
        setBackendStatus(ok ? "online" : "waking");
        if (fmtData?.formats) setRegistry(fmtData);
      })
      .catch(() => {
        if (!active) return;
        clearTimeout(timer);
        setBackendStatus("waking");
      });

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, []);

  const commonTargets = useMemo(() => {
    if (!files.length) return [];
    const sets = files.map((f) => new Set(registry.formats[getExt(f.name)]?.targets || []));
    return [...sets[0]].filter((t) => sets.every((s) => s.has(t)));
  }, [files, registry]);

  useEffect(() => {
    if (commonTargets.length && !commonTargets.includes(target)) {
      setTarget(commonTargets[0]);
    } else if (!commonTargets.length) {
      setTarget("");
    }
  }, [commonTargets, target]);

  const allImages = useMemo(
    () => files.length > 0 && files.every((f) => registry.formats[getExt(f.name)]?.category === "image"),
    [files, registry]
  );

  const hasPdfToImage = useMemo(
    () =>
      files.some((f) => getExt(f.name) === "pdf") &&
      ["png", "jpg", "jpeg"].includes(target),
    [files, target]
  );

  const thumbs = useMemo(() => {
    return files.map((f) =>
      f.type.startsWith("image/") && f.size < 10 * 1024 * 1024 ? URL.createObjectURL(f) : null
    );
  }, [files]);

  useEffect(() => {
    return () => {
      thumbs.forEach((u) => u && URL.revokeObjectURL(u));
    };
  }, [thumbs]);

  const handleConvert = async () => {
    if (!files.length || !target) return;
    setBusy(true);
    setLastSavings(null);
    setStatus({ type: "info", text: "Converting securely on server..." });

    const totalBefore = files.reduce((acc, f) => acc + f.size, 0);
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("target_format", target);
    fd.append("quality", String(quality));
    if (width) fd.append("width", width);
    if (height) fd.append("height", height);
    fd.append("keep_aspect", String(keepAspect));
    fd.append("dpi", dpi);
    fd.append("merge_images_pdf", String(mergeImagesPdf));

    try {
      const res = await fetch(`${API_BASE}/api/convert`, { method: "POST", body: fd });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Server error (${res.status})`);
      }
      const blob = await res.blob();
      const outName = extractFilename(res, `converted.${target}`);
      triggerDownload(blob, outName);

      setLastSavings({ before: totalBefore, after: blob.size, name: outName });
      setStatus({ type: "success", text: `Downloaded ${outName}` });
      pushHistory({
        action: `Convert → .${target.toUpperCase()}`,
        inputName: files.length > 1 ? `${files.length} files` : files[0].name,
        outputName: outName,
        beforeBytes: totalBefore,
        afterBytes: blob.size,
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Conversion failed";
      setStatus({ type: "error", text: msg });
    } finally {
      setBusy(false);
    }
  };

  const handlePdfToolkit = async () => {
    if (!pdfFiles.length) return;
    setBusy(true);
    setLastSavings(null);
    setStatus({ type: "info", text: `Running PDF ${pdfMode}...` });

    const totalBefore = pdfFiles.reduce((acc, f) => acc + f.size, 0);
    const fd = new FormData();
    let endpoint = "/api/pdf/merge";
    if (pdfMode === "merge") {
      pdfFiles.forEach((f) => fd.append("files", f));
    } else if (pdfMode === "split") {
      endpoint = "/api/pdf/split";
      fd.append("file", pdfFiles[0]);
      fd.append("pages", splitPages);
    } else {
      endpoint = "/api/pdf/compress";
      fd.append("file", pdfFiles[0]);
    }

    try {
      const res = await fetch(`${API_BASE}${endpoint}`, { method: "POST", body: fd });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `Server error (${res.status})`);
      }
      const blob = await res.blob();
      const outName = extractFilename(res, `output_${pdfMode}.pdf`);
      triggerDownload(blob, outName);

      setLastSavings({ before: totalBefore, after: blob.size, name: outName });
      setStatus({ type: "success", text: `Downloaded ${outName}` });
      pushHistory({
        action: `PDF ${pdfMode.toUpperCase()}`,
        inputName: pdfFiles.length > 1 ? `${pdfFiles.length} PDFs` : pdfFiles[0].name,
        outputName: outName,
        beforeBytes: totalBefore,
        afterBytes: blob.size,
      });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "PDF operation failed";
      setStatus({ type: "error", text: msg });
    } finally {
      setBusy(false);
    }
  };

  const matrixGroups = useMemo(() => {
    const groups: Record<string, string[]> = { image: [], document: [], data: [], audio: [], video: [] };
    Object.entries(registry.formats || {}).forEach(([ext, info]) => {
      if (groups[info.category]) groups[info.category].push(ext.toUpperCase());
    });
    const labels: Record<string, string> = {
      image: "Photos & Images",
      document: "Documents",
      data: "Spreadsheets & Data",
      audio: "Audio (FFmpeg)",
      video: "Video (FFmpeg)",
    };
    return Object.entries(groups)
      .filter(([, exts]) => exts.length > 0)
      .map(([k, exts]) => ({ title: labels[k], exts }));
  }, [registry]);

  return (
    <div className="relative min-h-screen overflow-x-hidden">
      {/* Ambient gradient glow */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden">
        <div className="absolute -top-40 -left-32 h-[480px] w-[480px] rounded-full bg-indigo-500/20 blur-[120px]" />
        <div className="absolute top-1/4 -right-32 h-[420px] w-[420px] rounded-full bg-cyan-500/20 blur-[120px]" />
      </div>

      {/* Navbar */}
      <header className="sticky top-0 z-20 border-b border-slate-200/80 dark:border-slate-800/80 bg-white/75 dark:bg-[#070b16]/75 backdrop-blur-xl">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-3.5">
          <div className="flex items-center gap-3">
            <img src="/icon.svg" alt="UniConvert" className="h-9 w-9 rounded-xl shadow-md shadow-indigo-500/30" />
            <div>
              <div className="flex items-center gap-2">
                <span className="text-lg font-extrabold tracking-tight">UniConvert</span>
                <span className="rounded-full bg-indigo-500/15 px-2 py-0.5 text-[11px] font-bold text-indigo-500 dark:text-indigo-300">
                  Studio
                </span>
              </div>
              <p className="hidden text-xs text-slate-500 dark:text-slate-400 sm:block">
                Next.js + FastAPI Document &amp; Media Suite
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <span
              className={`hidden sm:inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${
                backendStatus === "online"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-500"
                  : "border-amber-500/30 bg-amber-500/10 text-amber-400"
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  backendStatus === "online" ? "bg-emerald-500" : "bg-amber-400 animate-pulse"
                }`}
              />
              {backendStatus === "online" ? "Backend Online" : "Waking Backend..."}
            </span>

            <span className="hidden md:inline-flex items-center gap-1.5 rounded-full border border-slate-200 dark:border-slate-700 px-3 py-1 text-xs font-medium text-slate-600 dark:text-slate-300">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-500" />
              Auto-Deleted
            </span>

            <button
              type="button"
              onClick={() => setDark((d) => !d)}
              className="grid h-9 w-9 place-items-center rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 hover:border-indigo-500 transition"
              aria-label="Toggle theme"
            >
              {dark ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4 text-slate-700" />}
            </button>
          </div>
        </div>
      </header>

      <main className="relative z-10 mx-auto max-w-5xl px-4 py-10 space-y-8">
        {/* Hero */}
        <section className="text-center space-y-3">
          <div className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-3.5 py-1 text-xs font-bold uppercase tracking-wider text-cyan-600 dark:text-cyan-300">
            <Sparkles className="h-3.5 w-3.5" />
            Preserves Original Layout &amp; Fonts
          </div>
          <h1 className="mx-auto max-w-2xl text-3xl font-extrabold tracking-tight sm:text-4xl">
            Convert files, photos &amp; PDFs in seconds.
          </h1>
          <p className="mx-auto max-w-xl text-sm text-slate-600 dark:text-slate-400 sm:text-base">
            PDF ↔ Word, PNG/HEIC/WEBP, CSV/Excel/JSON, Audio/Video, plus PDF Merge, Split &amp; Compress.
          </p>

          {/* Navigation Tabs */}
          <div className="pt-3 flex justify-center">
            <div className="inline-flex rounded-2xl border border-slate-200 dark:border-slate-800 bg-white/80 dark:bg-slate-900/70 p-1.5 backdrop-blur-md">
              {[
                { id: "convert", label: "Universal Converter", icon: UploadCloud },
                { id: "pdf", label: "PDF Toolkit", icon: FileText },
                { id: "history", label: `History (${history.length})`, icon: History },
              ].map((t) => {
                const Icon = t.icon;
                const active = tab === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => {
                      setTab(t.id as "convert" | "pdf" | "history");
                      setStatus(null);
                    }}
                    className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs sm:text-sm font-semibold transition ${
                      active
                        ? "bg-gradient-to-r from-indigo-500 to-cyan-500 text-white shadow-md shadow-indigo-500/25"
                        : "text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {t.label}
                  </button>
                );
              })}
            </div>
          </div>
        </section>

        {/* Main Workspace Card */}
        <section className="rounded-3xl border border-slate-200/90 dark:border-slate-800 bg-white/85 dark:bg-slate-900/75 p-6 sm:p-8 shadow-2xl shadow-slate-950/10 dark:shadow-slate-950/60 backdrop-blur-xl space-y-6">
          {tab === "convert" && (
            <>
              <div
                onClick={() => fileInputRef.current?.click()}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOver(false);
                  if (e.dataTransfer.files.length) setFiles((p) => [...p, ...Array.from(e.dataTransfer.files)]);
                }}
                className={`cursor-pointer rounded-2xl border-2 border-dashed p-10 text-center transition ${
                  dragOver
                    ? "border-cyan-400 bg-indigo-500/10 scale-[1.01]"
                    : "border-indigo-500/35 bg-slate-100/70 dark:bg-slate-800/40 hover:border-cyan-400"
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files?.length) setFiles((p) => [...p, ...Array.from(e.target.files!)]);
                    e.target.value = "";
                  }}
                />
                <div className="mx-auto mb-3 grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br from-indigo-500 to-cyan-500 text-white shadow-lg shadow-indigo-500/30">
                  <UploadCloud className="h-7 w-7" />
                </div>
                <h2 className="text-lg font-bold">Drop files or photos here</h2>
                <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
                  or <span className="font-semibold text-cyan-500 underline">browse from your device</span>
                </p>
                <div className="mt-4 flex flex-wrap justify-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                  <span className="rounded-full border border-slate-200 dark:border-slate-700 px-3 py-1">
                    Max {registry.limits?.max_file_size_mb ?? 25} MB / file
                  </span>
                  <span className="rounded-full border border-slate-200 dark:border-slate-700 px-3 py-1">
                    Up to {registry.limits?.max_files ?? 20} files
                  </span>
                  <span className="rounded-full border border-slate-200 dark:border-slate-700 px-3 py-1">
                    Batch ZIP &amp; Photo-to-PDF
                  </span>
                </div>
              </div>

              {files.length > 0 && (
                <div className="space-y-4">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-bold">Selected Files ({files.length})</h3>
                    <button
                      type="button"
                      onClick={() => {
                        setFiles([]);
                        setStatus(null);
                        setLastSavings(null);
                      }}
                      className="text-xs font-semibold text-rose-500 hover:underline"
                    >
                      Clear all
                    </button>
                  </div>

                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {files.map((f, idx) => {
                      const ext = getExt(f.name);
                      const cat = registry.formats[ext]?.category || "unsupported";
                      const thumb = thumbs[idx];
                      return (
                        <div
                          key={`${f.name}-${idx}`}
                          className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50 p-2.5"
                        >
                          <div className="flex items-center gap-3 min-w-0">
                            {thumb ? (
                              <img src={thumb} alt="" className="h-10 w-10 rounded-lg object-cover border border-slate-700" />
                            ) : (
                              <span className="rounded-lg bg-indigo-500/15 px-2.5 py-1.5 text-[11px] font-extrabold uppercase text-indigo-500 dark:text-cyan-300">
                                {ext || "?"}
                              </span>
                            )}
                            <div className="min-w-0">
                              <p className="truncate text-sm font-semibold">{f.name}</p>
                              <p className="text-xs text-slate-500 dark:text-slate-400">
                                {fmtSize(f.size)} · {cat}
                              </p>
                            </div>
                          </div>
                          <button
                            type="button"
                            onClick={() => setFiles((p) => p.filter((_, i) => i !== idx))}
                            className="p-1 text-slate-400 hover:text-rose-500"
                            aria-label="Remove file"
                          >
                            <X className="h-4 w-4" />
                          </button>
                        </div>
                      );
                    })}
                  </div>

                  {/* Target Format Picker */}
                  <div>
                    <h3 className="mb-2.5 text-sm font-bold">Convert To</h3>
                    {commonTargets.length === 0 ? (
                      <p className="text-xs text-rose-400">
                        No common output format for these files. Select files of the same category.
                      </p>
                    ) : (
                      <div className="flex flex-wrap gap-2">
                        {commonTargets.map((t) => (
                          <button
                            key={t}
                            type="button"
                            onClick={() => setTarget(t)}
                            className={`rounded-xl border px-4 py-2 text-xs font-bold uppercase transition ${
                              target === t
                                ? "border-transparent bg-gradient-to-r from-indigo-500 to-violet-500 text-white shadow-md shadow-indigo-500/30"
                                : "border-slate-200 dark:border-slate-700 bg-slate-100 dark:bg-slate-800 hover:border-indigo-400"
                            }`}
                          >
                            .{t}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Contextual Options */}
                  {(allImages || hasPdfToImage) && (
                    <div className="grid gap-4 rounded-2xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40 p-4 sm:grid-cols-2">
                      {allImages && (
                        <>
                          <div>
                            <div className="flex justify-between text-xs font-semibold mb-1.5">
                              <span>Photo Quality</span>
                              <span>{quality}%</span>
                            </div>
                            <input
                              type="range"
                              min={10}
                              max={100}
                              value={quality}
                              onChange={(e) => setQuality(Number(e.target.value))}
                              className="w-full accent-indigo-500"
                            />
                          </div>
                          <div>
                            <p className="text-xs font-semibold mb-1.5">Resize (optional px)</p>
                            <div className="flex items-center gap-2">
                              <input
                                type="number"
                                min={1}
                                placeholder="Width"
                                value={width}
                                onChange={(e) => setWidth(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs"
                              />
                              <span className="text-xs">×</span>
                              <input
                                type="number"
                                min={1}
                                placeholder="Height"
                                value={height}
                                onChange={(e) => setHeight(e.target.value)}
                                className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs"
                              />
                            </div>
                            <label className="mt-2 inline-flex items-center gap-2 text-xs">
                              <input
                                type="checkbox"
                                checked={keepAspect}
                                onChange={(e) => setKeepAspect(e.target.checked)}
                              />
                              Keep aspect ratio
                            </label>
                          </div>
                          {files.length > 1 && target === "pdf" && (
                            <label className="inline-flex items-center gap-2 text-xs font-medium sm:col-span-2">
                              <input
                                type="checkbox"
                                checked={mergeImagesPdf}
                                onChange={(e) => setMergeImagesPdf(e.target.checked)}
                              />
                              Merge all selected photos into 1 PDF
                            </label>
                          )}
                        </>
                      )}

                      {hasPdfToImage && (
                        <div>
                          <label className="block text-xs font-semibold mb-1.5">PDF Page Render DPI</label>
                          <select
                            value={dpi}
                            onChange={(e) => setDpi(e.target.value)}
                            className="w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-xs"
                          >
                            <option value="100">100 DPI (Fast)</option>
                            <option value="150">150 DPI (Balanced)</option>
                            <option value="300">300 DPI (High Res)</option>
                          </select>
                        </div>
                      )}
                    </div>
                  )}

                  <div className="flex justify-end">
                    <button
                      type="button"
                      disabled={busy || !target}
                      onClick={handleConvert}
                      className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-cyan-500 px-6 py-3 text-sm font-bold text-white shadow-lg shadow-indigo-500/30 hover:opacity-95 disabled:opacity-40 transition"
                    >
                      <span>{busy ? "Converting..." : "Convert & Download"}</span>
                      <ArrowRight className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              )}
            </>
          )}

          {tab === "pdf" && (
            <div className="space-y-5">
              <div className="grid grid-cols-3 gap-2">
                {[
                  { id: "merge", label: "Merge PDFs", icon: Layers },
                  { id: "split", label: "Split / Extract", icon: Scissors },
                  { id: "compress", label: "Compress PDF", icon: Minimize2 },
                ].map((m) => {
                  const Icon = m.icon;
                  const active = pdfMode === m.id;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => {
                        setPdfMode(m.id as "merge" | "split" | "compress");
                        setPdfFiles([]);
                        setStatus(null);
                      }}
                      className={`flex items-center justify-center gap-2 rounded-xl border p-3 text-xs sm:text-sm font-semibold transition ${
                        active
                          ? "border-indigo-500 bg-indigo-500/15 text-indigo-500 dark:text-cyan-300"
                          : "border-slate-200 dark:border-slate-800 hover:border-slate-400"
                      }`}
                    >
                      <Icon className="h-4 w-4" />
                      {m.label}
                    </button>
                  );
                })}
              </div>

              <div
                onClick={() => pdfInputRef.current?.click()}
                className="cursor-pointer rounded-2xl border-2 border-dashed border-indigo-500/35 bg-slate-100/70 dark:bg-slate-800/40 p-8 text-center hover:border-cyan-400 transition"
              >
                <input
                  ref={pdfInputRef}
                  type="file"
                  accept=".pdf,application/pdf"
                  multiple={pdfMode === "merge"}
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files?.length) {
                      const picked = Array.from(e.target.files);
                      setPdfFiles((p) => (pdfMode === "merge" ? [...p, ...picked] : [picked[0]]));
                    }
                    e.target.value = "";
                  }}
                />
                <FileText className="mx-auto mb-2 h-8 w-8 text-indigo-400" />
                <p className="text-sm font-bold">
                  {pdfMode === "merge" ? "Select 2 or more PDFs to merge" : "Select a PDF file"}
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                  {pdfFiles.length ? `${pdfFiles.length} PDF(s) selected` : "Click to browse"}
                </p>
              </div>

              {pdfFiles.length > 0 && (
                <div className="space-y-3">
                  {pdfFiles.map((f, i) => (
                    <div
                      key={`${f.name}-${i}`}
                      className="flex items-center justify-between rounded-xl border border-slate-200 dark:border-slate-800 px-3.5 py-2 text-sm"
                    >
                      <span className="truncate font-medium">
                        {i + 1}. {f.name} <span className="text-xs text-slate-400">({fmtSize(f.size)})</span>
                      </span>
                      <button
                        type="button"
                        onClick={() => setPdfFiles((p) => p.filter((_, idx) => idx !== i))}
                        className="text-slate-400 hover:text-rose-500"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    </div>
                  ))}

                  {pdfMode === "split" && (
                    <div>
                      <label className="block text-xs font-semibold mb-1">
                        Pages to Extract (e.g. <code className="text-cyan-400">1-3, 5</code>)
                      </label>
                      <input
                        type="text"
                        value={splitPages}
                        onChange={(e) => setSplitPages(e.target.value)}
                        placeholder="1-3, 5"
                        className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3.5 py-2 text-sm"
                      />
                    </div>
                  )}

                  <div className="flex justify-end">
                    <button
                      type="button"
                      disabled={busy || (pdfMode === "merge" && pdfFiles.length < 2)}
                      onClick={handlePdfToolkit}
                      className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-cyan-500 px-6 py-3 text-sm font-bold text-white shadow-lg shadow-indigo-500/30 disabled:opacity-40"
                    >
                      <span>{busy ? "Processing..." : `Run PDF ${pdfMode}`}</span>
                      <ArrowRight className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {tab === "history" && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold">Recent Conversions (Saved Locally in Browser)</h3>
                {history.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      setHistory([]);
                      localStorage.removeItem("uniconvert_history");
                    }}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-rose-500 hover:underline"
                  >
                    <Trash2 className="h-3.5 w-3.5" /> Clear
                  </button>
                )}
              </div>

              {history.length === 0 ? (
                <p className="py-8 text-center text-sm text-slate-500 dark:text-slate-400">
                  No conversions yet in this browser.
                </p>
              ) : (
                <div className="space-y-2">
                  {history.map((h) => {
                    const diffPct =
                      h.beforeBytes > 0 ? Math.round(((h.afterBytes - h.beforeBytes) / h.beforeBytes) * 100) : 0;
                    return (
                      <div
                        key={h.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40 px-4 py-3 text-xs"
                      >
                        <div>
                          <p className="font-bold text-sm">{h.outputName}</p>
                          <p className="text-slate-500 dark:text-slate-400">
                            {h.action} · from {h.inputName}
                          </p>
                        </div>
                        <div className="text-right">
                          <p className="font-semibold">
                            {fmtSize(h.beforeBytes)} → {fmtSize(h.afterBytes)}{" "}
                            {diffPct < 0 && <span className="text-emerald-500">({diffPct}%)</span>}
                          </p>
                          <p className="inline-flex items-center gap-1 text-slate-400">
                            <Clock className="h-3 w-3" /> {h.createdAt}
                          </p>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* Status & Before/After Savings */}
          {status && (
            <div
              className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-4 py-3 text-sm font-medium ${
                status.type === "success"
                  ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-600 dark:text-emerald-300"
                  : status.type === "error"
                  ? "border-rose-500/35 bg-rose-500/10 text-rose-600 dark:text-rose-300"
                  : "border-indigo-500/35 bg-indigo-500/10 text-indigo-600 dark:text-indigo-300"
              }`}
            >
              <span className="inline-flex items-center gap-2">
                {status.type === "success" && <CheckCircle2 className="h-4 w-4" />}
                {status.text}
              </span>
              {lastSavings && (
                <span className="text-xs font-bold">
                  {fmtSize(lastSavings.before)} → {fmtSize(lastSavings.after)}
                  {lastSavings.after < lastSavings.before &&
                    ` (${Math.round(((lastSavings.after - lastSavings.before) / lastSavings.before) * 100)}%)`}
                </span>
              )}
            </div>
          )}
        </section>

        {/* Supported Formats Bento Grid */}
        <section className="rounded-3xl border border-slate-200 dark:border-slate-800 bg-white/80 dark:bg-slate-900/65 p-6 backdrop-blur-xl">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-sm font-bold">Supported Formats</h3>
            <span className="text-xs text-slate-500 dark:text-slate-400">Auto-detected on upload</span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {matrixGroups.map((g) => (
              <div
                key={g.title}
                className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40 p-4"
              >
                <h4 className="mb-1.5 text-xs font-bold uppercase tracking-wider text-cyan-600 dark:text-cyan-400">
                  {g.title}
                </h4>
                <p className="text-xs leading-relaxed text-slate-600 dark:text-slate-400">{g.exts.join(", ")}</p>
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
