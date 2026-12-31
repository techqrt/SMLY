# Release Checklist

## Per module
- [ ] Plan approved
- [ ] Endpoints match the spec (path, verb, envelope, status codes, pagination)
- [ ] Every endpoint: authentication + permission check, denied-role test
- [ ] Every endpoint and task: cross-society access test
- [ ] No endpoint without an explicit permission class (automated test)
- [ ] Sort/filter allowlisted
- [ ] Money paths: atomic, locked, ledgered, idempotent, retry tested
- [ ] Sensitive actions audited; no secrets in responses or logs
- [ ] Uploads validated and private
- [ ] Tests pass on PostgreSQL; `check`, `makemigrations --check`, schema generation clean
- [ ] Memory files updated

## M00 record (2026-12-28)
Passed: plan approved, permission and isolation tests, allowlists, audit, `check`,
`makemigrations --check`, schema, 54 tests on PostgreSQL 16.2.
Open: real Redis and Celery worker; Docker file not run; HSTS subdomains/preload warnings.

## M01 record (2026-12-28)
Passed: plan approved, 86 tests (incl. locking), schema, live register/verify/refresh/reuse.
Open: real OTP sender (send through Celery), real Redis, proxy count at hosting.

## M02 record (2026-12-28)
Passed: plan approved, role and isolation matrix, allowlists, audit, schema, 114 tests.
Open: no live-server smoke test for M02; new admins need a real OTP sender.

## M03 record (2026-12-28)
Passed: plan approved, role matrix, escalation and isolation tests, M02 tests unchanged,
audit, schema, 129 tests. Open: no live-server smoke test.

## M04 record (2026-12-28)
Passed: plan approved, role matrix, isolation, parallel create, import tests, audit, schema,
157 tests, 5,000-row CSV import in 0.8 s locally. Open: no live-server smoke test; no file
made by Microsoft Excel itself has been tried.

## M05 part A record (2026-12-29)
Passed: role matrix, cross-society and cross-flat isolation, family cascade, parallel add,
audit, schema, leave-flat and typed-detail privacy, 181 tests. Open: no live-server smoke test.

## M05 part B record (2026-12-29)
Passed: role matrix, isolation, account reach, invitation accept and limits, audit, schema,
199 tests. Open: no live-server smoke test; no real SMS or email sender; a society admin can
link an unaffiliated account by phone and then see and rename it.

## M06 record (2026-12-29)
Passed: role matrix, isolation, exact decimals, overdraw, idempotency, parallel transfers,
append-only trigger, balance command, audit, schema, 218 tests. Open: no live-server smoke
test; `check_fund_balances` is not scheduled.

## M07 record (2026-12-29)
Passed: role matrix, isolation, resident visibility, exact decimals, idempotency, parallel
generation and payments, late fee cases, ledger balance, PDF viewed, audit, schema, 251 tests,
2,002 bills generated in under 1 s locally. Open: no live-server smoke test; Celery worker and
beat never run; one-off bill creation is not idempotent; PDFs cannot show Indian scripts.

## M08 record (2026-12-29)
Passed: role matrix, isolation, signatures, repeated and out-of-order events, parallel verify
and webhook, parallel refunds, unapplied money, refund failure paths, secrets absent from
responses and audit, client request shape and error mapping (network mocked), schema, 291
tests. Open: **never run against Razorpay** (needs test keys and a public webhook address);
Celery worker and beat never run.

## M09 record (2026-12-29)
Passed: plan approved, role matrix, isolation, resident visibility, approval states, parallel
approvals, overdraw, income idempotency, fee booked once and retried, upload content and size,
signed link expiry and revoked access, reports against the ledger, audit, schema, 313 tests.
Open: no live-server smoke test; attachments are not virus-scanned; download links appear in
server access logs (valid 5 minutes, access rechecked).

