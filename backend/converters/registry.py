from pathlib import Path
from typing import Any, Dict, List, Optional

from .data_converter import DATA_EXTENSIONS, DATA_TARGETS, convert_data
from .document_converter import (
    DOCUMENT_EXTENSIONS,
    DOCUMENT_TARGETS_BY_SRC,
    convert_document,
)
from .image_converter import (
    IMAGE_EXTENSIONS,
    IMAGE_TARGETS,
    convert_image,
    convert_multiple_images_to_pdf,
)
from .media_converter import (
    AUDIO_EXTENSIONS,
    AUDIO_TARGETS,
    MEDIA_EXTENSIONS,
    VIDEO_EXTENSIONS,
    VIDEO_TARGETS,
    convert_media,
    find_ffmpeg,
)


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

    if src_ext in IMAGE_EXTENSIONS:
        return convert_image(input_path, target_ext, output_path, options)
    if src_ext in DOCUMENT_EXTENSIONS:
        return convert_document(input_path, target_ext, output_path, options)
    if src_ext in DATA_EXTENSIONS:
        return convert_data(input_path, target_ext, output_path, options)
    if src_ext in MEDIA_EXTENSIONS:
        return convert_media(input_path, target_ext, output_path, options)

    raise ValueError(f"No converter registered for .{src_ext}")


__all__ = [
    "FORMAT_REGISTRY",
    "get_supported_targets",
    "convert_file",
    "convert_multiple_images_to_pdf",
]
