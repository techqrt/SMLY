# M00 Foundation: Plan (2026-12-28)

Status: **approved and built** (2026-12-28). Results: `project-control/IMPLEMENTATION_STATUS.md`.

## 1. Requirement
The base every later module builds on: project skeleton, common request/response layer,
tenancy, default-deny access, audit writer, private storage setting, Celery and a health
check. No business features and no login flows.

## 2. Existing implementation
None. There is no SMLY code.

## 3. PMS reference files (under `PMS_extracted/PMS/`)
| SMLY piece | PMS reference | Change |
|---|---|---|
| Settings, env | `pms/settings.py`, `pms/config.py`, `pms/constants.py` | All secrets from env; safe defaults |
| Request flow | `property/controller.py`, `common/serializer_validations.py` | Decoded `query_params`; no merge into body |
| Errors, envelope | `common/common.py`, `common/utils.py` | Correct status codes; no exception text |
| Lists | `common/serializers/request/get_all.py` | `limit` maximum; sort/filter allowlist |
| Mapper | `legal/utils.py` | One mapper, no pandas |
| Audit | `activity_log/` | Explicit writer; `contextvars`; no signals |
| Swagger | `common/swagger.py` | Schema restricted outside debug |

## 4. Scope change to approve
The registry lists only a "tenancy base". M00 also needs these tables, with no APIs:

- **User:** Django requires the custom user before the first migration, and changing it later
  is very difficult.
- **Organization, Society:** every scoped row has a foreign key to them.
- **Role, Membership:** M02 endpoints need permission checks before M03 exists.

M01 adds login, OTP and sessions. M02 adds organization and society APIs and settings.
M03 adds Permission tables and editable roles.

## 5. Files to create
```
backend/
  manage.py  requirements.txt  .env.example
  smly/            settings, config, constants, urls, asgi, wsgi, celery
  smly_apps/
    common/        responses, exceptions, serializer_validations, pagination, mapper,
                   tenancy, permissions, models, middleware, swagger, health, tests/
    accounts/      User model, tests/
    organizations/ Organization, Society, create_rwp_admin command, tests/
    access/        Role, Membership, seeded roles, tests/
    audit/         AuditLog, record_audit(), tests/
.gitignore  docker-compose.yml   (PostgreSQL, Redis)
```
Modified: `CLAUDE.md` and `project-control/`. Nothing in PMS.

## 6. Database
| Table | Main fields | Constraints |
|---|---|---|
| `users` | phone, email, name, password, is_active | phone unique; email unique (stored lowercase); at least one of the two |
| `organizations` | name, is_active | |
| `societies` | organization, name, code, is_active | unique (organization, code) |
| `roles` | code, name, level, is_system, is_active | code unique |
| `memberships` | user, organization, society (null for RWP), role, is_active | two partial unique constraints (with and without society) |
| `audit_logs` | actor, organization, society, action, entity type and id, old, new, IP, agent, time | append-only; indexes on (society, time) and (entity type, id) |

Foreign keys use `PROTECT`. Records are deactivated, not deleted.
Seeded roles: `rwp_super_admin`, `society_admin`, `owner`, `tenant`, `family_member`,
`guard`, `service_provider`.
The rule that a membership's society belongs to its organization is enforced in the model.

## 7. API
| Endpoint | Access | Returns |
|---|---|---|
| `GET /health/` | Public | Database and Redis up/down; 503 if either is down; no versions |
| `GET /api/schema/` and Swagger UI | Staff (open when `DEBUG`) | OpenAPI schema |

Django admin is off unless enabled by an environment flag, because it bypasses tenant scoping.

## 8. Business logic
- **Scope:** built from the user's active memberships. An RWP admin sees every society in
  their own organization. `X-Society-Id` may only pick among the user's societies.
- **Scoped data access:** `for_scope(scope)` queryset on an abstract `SocietyScopedModel`;
  search and filters narrow it.
- **Bootstrap:** `create_rwp_admin` creates the organization, user and membership; running it
  twice changes nothing.
- **Audit:** called inside the caller's transaction, so it rolls back with it. Passwords,
  tokens and OTPs are redacted.
- **Celery:** app and settings only; no scheduled jobs.

## 9. Validation and permissions
- DRF default permission denies everything; each endpoint states its own.
- A test walks every route and fails if one has no explicit permission.
- List input: `page_num` ≥ 1, `limit` ≤ 100, `sort_by`/`filter_key` from the endpoint's
  allowlist, dates as `YYYY-MM-DD`. Invalid values return 400.
- Errors: 400, 401, 403, 404 (also for another tenant's object), 409 conflict, 500 with a
  generic message and a logged traceback.

## 10. Tests (PostgreSQL, Django test runner)
| Area | Cases |
|---|---|
| Envelope | Success, each error status, no internal text in responses |
| Input | Missing fields, URL-encoded values, limit cap, disallowed sort/filter |
| Access | Default deny, route walk, anonymous and wrong role |
| Isolation | Two organizations, two societies: foreign header, foreign object id, inactive membership or user, search does not widen scope |
| Integrity | Duplicate membership and society code, user without phone or email, repeated bootstrap |
| Audit | Append-only, redaction, rollback |
| Health | Up, database down, Redis down |

Plus `check`, `makemigrations --check` and schema generation. Cross-society cases use a
test-only scoped model, since M00 has no business tables.

## 11. Dependencies
| Package | Version | Why |
|---|---|---|
| Django | 5.2.20 | ADR 012 |
| djangorestframework | 3.18.3 | API |
| djangorestframework-simplejwt | 5.5.1 | Authentication class; flows in M01 |
| drf-spectacular | 0.30.0 | Schema |
| psycopg | 3.3.11 | Django recommends it over psycopg2, which PMS uses |
| celery[redis] | 5.7.0 | Background jobs |
| django-cors-headers | 4.9.0 | Explicit allowed origins |
| python-decouple | 3.8 | As PMS |

PostgreSQL 14 or higher. Channels arrives in M11 with the first WebSocket. A cloud storage
library arrives with the first upload module, once a provider is chosen; M00 only defines a
private local storage with no public URL.

## 12. Risks
- **Local services:** PostgreSQL, Redis, Docker and Homebrew were not found on this machine.
  Without PostgreSQL and Redis, M00 cannot be verified.
- **User model:** hard to change after the first migration, so check section 6.
- **No version control:** nothing can be rolled back.
- **Compatibility:** nothing to break.