## M10 record (2026-12-29)
Passed: plan approved, role matrix, isolation, guard sees own shifts only, overlap and parallel
create, check-in window and selfie checks, private selfie and incident photos, corrections
audited, leaving cancels shifts, handover acknowledge, schema, 330 tests. Open: no live-server
smoke test; a selfie cannot be proven live; photos are not virus-scanned; selfies are kept with
no automatic delete; overlap is checked per society, not across societies.

## M11 part A record (2026-12-29)
Passed: plan approved, role matrix, flat and society isolation, resident-only approval, parallel
answers, move-in and move-out visibility, hashed codes, pass reuse, expiry, revocation and
guessing limit, upload checks, ID documents managers only and audited, socket authentication and
per-event access, push recipients and dead tokens, schema, 351 tests. Open: **no push ever sent
through Firebase**; channel layer and Celery never run against Redis; photos not virus-scanned;
an approved visit does not expire if never checked in.

## M11 part B record (2026-12-29)
Passed: role matrix, isolation, resident visibility, state order, one plate inside once,
resident-only material approval, private vehicle photos, archive move, interrupted and repeated
runs, archive search and file access audited, resident approval of deliveries and vehicles,
resident-registered vehicles, left-at-gate deliveries, schema, 367 tests; worker and beat ran the archive task against a
fake Redis. Open: the archive database needs its own backup; a worker and exactly one beat must
run in deployment; never run against a real Redis server.

## M12 part A record (2026-12-29)
Passed: plan approved, role matrix, society isolation, a provider of two societies, provider
sees only themself, role removed on deactivation, deactivated items refused, schema, 375 tests.
Open: provider sign-in never tried with a real OTP provider.

## M12 part B record (2026-12-29)
Passed: role matrix, society isolation, only the provider answers, moved-out resident loses
access, state order, accept and cancel at once, review once after completion and hidden reviews
excluded from rating, names hidden from residents, invoice file checks and signed link, one
draft expense per invoice, schema, 387 tests. Open: an invoice file becomes visible to
residents once its expense is approved; a flat booking cannot be cancelled by anyone after the
resident who made it moves out (the provider can decline).

## M13 part A record (2026-12-29)
Passed: role matrix, society isolation, staff reach nothing else, resident flat and common-area
visibility, names hidden from residents, state order, review and send-back, one rating per
completion, assignee release on leaving, private files, socket audience, staff backfill, schema,
399 tests. Open: no live socket run; no real push; files not virus-scanned.

## M13 part B record (2026-12-29)
Passed: role and society isolation, approval limit and unset limit, budget raised before and
during work, reject needs a reason, state order, assignee sees no figures, review and send-back,
complaint moved to review, expense permission and spent total, release on leaving and on
provider removal, socket audience, schema, 411 tests. Open: no live-server run; no real push.
The same expense cannot be linked twice (unique column; no endpoint links an existing one).

## M14 part A record (2026-12-29)
Passed: own inbox only, 30-day and lost-access hiding, preferences, approval push despite a
preference, retry limit, broker down then swept, no double send, request succeeds when storing
or building a message fails, internal mail hosts refused, password never returned or sent to a
new server, reminders once per day and switchable, schema, 424 tests. Open: no real SMTP, push,
socket or beat run; the mail host check does not pin the address it checked (DNS rebinding).

## M14 part B record (2026-12-29)
Passed: audience and once each, repeated request, role and society isolation, guard emergency
with sender shown to admins only, preferences and opt-in, SMS only with an approved template,
placeholders restricted, OTP account choice, OTP absent from storage and logs, schema, 434
tests. Open: no SMS or WhatsApp provider; no limit on how often a guard can raise an emergency.

## M15 part A record (2026-12-30)
Passed: owner and tenant see the same, wing audience, guard and resident cannot publish, other
society and moved-out resident excluded, expiry and pinning, notice numbers, removal hides, a
notification fault does not fail the post, one reply per flat, no reply after start or
cancellation, society-time entry, file type, links re-checked, schema, 444 tests. Open: no
live-server run; no real push; files not virus-scanned.

