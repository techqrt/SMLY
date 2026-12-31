# Implementation Status

**Active module:** `TEST.md` break tests, M07 tested and fixed (ADR 111), committed on `Rayyan` · **Next:** M08 tested and fixed (ADR 112), committed on `Rayyan`; M09 tested and fixed (ADR 113), committed on `Rayyan`; M10 tested and fixed 2026-12-30 (ADR 114), committed on `Rayyan`; M11 tested and fixed 2026-12-30 (ADR 115), committed on `Rayyan`; M12 tested and fixed 2026-12-30 (ADR 116), committed on `Rayyan`; M13 tested and fixed 2026-12-30 (ADR 117), committed on `Rayyan`; M14 tested and fixed 2026-12-30 (ADR 118), committed on `Rayyan`; M15 tested and fixed 2026-12-31 (ADR 119), committed on `Rayyan`; M16 tested and fixed 2026-12-31 (ADR 120), committed on `Rayyan`; M17 tested and fixed 2026-12-31 (ADR 121), committed on `Rayyan`; open items in `STILL_OPEN.md`; M08 test-mode run still open

## Log

- 2026-12-31: API guide built at `docs/smly-api-guide.html` (548 operations, 480 with recorded samples), generator in `docs/tools/`. No app code changed. The guide and its generator stay uncommitted (user). Next: rebuild the guide after any API change.
- 2026-12-31: M22 fixes committed on `Rayyan`. Break tests for M00–M22 are done.
- 2026-12-31: M22 gaps fixed (ADR 126, migration `chat/0002`, `chat` Celery queue), 790 tests pass, retested live. Not committed. Next: commit when asked.
- 2026-12-31: M22 break tests run live: 9 gaps recorded in `TEST.md`, no code changed. Gap 1: chat shows another society's name for a person. Next: the user's decision on the fixes.
- 2026-12-31: M21 fixes committed on `Rayyan`. Next: M22 break tests.
- 2026-12-31: M21 gaps fixed (ADR 125, migration `attendance/0002`, `pillow` pinned), 782 tests pass, retested live. Not committed. Next: commit when asked, then M22 break tests.
- 2026-12-31: M21 break tests run live: 13 gaps recorded in `TEST.md`, no code changed. Gap 1: a worker's name and photo open to anyone who types the phone number. Next: the user's decision on the fixes.
- 2026-12-31: M21 and M22 break-test lists written in `TEST.md` (110 scenarios); 768 tests pass; no code changed. Not committed. Next: M21 break tests when asked.
- 2026-12-31: M20 fixes committed on `Rayyan`. M21 and M22 have no break-test list.
- 2026-12-31: M20 gaps fixed (ADR 124), 768 tests pass, retested live. Not committed. Next: commit when asked; M21 and M22 have no break-test list.
- 2026-12-31: M20 break tests run: 10 gaps recorded in `TEST.md`, backup and restore drill passed, 19 system tests pass, no code changed. Next: the user's decision on the fixes.
- 2026-12-31: M19 fixes and the bill PDF fix committed on `Rayyan`. Next: M20 break tests.
- 2026-12-31: Bill PDF 500 on line breaks fixed, 757 tests pass, retested live. Not committed. Next: commit when asked, then M20 break tests.
- 2026-12-31: M19 gaps fixed (ADR 123), 756 tests pass, retested live. Not committed. The app must send `lives_here` for owners. Open: bill PDF 500 on line breaks. Next: commit when asked, then M20 break tests.
- 2026-12-31: M19 break tests run: 9 gaps recorded in `TEST.md`, 22 report tests pass, no code changed. Next: the user's decision on the fixes.
- 2026-12-31: M18 gaps fixed (ADR 122, migration `assets/0003`), 747 tests pass, retested live. Committed on `Rayyan`. Next: M19 break tests.
- 2026-12-31: M18 break tests run live: 13 gaps recorded in `TEST.md`, no code changed. Gap 1: stock-in can return 500. Next: the user's decision on the fixes.
- 2026-12-31: M17 gaps fixed (ADR 121, migrations `amenities/0002`, `gate_operations/0003`), 741 tests pass, retested live. Committed on `Rayyan`. Next: M18 break tests.
- 2026-12-31: M17 break tests run live: 14 gaps recorded in `TEST.md`, no code changed. Gap 1: a blank plate opens the gate. Next: the user's decision on the fixes.
- 2026-12-31: M16 gaps fixed (ADR 120, migration `documents/0002`), 730 tests pass, retested live. Committed on `Rayyan`. Next: M17 break tests.
- 2026-12-31: M16 break tests run live: 8 gaps recorded in `TEST.md`, no code changed. Gap 1: a hidden document is still announced. Next: the user's decision on the fixes.
- 2026-12-31: M15 gaps fixed (ADR 119, migration `community/0003`), 722 tests pass, retested live. Committed on `Rayyan`. Next: M16 break tests.
- 2026-12-31: M15 break tests run live: 13 gaps recorded in `TEST.md`, no code changed. Gap 1 lets one event edit break a society's event list. Next: the user's decision on the fixes.
- 2026-12-30: M14 gaps fixed (ADR 118, migration `notifications/0004`), 710 tests pass, retested live. Committed on `Rayyan`. Next: M15 break tests.
- 2026-12-30: M14 break tests run live: 14 gaps recorded in `TEST.md`, no code changed. Gap 1 is an account takeover through society mail servers. Next: the user's decision on the fixes.

