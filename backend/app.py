import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import ValidationError
from starlette.background import BackgroundTask

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from admission import MetricsRegistry, PreParseAdmissionMiddleware, log_event
from contracts import (
    ApiError,
    ConversionOptions,
    OutputArtifact,
    canonicalize_extension,
    mime_for_extension,
)
from converters import (
    ALL_SUPPORTED_INPUTS,
    IMAGE_EXTENSIONS,
    build_registry,
    get_supported_targets,
)
from execution import run_in_worker
from settings import get_settings
from workspace import JobWorkspace, sweep_orphan_workspaces

settings = get_settings()
metrics = MetricsRegistry()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    cleaned = sweep_orphan_workspaces(settings.orphan_ttl_seconds, metrics)
    log_event("startup", profile=settings.app_profile, orphan_cleaned=cleaned)
    yield
    log_event("shutdown", **metrics.snapshot())


app = FastAPI(
    title="UniConvert Studio API",
    version="2.0.0",
    docs_url="/docs" if settings.expose_docs else None,
    redoc_url="/redoc" if settings.expose_docs else None,
    openapi_url="/openapi.json" if settings.expose_docs else None,
    lifespan=lifespan,
)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    req_id = _request_id(request)
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "requestId": req_id,
                "field": exc.field,
            },
            "detail": exc.message,
        },
        headers={**exc.headers, "X-Request-Id": req_id},
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    req_id = _request_id(request)
    first = exc.errors()[0] if exc.errors() else {}
    loc = first.get("loc") or []
    field_name = str(loc[-1]) if loc else None
    msg = str(first.get("msg", "Invalid request parameters."))
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": msg,
                "requestId": req_id,
                "field": field_name,
            },
            "detail": msg,
        },
        headers={"X-Request-Id": req_id},
    )


@app.exception_handler(ValidationError)
async def pydantic_validation_error_handler(request: Request, exc: ValidationError):
    req_id = _request_id(request)
    first = exc.errors()[0] if exc.errors() else {}
    loc = first.get("loc") or []
    field_name = str(loc[-1]) if loc else None
    msg = str(first.get("msg", "Invalid request parameters."))
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": msg,
                "requestId": req_id,
                "field": field_name,
            },
            "detail": msg,
        },
        headers={"X-Request-Id": req_id},
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    req_id = _request_id(request)
    log_event("unhandled_exception", request_id=req_id, error_type=type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected internal error occurred.",
                "requestId": req_id,
                "field": None,
            },
            "detail": "An unexpected internal error occurred.",
        },
        headers={"X-Request-Id": req_id},
    )


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if request.url.path.startswith(("/api/convert", "/api/pdf/", "/api/status", "/api/metrics")):
        response.headers.setdefault("Cache-Control", "no-store")
    req_id = getattr(request.state, "request_id", None)
    if req_id:
        response.headers.setdefault("X-Request-Id", req_id)
    return response


# PreParseAdmissionMiddleware runs inside CORSMiddleware so rejected responses still carry CORS headers
app.add_middleware(PreParseAdmissionMiddleware, settings_provider=get_settings, metrics=metrics)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Accept"],
    expose_headers=["Content-Disposition", "X-Request-Id", "Retry-After"],
)


def _artifact_response(artifact: OutputArtifact, workspace: JobWorkspace, request_id: str) -> FileResponse:
    return FileResponse(
        path=str(artifact.path),
        filename=artifact.download_name,
        media_type=artifact.media_type,
        headers={
            "Cache-Control": "no-store",
            "X-Request-Id": request_id,
        },
        background=BackgroundTask(workspace.cleanup),
    )


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/health/live")
async def health_live():
    return {"status": "ok"}


@app.get("/health/ready")
async def health_ready():
    tmp_root = Path(tempfile.gettempdir())
    if not tmp_root.exists():
        return JSONResponse(status_code=503, content={"status": "unavailable", "reason": "scratch_missing"})
    return {
        "status": "ready",
        "profile": settings.app_profile,
        "active_jobs": metrics.active_jobs,
    }


