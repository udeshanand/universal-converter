from pathlib import Path
from typing import Any, Dict, List, Optional

from .media_converter import find_ffmpeg

IMAGE_EXTENSIONS = {
    "png", "jpg", "jpeg", "webp", "bmp", "gif", "tiff", "tif", "ico",
    "heic", "heif", "avif",
}
IMAGE_TARGETS = ["png", "jpg", "webp", "bmp", "gif", "tiff", "ico", "pdf"]

DOCUMENT_EXTENSIONS = {"pdf", "docx", "txt", "md", "html", "htm"}
DOCUMENT_TARGETS_BY_SRC = {
    "pdf": ["docx", "txt", "md", "html", "png", "jpg"],
    "docx": ["pdf", "txt", "md", "html"],
    "txt": ["pdf", "docx", "md", "html"],
    "md": ["pdf", "docx", "html", "txt"],
    "html": ["pdf", "docx", "md", "txt"],
    "htm": ["pdf", "docx", "md", "txt"],
}

DATA_EXTENSIONS = {"csv", "xlsx", "xls", "json", "yaml", "yml", "xml"}
DATA_TARGETS = ["csv", "xlsx", "json", "yaml", "xml", "html"]

AUDIO_EXTENSIONS = {"mp3", "wav", "ogg", "flac", "aac", "m4a", "wma"}
VIDEO_EXTENSIONS = {"mp4", "webm", "mkv", "avi", "mov", "flv", "wmv"}
MEDIA_EXTENSIONS = AUDIO_EXTENSIONS | VIDEO_EXTENSIONS
AUDIO_TARGETS = ["mp3", "wav", "ogg", "flac", "aac", "m4a"]
VIDEO_TARGETS = ["mp4", "webm", "mkv", "avi", "mov", "gif", "mp3", "wav"]


def _build_registry() -> Dict[str, Any]:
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
            "targets": DOCUMENT_TARGETS_BY_SRC.get(ext, []),
        }

    for ext in sorted(DATA_EXTENSIONS):
        norm = "yaml" if ext == "yml" else ext
        formats[ext] = {
            "category": "data",
            "targets": [t for t in DATA_TARGETS if t != norm],
        }

    if ffmpeg_available:
        for ext in sorted(AUDIO_EXTENSIONS):
            formats[ext] = {
                "category": "audio",
                "targets": [t for t in AUDIO_TARGETS if t != ext],
            }
        for ext in sorted(VIDEO_EXTENSIONS):
            formats[ext] = {
                "category": "video",
                "targets": [t for t in VIDEO_TARGETS if t != ext],
            }

    return {
        "ffmpeg_available": ffmpeg_available,
        "formats": formats,
    }


FORMAT_REGISTRY = _build_registry()


def get_supported_targets(src_ext: str) -> List[str]:
    src = src_ext.lower().lstrip(".")
    info = FORMAT_REGISTRY["formats"].get(src)
    return info["targets"] if info else []


def convert_file(
    input_path: Path,
    target_ext: str,
    output_dir: Path,
    options: Optional[Dict[str, Any]] = None,
) -> Path:
    src_ext = input_path.suffix.lower().lstrip(".")
    target_ext = target_ext.lower().lstrip(".")

    if src_ext not in FORMAT_REGISTRY["formats"]:
        raise ValueError(f"Unsupported input file type: .{src_ext}")

    allowed = get_supported_targets(src_ext)
    if target_ext not in allowed:
        raise ValueError(f"Cannot convert .{src_ext} to .{target_ext}")

    output_path = output_dir / f"{input_path.stem}.{target_ext}"

    # Lazy-import converter modules to keep baseline RAM low (critical on 512MB containers)
    if src_ext in IMAGE_EXTENSIONS:
        from .image_converter import convert_image
        return convert_image(input_path, target_ext, output_path, options)
    if src_ext in DOCUMENT_EXTENSIONS:
        from .document_converter import convert_document
        return convert_document(input_path, target_ext, output_path, options)
    if src_ext in DATA_EXTENSIONS:
        from .data_converter import convert_data
        return convert_data(input_path, target_ext, output_path, options)
    if src_ext in MEDIA_EXTENSIONS:
        from .media_converter import convert_media
        return convert_media(input_path, target_ext, output_path, options)

    raise ValueError(f"No converter registered for .{src_ext}")


def convert_multiple_images_to_pdf(
    input_paths: List[Path],
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
) -> Path:
    from .image_converter import convert_multiple_images_to_pdf as _merge_pdf
    return _merge_pdf(input_paths, output_path, options)


__all__ = [
    "FORMAT_REGISTRY",
    "get_supported_targets",
    "convert_file",
    "convert_multiple_images_to_pdf",
    "IMAGE_EXTENSIONS",
]