- 2026-12-30: M13 gaps fixed (ADR 117, migrations `access/0032`, `complaints/0002`, `work_orders/0002`), 695 tests pass, retested live. Committed on `Rayyan`. Next: M14 break tests.

- 2026-12-30: M13 break tests run live: 14 gaps recorded in `TEST.md`, no code changed. Next: the user's decision on the fixes.

- 2026-12-30: M12 gaps fixed (ADR 116, migration `service_providers/0003`), 677 tests pass, retested live. Committed on `Rayyan`. Next: M13 break tests.

- 2026-12-30: M12 break tests run live: 14 gaps recorded in `TEST.md`, no code changed. Next: the user's decision on the fixes.

- 2026-12-30: M11 gaps fixed (ADR 115, migrations `visitors/0002`, `gate_operations/0002`), 664 tests pass, retested live. Committed on `Rayyan`. Next: M12 break tests.

- 2026-12-30: M11 break tests run live: 12 gaps recorded in `TEST.md`, no code changed. Next: the user's decision on the fixes.

- 2026-12-30: M10 gaps fixed (ADR 114, migration `security/0003`), 653 tests pass, retested live. Committed on `Rayyan`. Next: M11 break tests when asked.

- 2026-12-30: M10 break tests run live: 10 gaps recorded in `TEST.md`, no code changed. Next: the user's decision on the fixes.
### 2026-12-30 — M09 fixes (ADR 113)
- Fixed the 8 approved gaps; migration `finance/0006_expense_keys`; 642 tests pass; live retest, no 500. Also fixed the 404 on parallel income edits (643 tests).
### 2026-12-30 — M09 break tests
- About 750 live requests, no 500; 44 finance tests pass. 8 gaps in `TEST.md`, none fixed, awaiting approval.
### 2026-12-30 — M08 fixes (ADR 112)
- Fixed the 12 approved gaps; migration `payments/0002_webhook_times`; 635 tests pass; live retest. Committed on `Rayyan`.
### 2026-12-30 — M08 break tests
- About 1,200 live requests with a stand-in gateway; 42 payment tests pass. 12 gaps in `TEST.md`, none fixed, awaiting approval.
### 2026-12-30 — M07 fixes (ADR 111)
- Fixed the six approved gaps; 621 tests pass; live retest, no 500. Committed on `Rayyan`.
- Migration `maintenance/0003`: run `migrate` before using an existing database.
- App screens need: `Idempotency-Key` on one-off bills; `confirm=true` for a repeated payment;
  `rebill_cancelled` on generation; the new cancel-month action.

### 2026-12-30 — M07 break tests
- Tested categories, plans, bills, payments, late fees and summaries live. No code changed.
- Gaps are listed in `TEST.md` M07; one is a 500.

### 2026-12-30 — M06 fixes (ADR 110)
- Fixed the three approved gaps; 615 tests pass; live retest, no 500. Committed on `Rayyan`.
- New 409 messages for the app: fund still in use, money not held on that date, opening balance
  after other entries.

### 2026-12-30 — M06 break tests
- Tested funds, transfers and ledger live. No code changed.
- Gaps are listed in `TEST.md` M06.

### 2026-12-30 — Open items listed
- `STILL_OPEN.md` added, with the per-society integration requirement. No code changed.

### 2026-12-30 — M05 fixes (ADR 109)
- Fixed the eight approved gaps; 610 tests pass; live retest, no 500. Committed on `Rayyan`.
- App screens need: `confirm=true` on leave, transfer, remove and account deactivation; PATCH
  resident takes `flat_id` with `lives_here` or `start_date`.

### 2026-12-30 — M05 break tests
- Tested users, residents, family, invitations, flat history and staff live. No code changed.
- Gaps are listed in `TEST.md` M05.

### 2026-12-30 — M04 fixes
- ADR 108: safer unit import, normalised names and flat numbers, guarded flat deactivation,
  notice for flats the daily billing skipped.
- 600 tests and schema validation pass; retested live. No migration. No new dependency.

### 2026-12-30 — M04 break tests
- Tested the 20 unit APIs and the import live. No 500; 28 unit tests pass. No code changed.
- Gaps in `TEST.md` M04: importer memory and skipped rows, spreadsheet values and `????`,
  look-alike names, flat deactivated with dues or parking, silent skip in daily billing.

### 2026-12-30 — M03 fixes
- ADR 107: fixed built-in role permissions, `confirm` to narrow `society_admin`, optional
  `updated_at` on role saves, role name in the new-admin message.
- 591 tests and schema validation pass; retested live. No migration.

