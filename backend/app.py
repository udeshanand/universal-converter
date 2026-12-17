import gc
import os
import re
import shutil
import tempfile
import time
import zipfile
from collections import defaultdict, deque
from pathlib import Path
from typing import Deque, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from converters import (
    FORMAT_REGISTRY,
    IMAGE_EXTENSIONS,
    convert_file,
    convert_multiple_images_to_pdf,
)

BASE_DIR = Path(__file__).resolve().parent
_CANDIDATE_OUT = BASE_DIR.parent / "frontend" / "out"
_CANDIDATE_ROOT = BASE_DIR.parent / "frontend"
FRONTEND_DIR = _CANDIDATE_OUT if (_CANDIDATE_OUT / "index.html").exists() else (
    _CANDIDATE_ROOT if (_CANDIDATE_ROOT / "index.html").exists() else None
)

app = FastAPI(title="Universal File & Photo Converter API", version="1.0.0")

allowed_origins_raw = os.getenv("ALLOWED_ORIGINS", "*")
allowed_origins = [o.strip().rstrip("/") for o in allowed_origins_raw.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "25"))
MAX_TOTAL_SIZE_MB = int(os.getenv("MAX_TOTAL_SIZE_MB", "50"))
MAX_FILES_PER_REQUEST = int(os.getenv("MAX_FILES_PER_REQUEST", "20"))
RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "30"))
CHUNK_SIZE = 1024 * 1024  # 1 MB

_rate_buckets: Dict[str, Deque[float]] = defaultdict(deque)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


def _check_rate_limit(request: Request) -> None:
    forwarded = request.headers.get("x-forwarded-for", "")
    client_ip = (forwarded.split(",")[0].strip() if forwarded else None) or (
        request.client.host if request.client else "unknown"
    )
    now = time.monotonic()
    bucket = _rate_buckets[client_ip]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_PER_MIN:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded ({RATE_LIMIT_PER_MIN} requests/minute). Please wait a moment.",
        )
    bucket.append(now)


def _sanitize_filename(raw_name: Optional[str], idx: int) -> str:
    base = Path(raw_name or f"file_{idx}").name
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", Path(base).stem)[:100] or f"file_{idx}"
    ext = re.sub(r"[^A-Za-z0-9]", "", Path(base).suffix.lower().lstrip("."))[:12]
    return f"{stem}.{ext}" if ext else stem


