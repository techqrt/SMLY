"""Opens a backup into a database or folder that is empty. It never writes over anything."""
import subprocess
import tarfile
import tempfile
from pathlib import Path

import psycopg
from django.conf import settings

from smly_apps.system.backup.crypto import decrypted, read_key
from smly_apps.system.backup.run import ToolFailed, server_environment, tool


class TargetNotEmpty(Exception):
    pass


def _keys() -> list:
    return [read_key(text) for text in settings.BACKUP_KEYS]


def check(path: Path) -> None:
    """Reads the whole file, so that nothing is restored from a damaged one."""
    with path.open("rb") as source:
        for _ in decrypted(source, _keys()):
            pass


def _holds_tables(alias: str, name: str) -> bool:
    env = server_environment(alias)
    parts = {"PGHOST": "host", "PGPORT": "port", "PGUSER": "user", "PGPASSWORD": "password", "PGSSLMODE": "sslmode"}
    reach = {key: env[variable] for variable, key in parts.items() if env.get(variable)}
    with psycopg.connect(dbname=name, **reach) as link:
        found = link.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname NOT IN ('pg_catalog', 'information_schema')"
        ).fetchone()
    return found[0] > 0


def restore_database(path: Path, into: str, alias: str = "default") -> None:
    """`into` must be an existing empty database on the server of `alias`."""
    check(path)
    if _holds_tables(alias, into):
        raise TargetNotEmpty(f"Database {into} already has tables. Restore into an empty one.")
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(
            [
                tool("pg_restore"), "--no-owner", "--no-privileges", "--exit-on-error", "--single-transaction",
                "--no-password", "--dbname", into,
            ],
            env=server_environment(alias), stdin=subprocess.PIPE, stderr=errors,
        )
        try:
            with path.open("rb") as source:
                for chunk in decrypted(source, _keys()):
                    process.stdin.write(chunk)
        except BrokenPipeError:
            pass
        finally:
            process.stdin.close()
            code = process.wait()
        if code:
            errors.seek(0)
            raise ToolFailed("pg_restore", code, errors.read()[-2000:].decode(errors="replace"))


def restore_files(path: Path, into: Path) -> None:
    check(path)
    if into.exists() and any(into.iterdir()):
        raise TargetNotEmpty(f"Folder {into} is not empty.")
    into.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryFile() as plain:
        with path.open("rb") as source:
            for chunk in decrypted(source, _keys()):
                plain.write(chunk)
        plain.seek(0)
        with tarfile.open(fileobj=plain) as archive:
            # Refuses anything that would land outside the folder.
            archive.extractall(into, filter="data")