### 2026-12-30 — M03 break tests
- Tested all 7 role APIs live. No 500; 19 access tests pass. No code changed.
- Gaps in `TEST.md` M03: built-in roles editable, `society_admin` can be emptied without
  `confirm`, no stale-save check on roles, wording of the new-member notice.

### 2026-12-30 — M02 fixes
- Admin notice, confirmations for deactivation and last admin, ISO currencies, setting `reset`,
  unique name per city, `updated_at` check (ADR 106). No migration.
- 588 tests and schema validation pass; M02 scenarios retested live.

### 2026-12-30 — M02 break tests
- Organization, society and admin APIs tried live against their scenarios (`TEST.md`). No code changed.
- Gaps: a mistyped admin number gets access with no notice; deactivation ignores open money and
  blocks RWP's own records; settings cannot return to inherited; any currency code; duplicate names;
  last admin removable; stale forms overwrite.

### 2026-12-30 — M01 fixes
- Sign-in limits per address and in total, registration cap, codes sent after the reply, 413 for
  oversized requests, `+91 0…` refused, passwords NFC normalised (ADR 105). Migration
  `accounts.0003`, applied to the dev database.
- 581 tests and schema validation pass; M01 scenarios retested live.

### 2026-12-30 — M01 break tests
- The 16 `auth/` APIs tried live against their scenarios (results in `TEST.md`). No code changed.
- Open: 500 on a body over 2.5 MB (every API); shared sign-in counter lets anyone block a user for
  an hour; reply timing shows registered numbers; `+91 0…` makes a second account; no SMS cap;
  Unicode password forms; spoofable `X-Forwarded-For` if the proxy appends.

### 2026-12-30 — M00 break tests
- `GET /health/` tried live against its five scenarios (results in `TEST.md`).
- Fixed: the archive database is checked (`data.archive`, 503 when down); `HEAD` is answered.
  574 tests and schema validation pass.
- Gaps left: no check of migrations, worker, beat or `CACHE_URL`.
- Deployment rule: behind a TLS proxy, `daphne --proxy-headers` plus both forwarded headers.

### 2026-12-30 — Idle socket fix
- Channel layer Redis `socket_timeout` is 15 seconds; `redis==8.2.1` pinned; `lupa==2.9` added for
  the new test.
- Full check: 572 tests and schema validation pass. Live retest: sockets open after 90 seconds idle.
- Not tried: a real Redis server.

