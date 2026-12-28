# SMLY.IO Bootstrap Report (2026-12-28)

For approval. No application code or migrations were written, and PMS was not modified.
PMS paths are relative to `PMS_extracted/PMS/`.

**Coverage.** Read: settings, config, urls, `common/` (core files), authentication, permissions
(parts), activity log, the `legal` employee slice, `property` (routing, parts of views, upload
and mapper utils), `lead` (routing, part of views). Scanned by script: endpoint permission
declarations, query and constraint patterns, tenancy terms. **Not read line by line:** the other
department modules, most property serializers and models. Nothing in PMS was run.

## 1. PMS repository analysis

A property-rental management backend organised by department. Django 5.2.7, DRF 3.16.1,
SimpleJWT, drf-spectacular, PostgreSQL, pandas, python-decouple (`requirements.txt`).
No Celery, Redis, Channels, push, payments or logging setup found.

### Structure and execution flow
`pms/urls.py` → `<app>/urls.py` → controller → `SerializerValidations` → request serializer
`create()` returns a dataclass → `request.params` → `View.<action>_extract` → model method →
`Utils` envelope. Apps live in `pms_apps/<domain>/` with `controllers/`, `views/`, `models/`,
`serializers/{request,response}/<action>/`, `dataclasses/request/<action>/`.

```python
# pms_apps/legal/controllers/legal_employee.py
@extend_schema(description="Add a Legal Employee", request=..., responses=...)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
@SerializerValidations(serializer=LegalEmployeeCreateRequestSerializer).validate
def create_employee(request: Request) -> Response:
    return LegalEmployeeView().create_employee_extract(params=request.params)
```

### Conventions
| Area | What PMS does | Where |
|---|---|---|
| Style | 4 spaces, absolute imports, `snake_case`/`PascalCase`, type hints | README, all modules |
| Controllers | Functions in a class body, no `self`, called on the class | `*/controller*.py` |
| Views | Messages as attributes in `__init__`; `@Common(...).exception_handler` | `legal/views/legal_employee.py` |
| Models | Instance `create`; static `update`, `remove`, `get`, `get_all` returning dicts | `legal/models/legal_employee.py` |
| Envelope | `{status, message, data}` / `{status, message, error}` | `common/utils.py` |
| Errors | `ValidationErrors`, `TokenErrors`; everything else becomes 400 | `common/common.py:44` |
| Lists | Django `Paginator`; `presentPage`, `totalPage`, next/previous URL | `common/utils.py` |
| Query input | `GetAllSerializer`; dates as `dd-mm-yy` | `common/serializers/request/get_all.py` |
| Response mapping | pandas rename to camelCase, `values` picks columns (15 `mapper` copies) | `*/utils.py` |
| Transactions | `transaction.atomic()` in views (91 matching lines) | views |
| Query optimisation | `select_related` 3, `prefetch_related` 1, `select_for_update` 0 | scan |
| Constraints, indexes | No `UniqueConstraint`, `unique_together`, `db_index`, `Index` | scan |
| Uploads | Base64 or URL; decoded, named `.jpg`, local storage | `property/image_utils.py` |
| Audit | Middleware + thread-local + signals, connected to `Lead` only | `activity_log/apps.py` |
| Config | `python-decouple` for DB; `SECRET_KEY` literal | `pms/config.py`, `pms/settings.py` |
| Testing | No test cases; `helper_apis/tests.py` only seeds data | `*/tests.py` |

Naming is not uniform: `serilizers` (lead, helper_apis), `controller.py` beside `controllers/`
(property), `dataclasses/requests` beside `request`, two `GetAll` dataclasses.

### Authentication and authorization
One custom `users` table with fixed `department` and `role` choices, beside
`AUTH_USER_MODEL = 'auth.User'`. 7-day HS256 token, one stored per user. Per-role permission
tables with one boolean each. The permission gate compares URL path segments with module names
(`authentication/authentication.py:65`).

### Security findings in PMS
These matter to whoever runs PMS today, not only to SMLY. Found by reading, not exploited.

| # | Finding | Where |
|---|---|---|
| 1 | 22 endpoints declare no permission (property 11, lead 6, helper 3, activity log 2). No default is set, so DRF applies `AllowAny` | controllers |
| 2 | Any signed-in user, in any department, passes the gate for `activity/admin/logs/`, which returns all users' logs with IPs and emails | `activity_log/`, path gate |
| 3 | Property update and delete check no ownership | `property/views.py:247,511,525` |
| 4 | The gate key `general manager` never matches the path `general-manager` | `authentication.py:65-95` |
| 5 | Public `register` accepts `role`, including Owner and General Manager | `authentication/views.py` |
| 6 | OTP is looked up by code alone; generated with `random` | `authentication/views.py`, `models.py` |
| 7 | Plaintext password fallback | `authentication/views.py` |
| 8 | Search and filter restart from `objects`, dropping earlier scope; filter field is client-controlled | `legal/models/legal_employee.py` |
| 9 | Uploads have no type or size check | `property/image_utils.py` |
| 10 | `DEBUG=True`, hosts `*`, all CORS origins, literal secrets | `pms/settings.py` |

