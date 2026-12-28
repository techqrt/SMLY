from django.conf import settings
from django.core.files.storage import FileSystemStorage


class PrivateStorage(FileSystemStorage):
    """Files have no public URL. Signed downloads come with the first upload module."""

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("location", settings.PRIVATE_MEDIA_ROOT)
        super().__init__(*args, **kwargs)

    def url(self, name: str) -> str:
        raise NotImplementedError("Private files are not served by URL")