## M15 part B record (2026-12-30)
Passed: one vote per flat including two at once, owner-only and resident voting, landlord and
tenant both see, wing audience, option from another poll, closed early or by time, role and
society isolation, results name no voter, schema, 449 tests. Open: no live-server run; a
database operator could still infer the latest voter of an option from transaction ids.

## M16 record (2026-12-30)
Passed: owner and tenant download the same, wing and admins-only audiences, moved-out and
archived lose access including old links, role and society isolation, file type and size,
duplicate and inactive category, notification fault, schema, 454 tests. Open: no live-server
run; files not virus-scanned; the web server's upload limit must allow 10 MB.

## M17 part A record (2026-12-30)
Passed: approval and one bill, owner and tenant both book, neighbour, guard and later occupant
excluded, cancel with unpaid and paid bill, free amenity, hours, length and date limits, overlap
and capacity, two at once, admin move, setup checks across societies, schema, 465 tests. Open:
no live-server run; no online payment of an amenity bill against Razorpay.

## M17 part B record (2026-12-30)
Passed: one holder per slot, history, owner and tenant see the flat's slot, neighbour and guard
limits, vehicle of another flat, moved-out vehicle hidden, admin cannot register, society
isolation, schema, 469 tests. Open: no live-server run.

## M18 part A record (2026-12-30)
Passed: one next entry per completed repeat, done twice, staff limits and no costs, resident and
guard refused, society isolation, future done date, inactive asset, reminder once and retried if
it cannot be stored, schema, 474 tests. Open: no live-server or beat run.

## M18 part B record (2026-12-30)
Passed: balances and history, never below zero including two at once, low stock told once and
again after topping up, alert fault keeps the stock record, staff limits, resident and guard
refused, society isolation, inactive item, schema, 479 tests. Open: no live-server run; a
repeated stock request is recorded twice.

## Before production
- [ ] SMS provider chosen, its sender class written, `SMS_SENDER` and `OTP_SENDER` set
- [ ] `DEBUG` off; hosts and CORS restricted; secrets from environment
- [ ] HTTPS; rate limits on login, OTP and webhooks
- [ ] WebSocket authentication and group isolation tested
- [ ] Celery Beat schedules verified (billing, penalties, reminders)
- [ ] Backup taken and restored successfully on the production server (`docs/BACKUP_AND_RESTORE.md`);
      `BACKUP_KEY` stored away from it
- [ ] Health check, error monitoring and logging in place
- [ ] Probes use `GET` with a listed `Host`; behind a TLS proxy, Daphne runs with `--proxy-headers`
- [ ] The proxy overwrites `X-Forwarded-For`, and Daphne's port is not reachable directly
- [x] M01 findings in `TEST.md` fixed or accepted
- [ ] The real SMS sender has a request timeout; registration cap fits the onboarding plan
- [x] M02 gaps in `TEST.md` fixed or accepted
- [x] M03 gaps in `TEST.md` fixed or accepted
- [x] M04 gaps in `TEST.md` fixed or accepted
- [x] M05 gaps in `TEST.md` fixed or accepted (ADR 109)
- [x] M06 gaps in `TEST.md` fixed or accepted (ADR 110)
- [x] M07 gaps in `TEST.md` fixed or accepted (ADR 111)
- [x] M08 gaps in `TEST.md` fixed or accepted (ADR 112)
- [x] M09 gaps in `TEST.md` fixed or accepted (ADR 113)
- [x] M10 gaps in `TEST.md` fixed or accepted (ADR 114)
- [x] M11 gaps in `TEST.md` fixed or accepted (ADR 115)
- [x] M12 gaps in `TEST.md` fixed or accepted (ADR 116)
- [x] M13 gaps in `TEST.md` fixed or accepted (ADR 117)
- [x] M14 gaps in `TEST.md` fixed or accepted (ADR 118)
- [x] M15 gaps in `TEST.md` fixed or accepted (ADR 119)
- [x] M16 gaps in `TEST.md` fixed or accepted (ADR 120)
- [x] M17 gaps in `TEST.md` fixed or accepted (ADR 121)
- [x] M18 gaps in `TEST.md` fixed or accepted (ADR 122)
- [x] M19 gaps in `TEST.md` fixed or accepted (ADR 123)
- [x] M20 gaps in `TEST.md` fixed or accepted (ADR 124)
- [ ] A worker takes the `urgent` queue (one without `-Q` does; a second with `-Q urgent` recommended)
- [ ] A worker takes the `chat` queue; run it apart (`-Q chat`, the others `-Q celery,urgent`)
- [ ] The proxy limits the request body size
- [ ] After an update that adds permissions, RWP reviews the custom roles
- [ ] Apps send `updated_at` and `confirm` (societies, settings, admins, roles, flats); the SMS provider approves the admin notice wording if it must
- [ ] The worker and beat are monitored separately: `/health/` does not check them
- [ ] Razorpay live keys and webhook secret configured and tested

