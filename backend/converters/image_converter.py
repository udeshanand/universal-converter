from pathlib import Path
from typing import Any, Dict, List, Optional
from PIL import Image, ImageOps

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIF_SUPPORTED = True
except ImportError:
    HEIF_SUPPORTED = False


IMAGE_EXTENSIONS = {
    "png", "jpg", "jpeg", "webp", "bmp", "gif", "tiff", "tif", "ico",
    "heic", "heif", "avif",
}

IMAGE_TARGETS = ["png", "jpg", "webp", "bmp", "gif", "tiff", "ico", "pdf"]


def _prepare_image(img: Image.Image, options: Dict[str, Any]) -> Image.Image:
    """Apply EXIF orientation and optional resizing."""
    img = ImageOps.exif_transpose(img)

    width = options.get("width")
    height = options.get("height")
    keep_aspect = options.get("keep_aspect", True)

    if width or height:
        orig_w, orig_h = img.size
        target_w = int(width) if width else None
        target_h = int(height) if height else None

        if keep_aspect:
            if target_w and target_h:
                img.thumbnail((target_w, target_h), Image.Resampling.LANCZOS)
            elif target_w:
                ratio = target_w / orig_w
                img = img.resize((target_w, max(1, int(orig_h * ratio))), Image.Resampling.LANCZOS)
            elif target_h:
                ratio = target_h / orig_h
                img = img.resize((max(1, int(orig_w * ratio)), target_h), Image.Resampling.LANCZOS)
        else:
            new_w = target_w or orig_w
            new_h = target_h or orig_h
            img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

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


def convert_image(
    input_path: Path,
    target_ext: str,
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
) -> Path:
    """Convert a single image to the requested target format."""
    options = options or {}
    target_ext = target_ext.lower().lstrip(".")
    quality = max(1, min(100, int(options.get("quality", 90))))

    with Image.open(input_path) as img:
        img = _prepare_image(img, options)

        if target_ext in ("jpg", "jpeg"):
            rgb = _to_rgb(img)
            rgb.save(output_path, format="JPEG", quality=quality, optimize=True)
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
            _to_rgb(img).save(output_path, format="PDF", resolution=150.0)
        else:
            raise ValueError(f"Unsupported image target format: {target_ext}")

    return output_path


def convert_multiple_images_to_pdf(
    input_paths: List[Path],
    output_path: Path,
    options: Optional[Dict[str, Any]] = None,
) -> Path:
    """Combine multiple images into a single multi-page PDF."""
    options = options or {}
    if not input_paths:
        raise ValueError("No input images provided")

    rgb_images: List[Image.Image] = []
    for path in input_paths:
        with Image.open(path) as img:
            prepared = _prepare_image(img, options)
            rgb_images.append(_to_rgb(prepared))

    first, rest = rgb_images[0], rgb_images[1:]
    first.save(output_path, format="PDF", resolution=150.0, save_all=True, append_images=rest)
    return output_path
