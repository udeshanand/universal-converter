import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from settings import Settings


_TARGET_PATTERN = re.compile(r"^[a-z0-9]{1,10}$")

CANONICAL_EXTENSIONS: Dict[str, str] = {
    "jpeg": "jpg",
    "tif": "tiff",
    "yml": "yaml",
    "htm": "html",
}

MIME_BY_EXTENSION: Dict[str, str] = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "bmp": "image/bmp",
    "gif": "image/gif",
    "tiff": "image/tiff",
    "tif": "image/tiff",
    "ico": "image/x-icon",
    "heic": "image/heic",
    "heif": "image/heif",
    "avif": "image/avif",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "htm": "text/html; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "xls": "application/vnd.ms-excel",
    "json": "application/json; charset=utf-8",
    "yaml": "application/yaml; charset=utf-8",
    "yml": "application/yaml; charset=utf-8",
    "xml": "application/xml; charset=utf-8",
    "zip": "application/zip",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "ogg": "audio/ogg",
    "flac": "audio/flac",
    "aac": "audio/aac",
    "m4a": "audio/mp4",
    "mp4": "video/mp4",
    "webm": "video/webm",
    "mkv": "video/x-matroska",
    "avi": "video/x-msvideo",
    "mov": "video/quicktime",
}


class ApiError(Exception):
    """Structured public API error that never exposes internal paths or secrets."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        field: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.field = field
        self.headers = headers or {}


def canonicalize_extension(raw: str, field: str = "target_format") -> str:
    """Strictly validate an extension without silently stripping invalid characters."""
    cleaned = raw.strip().lower()
    if cleaned.startswith("."):
        cleaned = cleaned[1:]
    if not _TARGET_PATTERN.match(cleaned):
        raise ApiError(
            status_code=400,
            code="INVALID_FORMAT",
            message="Format must be a valid alphanumeric extension.",
            field=field,
        )
    return cleaned


def mime_for_extension(ext: str) -> str:
    return MIME_BY_EXTENSION.get(ext.lower().lstrip("."), "application/octet-stream")


class ConversionOptions(BaseModel):
    """Validated conversion options bounded by active Settings."""

    quality: int = Field(default=90, ge=1, le=100)
    width: Optional[int] = Field(default=None, ge=1)
    height: Optional[int] = Field(default=None, ge=1)
    keep_aspect: bool = True
    dpi: int = Field(default=150, ge=50, le=600)
    merge_images_pdf: bool = False
    preserve_text_identifiers: bool = True
    sheet_name: Optional[str] = Field(default=None, max_length=128)
    first_frame_only: bool = True

    @field_validator("sheet_name", mode="before")
    @classmethod
    def _clean_sheet(cls, v):
        if v is None:
            return None
        s = str(v).strip()
        return s or None

    def enforce_settings(self, settings: Settings) -> "ConversionOptions":
        if self.width is not None and self.width > settings.max_image_dimension:
            raise ApiError(
                status_code=400,
                code="IMAGE_DIMENSION_EXCEEDED",
                message=f"Width must be between 1 and {settings.max_image_dimension} pixels.",
                field="width",
            )
        if self.height is not None and self.height > settings.max_image_dimension:
            raise ApiError(
                status_code=400,
                code="IMAGE_DIMENSION_EXCEEDED",
                message=f"Height must be between 1 and {settings.max_image_dimension} pixels.",
                field="height",
            )
        if self.width is not None and self.height is not None:
            if self.width * self.height > settings.max_image_pixels:
                raise ApiError(
                    status_code=400,
                    code="IMAGE_PIXEL_BUDGET_EXCEEDED",
                    message=f"Requested dimensions exceed {settings.max_image_pixels:,} pixels.",
                    field="width",
                )
        if self.dpi > settings.max_pdf_dpi:
            raise ApiError(
                status_code=400,
                code="DPI_EXCEEDED",
                message=f"DPI cannot exceed {settings.max_pdf_dpi} in this profile.",
                field="dpi",
            )
        return self


@dataclass(frozen=True)
class StagedFile:
    """Validated uploaded file staged under an unpredictable internal path."""

    file_id: str
    staged_path: Path
    display_name: str
    display_stem: str
    ext: str
    size_bytes: int


@dataclass
class OutputArtifact:
    """Validated conversion output with unique disk path and safe download metadata."""

    path: Path
    download_name: str
    archive_name: str
    ext: str
    media_type: str
    size_bytes: int
    warnings: List[str] = field(default_factory=list)