## M19 part A record (2026-12-30)
- [x] 489 tests and schema validation pass; `access.0026` applied to the dev database.
- [x] Another society gives 404; resident and guard refused society and RWP dashboards.
- [x] RWP money totals kept per currency; society money matches the finance dashboard.
- [ ] Live-server run; response time with many societies.

## M19 part B record (2026-12-30)
- [x] 500 tests and schema validation pass; Hindi, Hinglish and the rupee sign checked in a PDF.
- [x] No phone numbers or emails in any report export; formula injection neutralised.
- [x] Another society 404; resident and guard refused; row and period limits; exports audited.
- [ ] Deploy installs `uharfbuzz`; live-server run; open the CSV and xlsx in Excel.

## M20 part A record (2026-12-30)
- [x] 510 tests and schema validation pass; `access.0027`, `audit.0003` applied to the dev database.
- [x] Another society 404; resident and guard refused; secrets redacted; entries not writable.
- [ ] Live-server run; response time on a large audit table.

## M20 part B record (2026-12-30)
- [x] 518 tests and schema validation pass; `system.0001` applied to the dev database.
- [x] Real dump and restore with equal row counts; damaged, cut or wrong-key files refused.
- [ ] Real beat run; backup folder on a separate disk or cloud mount.

## M21 part A record (2026-12-30)
- [x] 530 tests and schema validation pass; `access.0028` and `directory.0001` applied to the dev database.
- [ ] SOS tried on a live server with a guard's open socket and a real phone push.
- [ ] Each society has entered its emergency numbers.

## M21 part B record (2026-12-30)
- [x] 548 tests and schema validation pass; `access.0029` and `attendance.0001` applied to the dev database.
- [ ] Gate check-in and a worker photo upload tried from a real phone on a live server.
- [ ] Each society has decided which of the two switches to turn on.

## M21 part C record (2026-12-30)
- [x] 559 tests and schema validation pass; `access.0030` and `meetings.0001` applied to the dev database.
- [ ] Celery beat runs `meeting-reminders` on the server.
- [ ] A meeting called, reminded and its minutes published on a live server.

## M22 record (2026-12-30)
- [x] 571 tests and schema validation pass; `access.0031` and `chat.0001` applied to the dev database.
- [ ] Redis and a Celery worker run; a message reaches a second phone live and as a push.
- [ ] Societies are told the chat is on by default and who moderates it.
- [ ] Privacy notice and chat rules cover resident messages and photos.

## Live smoke test record (2026-12-30)
- [x] Local server, worker and beat: main flows, scheduled jobs, backup and restore pass.
- [x] Idle WebSockets no longer close after about 5 seconds (see `TEST.md`).
- [ ] Repeat on a real Redis server.