On finding 1: anonymous calls that pass validation should fail with a 500, because
`serializer_validations.py` reads `request.user.user_id`, which `AnonymousUser` lacks. That is
accidental protection and is inferred from the code, not tested.

Other limits: `corsheaders` is installed in settings but missing from `requirements.txt`;
a user with no department would crash the authenticator.

## 2. SMLY existing implementation
No SMLY code. No Django project, apps, models, APIs, dependencies or tests, and no git
repository. Present: `MASTER_PROMPT.md`, `SMLY.IO.docx`, `docs/SMLY_SPEC.txt` (matches the
docx ignoring whitespace), `CLAUDE.md`, `project-control/`. Implemented features: none.
Partially implemented: none. Code-level technical debt: none.

## 3. PMS vs SMLY

| Topic | PMS | SMLY | Action |
|---|---|---|---|
| Layering, envelope, list shape | As above | Same | Adopt |
| URLs | Verb paths (`create/`, `get_all/`) | Spec REST under `/api/v1/` | Adapt |
| Tenancy | No organisation or society concept | Required everywhere | Build new |
| Access | Booleans + URL substrings | Role × permission × membership, default deny | Replace |
| Users | Two user models | One custom user | Replace |
| Sessions | One token per user | Per-device, revocable | Replace |
| Data access | Unscoped static queries | Scoped queryset passed in | Adapt |
| Mapper | pandas, 15 copies | One shared mapper | Adapt |
| Errors | Generic 400, raw text in debug | Correct status codes, no internals | Adapt |
| Money | None with locking | Ledger, locks, idempotency | Build new |
| Integrity | No constraints or indexes | Constraints and indexes by design | Build new |
| Async, real time | None | Celery, Redis, Channels, FCM | Build new |
| Tests | None | Required per module | Build new |

"Tenant" in PMS means a renter. It is unrelated to SaaS tenancy.

## 4. Recommended backend architecture
A modular DRF monolith on PostgreSQL:

```
backend/smly/            settings, config, constants, urls, asgi, celery
backend/smly_apps/common/  envelope, errors, validation, pagination, mapper, tenancy, permissions
backend/smly_apps/<module>/  urls, controllers, views, models, serializers, dataclasses, tests
```

Tenancy: Organization → Society; a membership (user, society, role) decides scope. The
controller resolves the scope, and model methods receive it instead of querying `objects`
freely. Another society's object returns 404. Decisions 001–014 and their status are in
`project-control/ARCHITECTURE_DECISIONS.md`; 004–014 still need approval.

## 5. Database and dependency observations
PMS relations: one-to-one profile per role on `User`; `Property` → details, photos,
assignment (tenant = `Lead`). `Property.created_by/assigned_to` use `DO_NOTHING`.
None of it carries over as tables.

SMLY dependency chain:
`common → accounts → organizations/societies → roles → units → residents/staff`, then
finance core → maintenance → payments, and security → visitors. Audit writing and file
storage belong in the foundation. Money tables use `PROTECT`, never cascade.

## 6. Coding standards and rules
Section 6 and 7 of `MASTER_PROMPT.md`, plus `project-control/AGENT_RULES.md`. Added from this
review: set `DEFAULT_PERMISSION_CLASSES` to deny; add a test that fails if any endpoint lacks
a permission declaration; declare constraints and indexes per model; lock money rows.

## 7. Risks and gaps

| Risk | Response |
|---|---|
| Copying PMS copies its access flaws | Default deny and the endpoint test, in M00 |
| Cross-society leak through search, tasks, sockets | Scoped base queryset, cross-society tests |
| RBAC (M03) comes after societies (M02), which needs permission checks | Put membership and a minimal role check in M00/M01; M03 adds editable permissions |
| Visitor approval (P0) needs notifications (P1) | Minimal dispatcher in M11 (ADR 011) |
| Marketplace is in the brief and spec, with no listing or booking endpoints | Decide scope before M12 |
| Payment account model unknown | Answer before M08 |
| SMLY has no version control | `git init` before M00 |
| Spec features without endpoints | See the registry |

## 8. Feature registry
`project-control/FEATURE_REGISTRY.md`: M00–M20, all **Not started**.

## 9. P0 roadmap
| Step | Modules | Done when |
|---|---|---|
| 1 | M00 foundation | Envelope, scoping, default deny, audit writer, `/health/`, tests run on PostgreSQL |
| 2 | M01–M03 accounts, societies, roles | Role-allowed, role-denied and cross-society tests pass |
| 3 | M04–M05 units, residents, staff | Ownership checks on every ID |
| 4 | M06–M09 ledger, billing, payments, finance | Retries and duplicate webhooks cause no double entry |
| 5 | M10–M11 security, visitors | Approval state machine and socket isolation tested |

## 10. Project memory status
`CLAUDE.md` and all seven `project-control/` files exist and are updated with this review.

The brief pasted on 2026-12-28 is longer than the saved `MASTER_PROMPT.md`. It adds the
nine-step per-feature workflow with a test list, a PMS reference file list in every plan,
the marketplace, and stage-by-stage module lists. The saved file was left unchanged.

## Decisions needed
1. Approve ADRs 004–014 and assign M00?
2. Should the pasted brief replace `MASTER_PROMPT.md`?
3. Is the marketplace a browse-and-book feature for residents and admins, or only a provider directory?