def _cleanup_dir(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
    gc.collect()


@app.get("/health")
async def health():
    return {"status": "ok"}


if FRONTEND_DIR is None:
    @app.api_route("/", methods=["GET", "HEAD"])
    async def root():
        return JSONResponse({"service": "uniconvert-api", "status": "ok", "docs": "/docs"})


@app.get("/api/formats")
async def get_formats():
    return {
        **FORMAT_REGISTRY,
        "limits": {
            "max_file_size_mb": MAX_FILE_SIZE_MB,
            "max_total_size_mb": MAX_TOTAL_SIZE_MB,
            "max_files": MAX_FILES_PER_REQUEST,
        },
    }


@app.post("/api/convert")
async def convert_endpoint(
    request: Request,
    files: List[UploadFile] = File(...),
    target_format: str = Form(...),
    quality: Optional[int] = Form(90),
    width: Optional[int] = Form(None),
    height: Optional[int] = Form(None),
    keep_aspect: bool = Form(True),
    dpi: int = Form(150),
    merge_images_pdf: bool = Form(False),
):
    _check_rate_limit(request)

    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded.")
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(
            status_code=400,
            detail=f"Too many files. Maximum {MAX_FILES_PER_REQUEST} files per request.",
        )

    target_ext = re.sub(r"[^a-z0-9]", "", target_format.lower().lstrip("."))
    max_file_bytes = MAX_FILE_SIZE_MB * 1024 * 1024
    max_total_bytes = MAX_TOTAL_SIZE_MB * 1024 * 1024
    total_bytes = 0

    work_dir = Path(tempfile.mkdtemp(prefix="ufc_"))
    in_dir = work_dir / "in"
    out_dir = work_dir / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    options = {
        "quality": max(1, min(100, quality if quality is not None else 90)),
        "width": width,
        "height": height,
        "keep_aspect": keep_aspect,
        "dpi": max(50, min(600, dpi)),
    }

    try:
        saved_inputs: List[Path] = []
        for idx, upload in enumerate(files):
            filename = _sanitize_filename(upload.filename, idx)
            src_ext = Path(filename).suffix.lower().lstrip(".")
            if src_ext not in FORMAT_REGISTRY["formats"]:
                raise ValueError(f"Unsupported input file type: .{src_ext or 'unknown'}")

            dest = in_dir / filename
            if dest.exists():
                dest = in_dir / f"{dest.stem}_{idx}{dest.suffix}"

            file_bytes = 0
            with open(dest, "wb") as f:
                while chunk := await upload.read(CHUNK_SIZE):
                    file_bytes += len(chunk)
                    total_bytes += len(chunk)
                    if file_bytes > max_file_bytes:
                        raise HTTPException(
                            status_code=413,
                            detail=f"{filename} exceeds the {MAX_FILE_SIZE_MB} MB per-file limit.",
                        )
                    if total_bytes > max_total_bytes:
                        raise HTTPException(
                            status_code=413,
                            detail=f"Total upload exceeds the {MAX_TOTAL_SIZE_MB} MB limit.",
                        )
                    f.write(chunk)

            if file_bytes == 0:
                raise ValueError(f"{filename} is empty.")
            saved_inputs.append(dest)

        # Special mode: merge multiple photos into one PDF
        if (
            merge_images_pdf
            and target_ext == "pdf"
            and len(saved_inputs) > 1
            and all(p.suffix.lower().lstrip(".") in IMAGE_EXTENSIONS for p in saved_inputs)
        ):
            merged_pdf = out_dir / "merged_images.pdf"
            convert_multiple_images_to_pdf(saved_inputs, merged_pdf, options)
            return FileResponse(
                path=str(merged_pdf),
                filename="merged_images.pdf",
                media_type="application/pdf",
                background=BackgroundTask(_cleanup_dir, work_dir),
            )

        converted_outputs: List[Path] = []
        for inp in saved_inputs:
            out_file = convert_file(inp, target_ext, out_dir, options)
            converted_outputs.append(out_file)

        if len(converted_outputs) == 1:
            result_path = converted_outputs[0]
            return FileResponse(
                path=str(result_path),
                filename=result_path.name,
                media_type="application/octet-stream",
                background=BackgroundTask(_cleanup_dir, work_dir),
            )

        # Multiple files -> package as ZIP
        zip_path = work_dir / f"converted_{target_ext}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for out_file in converted_outputs:
                zf.write(out_file, arcname=out_file.name)

        return FileResponse(
            path=str(zip_path),
            filename=zip_path.name,
            media_type="application/zip",
            background=BackgroundTask(_cleanup_dir, work_dir),
        )

    except HTTPException:
        _cleanup_dir(work_dir)
        raise
    except ValueError as exc:
        _cleanup_dir(work_dir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(work_dir)
        raise HTTPException(status_code=500, detail=f"Conversion error: {exc}") from exc


async def _save_uploads(
    files: List[UploadFile],
    in_dir: Path,
    allowed_exts: Optional[set] = None,
) -> List[Path]:
    """Validate extensions, enforce size/count limits, and save uploads safely."""
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded.")
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(
            status_code=400,
            detail=f"Too many files. Maximum {MAX_FILES_PER_REQUEST} files per request.",
        )

    max_file_bytes = MAX_FILE_SIZE_MB * 1024 * 1024
    max_total_bytes = MAX_TOTAL_SIZE_MB * 1024 * 1024
    total_bytes = 0
    saved: List[Path] = []

    for idx, upload in enumerate(files):
        filename = _sanitize_filename(upload.filename, idx)
        src_ext = Path(filename).suffix.lower().lstrip(".")
        valid_set = allowed_exts if allowed_exts is not None else FORMAT_REGISTRY["formats"]
        if src_ext not in valid_set:
            raise ValueError(f"Unsupported input file type: .{src_ext or 'unknown'}")

        dest = in_dir / filename
        if dest.exists():
            dest = in_dir / f"{dest.stem}_{idx}{dest.suffix}"

        file_bytes = 0
        with open(dest, "wb") as f:
            while chunk := await upload.read(CHUNK_SIZE):
                file_bytes += len(chunk)
                total_bytes += len(chunk)
                if file_bytes > max_file_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"{filename} exceeds the {MAX_FILE_SIZE_MB} MB per-file limit.",
                    )
                if total_bytes > max_total_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Total upload exceeds the {MAX_TOTAL_SIZE_MB} MB limit.",
                    )
                f.write(chunk)

        if file_bytes == 0:
            raise ValueError(f"{filename} is empty.")
        saved.append(dest)
    return saved