@app.get("/api/status")
async def api_status():
    busy = metrics.active_jobs >= settings.max_concurrent_jobs
    return JSONResponse(
        content={
            "status": "busy" if busy else "ready",
            "active_jobs": metrics.active_jobs,
            "max_concurrent_jobs": settings.max_concurrent_jobs,
            "retry_after_seconds": 5 if busy else 0,
        },
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/metrics")
async def api_metrics():
    return JSONResponse(content=metrics.snapshot(), headers={"Cache-Control": "no-store"})


@app.api_route("/", methods=["GET", "HEAD"])
async def root():
    return JSONResponse({"service": "uniconvert-api", "status": "ok", "version": "2.0.0"})


@app.get("/api/formats")
async def get_formats():
    reg = build_registry(settings)
    payload = {
        **reg,
        "limits": {
            "max_file_size_mb": settings.max_file_size_mb,
            "max_total_size_mb": settings.max_total_size_mb,
            "max_files": settings.max_files_per_request,
            "max_image_dimension": settings.max_image_dimension,
            "max_image_pixels": settings.max_image_pixels,
            "max_pdf_pages": settings.max_pdf_pages,
            "max_pdf_dpi": settings.max_pdf_dpi,
            "max_audio_duration_seconds": settings.max_audio_duration_seconds,
            "max_video_duration_seconds": settings.max_video_duration_seconds,
            "max_output_bytes": settings.max_output_bytes,
        },
    }
    return JSONResponse(content=payload, headers={"Cache-Control": "public, max-age=60"})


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
    preserve_text_identifiers: bool = Form(True),
    sheet_name: Optional[str] = Form(None),
):
    req_id = _request_id(request)
    target_ext = canonicalize_extension(target_format, field="target_format")

    opts = ConversionOptions(
        quality=quality if quality is not None else 90,
        width=width,
        height=height,
        keep_aspect=keep_aspect,
        dpi=dpi,
        merge_images_pdf=merge_images_pdf,
        preserve_text_identifiers=preserve_text_identifiers,
        sheet_name=sheet_name,
    ).enforce_settings(settings)

    reg = build_registry(settings)
    allowed_inputs = set(reg["formats"].keys())
    workspace = JobWorkspace(settings, metrics, req_id)

    try:
        staged_files = await workspace.stage_uploads(files, allowed_exts=allowed_inputs)

        # Validate every staged input supports target_ext before running workers
        for sf in staged_files:
            allowed_targets = get_supported_targets(sf.ext, reg)
            if target_ext not in allowed_targets:
                raise ApiError(
                    status_code=400,
                    code="UNSUPPORTED_CONVERSION",
                    message=f"Cannot convert .{sf.ext} to .{target_ext}.",
                    field="target_format",
                )

        if (
            opts.merge_images_pdf
            and target_ext == "pdf"
            and len(staged_files) > 1
            and all(sf.ext in IMAGE_EXTENSIONS for sf in staged_files)
        ):
            out_path = workspace.allocate_output_path("pdf")
            actual_out = await run_in_worker(
                workspace.root,
                {
                    "action": "merge_images_pdf",
                    "input_paths": [str(sf.staged_path) for sf in staged_files],
                    "output_path": str(out_path),
                    "options": opts.model_dump(),
                },
                settings,
                req_id,
            )
            artifact = OutputArtifact(
                path=actual_out,
                download_name="merged_images.pdf",
                archive_name="merged_images.pdf",
                ext="pdf",
                media_type=mime_for_extension("pdf"),
                size_bytes=actual_out.stat().st_size,
            )
            metrics.conversions_succeeded += 1
            log_event("conversion_succeeded", request_id=req_id, target="pdf", count=len(staged_files))
            return _artifact_response(artifact, workspace, req_id)

        artifacts: List[OutputArtifact] = []
        for sf in staged_files:
            allocated_out = workspace.allocate_output_path(target_ext)
            actual_out = await run_in_worker(
                workspace.root,
                {
                    "action": "convert",
                    "input_paths": [str(sf.staged_path)],
                    "output_path": str(allocated_out),
                    "target_ext": target_ext,
                    "options": opts.model_dump(),
                },
                settings,
                req_id,
            )
            actual_ext = actual_out.suffix.lower().lstrip(".")
            archive_name = workspace.unique_archive_name(sf.display_stem, actual_ext)
            artifacts.append(
                OutputArtifact(
                    path=actual_out,
                    download_name=archive_name,
                    archive_name=archive_name,
                    ext=actual_ext,
                    media_type=mime_for_extension(actual_ext),
                    size_bytes=actual_out.stat().st_size,
                )
            )

        if len(artifacts) == 1:
            metrics.conversions_succeeded += 1
            log_event("conversion_succeeded", request_id=req_id, target=artifacts[0].ext, count=1)
            return _artifact_response(artifacts[0], workspace, req_id)

        zip_artifact = workspace.build_zip_artifact(artifacts, f"converted_{target_ext}.zip")
        metrics.conversions_succeeded += 1
        log_event("conversion_succeeded", request_id=req_id, target="zip", count=len(artifacts))
        return _artifact_response(zip_artifact, workspace, req_id)

    except Exception as exc:
        metrics.conversions_failed += 1
        workspace.cleanup()
        log_event("conversion_failed", request_id=req_id, error_type=type(exc).__name__)
        raise