### 2026-12-30 — Live smoke test
- Ran the `TEST.md` flows on a local server with a worker and beat: 346 of 350 checks passed.
- Open bug: WebSockets close after about 5 seconds idle (`redis` 8.2.1 default socket timeout
  against the channel layer's 5 second wait). No application code changed.
- Next: fix when approved (channel layer `socket_timeout`, pin `redis`), then retest.

### 2026-12-30 — M22 Society common chat committed on `Rayyan`
- New app `chat` (`api/v1/chat/`, `ws/chat/`): messages (text or photo), delete, report, mute,
  read position, own push switch. Tables `chat_messages`, `chat_reports`, `chat_mutes`,
  `chat_members`. Setting `common_chat` (on). Permission `chat.moderate` (access.0031).
- Full check: 571 tests and schema validation pass; dev database migrated.
- Not tried: a live server, Redis, a Celery worker, a real push, load.
- Next: live smoke testing when asked.

### 2026-12-30 — M22 plan
- Wrote `docs/M22_PLAN.md`: one common chat per society (residents and admin, text and photos,
  push per message, on by default). No code.
- Next: approval to build.

### 2026-12-30 — M21 part C Meetings committed on `Rayyan`
- New app `meetings` (`api/v1/meetings/`): call, change, cancel, minutes (save, publish, amend),
  private files. Tables `meetings`, `meeting_invitees`, `meeting_files`. Permission
  `meeting.manage` (access.0030). Task `remind_meetings` every 15 minutes.
- Full check: 559 tests and schema validation pass; dev database migrated.
- Not tried: a live server, Celery beat running the reminder, real push.
- Next: live smoke testing when asked.

### 2026-12-30 — M21 part B Staff attendance and domestic workers committed on `Rayyan`
- New app `attendance` (`api/v1/attendance/`): staff roster, mark in and out; workers add, list,
  remove, block, photo, check-in, check-out, history. Tables `staff_attendance`, `domestic_workers`,
  `worker_flats`, `worker_entries`. Settings `staff_attendance` (on), `domestic_workers` (off).
  Permissions `attendance.manage`, `attendance.record` (access.0029). Staff attendance report now
  includes non-guard staff; its first column key changed from `guard` to `name`.
- Moving the last person out of a flat ends that flat's workers (`residents/occupancy.end`).
- Full check: 548 tests and schema validation pass; dev database migrated.
- Not tried: a live server, a real phone camera upload, real push.
- Next: part C (meetings).

### 2026-12-30 — M21 part A Directory, emergency contacts, resident SOS committed on `Rayyan`
- New app `directory`: `directory/`, `directory/emergency-contacts/` (+ `{id}/`); table
  `emergency_contacts`. `POST notifications/sos/`. Permission `directory.manage` (access.0028).
- Full check: 530 tests and schema validation pass; dev database migrated.
- Not tried: a live server, sockets for the SOS event, real push or SMS.
- Next: part B (attendance and domestic workers).

### 2026-12-30 — M21 plan
- Wrote `docs/M21_PLAN.md` (A directory and SOS, B attendance and domestic workers, C meetings).
  No code. Next: approval to build part A; live smoke testing comes after.
### 2026-12-30 — `TEST.md` written (not committed)
- Test coverage per API and five break scenarios per feature. No full live-server smoke test yet.
  Next: run the smoke flows in `TEST.md` when asked.
### 2026-12-30 — `SMLY.IO.docx` marked with what is built
- Struck through 88 features and 396 API/WebSocket rows. Left open: 12 missing or partly built
  features, organization create and delete, `ws/dashboard/`. Document only, no code.
### 2026-12-30 — M20 part B Backup and restore committed on `Rayyan`
- Daily task and `manage.py backup`: both databases by `pg_dump` and `private_media/`, encrypted
  as written (AES-256-GCM), 30 copies. `manage.py restore_backup` into empty targets only.
  `system/backup-status/` (RWP). `system.0001` (`backup_runs`). Guide: `docs/BACKUP_AND_RESTORE.md`.
- A failure is recorded and put in the RWP admins' inbox, filed under the first society.
- Off until `BACKUP_DIR` and `BACKUP_KEY` are set. The server needs `pg_dump`.
- Results: 518 tests and schema validation pass, including a real dump and restore with equal
  row counts on PostgreSQL 16.2; a manual run on the dev database wrote all three files.
- Not tried: a real beat run, a separate disk or cloud mount, large databases.
### 2026-12-30 — M20 part A Audit logs, activity logs, system settings committed on `Rayyan`
- `smly_apps/system`: `system/audit-logs/`, `{id}/`, `system/activity-logs/`, `system/settings/`
  (the organization settings), `super-admin/audit-logs/`. `access.0027` seeds `audit.view`
  (society admin), `audit.0003` adds indexes.
- A society admin reads their society's entries and its current members' sign-ins, never an
  RWP admin's. Stored values are redacted again when read.
- Audit values hold some contact details (emergency contact, staff phone, provider email).
  No passwords, OTPs or payment secrets were found.
- Results: 510 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run, speed on a large audit table.
### 2026-12-30 — M20 plan
- Wrote `docs/M20_PLAN.md` (part A audit logs, activity logs, system settings; part B backup and
  restore drill). Questions answered (ADR 098). No code. Next: approval to build part A.
### 2026-12-30 — M19 part B Reports and exports committed on `Rayyan`
- `reports/{financial,maintenance,expenses,income,occupancy,visitors,complaints,
  service-providers,security,staff-attendance,amenities}/`, `super-admin/reports/`, and
  `reports/export/{pdf,excel,csv}/?report=&society_id=&from_date=&to_date=`. No new tables.
- Default period is this month; at most one year; exports at most 10,000 rows, audited.
  Names and flats only. Text that could run as a formula gets a leading quote.
- PDFs, including bills and receipts, use Noto Sans Devanagari (`common/fonts/`, OFL) with
  `uharfbuzz==0.57.0`. **Install requirements again before running.** Headings are English.
- Results: 500 tests and schema validation pass; Hindi checked by eye in a report PDF.
  10,000 rows of 8 columns: PDF 1-3 s, Excel 0.4 s. No migration.
- Not tried: a live-server run, opening the files in Excel itself.
### 2026-12-30 — M19 part A Dashboards committed on `Rayyan`
- `smly_apps/reports`, no tables. `reports/dashboard/` (a part per hat in each society:
  `management`, `home`, `gate`, `work`); `societies/{id}/dashboard/` and `statistics/`;
  `super-admin/dashboard/` with `financial-summary/`, `operational-summary/`, and
  `super-admin/societies/{id}/dashboard/`, `financial-summary/`. `access.0026` seeds
  `report.view` (society admin).
- Money totals are per currency. A flat is rented with a current tenant, else owner occupied
  with an owner living in it, else vacant. RWP's resident total counts a person once per society.
- Results: 489 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run, speed with many societies.
### 2026-12-30 — M19 plan
- Wrote `docs/M19_PLAN.md` (part A dashboards, part B reports and exports). Names without phones, no live
  updates, PDFs in English, Hindi and Hinglish. No code. Next: approval to build part A.
### 2026-12-30 — M18 part B Inventory committed on `Rayyan`
- `assets/inventory/`: items, `stock-in/`, `stock-out/`, `inventory/transactions/`.
  `assets.0002`. Stock changes only by a transaction with the item locked and never goes below
  zero; a low item is told to admins once until topped up. Staff read items and issue stock.
- Stock requests have no idempotency key: a request sent twice is recorded twice.
- Results: 479 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run.
### 2026-12-30 — M18 part A Assets and maintenance committed on `Rayyan`
- `smly_apps/assets` under `api/v1/assets/`: `categories/`, assets, `{id}/maintenance/` (schedule,
  `done/`, `cancel/`), `{id}/maintenance-history/`. `access.0025` seeds `asset.view` /
  `asset.manage` (society admin) and `asset.record` (staff). `assets.0001`.
- A repeating job makes its next entry when marked done. Celery beat now also needs
  `remind_due_maintenance` (daily, 09:00 India). Staff see no costs.
- Results: 474 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run, a real beat run.
### 2026-12-30 — M18 plan
- Wrote `docs/M18_PLAN.md` (part A assets and maintenance, part B inventory). PMS has nothing
  like it. Repeating schedule, admin and staff record, low-stock alert. No code. Next: approval
  to build part A.
### 2026-12-30 — M17 part B Parking committed on `Rayyan`
- `smly_apps/parking` under `api/v1/parking/`: `slots/`, `allocations/`, `vehicles/` (the same
  rows as `gate-operations/resident-vehicles/`). `access.0024` seeds `parking.view` (society
  admin, guard) and `parking.manage` (society admin). `parking.0001`.
- One holder per slot; ending keeps history. Admins may correct or remove a vehicle but not
  register one, since a registration enters the gate without approval.
- Results: 469 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run.
### 2026-12-30 — M17 part A Amenities and bookings committed on `Rayyan`
- `smly_apps/amenities` under `api/v1/amenities/`: amenities, `{id}/availability/`, `bookings/`
  (book, move, approve, reject, cancel), `my-bookings/`. `access.0023` seeds `amenity.view` /
  `amenity.manage` (society admin). `amenities.0001`.
- A fee raises a one-off bill on the flat when confirmed; `BillView.add` and `BillView.cancel`
  are now callable from other modules. An admin's own booking needs no approval.
- Results: 465 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run, online payment of an amenity bill against Razorpay, real push.
### 2026-12-30 — M17 plan
- Wrote `docs/M17_PLAN.md` (part A amenities and bookings, part B parking). PMS has nothing like
  it. Fee billed to the flat, approval
  set per amenity, owner and tenant both book, parking free. No code. Next: approval to build
  part A.
### 2026-12-30 — M16 Documents committed on `Rayyan`
- `smly_apps/documents` under `api/v1/documents/`: categories, upload, change, archive,
  `{id}/download/` (short-lived link), `my-documents/`. `access.0022` seeds `document.view` /
  `document.manage` (society admin). `documents.0001`. `check_upload` takes a size limit.
- Society documents only, PDF/PNG/JPG up to 10 MB, admins upload. Owners and tenants see the
  same.
- Results: 454 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run, a real 10 MB upload behind a web server, real push.
### 2026-12-30 — M16 plan
- Wrote `docs/M16_PLAN.md` (documents, one part). PMS has nothing like it. Society documents only, PDF and
  images up to 10 MB; resident uploads left open. No code. Next: approval to build.
### 2026-12-30 — M15 part B Polls committed on `Rayyan`
- `community/polls/`: list, publish, get, `vote/`, `results/`, `close/`. `community.0002`;
  `access.0021` renames the two permissions to mention polls.
- One vote per flat, by owners or by whoever lives there (chosen per poll). Counts are live. No
  row ties a voter to a choice: the count is kept on the option (the plan had a votes table).
- Results: 449 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run, real push.
### 2026-12-30 — M15 part A Announcements, notices and events committed on `Rayyan`
- `smly_apps/community` under `api/v1/community/`: `announcements/`, `notices/`, `events/` with
  files and short-lived links; `events/{id}/reply/` (one per flat) and `replies/` for admins.
  `access.0020` seeds `community.view` / `community.manage` (society admin). `community.0001`.
- A flat's owner and tenant see the same posts, wherever the owner lives. Replies come from
  whoever lives in the flat.
- Results: 444 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run, real push.
### 2026-12-29 — M15 plan
- Wrote `docs/M15_PLAN.md` (part A announcements, notices, events; part B polls). PMS has no such
  feature. Questions answered (one vote per flat, secret with live results, event replies;
  owner and tenant both see everything). No code. Next: approval to build part A.
### 2026-12-29 — M14 part B Broadcasts, templates, SMS and WhatsApp committed on `Rayyan`
- `broadcast/` (society, wing or flats), `emergency/` (admins and guards), `templates/`,
  `platform-accounts/` (RWP), SMS and WhatsApp in `accounts/`. `access.0019` seeds
  `notification.broadcast` and `notification.emergency`.
- `OTP_SENDER=smly_apps.notifications.otp.AccountOtpSender` sends codes through the person's
  society account, else RWP's.
- **No SMS or WhatsApp provider is connected**: those channels, SMS codes included, send nothing
  until a sender class is written for the chosen provider.
- Results: 434 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
### 2026-12-29 — M14 part A Inbox, preferences, push and email committed on `Rayyan`
- `api/v1/notifications/`: inbox, unread count, read, remove, `preferences/`, `accounts/`
  (society email); `ws/notifications/`. `access.0018` seeds `notification.manage`.
- New messages: bill issued, payment received, due reminders (daily, 10:00 India). Society
  settings `due_reminders`, `reminder_days_before`, `reminder_repeat_days`.
- Celery beat now also needs `sweep` (every 5 minutes) and `send_due_reminders`.
- Results: 424 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a real mail server, real push, a live socket, real beat.
### 2026-12-29 — M14 plan
- Wrote `docs/M14_PLAN.md` (part A inbox, preferences, push and email, bill reminders; part B
  broadcasts, emergency alerts, templates, SMS and WhatsApp). Questions answered.
- Found: production OTP sign-in does not work until an SMS provider is connected.
### 2026-12-29 — M13 part B Work orders committed on `Rayyan`
- `smly_apps/work_orders` under `api/v1/work-orders/`: create, change, cancel, approve, reject,
  assign, start, complete, confirm, send back, history, linked draft expenses,
  `my-assignments/`. `access.0017` seeds `work.view` / `work.manage` / `work.approve`.
- New society setting `work_approval_limit` (text amount or null). It now appears in every
  settings response.
- A finished order puts its open complaint in review. A leaving staff member or deactivated
  provider returns unfinished work to unassigned.
- Results: 411 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run, real push.
### 2026-12-29 — M13 part A Staff sign-in and complaints committed on `Rayyan`
- Staff sign-in: every current staff member with a phone gets an account and the `staff` role
  (guards keep `guard`); `staff.0002` does the same for staff already on record; `access.0016`
  seeds the role and `complaint.view` / `complaint.manage`.
- `smly_apps/complaints` under `api/v1/complaints/`: categories, raise, assign (`admin_id`,
  `staff_id` or `provider_id`), start, complete, in review, confirm, send back, reject, cancel,
  reopen, feedback, history, files, `my-complaints/`, `my-assignments/`, `ws/complaints/`.
- A leaving staff member or deactivated provider returns unfinished work to pending.
- Results: 399 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server socket run, real push.
- Next: M13 part B (work orders) after approval.
### 2026-12-29 — M13 plan
- Wrote `docs/M13_PLAN.md` (part A complaints, part B work orders). Questions answered; then
  added staff sign-in and an in-review status. No code. Next: approval to build part A.
### 2026-12-29 — M12 part B Bookings, reviews, invoices committed on `Rayyan`
- `service-providers/`: `bookings/` (accept, decline, complete by the provider; cancel,
  record-payment, review by whoever booked), `my-assignments/`, `{id}/assignments/`,
  `{id}/reviews/`, `reviews/{id}/hide/`, `invoices/` (file, cancel, create-expense).
- A provider may also decline an accepted booking, so they can back out.
- An invoice makes a draft expense (needs `expense.create` too) with the invoice file attached;
  a new one only after that expense is cancelled. Expense creation moved to `ExpenseView.add`.
- Provider records now carry `averageRating` and `reviewCount`.
- Results: 387 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run, real push to a provider's phone.
- Next: the M13 plan when asked.
### 2026-12-29 — M12 part A Provider directory built, committed on `Rayyan`
- `smly_apps/service_providers`: categories, providers, services with optional price, under
  `api/v1/service-providers/`. Permissions `provider.view`, `provider.manage` (society admin,
  `access.0015`).
- A provider signs in with their phone; the `service_provider` role follows the active record.
  A provider-only member sees just their own record and no other society data.
- Results: 375 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: a live-server run, real OTP sign-in for a provider.
- Next: M12 part B (bookings, reviews, invoices) after approval.
### 2026-12-29 — M12 plan
- Wrote `docs/M12_PLAN.md` (part A directory and provider sign-in, part B bookings, reviews,
  invoices). Questions answered. No code. Next: approval to build part A.
### 2026-12-29 — Deliveries can be left at the gate
- `deliveries/{id}/leave-at-gate/` (guard) from pending or approved, not rejected; no approval
  needed; everyone living in the flat (and flagged family) is notified; receipt can be confirmed afterwards. Uncollected items are
  not archived.
- Results: 367 tests and schema validation pass. Next: M12 plan when asked.
### 2026-12-29 — M11 part B changes after review
- Deliveries and vehicles now need a resident of the flat to approve (`.../approve/`,
  `.../reject/`); a flat with nobody to answer takes no entry. A visitor's vehicle follows the
  visit's answer.
- New `resident_vehicles` table and `gate-operations/resident-vehicles/`: a resident adds a
  plate once and it enters unasked, only while that resident still answers for the flat.
- The archive now runs at 20:30 UTC (02:00 in India); it was 08:30 in India. Worker and
  scheduler commands are in `backend/README.md`.
- Results: 365 tests and schema validation pass. A real Celery worker and beat ran the archive
  task against a temporary fake Redis (interval shortened to 5 s).
- Migration `gate_operations.0001` was rewritten (never committed).
- Not tried: a real Redis server, the 20:30 firing itself.
### 2026-12-29 — M11 part B Gate operations and archive committed on `Rayyan`
- `smly_apps/gate_operations` (deliveries, vehicles with plate photo, material movement) and
  `smly_apps/archive` (second database, router, daily task, `archive_old_records`, search and
  file links under `visitors/archive/`). `visitors/extract-details/` answers 503.
- New settings `ARCHIVE_DB_NAME`, `ARCHIVE_DB_HOST`, `ARCHIVE_AFTER_DAYS` (30). `local.py`
  creates the second database. Deploy needs `migrate --database=archive`.
- One table `archived_records` instead of one per kind.
- Results: 361 tests and schema validation pass on PostgreSQL 16.2; both dev databases migrated.
- Not tried: a separate archive server, Celery beat, real volumes.
- Next: M12 plan when asked.
### 2026-12-29 — M11 part A Visitors built, committed on `Rayyan`
- `smly_apps/visitors` (visits, invitations, photos, ID documents) and `smly_apps/notifications`
  (devices, FCM sender, three WebSockets). ASGI routes; `daphne` serves `runserver`.
- `visitor.view/manage` (society admin), `visitor.view/register` (guard): migration 0014.
  Pending visitors in handovers and dashboard (security migration 0002).
- New: `channels`, `channels-redis`, `daphne`, `google-auth`, `requests`; settings
  `FIREBASE_CREDENTIALS`, `THROTTLE_VISIT_CODE`; broker timeouts so a dead Redis fails fast.
- Results: 351 tests and schema validation pass on PostgreSQL 16.2; dev database migrated;
  the three sockets answered on a temporary server and refused a bad token.
- Not tried: real Firebase, real Redis channel layer, Celery worker.
- Next: part B when the user asks.
### 2026-12-29 — M11 plan
- Wrote `docs/M11_PLAN.md` (part A visitors, part B gate operations and archive). No code.
- Answered: no entry without a resident's approval, repeating passes, residents approve
  material, no OCR provider yet.
- Next: user approves.
### 2026-12-29 — M10 Guards, gates, shifts and incidents built, committed on `Rayyan`
- `smly_apps/security`: guards (over staff records), gates, single and daily repeated shifts,
  selfie check-in, incidents with photos, activity log, handover, dashboard.
- `security.view/manage` (society admin), `security.view/duty` (guard): access migration 0013.
  Upload check and signed link moved to `common/files.py`. Leaving cancels future shifts.
- `ENUM_NAME_OVERRIDES` added for two fields called `kind`.
- Results: 330 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: live-server smoke test; a selfie from a real phone camera.
- Next: M11 plan when the user asks.
### 2026-12-29 — M10 plan
- Wrote `docs/M10_PLAN.md`. No code, no tests.
- Answered: single or daily repeated shifts, selfie at check-in, incidents staff only, each
  guard signs in as themselves.
- Next: user approves.
### 2026-12-29 — M09 Income, expenses and statements built, committed on `Rayyan`
- `smly_apps/finance`: other income, expense categories, expenses with approval, bill
  attachments with signed links, dashboard, cash flow, balance sheet, gateway fee booking.
- `expense.create`, `expense.approve` (society admin): access migration 0012; finance
  migration 0005 (four tables, `income`/`expense` entry types, `created_by` may be empty).
- An income correction dates its reversal like the entry it undoes; a cancel dates it today.
- Results: 313 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not tried: live-server smoke test; fee booking against a real Razorpay report.
- Next: M10 plan when the user asks.
### 2026-12-29 — M09 plan
- Wrote `docs/M09_PLAN.md`. No code, no tests.
- Answered: anyone with approve right may approve, bill attachments now, residents see every
  approved expense, money moves at approval.
- Next: user approves.
### 2026-12-29 — M08 Payments built, committed on `Rayyan`
- `smly_apps/payments`: accounts, checkout, verify, webhook, refunds, reconciliation, two
  scheduled tasks; `api/v1/payments/` and `api/v1/finance/reconciliation/`.
- `BillPayment` gains `online` and `refunded_amount`; finance entry type `refund`;
  `payment.view/refund/reconcile` (society admin), `payment.configure` (RWP): migration 0011.
- New dependency `cryptography`; new setting `PAYMENT_ENCRYPTION_KEY`.
- Results: 291 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Not done: any call to Razorpay itself.
- Next: test-mode run with a society's test keys; then the M09 plan.
### 2026-12-29 — M08 plan
- Wrote `docs/M08_PLAN.md`. No code, no tests.
- Razorpay behaviour read from its official docs.
- Answered: unapplied money held, keys entered by RWP only, fee recorded for M09, online pays
  the full due only.
- Next: user approves.
### 2026-12-29 — M07 Maintenance bills built, committed on `Rayyan`
- `smly_apps/maintenance`: categories, plans, bills, monthly generation, late fees,
  adjustments, cancel, offline payments and reversal, PDF bill and receipt, resident views,
  summaries; daily task `run_daily_billing` (01:00 UTC).
- `maintenance.view/manage/collect/adjust` (society admin): access migration 0010; finance
  migration 0003 adds `bill_payment` entries. New dependency: `reportlab`.
- Shared: list filters take `__iexact`; `zone_of`, `currency_of`; locks are "no key"; the
  currency is also fixed once a society has bills.
- Results: 251 tests and schema validation pass on PostgreSQL 16.2; dev database migrated.
- Next: M08 plan (payments) when the user asks.
### 2026-12-29 — M07 plan
- Wrote `docs/M07_PLAN.md`. No code, no tests.
- PMS has no maintenance billing.
- Answered: offline payments in M07, bills visible by relation, overpayment refused, PDFs in
  M07.
- Next: user approves.
### 2026-12-29 — M06 Funds and ledger built, committed on `Rayyan`
- `smly_apps/finance`: funds, opening balance, transfers, ledger, reversals,
  `check_fund_balances`; append-only trigger on `ledger_entries`.
- `finance.view`, `finance.manage`, `finance.transfer` (society admin): migration 0009.
- `organizations/dates.py` now holds society-local dates; settings updates refuse a currency
  change once money is recorded.
- Results: 218 tests and schema validation pass on PostgreSQL 16.2.
- Next: M07 plan (maintenance bills) when the user asks.
### 2026-12-29 — M06 plan
- Wrote `docs/M06_PLAN.md`. No code.
- Answered: ledger per fund, no negative funds, one-person transfers, resident totals in M09.
- Next: user approves.
### 2026-12-29 — ID storage and no-endpoint features decided
- ADR 040 (keep ID and vehicle photos, archive, no auto-delete) and 041. The user states
  they have legal permission; purpose noted under the ADRs.
### 2026-12-29 — Open questions answered
- Renaming limited to accounts wholly in the admin's society (ADR 038); 199 tests pass.
- Razorpay: one account per society (ADR 039). SMS/email provider and hosting: decide later.
### 2026-12-29 — M05 part B built, committed on `Rayyan`
- `smly_apps/staff` (`users/staff/`, `societies/{id}/staff/`), `users/` accounts in
  `accounts`, invitations in `residents`.
- `staff.*`, `user.view`, `user.edit` (society admin), `user.manage` (RWP): migration 0008.
- Results: 198 tests and schema validation pass on PostgreSQL 16.2.
- Next: M06 plan (funds, ledger, transfers) when the user asks.
### 2026-12-29 — M05 part A built, committed on `Rayyan`
- `smly_apps/residents`: residents, occupancies, family; `units/flats/{id}/residents/` and
  `history/`, `units/occupancy-summary/`; residents see their own flats.
- `resident.view`, `resident.manage` (society admin): access migration 0007.
- `accounts/provisioning.py` now shared with admin assignment.
- A flat with current occupants cannot be deactivated.
- Added `leave-flat/`; residents see typed names and contacts only.
- Results: 181 tests and schema validation pass on PostgreSQL 16.2.
- Next: part B (staff, `users/`, invitations) when the user asks.
### 2026-12-29 — M05 plan
- Wrote `docs/M05_PLAN.md`. No code. M04 was merged into `main` (PR #1).
- Answered: direct access at once, two family flags, society admins also view and edit
  accounts, two parts.
- Next: user approves.
### 2026-12-28 — M04 Units built, committed on `Rayyan`
- `smly_apps/units`: buildings, wings, floors, flats, `bulk-import/` (CSV and `.xlsx`).
- `unit.view` (society admin, guard), `unit.manage` (society admin): access migration 0006.
- New dependencies: `openpyxl`, `defusedxml` (`pip install -r requirements.txt`).
- Results: 157 tests and schema validation pass on PostgreSQL 16.2.
- Next: M05 plan when the user asks.
### 2026-12-28 — M04 plan
- Wrote `docs/M04_PLAN.md`. No code. Proposes moving occupancy endpoints to M05.
- Answered: occupancy to M05, wings optional, CSV and `.xlsx`, guards view flats. Branch `Rayyan`.
- Next: user approves the plan.
### 2026-12-28 — Project instruction files removed from git
- `CLAUDE.md` and `MASTER_PROMPT.md` removed from all history and gitignored; kept on disk.
  Commit hashes named in older entries no longer exist.
### 2026-12-28 — M03 Roles and permissions built and committed
- `smly_apps/access`: registry, urls, controllers, views, serializers, dataclasses,
  migrations 0004 (permissions, role_permissions, role fields) and 0005 (seed).
- APIs: `system/permissions/`, `system/roles/` (+detail, `{id}/permissions/`),
  `auth/permissions/`. `super-admin/admins/` takes `role_id`, returns `roleId`/`role`, and
  lists custom-role assignments too.
- M02 endpoints now check permission codes; M02 tests unchanged.
- Results: 129 tests and schema validation pass on PostgreSQL 16.2.
- Next: plan M04 (units) when the user asks.
### 2026-12-28 — Commit and M03 plan
- Committed M00–M02 on `main` (`5b0a03c`); added `origin`; not pushed. The remote repository
  is public and these docs describe PMS security flaws: decide visibility before pushing.
- Wrote `docs/M03_PLAN.md`. No code.
- Next: user approves and answers its three questions.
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
