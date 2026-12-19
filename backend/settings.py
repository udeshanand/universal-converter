import os
from functools import lru_cache
from typing import List, Literal

from pydantic import BaseModel, Field, field_validator


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    val = raw.strip().lower()
    if val in ("1", "true", "yes", "on"):
        return True
    if val in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"Invalid boolean for {name}: {raw!r}")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid integer for {name}: {raw!r}") from exc


class Settings(BaseModel):
    """Validated runtime configuration and resource budgets."""

    app_profile: Literal["render_free", "full"] = "full"
    allowed_origins: List[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:3000", "http://localhost:3000"]
    )
    trust_proxy_headers: bool = False
    expose_docs: bool = True

    # Concurrency & ingress admission
    max_concurrent_jobs: int = Field(default=1, ge=1, le=32)
    max_waiting_jobs: int = Field(default=0, ge=0, le=64)
    max_file_size_mb: int = Field(default=5, ge=1, le=500)
    max_total_size_mb: int = Field(default=8, ge=1, le=1000)
    max_files_per_request: int = Field(default=3, ge=1, le=50)
    max_request_body_bytes: int = Field(default=10_485_760, ge=1024, le=1_073_741_824)
    max_form_fields: int = Field(default=12, ge=1, le=100)
    max_form_field_bytes: int = Field(default=4096, ge=256, le=65536)

    # Image & PDF budgets
    max_image_pixels: int = Field(default=4_000_000, ge=10_000, le=100_000_000)
    max_image_dimension: int = Field(default=4096, ge=64, le=20_000)
    max_total_image_pixels: int = Field(default=8_000_000, ge=10_000, le=250_000_000)
    max_image_frames: int = Field(default=1, ge=1, le=240)
    max_pdf_pages: int = Field(default=10, ge=1, le=500)
    max_pdf_dpi: int = Field(default=150, ge=50, le=600)
    max_pdf_page_pixels: int = Field(default=4_000_000, ge=10_000, le=50_000_000)

    # Archive & data budgets
    max_archive_expanded_bytes: int = Field(default=24 * 1024 * 1024, ge=1024 * 1024, le=512 * 1024 * 1024)
    max_archive_entries: int = Field(default=256, ge=10, le=10_000)
    max_data_rows: int = Field(default=10_000, ge=10, le=1_000_000)
    max_data_columns: int = Field(default=100, ge=1, le=5_000)
    max_data_cells: int = Field(default=100_000, ge=100, le=10_000_000)

    # Media & execution budgets
    max_audio_duration_seconds: int = Field(default=15, ge=0, le=3600)
    max_video_duration_seconds: int = Field(default=0, ge=0, le=3600)
    max_output_bytes: int = Field(default=10_485_760, ge=1024, le=1_073_741_824)
    job_deadline_seconds: int = Field(default=40, ge=5, le=600)
    job_cpu_seconds: int = Field(default=15, ge=1, le=600)
    orphan_ttl_seconds: int = Field(default=1800, ge=60, le=86400)

    # Rate limiting
    rate_limit_per_min: int = Field(default=10, ge=1, le=10_000)
    global_jobs_per_min: int = Field(default=20, ge=1, le=10_000)
    rate_bucket_capacity: int = Field(default=1024, ge=16, le=100_000)

    # Feature gates
    low_memory_mode: bool = True
    enable_office: bool = False
    enable_heavy_media: bool = False

    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _parse_origins(cls, v):
        if isinstance(v, str):
            return [o.strip().rstrip("/") for o in v.split(",") if o.strip()]
        return v

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def max_total_bytes(self) -> int:
        return self.max_total_size_mb * 1024 * 1024


