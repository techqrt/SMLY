# Agent Rules

Binding rules: `MASTER_PROMPT.md` sections 3 and 6–9. This file collects what we learn.

## Standing
- Work on one module at a time; get plan approval first.
- Never edit `PMS_extracted/`. Never print or copy values from its `.env` or settings.
- Do not commit or push unless asked.

## Inherited PMS patterns that must NOT be copied
(evidence in `RESEARCH_EVIDENCE.md`)
- Client-chosen role at public registration.
- OTP lookup without the user identifier; `random` for OTPs.
- Plaintext password fallback.
- Client-controlled ORM filter field; search/filter that replaces the scoped queryset.
- Permission checks based on substrings of the URL path.
- One stored access token per user.
- Raw exception text in responses; hardcoded secrets; `DEBUG=True`, open hosts and CORS.
- `AUTH_USER_MODEL` pointing at `auth.User` beside a separate custom user table.

- Endpoints with no permission declared and no DRF default, so `AllowAny` applies.
- No database constraints, indexes or row locks.

## From the 2026-12-28 brief
- Per feature: understand, investigate, compare with PMS (name the files), plan, wait for
  approval, build, test, update memory, report, stop.
- Set a deny-by-default permission class and test that every endpoint declares one (M00).

## Learned during the build

### 2026-12-28 — M00
- Gate endpoints with `has_role(...)`; query with `for_scope(request.scope)`. The scope is
  limited to societies where the user holds an allowed role.
- A society or object id from the client must be checked against `request.scope` before use,
  including on create.
- Each list endpoint builds its serializer with `get_all_serializer` (sort/filter allowlist).
- Call `record_audit` inside the same transaction as the change.
- New routes need `permission_classes`; `test_routes.py` fails otherwise.
- Test with `backend/.venv/bin/python backend/scripts/local.py test`.
- Background shell jobs ignore `SIGINT`: stop a test server with `kill -TERM` on its PID.

### 2026-12-28 — M01
- Raising inside `transaction.atomic()` undoes counters and revocations. Commit first, raise
  outside (`OtpService.consume`, `SessionService.rotate`).
- Public endpoints set no authenticator; raise `Unauthorized`, or DRF answers 403, not 401.
- Keep `NUM_PROXIES` set, or clients can spoof `X-Forwarded-For` past IP limits.
- Tests get tokens from `access_token_for(user)`: a token without a session is rejected.
- Test locking with `TransactionTestCase` and threads.
- `pgserver` leaves PostgreSQL running if Python dies on a signal; `local.py` handles `SIGTERM`.
- Check that a port is free before a smoke test.

### 2026-12-28 — M02
- Several methods on one path: one `api_view` with `by_method(...)` and `extend_schema(methods=...)`.
  Give list routes an explicit `operation_id`, or schema validation fails.
- Declare id and boolean filters as `field__exact`; plain fields match partially.
- `request.scope` lists active societies only. RWP management queries by organization, so
  deactivated societies stay visible (`visible_societies`).
- Audit edits with `apply_changes`, which records only what differed.
- RWP is the only organization; `create_rwp_admin` refuses a second one.

### 2026-12-28 — M03
- New endpoints gate on `has_permission(Perm.x)`, not role names.
- A new permission goes in `permission_registry.py` and in a data migration with its default
  grants; a test compares the registry with the table.
- Commit messages carry no `Co-Authored-By: Claude` line (user, 2026-12-28).
- A role change is read per request; do not cache permissions without invalidation.

### 2026-12-28 — M04
- Every unit write locks the society row first (`lock_society`), then reads what it checks.
  Later modules that depend on a flat being active must take the same lock.
- A new default grant changes M03's expected permission lists in `test_roles.py`.

### 2026-12-29 — M05 part A
- Start and end occupancies only through `residents/occupancy.py`, which keeps roles in step.
- Resident access is per flat (`residents/access.py`), never just the `owner` or `tenant` role.
- A response to a resident never carries another account's name, phone or email
  (`family_rows`, `BASIC_COLUMNS`). Part B invitations must follow this, and renaming an
  account does not change what residents see.
- A field called `date` in a dataclass shadows the type: import `datetime as dt`.

### 2026-12-29 — M05 part B
- Hire and remove staff only through `staff/employment.py`, which keeps the guard role in step.
- Anything that sends a message needs a per-recipient limit that revoke-and-recreate cannot reset.

### 2026-12-29 — M06
- Money moves only through `finance/ledger.py` with the fund locked (`lock_funds`). M07 to M09
  add entry types there; each module reverses its own.
- DRF's JSON turns `Decimal` into a float: write money with `money_rows`.
- A `POST` that moves money takes an `Idempotency-Key`.
(add dated entries: what happened → rule)
