import asyncio
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Dict

from admission import log_event
from contracts import ApiError
from settings import Settings

BACKEND_DIR = Path(__file__).resolve().parent
WORKER_SCRIPT = BACKEND_DIR / "conversion_worker.py"

_SAFE_ENV_KEYS = (
    "PATH",
    "SYSTEMROOT",
    "COMSPEC",
    "TEMP",
    "TMP",
    "HOME",
    "LANG",
    "LC_ALL",
    "APP_PROFILE",
    "RENDER",
    "LOW_MEMORY_MODE",
    "ENABLE_OFFICE",
    "ENABLE_HEAVY_MEDIA",
    "MAX_IMAGE_PIXELS",
    "MAX_IMAGE_DIMENSION",
    "MAX_TOTAL_IMAGE_PIXELS",
    "MAX_IMAGE_FRAMES",
    "MAX_PDF_PAGES",
    "MAX_PDF_DPI",
    "MAX_PDF_PAGE_PIXELS",
    "MAX_ARCHIVE_EXPANDED_BYTES",
    "MAX_ARCHIVE_ENTRIES",
    "MAX_DATA_ROWS",
    "MAX_DATA_COLUMNS",
    "MAX_DATA_CELLS",
    "MAX_AUDIO_DURATION_SECONDS",
    "MAX_VIDEO_DURATION_SECONDS",
    "JOB_DEADLINE_SECONDS",
)


def _build_worker_env() -> Dict[str, str]:
    env: Dict[str, str] = {}
    for key in _SAFE_ENV_KEYS:
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    env["PYTHONPATH"] = str(BACKEND_DIR)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    return env


async def run_in_worker(
    work_dir: Path,
    manifest: Dict[str, Any],
    settings: Settings,
    request_id: str,
) -> Path:
    """Execute one conversion job in a bounded, isolated child process."""
    manifest_path = work_dir / f"manifest_{uuid.uuid4().hex[:8]}.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        str(WORKER_SCRIPT),
        str(manifest_path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(BACKEND_DIR),
        env=_build_worker_env(),
    )

    try:
        stdout_bytes, _ = await asyncio.wait_for(
            proc.communicate(),
            timeout=settings.job_deadline_seconds,
        )
    except asyncio.TimeoutError as exc:
        try:
            proc.kill()
            await proc.wait()
        except ProcessLookupError:
            pass
        log_event("worker_timeout", request_id=request_id, action=manifest.get("action"))
        raise ApiError(
            status_code=504,
            code="JOB_TIMEOUT",
            message="Conversion exceeded the allowed time limit.",
        ) from exc
    except asyncio.CancelledError:
        try:
            proc.kill()
            await proc.wait()
        except ProcessLookupError:
            pass
        raise

    raw_out = (stdout_bytes or b"").decode("utf-8", errors="replace").strip()
    last_line = raw_out.splitlines()[-1] if raw_out else ""
    try:
        result = json.loads(last_line)
    except json.JSONDecodeError as exc:
        log_event("worker_crash", request_id=request_id, returncode=proc.returncode)
        raise ApiError(
            status_code=500,
            code="WORKER_CRASHED",
            message="Conversion worker terminated unexpectedly.",
        ) from exc

    if not result.get("ok"):
        raise ApiError(
            status_code=int(result.get("status_code", 400)),
            code=str(result.get("code", "CONVERSION_FAILED")),
            message=str(result.get("message", "Conversion failed.")),
        )

    out_path = Path(result["output_path"])
    if not out_path.exists() or out_path.stat().st_size == 0:
        raise ApiError(
            status_code=500,
            code="EMPTY_OUTPUT",
            message="Conversion produced no output.",
        )

    out_size = out_path.stat().st_size
    if out_size > settings.max_output_bytes:
        raise ApiError(
            status_code=413,
            code="OUTPUT_TOO_LARGE",
            message="Converted output exceeds the maximum allowed size.",
        )

    return out_path
