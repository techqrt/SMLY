"""The `archive` app lives in the archive database, and nothing else does."""

DATABASE = "archive"


class ArchiveRouter:
    def db_for_read(self, model, **hints) -> str | None:
        return DATABASE if model._meta.app_label == "archive" else None

    db_for_write = db_for_read

    def allow_migrate(self, db: str, app_label: str, **hints) -> bool:
        return (app_label == "archive") == (db == DATABASE)
