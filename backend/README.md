# SMLY.IO backend

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python scripts/local.py test
.venv/bin/python scripts/local.py manage migrate
.venv/bin/python scripts/local.py manage create_rwp_admin --organization RWP --phone <phone>
.venv/bin/python scripts/local.py manage runserver
```

`scripts/local.py` uses PostgreSQL binaries bundled by `pgserver`; nothing is installed
system wide. Redis is not bundled: without it `/health/` returns 503 and background jobs do
not run. For deployment, set the variables in `.env.example` and use real services.

## Background jobs

Scheduled jobs (nightly archive, daily billing, payment checks) run only while Redis, one
worker and exactly one scheduler are running:

```bash
.venv/bin/celery -A smly worker -l info
.venv/bin/celery -A smly beat -l info
```

Schedule times in `smly/settings.py` are UTC. The archive runs at 20:30 UTC, 02:00 in India.
`manage archive_old_records` runs the same archive by hand.
