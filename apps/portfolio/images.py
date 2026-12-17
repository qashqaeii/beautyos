"""Safe, bounded WebP processing for newly uploaded portfolio photos."""
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps, UnidentifiedImageError


MAX_SIDE = 1800


def optimize_portfolio_image(upload):
    """Return a new WebP upload; never rewrite or delete existing stored media."""
    if upload is None:
        return None
    try:
        upload.seek(0)
        with Image.open(upload) as original:
            original.load()
            if original.format not in ("JPEG", "PNG", "WEBP"):
                raise ValueError("Unsupported portfolio image format")
            if original.width * original.height > 25_000_000:
                raise ValueError("Portfolio image dimensions exceed the limit")
            image = ImageOps.exif_transpose(original)
            image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
            result = BytesIO()
            image.save(result, format="WEBP", quality=84, method=5)
    except (UnidentifiedImageError, OSError, ValueError):
        raise ValueError("تصویر قابل پردازش نیست.") from None
    finally:
        upload.seek(0)
    name = f"{Path(upload.name).stem[:48]}-{uuid4().hex[:12]}.webp"
    return SimpleUploadedFile(name, result.getvalue(), content_type="image/webp")