@app.post("/api/pdf/merge")
async def pdf_merge_endpoint(request: Request, files: List[UploadFile] = File(...)):
    _check_rate_limit(request)
    work_dir = Path(tempfile.mkdtemp(prefix="ufc_merge_"))
    in_dir = work_dir / "in"
    out_dir = work_dir / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        from converters.document_converter import merge_pdfs
        saved = await _save_uploads(files, in_dir, allowed_exts={"pdf"})
        merged_path = out_dir / "merged.pdf"
        merge_pdfs(saved, merged_path)
        return FileResponse(
            path=str(merged_path),
            filename="merged.pdf",
            media_type="application/pdf",
            background=BackgroundTask(_cleanup_dir, work_dir),
        )
    except HTTPException:
        _cleanup_dir(work_dir)
        raise
    except ValueError as exc:
        _cleanup_dir(work_dir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(work_dir)
        raise HTTPException(status_code=500, detail=f"PDF merge error: {exc}") from exc


@app.post("/api/pdf/split")
async def pdf_split_endpoint(
    request: Request,
    file: UploadFile = File(...),
    pages: str = Form(...),
):
    _check_rate_limit(request)
    work_dir = Path(tempfile.mkdtemp(prefix="ufc_split_"))
    in_dir = work_dir / "in"
    out_dir = work_dir / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        from converters.document_converter import split_pdf
        saved = await _save_uploads([file], in_dir, allowed_exts={"pdf"})
        out_path = out_dir / f"{saved[0].stem}_split.pdf"
        split_pdf(saved[0], pages, out_path)
        return FileResponse(
            path=str(out_path),
            filename=out_path.name,
            media_type="application/pdf",
            background=BackgroundTask(_cleanup_dir, work_dir),
        )
    except HTTPException:
        _cleanup_dir(work_dir)
        raise
    except ValueError as exc:
        _cleanup_dir(work_dir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(work_dir)
        raise HTTPException(status_code=500, detail=f"PDF split error: {exc}") from exc


@app.post("/api/pdf/compress")
async def pdf_compress_endpoint(request: Request, file: UploadFile = File(...)):
    _check_rate_limit(request)
    work_dir = Path(tempfile.mkdtemp(prefix="ufc_cmp_"))
    in_dir = work_dir / "in"
    out_dir = work_dir / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        from converters.document_converter import compress_pdf
        saved = await _save_uploads([file], in_dir, allowed_exts={"pdf"})
        out_path = out_dir / f"{saved[0].stem}_compressed.pdf"
        compress_pdf(saved[0], out_path)
        return FileResponse(
            path=str(out_path),
            filename=out_path.name,
            media_type="application/pdf",
            background=BackgroundTask(_cleanup_dir, work_dir),
        )
    except HTTPException:
        _cleanup_dir(work_dir)
        raise
    except ValueError as exc:
        _cleanup_dir(work_dir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(work_dir)
        raise HTTPException(status_code=500, detail=f"PDF compress error: {exc}") from exc


if FRONTEND_DIR is not None:
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
