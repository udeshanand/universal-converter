import { PDFDocument } from "pdf-lib";

function parsePageRanges(spec: string, totalPages: number): number[] {
  if (spec.length > 500) {
    throw new Error("Page range specification is too long.");
  }
  const indices: number[] = [];
  const seen = new Set<number>();
  for (const rawPart of spec.split(",")) {
    const part = rawPart.trim();
    if (!part) continue;
    if (part.includes("-")) {
      const [a, b, ...rest] = part.split("-");
      if (rest.length > 0) throw new Error(`Invalid range "${part}".`);
      const start = parseInt(a.trim(), 10);
      const end = parseInt(b.trim(), 10);
      if (!Number.isFinite(start) || !Number.isFinite(end) || start < 1 || end > totalPages || start > end) {
        throw new Error(`Invalid page range "${part}" for ${totalPages}-page PDF.`);
      }
      for (let p = start - 1; p < end; p++) {
        if (!seen.has(p)) {
          seen.add(p);
          indices.push(p);
        }
      }
    } else {
      const pageNum = parseInt(part, 10);
      if (!Number.isFinite(pageNum) || pageNum < 1 || pageNum > totalPages) {
        throw new Error(`Page "${part}" is out of range (1–${totalPages}).`);
      }
      if (!seen.has(pageNum - 1)) {
        seen.add(pageNum - 1);
        indices.push(pageNum - 1);
      }
    }
  }
  if (indices.length === 0) {
    throw new Error("No valid pages specified.");
  }
  return indices;
}

export async function mergePdfsLocally(files: File[]): Promise<Blob> {
  if (files.length < 2) {
    throw new Error("Select at least 2 PDF files to merge.");
  }
  const merged = await PDFDocument.create();
  for (const file of files) {
    const bytes = await file.arrayBuffer();
    const doc = await PDFDocument.load(bytes, { ignoreEncryption: false });
    const copied = await merged.copyPages(doc, doc.getPageIndices());
    for (const page of copied) {
      merged.addPage(page);
    }
  }
  const outBytes = await merged.save();
  return new Blob([outBytes as unknown as BlobPart], { type: "application/pdf" });
}

export async function splitPdfLocally(file: File, pagesSpec: string): Promise<Blob> {
  const bytes = await file.arrayBuffer();
  const src = await PDFDocument.load(bytes, { ignoreEncryption: false });
  const indices = parsePageRanges(pagesSpec, src.getPageCount());
  const out = await PDFDocument.create();
  const copied = await out.copyPages(src, indices);
  for (const page of copied) {
    out.addPage(page);
  }
  const outBytes = await out.save();
  return new Blob([outBytes as unknown as BlobPart], { type: "application/pdf" });
}
