import os
import re
import shutil
import tempfile
import time
import uuid
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

from fastapi import UploadFile

from admission import MetricsRegistry, log_event
from contracts import (
    CANONICAL_EXTENSIONS,
    ApiError,
    OutputArtifact,
    StagedFile,
    mime_for_extension,
)
from settings import Settings

CHUNK_SIZE = 1024 * 1024  # 1 MiB
_JOB_DIR_PREFIX = "ufc_job_"
_TEXT_EXTENSIONS = {"txt", "md", "html", "htm", "csv", "json", "yaml", "yml", "xml"}


def sanitize_display_filename(raw_name: Optional[str], idx: int) -> Tuple[str, str, str]:
    """Return (safe_display_name, stem, ext) without trusting caller paths."""
    base = Path(raw_name or f"file_{idx}").name
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", Path(base).stem)[:100] or f"file_{idx}"
    ext = re.sub(r"[^A-Za-z0-9]", "", Path(base).suffix.lower().lstrip("."))[:12]
    display_name = f"{stem}.{ext}" if ext else stem
    return display_name, stem, ext


def _check_zip_archive_budget(path: Path, settings: Settings, required_prefix: Optional[str] = None) -> None:
    """Validate ZIP/OOXML container entries and expanded byte budget before parsing."""
    try:
        with zipfile.ZipFile(path, "r") as zf:
            infos = zf.infolist()
            if len(infos) > settings.max_archive_entries:
                raise ApiError(
                    status_code=413,
                    code="ARCHIVE_TOO_MANY_ENTRIES",
                    message=f"Document archive exceeds {settings.max_archive_entries} entries.",
                    field="files",
                )
            total_uncompressed = 0
            names = set()
            for info in infos:
                if info.file_size < 0:
                    raise ApiError(415, "INVALID_ARCHIVE", "Malformed archive entry size.", "files")
                total_uncompressed += info.file_size
                if total_uncompressed > settings.max_archive_expanded_bytes:
                    raise ApiError(
                        status_code=413,
                        code="ARCHIVE_EXPANDED_TOO_LARGE",
                        message="Expanded archive size exceeds the allowed budget.",
                        field="files",
                    )
                names.add(info.filename)
            if required_prefix and not any(n.startswith(required_prefix) for n in names):
                if "[Content_Types].xml" not in names:
                    raise ApiError(
                        status_code=415,
                        code="FORMAT_MISMATCH",
                        message="File content does not match the declared Office document format.",
                        field="files",
                    )
    except zipfile.BadZipFile as exc:
        raise ApiError(
            status_code=415,
            code="FORMAT_MISMATCH",
            message="File content is not a valid archive for the declared format.",
            field="files",
        ) from exc


