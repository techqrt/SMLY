"""A photo is redrawn before it is kept, so nothing hidden in the file (location, camera) stays."""
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps
from rest_framework.exceptions import ValidationError

MAX_PIXELS = 50_000_000


def without_metadata(upload, field: str = "file") -> ContentFile:
    """For a PNG or JPG that passed `check_upload`. The turn a phone recorded is applied first."""
    try:
        upload.seek(0)
        with Image.open(upload, formats=("PNG", "JPEG")) as source:
            if source.width * source.height > MAX_PIXELS:
                raise ValidationError({field: "This picture is too large"})
            kind = source.format
            picture = ImageOps.exif_transpose(source)
            picture.info = {k: v for k, v in picture.info.items() if k in ("icc_profile", "transparency")}
            out = BytesIO()
            options = {"quality": 90} if kind == "JPEG" else {}
            picture.save(out, kind, icc_profile=picture.info.get("icc_profile"), **options)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise ValidationError({field: "This picture cannot be read"}) from None
    return ContentFile(out.getvalue())
