import gc
import os
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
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
    convert_file,
    convert_multiple_images_to_pdf,
)
from converters.image_converter import IMAGE_EXTENSIONS

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR.parent / "frontend"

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


def _cleanup_dir(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
    gc.collect()


@app.get("/health")
async def health():
    return {"status": "ok"}


if not FRONTEND_DIR.exists():
    @app.get("/")
    async def root():
        return JSONResponse({"service": "uniconvert-api", "status": "ok", "docs": "/docs"})


@app.get("/api/formats")
async def get_formats():
    return FORMAT_REGISTRY


@app.post("/api/convert")
async def convert_endpoint(
    files: List[UploadFile] = File(...),
    target_format: str = Form(...),
    quality: Optional[int] = Form(90),
    width: Optional[int] = Form(None),
    height: Optional[int] = Form(None),
    keep_aspect: bool = Form(True),
    dpi: int = Form(150),
    merge_images_pdf: bool = Form(False),
):
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded.")

    target_ext = target_format.lower().lstrip(".")
    work_dir = Path(tempfile.mkdtemp(prefix="ufc_"))
    in_dir = work_dir / "in"
    out_dir = work_dir / "out"
    in_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    options = {
        "quality": quality if quality is not None else 90,
        "width": width,
        "height": height,
        "keep_aspect": keep_aspect,
        "dpi": dpi,
    }

    try:
        saved_inputs: List[Path] = []
        for idx, upload in enumerate(files):
            filename = Path(upload.filename or f"file_{idx}").name
            dest = in_dir / filename
            if dest.exists():
                dest = in_dir / f"{dest.stem}_{idx}{dest.suffix}"
            with open(dest, "wb") as f:
                shutil.copyfileobj(upload.file, f)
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

    except ValueError as exc:
        _cleanup_dir(work_dir)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        _cleanup_dir(work_dir)
        raise HTTPException(status_code=500, detail=f"Conversion error: {exc}") from exc


if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
