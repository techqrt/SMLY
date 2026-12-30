"""Private uploads: the type is decided by content, and a file opens only through a short-lived link."""
from pathlib import PurePosixPath

from django.core import signing
from django.http import FileResponse, Http404
from rest_framework.exceptions import ValidationError

from smly.constants import Constants

MAX_BYTES = 5 * 1024 * 1024
LINK_SECONDS = 300
PDF = "application/pdf"
PNG = "image/png"
JPEG = "image/jpeg"
IMAGES = (PNG, JPEG)
# The first bytes decide the type; the name and the client's claim are not trusted.
SIGNATURES = ((b"%PDF-", PDF, ".pdf"), (b"\x89PNG\r\n\x1a\n", PNG, ".png"), (b"\xff\xd8\xff", JPEG, ".jpg"))


def safe_name(name: str, content_type: str) -> str:
    """Ends the name with the type found in the content, so `run.exe` cannot be saved as one."""
    suffix = next((end for _, kind, end in SIGNATURES if kind == content_type), "")
    endings = (suffix, ".jpeg") if content_type == JPEG else (suffix,)
    if not suffix or name.lower().endswith(endings):
        return name[-150:]
    return name[: 150 - len(suffix)] + suffix


def check_upload(upload, allowed: tuple, field: str = "file", max_bytes: int = MAX_BYTES) -> tuple:
    """Returns (content type, suffix, original name without folders)."""
    if upload.size > max_bytes:
        raise ValidationError({field: f"At most {max_bytes // (1024 * 1024)} MB"})
    head = upload.read(8)
    upload.seek(0)
    for start, kind, suffix in SIGNATURES:
        if kind in allowed and head.startswith(start):
            return kind, suffix, safe_name(PurePosixPath(upload.name.replace("\\", "/")).name[:150], kind)
    wanted = "PDF, PNG and JPG" if PDF in allowed else "PNG and JPG"
    raise ValidationError({field: f"Only {wanted} files"})


def make_token(salt: str, claim: dict) -> str:
    return signing.dumps(claim, salt=salt)


def read_token(salt: str, token: str) -> dict:
    try:
        return signing.loads(token, salt=salt, max_age=LINK_SECONDS)
    except signing.BadSignature:
        raise ValidationError({"link": Constants.link_expired}) from None


def download(stored, name: str, content_type: str) -> FileResponse:
    name = safe_name(name, content_type)
    try:
        content = stored.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    response = FileResponse(content, as_attachment=True, filename=name, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response
