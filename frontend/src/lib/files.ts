import { RegistryLimits } from "./types";

export const DEFAULT_LIMITS: RegistryLimits = {
  max_file_size_mb: 5,
  max_total_size_mb: 8,
  max_files: 3,
  max_image_dimension: 4096,
  max_image_pixels: 4_000_000,
  max_pdf_pages: 10,
  max_pdf_dpi: 150,
};

export function getExt(name: string): string {
  const i = name.lastIndexOf(".");
  return i >= 0 ? name.slice(i + 1).toLowerCase() : "";
}

export function fmtSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function extractFilename(res: Response, fallback: string): string {
  const disp = res.headers.get("Content-Disposition");
  if (disp) {
    const m = disp.match(/filename\*?=(?:UTF-8'')?["']?([^"';]+)["']?/i);
    if (m?.[1]) {
      try {
        return decodeURIComponent(m[1]);
      } catch {
        return m[1];
      }
    }
  }
  return fallback;
}

export function validateSelectionClientSide(
  files: File[],
  limits: RegistryLimits,
  options?: { minFiles?: number; maxFiles?: number; allowedExts?: Set<string> }
): string | null {
  const minFiles = options?.minFiles ?? 1;
  const maxFiles = options?.maxFiles ?? limits.max_files;

  if (files.length < minFiles) {
    return `Please select at least ${minFiles} file(s).`;
  }
  if (files.length > maxFiles) {
    return `Too many files selected. Maximum ${maxFiles} file(s) allowed.`;
  }

  const maxFileBytes = limits.max_file_size_mb * 1024 * 1024;
  const maxTotalBytes = limits.max_total_size_mb * 1024 * 1024;
  let totalBytes = 0;

  for (const f of files) {
    if (f.size === 0) {
      return `"${f.name}" is empty (0 bytes).`;
    }
    if (f.size > maxFileBytes) {
      return `"${f.name}" (${fmtSize(f.size)}) exceeds the ${limits.max_file_size_mb} MB per-file limit.`;
    }
    totalBytes += f.size;
    if (options?.allowedExts) {
      const ext = getExt(f.name);
      if (!options.allowedExts.has(ext)) {
        return `"${f.name}" has unsupported extension .${ext || "unknown"}.`;
      }
    }
  }

  if (totalBytes > maxTotalBytes) {
    return `Total selection (${fmtSize(totalBytes)}) exceeds the ${limits.max_total_size_mb} MB batch limit.`;
  }

  return null;
}
