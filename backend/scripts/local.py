"""Runs the project against the bundled PostgreSQL, with no installed server.

    python scripts/local.py test               check, migration check, schema, tests
    python scripts/local.py manage <command>   any manage.py command on a local database
"""
import os
import signal
import subprocess
import sys
from pathlib import Path

import pgserver

BACKEND = Path(__file__).resolve().parent.parent


def run(args: list, env: dict) -> int:
    return subprocess.run([sys.executable, "manage.py", *args], cwd=BACKEND, env=env).returncode


def environment(data_dir: Path, settings: str) -> dict:
    env = dict(os.environ)
    env.update(DB_HOST=str(data_dir), DB_NAME="postgres", DB_USER="postgres", DB_PASSWORD="", DB_PORT="5432")
    env["DJANGO_SETTINGS_MODULE"] = settings
    env["SECURE_HTTPS"] = "False"
    env["CACHE_URL"] = "locmem"
    env["ARCHIVE_DB_NAME"] = "smly_archive"
    env.setdefault("PG_BIN_DIR", str(Path(pgserver.__file__).parent / "pginstall" / "bin"))
    return env


def main() -> int:
    mode, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if mode not in ("test", "manage"):
        print(__doc__)
        return 2
    # Exit normally on SIGTERM, so that pgserver stops the database it started.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    data_dir = BACKEND / ".pgdata" / mode
    data_dir.mkdir(parents=True, exist_ok=True)
    server = pgserver.get_server(data_dir)  # stopped when this process exits
    server.psql("select 1;")
    if "smly_archive" not in server.psql("select datname from pg_database;"):
        server.psql("create database smly_archive;")

    if mode == "manage":
        env = environment(data_dir, "smly.settings")
        env.setdefault("SECRET_KEY", "local-development-only-not-for-deployment-0123456789")
        env.setdefault("DEBUG", "True")
        return run(args, env)

    env = environment(data_dir, "smly.settings_test")
    env.update(SECRET_KEY="test-only-secret-key-0123456789-abcdefghijklmnop", DEBUG="False", ADMIN_ENABLED="False")
    steps = [
        ["check"],
        ["makemigrations", "--check", "--dry-run"],
        ["spectacular", "--validate", "--fail-on-warn", "--file", os.devnull],
        ["test", "smly_apps", "--noinput", *args],
    ]
    failed = [step[0] for step in steps if run(step, env) != 0]
    print("FAILED: " + ", ".join(failed) if failed else "ALL STEPS PASSED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
