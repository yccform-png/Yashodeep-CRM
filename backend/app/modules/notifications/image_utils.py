import io
import logging
from typing import Tuple
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)


def compress_screenshot_for_ai(
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
    max_dimension: int = 1280,
    quality: int = 80,
    skip_if_under_bytes: int = 200_000,
) -> Tuple[bytes, str]:
    """
    Compresses and resizes an incoming verification screenshot in memory for fast AI Vision analysis.

    - Fixes EXIF orientation so rotated phone screenshots stay upright.
    - Skips re-encoding if already small (<= skip_if_under_bytes and <= max_dimension) and JPEG/WebP.
    - Converts RGBA/transparency onto a white RGB background and encodes as optimized JPEG.
    - Uses LANCZOS downscaling so small text (UTR numbers, amounts, timestamps) remains crisp.
    """
    if not image_bytes:
        return image_bytes, mime_type

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            width, height = img.size
            longest_side = max(width, height)

            # Fast-path: already compact JPEG/WebP within target dimensions
            if (
                len(image_bytes) <= skip_if_under_bytes
                and longest_side <= max_dimension
                and mime_type in ("image/jpeg", "image/jpg", "image/webp")
            ):
                logger.info(
                    f"[ImageCompress] Skipped (already compact: {len(image_bytes)} bytes, {width}x{height})"
                )
                return image_bytes, "image/jpeg" if mime_type == "image/jpg" else mime_type

            # Downscale proportionally if larger than max_dimension
            if longest_side > max_dimension:
                scale = max_dimension / float(longest_side)
                new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
                img = img.resize(new_size, Image.Resampling.LANCZOS)

            # Convert alpha/palette modes to RGB on white background for JPEG
            if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
                rgba_img = img.convert("RGBA")
                background = Image.new("RGB", rgba_img.size, (255, 255, 255))
                background.paste(rgba_img, mask=rgba_img.split()[3])
                img = background
            elif img.mode != "RGB":
                img = img.convert("RGB")

            out_buffer = io.BytesIO()
            img.save(out_buffer, format="JPEG", quality=quality, optimize=True)
            compressed_bytes = out_buffer.getvalue()

            logger.info(
                f"[ImageCompress] {len(image_bytes):,}B ({width}x{height}) -> "
                f"{len(compressed_bytes):,}B ({img.size[0]}x{img.size[1]}) JPEG q={quality}"
            )
            return compressed_bytes, "image/jpeg"
    except Exception as exc:
        logger.warning(f"[ImageCompress] Compression failed, falling back to original bytes: {exc}")
        return image_bytes, mime_type
