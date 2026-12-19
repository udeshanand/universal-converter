from pathlib import Path
from typing import Any, Dict, List, Optional

from settings import Settings, get_settings
from .media_converter import find_ffmpeg

IMAGE_EXTENSIONS = frozenset({
    "png", "jpg", "jpeg", "webp", "bmp", "gif", "tiff", "tif", "ico",
    "heic", "heif", "avif",
})
IMAGE_TARGETS = ("png", "jpg", "webp", "bmp", "gif", "tiff", "ico", "pdf")

DOCUMENT_EXTENSIONS = frozenset({"pdf", "docx", "txt", "md", "html", "htm"})
DOCUMENT_TARGETS_BY_SRC: Dict[str, TupleOrList := List[str]] = {
    "pdf": ["docx", "txt", "md", "html", "png", "jpg"],
    "docx": ["pdf", "txt", "md", "html"],
    "txt": ["pdf", "docx", "md", "html"],
    "md": ["pdf", "docx", "html", "txt"],
    "html": ["pdf", "docx", "md", "txt"],
    "htm": ["pdf", "docx", "md", "txt"],
}

# Note: legacy .xls is omitted until xlrd is installed and verified (M02).
DATA_EXTENSIONS = frozenset({"csv", "xlsx", "json", "yaml", "yml", "xml"})
DATA_TARGETS = ("csv", "xlsx", "json", "yaml", "xml", "html")

AUDIO_EXTENSIONS = frozenset({"mp3", "wav", "ogg", "flac", "aac", "m4a"})
VIDEO_EXTENSIONS = frozenset({"mp4", "webm", "mkv", "avi", "mov", "flv"})
MEDIA_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_EXTENSIONS
AUDIO_TARGETS = ("mp3", "wav", "ogg", "flac", "aac", "m4a")
VIDEO_TARGETS = ("mp4", "webm", "mkv", "avi", "mov", "gif", "mp3", "wav")

ALL_SUPPORTED_INPUTS = IMAGE_EXTENSIONS | DOCUMENT_EXTENSIONS | DATA_EXTENSIONS | MEDIA_EXTENSIONS


def build_registry(settings: Optional[Settings] = None) -> Dict[str, Any]:
    """Build authoritative capability registry reflecting active profile and tools."""
    cfg = settings or get_settings()
    ffmpeg_available = find_ffmpeg() is not None
    formats: Dict[str, Dict[str, Any]] = {}

    for ext in sorted(IMAGE_EXTENSIONS):
        norm = "jpg" if ext == "jpeg" else ("tiff" if ext == "tif" else ext)
        formats[ext] = {
            "category": "image",
            "targets": [t for t in IMAGE_TARGETS if t != norm],
        }

    for ext in sorted(DOCUMENT_EXTENSIONS):
        formats[ext] = {
            "category": "document",
            "targets": list(DOCUMENT_TARGETS_BY_SRC.get(ext, [])),
        }

    for ext in sorted(DATA_EXTENSIONS):
        norm = "yaml" if ext == "yml" else ext
        formats[ext] = {
            "category": "data",
            "targets": [t for t in DATA_TARGETS if t != norm],
        }

    audio_enabled = ffmpeg_available and cfg.max_audio_duration_seconds > 0
    if audio_enabled:
        for ext in sorted(AUDIO_EXTENSIONS):
            formats[ext] = {
                "category": "audio",
                "targets": [t for t in AUDIO_TARGETS if t != ext],
            }

    video_enabled = ffmpeg_available and cfg.enable_heavy_media and cfg.max_video_duration_seconds > 0
    if video_enabled:
        for ext in sorted(VIDEO_EXTENSIONS):
            formats[ext] = {
                "category": "video",
                "targets": [t for t in VIDEO_TARGETS if t != ext],
            }

    return {
        "contract_version": "2.0",
        "profile": cfg.app_profile,
        "ffmpeg_available": ffmpeg_available,
        "audio_enabled": audio_enabled,
        "video_enabled": video_enabled,
        "office_enabled": cfg.enable_office,
        "formats": formats,
    }


FORMAT_REGISTRY = build_registry()


def get_supported_targets(src_ext: str, registry: Optional[Dict[str, Any]] = None) -> List[str]:
    reg = registry or FORMAT_REGISTRY
    src = src_ext.lower().lstrip(".")
    info = reg["formats"].get(src)
    return list(info["targets"]) if info else []


def convert_file(
    input_path: Path,
    target_ext: str,
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
    settings: Optional[Settings] = None,
) -> Path:
    """Dispatch conversion to the appropriate converter using an explicit output path."""
    cfg = settings or get_settings()
    reg = build_registry(cfg)
    src_ext = input_path.suffix.lower().lstrip(".")
    target_ext = target_ext.lower().lstrip(".")

    if src_ext not in reg["formats"]:
        raise ValueError(f"Unsupported input file type: .{src_ext}")

    allowed = get_supported_targets(src_ext, reg)
    if target_ext not in allowed:
        raise ValueError(f"Cannot convert .{src_ext} to .{target_ext}")

    if output_path.is_dir():
        output_path = output_path / f"{input_path.stem}.{target_ext}"

    if src_ext in IMAGE_EXTENSIONS:
        from .image_converter import convert_image
        return convert_image(input_path, target_ext, output_path, options, cfg)
    if src_ext in DOCUMENT_EXTENSIONS:
        from .document_converter import convert_document
        return convert_document(input_path, target_ext, output_path, options, cfg)
    if src_ext in DATA_EXTENSIONS:
        from .data_converter import convert_data
        return convert_data(input_path, target_ext, output_path, options, cfg)
    if src_ext in MEDIA_EXTENSIONS:
        from .media_converter import convert_media
        return convert_media(input_path, target_ext, output_path, options, cfg)

    raise ValueError(f"No converter registered for .{src_ext}")


def convert_multiple_images_to_pdf(
    input_paths: List[Path],
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
    settings: Optional[Settings] = None,
) -> Path:
    from .image_converter import convert_multiple_images_to_pdf as _merge_pdf
    return _merge_pdf(input_paths, output_path, options, settings)


__all__ = [
    "ALL_SUPPORTED_INPUTS",
    "AUDIO_EXTENSIONS",
    "DATA_EXTENSIONS",
    "DOCUMENT_EXTENSIONS",
    "FORMAT_REGISTRY",
    "IMAGE_EXTENSIONS",
    "MEDIA_EXTENSIONS",
    "VIDEO_EXTENSIONS",
    "build_registry",
    "convert_file",
    "convert_multiple_images_to_pdf",
    "get_supported_targets",
]