def load_settings() -> Settings:
    """Load validated settings from environment variables with profile defaults."""
    is_render = _env_bool("RENDER", False)
    raw_profile = os.getenv("APP_PROFILE", "render_free" if is_render else "full").strip().lower()
    if raw_profile not in ("render_free", "full"):
        raise ValueError(f"Invalid APP_PROFILE: {raw_profile!r}. Must be 'render_free' or 'full'.")

    free = raw_profile == "render_free"

    origins_default = "http://127.0.0.1:3000,http://localhost:3000"
    origins_raw = os.getenv("ALLOWED_ORIGINS", origins_default)

    return Settings(
        app_profile=raw_profile,  # type: ignore[arg-type]
        allowed_origins=origins_raw,
        trust_proxy_headers=_env_bool("TRUST_PROXY_HEADERS", is_render),
        expose_docs=_env_bool("EXPOSE_DOCS", not free),
        max_concurrent_jobs=_env_int("MAX_CONCURRENT_JOBS", 1 if free else 2),
        max_waiting_jobs=_env_int("MAX_WAITING_JOBS", 0 if free else 2),
        max_file_size_mb=_env_int("MAX_FILE_SIZE_MB", 5 if free else 25),
        max_total_size_mb=_env_int("MAX_TOTAL_SIZE_MB", 8 if free else 50),
        max_files_per_request=_env_int("MAX_FILES_PER_REQUEST", 3 if free else 20),
        max_request_body_bytes=_env_int("MAX_REQUEST_BODY_BYTES", 10_485_760 if free else 62_914_560),
        max_form_fields=_env_int("MAX_FORM_FIELDS", 12),
        max_form_field_bytes=_env_int("MAX_FORM_FIELD_BYTES", 4096),
        max_image_pixels=_env_int("MAX_IMAGE_PIXELS", 4_000_000 if free else 25_000_000),
        max_image_dimension=_env_int("MAX_IMAGE_DIMENSION", 4096 if free else 10_000),
        max_total_image_pixels=_env_int("MAX_TOTAL_IMAGE_PIXELS", 8_000_000 if free else 50_000_000),
        max_image_frames=_env_int("MAX_IMAGE_FRAMES", 1 if free else 60),
        max_pdf_pages=_env_int("MAX_PDF_PAGES", 10 if free else 100),
        max_pdf_dpi=_env_int("MAX_PDF_DPI", 150 if free else 300),
        max_pdf_page_pixels=_env_int("MAX_PDF_PAGE_PIXELS", 4_000_000 if free else 16_000_000),
        max_archive_expanded_bytes=_env_int(
            "MAX_ARCHIVE_EXPANDED_BYTES", (24 if free else 100) * 1024 * 1024
        ),
        max_archive_entries=_env_int("MAX_ARCHIVE_ENTRIES", 256 if free else 1024),
        max_data_rows=_env_int("MAX_DATA_ROWS", 10_000 if free else 100_000),
        max_data_columns=_env_int("MAX_DATA_COLUMNS", 100 if free else 500),
        max_data_cells=_env_int("MAX_DATA_CELLS", 100_000 if free else 1_000_000),
        max_audio_duration_seconds=_env_int("MAX_AUDIO_DURATION_SECONDS", 15 if free else 300),
        max_video_duration_seconds=_env_int("MAX_VIDEO_DURATION_SECONDS", 0 if free else 120),
        max_output_bytes=_env_int("MAX_OUTPUT_BYTES", 10_485_760 if free else 104_857_600),
        job_deadline_seconds=_env_int("JOB_DEADLINE_SECONDS", 40 if free else 90),
        job_cpu_seconds=_env_int("JOB_CPU_SECONDS", 15 if free else 60),
        orphan_ttl_seconds=_env_int("ORPHAN_TTL_SECONDS", 1800),
        rate_limit_per_min=_env_int("RATE_LIMIT_PER_MIN", 10 if free else 30),
        global_jobs_per_min=_env_int("GLOBAL_JOBS_PER_MIN", 20 if free else 60),
        rate_bucket_capacity=_env_int("RATE_BUCKET_CAPACITY", 1024),
        low_memory_mode=_env_bool("LOW_MEMORY_MODE", free or is_render),
        enable_office=_env_bool("ENABLE_OFFICE", not free),
        enable_heavy_media=_env_bool("ENABLE_HEAVY_MEDIA", not free),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return load_settings()
