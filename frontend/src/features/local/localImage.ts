const LOCAL_IMAGE_INPUTS = new Set(["png", "jpg", "jpeg", "webp", "bmp", "gif"]);
const LOCAL_IMAGE_TARGETS = new Set(["png", "jpg", "webp"]);
const MAX_LOCAL_DIMENSION = 4096;
const MAX_LOCAL_PIXELS = 16_000_000;

export function canConvertImageLocally(srcExts: string[], targetExt: string): boolean {
  const target = targetExt.toLowerCase();
  if (!LOCAL_IMAGE_TARGETS.has(target)) return false;
  return srcExts.length > 0 && srcExts.every((ext) => LOCAL_IMAGE_INPUTS.has(ext.toLowerCase()));
}

function targetMime(targetExt: string): string {
  if (targetExt === "jpg" || targetExt === "jpeg") return "image/jpeg";
  if (targetExt === "webp") return "image/webp";
  return "image/png";
}

export async function convertImageLocally(
  file: File,
  targetExt: string,
  options: {
    quality: number;
    width?: number;
    height?: number;
    keepAspect: boolean;
  }
): Promise<{ blob: Blob; filename: string }> {
  const bitmap = await createImageBitmap(file);
  try {
    const origW = bitmap.width;
    const origH = bitmap.height;
    let newW = origW;
    let newH = origH;

    if (options.width || options.height) {
      const tw = options.width;
      const th = options.height;
      if (options.keepAspect) {
        if (tw && th) {
          const scale = Math.min(tw / origW, th / origH, 1);
          newW = Math.max(1, Math.round(origW * scale));
          newH = Math.max(1, Math.round(origH * scale));
        } else if (tw) {
          newW = tw;
          newH = Math.max(1, Math.round((origH * tw) / origW));
        } else if (th) {
          newH = th;
          newW = Math.max(1, Math.round((origW * th) / origH));
        }
      } else {
        newW = tw || origW;
        newH = th || origH;
      }
    }

    if (newW > MAX_LOCAL_DIMENSION || newH > MAX_LOCAL_DIMENSION || newW * newH > MAX_LOCAL_PIXELS) {
      throw new Error(
        `Target dimensions (${newW}×${newH}) exceed the local browser limit (${MAX_LOCAL_DIMENSION}px).`
      );
    }

    const canvas = document.createElement("canvas");
    canvas.width = newW;
    canvas.height = newH;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("Canvas 2D context is unavailable.");

    if (targetExt === "jpg" || targetExt === "jpeg") {
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, newW, newH);
    }
    ctx.drawImage(bitmap, 0, 0, newW, newH);

    const mime = targetMime(targetExt);
    const quality = Math.max(0.01, Math.min(1, options.quality / 100));

    const blob = await new Promise<Blob>((resolve, reject) => {
      canvas.toBlob(
        (b) => (b ? resolve(b) : reject(new Error("Browser failed to encode image."))),
        mime,
        quality
      );
    });

    if (blob.type && blob.type !== mime) {
      throw new Error(`Your browser does not support local ${targetExt.toUpperCase()} encoding.`);
    }

    const stem = file.name.replace(/\.[^.]+$/, "") || "image";
    return { blob, filename: `${stem}.${targetExt}` };
  } finally {
    bitmap.close();
  }
}