def validate_file_signature(path: Path, claimed_ext: str, settings: Settings) -> None:
    """Verify file magic bytes / container structure match the claimed extension."""
    ext = CANONICAL_EXTENSIONS.get(claimed_ext.lower(), claimed_ext.lower())
    with open(path, "rb") as f:
        header = f.read(4096)

    if not header:
        raise ApiError(400, "EMPTY_FILE", "Uploaded file is empty.", "files")

    if ext == "png":
        ok = header.startswith(b"\x89PNG\r\n\x1a\n")
    elif ext == "jpg":
        ok = header.startswith(b"\xff\xd8\xff")
    elif ext == "gif":
        ok = header.startswith((b"GIF87a", b"GIF89a"))
    elif ext == "webp":
        ok = len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    elif ext == "bmp":
        ok = header.startswith(b"BM")
    elif ext == "tiff":
        ok = header.startswith((b"II*\x00", b"MM\x00*"))
    elif ext == "ico":
        ok = header.startswith((b"\x00\x00\x01\x00", b"\x00\x00\x02\x00"))
    elif ext in ("heic", "heif", "avif"):
        ok = len(header) >= 12 and header[4:8] == b"ftyp"
    elif ext == "pdf":
        ok = header.lstrip().startswith(b"%PDF-")
    elif ext == "docx":
        if not header.startswith(b"PK\x03\x04"):
            ok = False
        else:
            _check_zip_archive_budget(path, settings, required_prefix="word/")
            ok = True
    elif ext == "xlsx":
        if not header.startswith(b"PK\x03\x04"):
            ok = False
        else:
            _check_zip_archive_budget(path, settings, required_prefix="xl/")
            ok = True
    elif ext == "xls":
        ok = header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
    elif ext == "mp3":
        ok = header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0)
    elif ext == "wav":
        ok = len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE"
    elif ext == "ogg":
        ok = header.startswith(b"OggS")
    elif ext == "flac":
        ok = header.startswith(b"fLaC")
    elif ext in ("mp4", "m4a", "mov"):
        ok = len(header) >= 12 and (header[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free"))
    elif ext in ("webm", "mkv"):
        ok = header.startswith(b"\x1a\x45\xdf\xa3")
    elif ext == "avi":
        ok = len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"AVI "
    elif ext == "flv":
        ok = header.startswith(b"FLV\x01")
    elif ext in ("aac", "wma", "wmv"):
        ok = True  # Handled by bounded media probe when media is enabled
    elif ext in _TEXT_EXTENSIONS:
        ok = b"\x00" not in header
    else:
        ok = False

    if not ok:
        raise ApiError(
            status_code=415,
            code="FORMAT_MISMATCH",
            message=f"File content does not match declared .{claimed_ext} format.",
            field="files",
        )


class JobWorkspace:
    """Owns an isolated per-request temporary directory with unique input/output paths."""

    def __init__(self, settings: Settings, metrics: MetricsRegistry, request_id: str) -> None:
        self.settings = settings
        self.metrics = metrics
        self.request_id = request_id
        self.root = Path(tempfile.mkdtemp(prefix=_JOB_DIR_PREFIX))
        if os.name == "posix":
            os.chmod(self.root, 0o700)
        self.in_dir = self.root / "in"
        self.out_dir = self.root / "out"
        self.in_dir.mkdir(parents=True, exist_ok=True)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._cleaned = False
        self._used_archive_names: Set[str] = set()

    def allocate_output_path(self, ext: str) -> Path:
        clean_ext = ext.lower().lstrip(".")
        return self.out_dir / f"{uuid.uuid4().hex}.{clean_ext}"

    def unique_archive_name(self, stem: str, ext: str) -> str:
        """Allocate a deterministic collision-free filename for downloads or ZIP entries."""
        clean_ext = ext.lower().lstrip(".")
        candidate = f"{stem}.{clean_ext}"
        if candidate.lower() not in self._used_archive_names:
            self._used_archive_names.add(candidate.lower())
            return candidate
        counter = 2
        while True:
            candidate = f"{stem}_{counter}.{clean_ext}"
            if candidate.lower() not in self._used_archive_names:
                self._used_archive_names.add(candidate.lower())
                return candidate
            counter += 1

    async def stage_uploads(
        self,
        files: List[UploadFile],
        allowed_exts: Set[str],
        min_files: int = 1,
        max_files: Optional[int] = None,
    ) -> List[StagedFile]:
        if not files or len(files) < min_files:
            raise ApiError(
                status_code=400,
                code="INSUFFICIENT_FILES",
                message=f"Please upload at least {min_files} file(s).",
                field="files",
            )
        effective_max = max_files if max_files is not None else self.settings.max_files_per_request
        if len(files) > effective_max:
            raise ApiError(
                status_code=400,
                code="TOO_MANY_FILES",
                message=f"Too many files. Maximum {effective_max} file(s) allowed.",
                field="files",
            )

        max_file_bytes = self.settings.max_file_bytes
        max_total_bytes = self.settings.max_total_bytes
        total_bytes = 0
        staged: List[StagedFile] = []

        for idx, upload in enumerate(files):
            display_name, display_stem, raw_ext = sanitize_display_filename(upload.filename, idx)
            if not raw_ext or raw_ext not in allowed_exts:
                raise ApiError(
                    status_code=415,
                    code="UNSUPPORTED_INPUT_FORMAT",
                    message=f"Unsupported input file type: .{raw_ext or 'unknown'}.",
                    field="files",
                )

            file_id = uuid.uuid4().hex
            staged_path = self.in_dir / f"{file_id}.{raw_ext}"
            file_bytes = 0

            with open(staged_path, "xb") as f:
                while chunk := await upload.read(CHUNK_SIZE):
                    file_bytes += len(chunk)
                    total_bytes += len(chunk)
                    if file_bytes > max_file_bytes:
                        raise ApiError(
                            status_code=413,
                            code="FILE_TOO_LARGE",
                            message=f"File exceeds the {self.settings.max_file_size_mb} MB per-file limit.",
                            field="files",
                        )
                    if total_bytes > max_total_bytes:
                        raise ApiError(
                            status_code=413,
                            code="TOTAL_SIZE_EXCEEDED",
                            message=f"Total upload exceeds the {self.settings.max_total_size_mb} MB limit.",
                            field="files",
                        )
                    f.write(chunk)

            if file_bytes == 0:
                raise ApiError(400, "EMPTY_FILE", "Uploaded file is empty.", "files")

            validate_file_signature(staged_path, raw_ext, self.settings)

            staged.append(
                StagedFile(
                    file_id=file_id,
                    staged_path=staged_path,
                    display_name=display_name,
                    display_stem=display_stem,
                    ext=raw_ext,
                    size_bytes=file_bytes,
                )
            )

        return staged

    def build_zip_artifact(self, artifacts: Iterable[OutputArtifact], zip_name: str) -> OutputArtifact:
        """Package multiple validated outputs into a collision-free ZIP archive."""
        zip_path = self.allocate_output_path("zip")
        total_out = 0
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for art in artifacts:
                total_out += art.size_bytes
                if total_out > self.settings.max_output_bytes:
                    raise ApiError(
                        status_code=413,
                        code="OUTPUT_TOO_LARGE",
                        message="Converted output exceeds the maximum allowed size.",
                    )
                zf.write(art.path, arcname=art.archive_name)

        zip_size = zip_path.stat().st_size
        if zip_size > self.settings.max_output_bytes:
            raise ApiError(
                status_code=413,
                code="OUTPUT_TOO_LARGE",
                message="Converted archive exceeds the maximum allowed size.",
            )

        return OutputArtifact(
            path=zip_path,
            download_name=zip_name,
            archive_name=zip_name,
            ext="zip",
            media_type=mime_for_extension("zip"),
            size_bytes=zip_size,
        )

    def cleanup(self) -> None:
        if self._cleaned:
            return
        self._cleaned = True
        if not self.root.exists():
            return
        last_err: Optional[Exception] = None
        for attempt in range(3):
            try:
                shutil.rmtree(self.root)
                return
            except FileNotFoundError:
                return
            except Exception as exc:
                last_err = exc
                time.sleep(0.05 * (attempt + 1))
        self.metrics.cleanup_failures += 1
        log_event(
            "workspace_cleanup_failed",
            request_id=self.request_id,
            error_type=type(last_err).__name__ if last_err else "unknown",
        )


def sweep_orphan_workspaces(ttl_seconds: int, metrics: Optional[MetricsRegistry] = None) -> int:
    """Remove abandoned ufc_job_* temp directories older than ttl_seconds."""
    tmp_root = Path(tempfile.gettempdir())
    now = time.time()
    cleaned = 0
    try:
        for entry in tmp_root.iterdir():
            if not entry.is_dir() or not entry.name.startswith(_JOB_DIR_PREFIX):
                continue
            try:
                age = now - entry.stat().st_mtime
                if age >= ttl_seconds:
                    shutil.rmtree(entry, ignore_errors=False)
                    cleaned += 1
            except FileNotFoundError:
                continue
            except Exception as exc:
                if metrics is not None:
                    metrics.cleanup_failures += 1
                log_event("orphan_cleanup_failed", error_type=type(exc).__name__)
    except Exception:
        pass
    if metrics is not None and cleaned:
        metrics.orphan_dirs_cleaned += cleaned
    return cleaned