@app.post("/api/pdf/merge")
async def pdf_merge_endpoint(request: Request, files: List[UploadFile] = File(...)):
    req_id = _request_id(request)
    workspace = JobWorkspace(settings, metrics, req_id)
    try:
        staged = await workspace.stage_uploads(files, allowed_exts={"pdf"}, min_files=2)
        out_path = workspace.allocate_output_path("pdf")
        actual_out = await run_in_worker(
            workspace.root,
            {
                "action": "pdf_merge",
                "input_paths": [str(sf.staged_path) for sf in staged],
                "output_path": str(out_path),
            },
            settings,
            req_id,
        )
        artifact = OutputArtifact(
            path=actual_out,
            download_name="merged.pdf",
            archive_name="merged.pdf",
            ext="pdf",
            media_type=mime_for_extension("pdf"),
            size_bytes=actual_out.stat().st_size,
        )
        metrics.conversions_succeeded += 1
        return _artifact_response(artifact, workspace, req_id)
    except Exception:
        metrics.conversions_failed += 1
        workspace.cleanup()
        raise


@app.post("/api/pdf/split")
async def pdf_split_endpoint(
    request: Request,
    file: UploadFile = File(...),
    pages: str = Form(...),
):
    req_id = _request_id(request)
    workspace = JobWorkspace(settings, metrics, req_id)
    try:
        staged = await workspace.stage_uploads([file], allowed_exts={"pdf"}, min_files=1, max_files=1)
        out_path = workspace.allocate_output_path("pdf")
        actual_out = await run_in_worker(
            workspace.root,
            {
                "action": "pdf_split",
                "input_paths": [str(staged[0].staged_path)],
                "output_path": str(out_path),
                "pages": pages,
            },
            settings,
            req_id,
        )
        dl_name = workspace.unique_archive_name(f"{staged[0].display_stem}_split", "pdf")
        artifact = OutputArtifact(
            path=actual_out,
            download_name=dl_name,
            archive_name=dl_name,
            ext="pdf",
            media_type=mime_for_extension("pdf"),
            size_bytes=actual_out.stat().st_size,
        )
        metrics.conversions_succeeded += 1
        return _artifact_response(artifact, workspace, req_id)
    except Exception:
        metrics.conversions_failed += 1
        workspace.cleanup()
        raise


@app.post("/api/pdf/compress")
async def pdf_compress_endpoint(request: Request, file: UploadFile = File(...)):
    req_id = _request_id(request)
    workspace = JobWorkspace(settings, metrics, req_id)
    try:
        staged = await workspace.stage_uploads([file], allowed_exts={"pdf"}, min_files=1, max_files=1)
        out_path = workspace.allocate_output_path("pdf")
        actual_out = await run_in_worker(
            workspace.root,
            {
                "action": "pdf_compress",
                "input_paths": [str(staged[0].staged_path)],
                "output_path": str(out_path),
            },
            settings,
            req_id,
        )
        dl_name = workspace.unique_archive_name(f"{staged[0].display_stem}_compressed", "pdf")
        artifact = OutputArtifact(
            path=actual_out,
            download_name=dl_name,
            archive_name=dl_name,
            ext="pdf",
            media_type=mime_for_extension("pdf"),
            size_bytes=actual_out.stat().st_size,
        )
        metrics.conversions_succeeded += 1
        return _artifact_response(artifact, workspace, req_id)
    except Exception:
        metrics.conversions_failed += 1
        workspace.cleanup()
        raise
