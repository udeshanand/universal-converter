"use client";

import React, { useId, useRef, useState } from "react";
import { UploadCloud } from "lucide-react";

type Props = {
  accept?: string;
  multiple?: boolean;
  disabled?: boolean;
  title: string;
  subtitle: string;
  onFilesSelected: (files: File[]) => void;
};

export function FileDropzone({
  accept,
  multiple = true,
  disabled = false,
  title,
  subtitle,
  onFilesSelected,
}: Props) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);

  const handleFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0 || disabled) return;
    onFilesSelected(Array.from(fileList));
  };

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setDragOver(true);
      }}
      onDragLeave={() => setDragOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragOver(false);
        handleFiles(e.dataTransfer.files);
      }}
      className={`rounded-2xl border-2 border-dashed p-6 sm:p-8 text-center transition-colors ${
        dragOver
          ? "border-blue-500 bg-blue-50/70 dark:bg-blue-950/30"
          : "border-slate-300 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-900/40"
      } ${disabled ? "opacity-60 pointer-events-none" : ""}`}
    >
      <input
        ref={inputRef}
        id={inputId}
        type="file"
        accept={accept}
        multiple={multiple}
        disabled={disabled}
        className="sr-only"
        onChange={(e) => {
          handleFiles(e.target.files);
          e.target.value = "";
        }}
      />
      <UploadCloud className="w-9 h-9 mx-auto mb-3 text-blue-600 dark:text-blue-400" aria-hidden="true" />
      <p className="text-sm sm:text-base font-semibold text-slate-900 dark:text-slate-100">{title}</p>
      <p className="text-xs sm:text-sm text-slate-600 dark:text-slate-400 mt-1">{subtitle}</p>
      <div className="mt-4">
        <button
          type="button"
          disabled={disabled}
          onClick={() => inputRef.current?.click()}
          className="inline-flex items-center justify-center px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-medium focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2 dark:focus:ring-offset-slate-900 disabled:opacity-50"
        >
          Choose {multiple ? "files" : "file"}
        </button>
      </div>
    </div>
  );
}
