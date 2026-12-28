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
