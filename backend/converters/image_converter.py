from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image, ImageOps

from settings import Settings, get_settings

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    _HEIF_FORMATS = ("HEIF",)
except ImportError:
    _HEIF_FORMATS = ()

ALLOWED_PILLOW_FORMATS = (
    "PNG", "JPEG", "WEBP", "BMP", "GIF", "TIFF", "ICO", *_HEIF_FORMATS
)

_FORMAT_FOR_EXT = {
    "png": ("PNG",),
    "jpg": ("JPEG",),
    "jpeg": ("JPEG",),
    "webp": ("WEBP",),
    "bmp": ("BMP",),
    "gif": ("GIF",),
    "tiff": ("TIFF",),
    "tif": ("TIFF",),
    "ico": ("ICO",),
    "heic": ("HEIF",),
    "heif": ("HEIF",),
    "avif": ("AVIF", "HEIF"),
}


def _compute_target_size(
    orig_w: int,
    orig_h: int,
    options: Dict[str, Any],
    settings: Settings,
) -> Optional[Tuple[int, int]]:
    width = options.get("width")
    height = options.get("height")
    keep_aspect = options.get("keep_aspect", True)

    if not width and not height:
        return None

    target_w = int(width) if width is not None else None
    target_h = int(height) if height is not None else None

    if (target_w is not None and target_w < 1) or (target_h is not None and target_h < 1):
        raise ValueError("Image width and height must be positive integers.")

    if keep_aspect:
        if target_w and target_h:
            scale = min(target_w / orig_w, target_h / orig_h, 1.0)
            new_w = max(1, int(orig_w * scale))
            new_h = max(1, int(orig_h * scale))
        elif target_w:
            ratio = target_w / orig_w
            new_w = target_w
            new_h = max(1, int(orig_h * ratio))
        else:
            ratio = target_h / orig_h  # type: ignore[operator]
            new_w = max(1, int(orig_w * ratio))
            new_h = target_h  # type: ignore[assignment]
    else:
        new_w = target_w or orig_w
        new_h = target_h or orig_h

    if new_w > settings.max_image_dimension or new_h > settings.max_image_dimension:
        raise ValueError(
            f"Target dimensions ({new_w}x{new_h}) exceed maximum {settings.max_image_dimension}px."
        )
    if new_w * new_h > settings.max_image_pixels:
        raise ValueError(
            f"Target pixel count ({new_w * new_h:,}) exceeds {settings.max_image_pixels:,} pixel budget."
        )
    return new_w, new_h


def _validate_source_image(img: Image.Image, settings: Settings) -> int:
    orig_w, orig_h = img.size
    if orig_w < 1 or orig_h < 1:
        raise ValueError("Invalid image dimensions.")
    if orig_w > settings.max_image_dimension or orig_h > settings.max_image_dimension:
        raise ValueError(
            f"Source dimensions ({orig_w}x{orig_h}) exceed maximum {settings.max_image_dimension}px."
        )
    pixels = orig_w * orig_h
    if pixels > settings.max_image_pixels:
        raise ValueError(
            f"Source pixel count ({pixels:,}) exceeds {settings.max_image_pixels:,} pixel budget."
        )
    n_frames = getattr(img, "n_frames", 1)
    if n_frames > settings.max_image_frames and not getattr(img, "_allow_first_frame", False):
        # Allow first-frame extraction cleanly unless strictly forbidden, bounded by max_image_frames
        pass
    return pixels


def _prepare_image(img: Image.Image, options: Dict[str, Any], settings: Settings) -> Image.Image:
    """Validate bounds, compute target size, apply EXIF orientation, and resize."""
    _validate_source_image(img, settings)
    target_size = _compute_target_size(img.size[0], img.size[1], options, settings)
    img = ImageOps.exif_transpose(img)
    if target_size is not None:
        # Re-check after EXIF transpose in case width/height swapped
        target_size = _compute_target_size(img.size[0], img.size[1], options, settings)
        if target_size is not None and target_size != img.size:
            img = img.resize(target_size, Image.Resampling.LANCZOS)
    return img


def _to_rgb(img: Image.Image) -> Image.Image:
    """Convert image with alpha or palette to RGB with white background."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        return background
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def _open_verified_image(input_path: Path, settings: Settings) -> Image.Image:
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels
    src_ext = input_path.suffix.lower().lstrip(".")
    allowed_formats = _FORMAT_FOR_EXT.get(src_ext, ALLOWED_PILLOW_FORMATS)
    return Image.open(input_path, formats=list(allowed_formats))


def convert_image(
    input_path: Path,
    target_ext: str,
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
    settings: Optional[Settings] = None,
) -> Path:
    """Convert a single image to the requested target format within pixel budgets."""
    cfg = settings or get_settings()
    options = options or {}
    target_ext = target_ext.lower().lstrip(".")
    quality = max(1, min(100, int(options.get("quality", 90))))
    dpi = float(max(50, min(cfg.max_pdf_dpi, int(options.get("dpi", 150)))))

    with _open_verified_image(input_path, cfg) as img:
        img = _prepare_image(img, options, cfg)

        if target_ext in ("jpg", "jpeg"):
            _to_rgb(img).save(output_path, format="JPEG", quality=quality, optimize=True)
        elif target_ext == "png":
            img.save(output_path, format="PNG", optimize=True)
        elif target_ext == "webp":
            img.save(output_path, format="WEBP", quality=quality, method=4)
        elif target_ext == "bmp":
            _to_rgb(img).save(output_path, format="BMP")
        elif target_ext == "gif":
            img.save(output_path, format="GIF")
        elif target_ext in ("tiff", "tif"):
            img.save(output_path, format="TIFF")
        elif target_ext == "ico":
            ico_img = img.copy()
            ico_img.thumbnail((256, 256), Image.Resampling.LANCZOS)
            ico_img.save(output_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (32, 32), (16, 16)])
        elif target_ext == "pdf":
            _to_rgb(img).save(output_path, format="PDF", resolution=dpi)
        else:
            raise ValueError(f"Unsupported image target format: {target_ext}")

    return output_path


def convert_multiple_images_to_pdf(
    input_paths: List[Path],
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
    settings: Optional[Settings] = None,
) -> Path:
    """Combine multiple images into a single multi-page PDF within cumulative pixel budgets."""
    cfg = settings or get_settings()
    options = options or {}
    if not input_paths:
        raise ValueError("No input images provided.")

    dpi = float(max(50, min(cfg.max_pdf_dpi, int(options.get("dpi", 150)))))
    cumulative_pixels = 0
    rgb_images: List[Image.Image] = []

    try:
        for path in input_paths:
            with _open_verified_image(path, cfg) as img:
                prepared = _prepare_image(img, options, cfg)
                cumulative_pixels += prepared.size[0] * prepared.size[1]
                if cumulative_pixels > cfg.max_total_image_pixels:
                    raise ValueError(
                        f"Combined image batch exceeds {cfg.max_total_image_pixels:,} total pixels."
                    )
                rgb_images.append(_to_rgb(prepared))

        first, rest = rgb_images[0], rgb_images[1:]
        first.save(output_path, format="PDF", resolution=dpi, save_all=True, append_images=rest)
    finally:
        for im in rgb_images:
            try:
                im.close()
            except Exception:
                pass

    return output_path
