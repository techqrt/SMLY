# Research Evidence (2026-12-28)

## PMS review
Read: settings, urls, config, constants, common, authentication, `legal` (full slice),
`property` (parts), activity_log, scaffolder, README, git log (86 commits).
Sampled, not exhaustive. The other modules were not read line by line.

**What it is:** a property management backend (departments, leads, properties, tenants) —
not a society product. Django 5.2.7, DRF 3.16.1, SimpleJWT, drf-spectacular, PostgreSQL,
pandas, python-decouple. No Celery, Redis or Channels seen.

**Patterns to keep**
- App per domain under `pms_apps/`, `db_table` set explicitly.
- `<X>Controller` static methods: `extend_schema`, `api_view`, `permission_classes`,
  `SerializerValidations` (`common/serializer_validations.py`).
- Request serializer `create()` returns a dataclass placed on `request.params`.
- `<X>View.<action>_extract` wrapped by `Common().exception_handler`
  (`common/common.py:44`) and `transaction.atomic()`.
- Model methods `create/update/remove/get/get_all`.
- Envelope and pagination in `common/utils.py`; `GetAllSerializer` query params.
- Activity log: request middleware + signals storing old/new field values.
- README rules: naming, single responsibility, type hints, avoid nesting and `try/except`.

**Problems (paths under `PMS_extracted/PMS/`)**
| Problem | Where |
|---|---|
| Public `register` accepts `role`, including "Owner" and "General Manager" | `pms_apps/authentication/views.py:52,67`; `serializers_auth.py:7` |
| OTP checked by code alone, so a guess can match any user with a live OTP | `authentication/views.py:180` |
| Plaintext password fallback | `authentication/views.py:140` |
| Search/filter restart from `objects`, dropping earlier narrowing | `legal/models/legal_employee.py:97-101` |
| `filter_key` passed into ORM lookup unchecked | same, line 98 |
| Permissions inferred from URL path segments | `authentication/authentication.py:91` |
| Single access token per user | `authentication/authentication.py:33` |
| Query params merged into body without URL decoding | `common/serializer_validations.py:18`; `common/utils.py` |
| `DEBUG=True`, hosts `*`, all CORS origins, literal `SECRET_KEY` and test DB password | `pms/settings.py` |
| `send_otp_sms` is an empty stub | `authentication/utils.py` |
| No test cases; `helper_apis/tests.py` only seeds data (corrects the earlier entry) | `pms_apps/*/tests.py` |
| Scaffolder points at another project's folders (`remedizz`) | `common/management/commands/generate_app.py` |

`pms/.env` is not tracked by git.

## Second pass (details in `docs/BOOTSTRAP_REPORT.md`)
- 22 endpoints lack `permission_classes`; no default set, so `AllowAny` applies:
  https://www.django-rest-framework.org/api-guide/permissions/
- Admin activity log open to any signed-in user; property update/delete lack ownership checks.
- Path gate key `general manager` never matches `general-manager`.
- No `select_for_update`, constraints or indexes; 15 `mapper` copies.
- `corsheaders` missing from `requirements.txt`; no organisation/society concept.
- PMS was not run; other department modules were not read line by line.

## Local environment (2026-12-28)
arm64, Python 3.12.6, no PostgreSQL, Redis, Docker or Homebrew. `pgserver` 0.1.4 runs
PostgreSQL 16.2 from the virtualenv.

## External facts
- Django 5.2 LTS extended support ends April 2028: https://www.djangoproject.com/download/
- Razorpay webhooks: HMAC-SHA256 of raw body with webhook secret in `X-Razorpay-Signature`;
  `x-razorpay-event-id` identifies duplicates; delivery is at-least-once and may be out of
  order: https://razorpay.com/docs/webhooks/validate-test/

- 2026-12-29: Razorpay orders, checkout signature, webhooks, capture, refunds and settlement
  report facts and links are in `docs/M08_PLAN.md` section 4.
