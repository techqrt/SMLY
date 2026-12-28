# Implementation Status

**Active module:** none · M00–M02 done · **Next:** M03 plan (awaiting the user)

## Log
### 2026-12-28 — M02 Organization, societies, admins built
- `smly_apps/organizations`: urls, controllers, views, serializers, dataclasses,
  `settings_registry.py`, migration 0002 (address, contacts, `settings`).
- APIs: `super-admin/` organizations, settings, societies, admins; `societies/` with detail
  and settings.
- Shared changes: `by_method`, `IsMember`, `TenantScope.selected_society_id`, `__exact`
  filters, `Conflict`, `envelope`/`page_of` moved to `common/swagger.py`,
  `create_rwp_admin` allows one organization.
- Beyond the plan: organization settings act as society defaults.
- Results: 114 tests and schema validation pass on PostgreSQL 16.2. No live-server run.
- Next: plan M03 (roles and permissions) when the user asks.
### 2026-12-28 — M02 plan
- RWP confirmed as the only organization (ADR 022). Wrote `docs/M02_PLAN.md`. No code.
- Next: user approves and answers its two questions.
### 2026-12-28 — M01 Accounts and login built
- `smly_apps/accounts`: controllers, views, models (user, session, otp), serializers,
  dataclasses, OTP, sessions, authentication, throttles, sender, urls, migration 0002.
- APIs: 14 routes under `/api/v1/auth/` (spec list without `permissions/`).
- Changed M00: authentication class, settings, `create_rwp_admin` phone format,
  `Membership.in_force`, tests, `local.py` shutdown.
- Differs from plan: request serializers and dataclasses are one `auth.py` each, not one
  file per action.
- Results: 86 tests pass on PostgreSQL 16.2; live flow checked; app refuses the console
  sender with `DEBUG` off. Not tried: real Redis, a real SMS/email provider.
- Known limits: 10 attempts/hour per identifier means someone can lock another person out
  of sign-in for an hour; a real sender must be asynchronous to avoid timing disclosure.
- Next: plan M02 when the user asks.
### 2026-12-28 — M01 plan
- Wrote `docs/M01_PLAN.md`. No code, no tests.
- Proposes dropping the SimpleJWT blacklist from ADR 008 and moving `auth/permissions/` to M03.
- Next: user approves and answers the phone format and self-registration questions.
### 2026-12-28 — M00 Foundation built
- `git init` (no commits). Created `backend/` (`smly`, `smly_apps`: common, accounts,
  organizations, access, audit, testsupport), `scripts/local.py`, `.env.example`,
  `.gitignore`, `docker-compose.yml`.
- Tables: users, organizations, societies, roles, memberships, audit_logs.
- APIs: `GET /health/`, schema and Swagger UI. Command: `create_rwp_admin`.
- Results: check, migration check, schema validation and 54 tests pass on PostgreSQL 16.2.
  Live server: health 503 with Redis absent (expected), bootstrap idempotent.
- Not tried: real Redis, Celery worker, Docker compose.
- Added beyond the plan: private storage class, `SECURE_HTTPS` setting (default True).
- Next: plan M01 (accounts and login) when the user asks.

### 2026-12-28 — M00 plan
- ADRs 004–014 accepted; marketplace browse-and-book recorded (ADR 015);
  `MASTER_PROMPT.md` stays as is.
- Wrote `docs/M00_PLAN.md`. No code, no tests.
- Blocker for verification: no PostgreSQL, Redis, Docker or Homebrew found locally.
- Next: user approves the plan.

### 2026-12-28 — Bootstrap verification
- Created `docs/BOOTSTRAP_REPORT.md`; updated `CLAUDE.md` and project-control files.
- Read more of PMS and scanned it. No application code, migrations or PMS edits; no tests run.
- Next: user decides ADRs 004–014, whether the pasted brief replaces `MASTER_PROMPT.md`,
  and marketplace scope; then M00.

### 2026-12-28 — Planning
- Added `MASTER_PROMPT.md`, `CLAUDE.md`, `project-control/` (7 files), `docs/SMLY_SPEC.txt`.
- Reviewed PMS (sampled). No application code written; no tests run.
