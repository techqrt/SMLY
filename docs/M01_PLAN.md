# M01 Accounts and Login: Plan (2026-12-28)

Status: **approved and built** (2026-12-28). Results: `project-control/IMPLEMENTATION_STATUS.md`.

## 1. Requirement
Every app user can register or be created, sign in by password or OTP, stay signed in per
device, recover and change a password, see and edit a profile, and end sessions.

## 2. What exists (M00)
`User` (phone/email, hashed password, active flag), memberships, `has_role`, SimpleJWT access
token authentication, audit writer, envelope, validation. No login endpoint, sessions or OTP.

## 3. PMS reference (`PMS_extracted/PMS/pms_apps/authentication/`)
`controller.py`, `views.py`, `serializers_auth.py`, `authentication.py`, `models.py`,
`utils.py`. The controller → view → model layering is kept. Not copied: role chosen at
registration, OTP found by code alone, `random`, plaintext fallback, one token per user.

## 4. Endpoints (`/api/v1/auth/`)
| Endpoint | Access | Input → result |
|---|---|---|
| `POST register/` | Public | name, phone or email, password → `challengeId` |
| `POST send-otp/` | Public | phone or email → `challengeId` (OTP login) |
| `POST verify-otp/` | Public | `challengeId`, code → tokens |
| `POST login/` | Public | phone or email, password, device name → tokens |
| `POST refresh-token/` | Public, needs refresh token | new access and refresh tokens |
| `POST logout/` | Signed in | ends the current session |
| `POST forgot-password/` | Public | phone or email → `challengeId` |
| `POST reset-password/` | Public | `challengeId`, code, new password → ends all sessions |
| `POST change-password/` | Signed in | current and new password → ends other sessions |
| `GET profile/` | Signed in | user and memberships |
| `PUT/PATCH profile/update/` | Signed in | name only |
| `GET roles/` | Signed in | the caller's roles by society |
| `GET sessions/` | Signed in | own active sessions, paginated |
| `DELETE sessions/{id}/` | Signed in | own session only; another user's is 404 |

`GET permissions/` moves to M03, which creates the permission tables.

## 5. Database
| Change | Fields |
|---|---|
| `users` | add `phone_verified_at`, `email_verified_at` |
| new `user_sessions` | UUID, user, current refresh id, device name, agent, IP, created, last used, expires, revoked |
| new `otp_challenges` | UUID, purpose, identifier, user (may be null), code hash, pending name and password hash, attempts, expires, used |

## 6. Business rules
- **Registration** creates no user until the OTP is verified, and grants no role. Nobody can
  claim a number they cannot receive messages on.
- **No account disclosure:** `register`, `send-otp` and `forgot-password` answer the same
  whether or not the account exists. Failed logins use one message.
- **OTP:** 6 digits from `secrets`, stored as a keyed hash, tied to its `challengeId`, valid 5
  minutes, 5 attempts, single use, 60 seconds between sends, 5 sends per hour. A new code
  cancels the old one. All limits are settings.
- **Attempt counting** is committed even when the request fails, and the row is locked.
- **Tokens:** access 15 minutes, refresh 30 days. Both carry the session id, checked on every
  request, so revoking takes effect at once.
- **Refresh rotation:** reusing an old refresh token revokes that session.
- **Rate limits** on all public endpoints, by IP and by identifier. Redis in deployment,
  in-memory locally.
- **Audit:** registration, login, failed password, logout, password change and reset, session
  revoke. Never codes, passwords or tokens.

## 7. Change to an approved decision
ADR 008 says SimpleJWT's blacklist plus a session table. This plan keeps only the session
table, holding the current refresh id. It detects reuse, which revokes the session, and adds
one table instead of three.

## 8. OTP delivery
No provider is chosen. M01 defines a sender interface with a console sender for development,
and the app refuses to start with it when `DEBUG` is off. Production OTP stays unavailable
until a provider is added.

## 9. Files
Create in `backend/smly_apps/accounts/`: `urls.py`, `controllers/`, `views/`,
`models/` (replacing `models.py`), `serializers/{request,response}/`, `dataclasses/request/`,
`authentication.py`, `otp.py`, `tests/`, one migration.
Modify: `smly/settings.py`, `config.py`, `constants.py`, `urls.py`, `.env.example`,
`create_rwp_admin`, affected M00 tests. No new dependencies.

## 10. Tests
| Area | Cases |
|---|---|
| Registration, OTP | Success; wrong, expired, reused code; attempt limit; resend limits; existing account looks identical; a role in the input is ignored |
| Login | Phone and email; wrong password; unknown and inactive user; rate limit |
| Sessions | Refresh rotates; reuse revokes; logout and revoke block the access token; another user's session is 404 |
| Passwords | Weak password; wrong current one; reset ends sessions |
| Access | Every signed-in endpoint without a token; memberships show only the caller's |
| Safety | No code, password or token in responses, logs or audit |

All on PostgreSQL through `scripts/local.py test`.

## 11. Risks
- A mobile app that loses the refresh response and retries will be signed out. This is the
  price of reuse detection.
- IP limits need the proxy setup once hosting is chosen.
- Existing M00 routes and data are unaffected apart from phone formatting (question 1).

## 12. Questions (my proposal in brackets)
1. Phone format: store as `+<country><number>`, and read a 10-digit entry as Indian?
   [Yes; country code is a setting.] Otherwise one person can end up with two accounts.
2. Should anyone be able to self-register, with no access until invited? [Yes; the spec
   lists `register/`.]
