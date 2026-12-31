# Test status and break scenarios

Measured 2026-12-30 by recording every request the 518 automated tests make.

## Answer
**A smoke test on a running local server was done on 2026-12-30. It found one serious bug, fixed
the same day (below).** The counts under this heading are from the automated tests, measured before M21.

- HTTP operations: 478. With a successful automated call: 404. Without one: 74, of which never called: 26.
- With a refused call (401/403/404): 320. With an invalid-input call (400/409/429): 170.
- A call being made does not prove every rule behind it was checked.
- Not done: full-flow run on a live server with debugging, real Redis, Celery worker and beat, Docker, real SMS/push/email, Razorpay with real test keys, load testing, a real mobile or web client.
- WebSockets and scheduled jobs are not in the table below.

## Known gaps
- One-off bill creation and stock in/out have no idempotency key: a repeated request is recorded twice.
- No limit on how often a guard raises an emergency.
- Uploaded files are not virus-scanned.
- No SMS provider, so real users cannot receive an OTP.
- Changing a society's Razorpay account leaves its old payments unrefundable here.

## Live smoke test (2026-12-30)
Setup: Daphne, a Celery worker and beat, PostgreSQL 16, and `fakeredis` in place of Redis, with a
fake Razorpay gateway, a file in place of Firebase, and throwaway data.

346 of 350 checks passed; the 4 failures are one bug. No HTTP 500 in any request. Called with
success: 119 of 290 write operations and 213 of 233 read operations.

### Fixed: live sockets closed after about 5 seconds idle
- Was seen on `ws/chat/` and `ws/notifications/`; every socket uses the same layer.
- Cause: `redis` 8.2.1 has a 5 second default socket timeout, the same as the channel layer's
  blocking wait, so the client gave up first.
- Fix: `REDIS_CHANNEL_HOST` in `settings.py` sets `socket_timeout` to 15 seconds; `redis==8.2.1`
  is pinned.
- Test: `notifications/tests/test_channel_layer.py` waits past the blocking wait on a real Redis
  channel layer over a `fakeredis` server. It fails with a 5 second timeout.
- Retest on the running server: chat and notification sockets stayed open for 90 seconds idle and a
  chat message then arrived; no timeout in the server log.
- Not checked against a real Redis server.

### Flows
- [x] RWP creates society, admin, flats (import), residents, staff
- [x] Plan, bills, cash and online payment (fake gateway), refund, receipts, ledger and reports agree
- [x] Guard shift, visitor, approval, check-in and out, delivery, handover
- [x] Complaint, work order, expense approval, provider invoice
- [x] Announcement, poll, emergency, document, amenity booking, parking, asset, stock
- [x] Scheduled jobs, push, backup and restore; sockets (after the fix above)
- [x] Wrong role and second society: sampled on each flow, and every read endpoint as eight users
- [x] Directory, SOS, attendance, meetings, chat

Still not tested: real Redis, Razorpay, Firebase, SMS and email; 171 write operations that were
not called with success; load; a mobile or web client; handover acknowledged by a second guard; a
webhook from the gateway.

## Added after the measurement: M21 and M22
Not in the counts above. Their APIs, coverage and scenarios are under [M21](#m21) and [M22](#m22).

## Every API and how users may break it
Columns: OK = a test got success, Refused = a test was refused, Invalid = a test sent bad input. The five scenarios are things to try; they are not confirmed bugs, and some may already be handled.

## M00

### Health

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `/health/` | yes | **no** | **no** |

1. [x] A load balancer polls it every second
2. [x] Database is down but the check still says healthy
3. [x] Redis or worker is down and nothing reports it
4. [x] Attacker reads version or config from the reply
5. [x] Host header not in ALLOWED_HOSTS makes probes fail

**Tested 2026-12-30** (`[x]` means tried, not that it held): Daphne with `DEBUG=False`, PostgreSQL
and `fakeredis` behind proxies that could refuse or hang. The 8 tests in `test_health.py` pass.

| # | Result |
|---|---|
| 1 | **Holds.** 2,120 calls, up to 100 at once, all 200; p99 232 ms at 100; database connections did not grow. No rate limit |
| 2 | **Holds when unreachable:** refused gives 503 at once, hanging gives 503 after 3 s, recovers by itself. A missing archive database gives 503 (fixed). **Gap:** says healthy with no tables or a read-only database |
| 3 | **Holds for `REDIS_URL`:** refused or hanging (2 s) gives 503. **Gap:** says healthy with no worker or beat running, or with a separate `CACHE_URL` server down |
| 4 | **Holds.** No versions, paths or errors in the reply; `Server: daphne` (no version). Schema 401, admin 404 |
| 5 | **Confirmed:** an unlisted `Host`, including a bare IP, gets 400, so probes must send a listed name |

Also found:
- Fixed the same day: `HEAD /health/` returned 405; it now answers like `GET`. The archive database
  is now checked and reported as `archive`; live, a missing one gave 503 and restoring it gave 200.
- With both databases and Redis hanging, a probe takes 8 s: set the probe timeout above that.
- With `SECURE_HTTPS` on (the default), a plain HTTP probe gets 301. Behind a proxy that handles
  TLS, start Daphne with `--proxy-headers` and have the proxy set both `X-Forwarded-Proto` and
  `X-Forwarded-For` (overwriting what the client sent); without both, every request redirects.
  Tried: 200 with both, 301 without.
- Not tried: a real load balancer, a real Redis server, a long outage.

## M01

### Register and OTP

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `auth/register/` | yes | **no** | yes |
| POST `auth/send-otp/` | yes | **no** | yes |
| POST `auth/verify-otp/` | yes | **no** | yes |

1. [x] Script requests OTPs for thousands of numbers and runs up the SMS bill
2. [x] User taps Resend repeatedly and types the older code
3. [x] Same number typed with and without +91 makes two accounts or none
4. [x] Guessing 6 digits from many IPs against one number
5. [x] SMS arrives after expiry on a slow network

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Fixed.** Registration codes are capped at 200 an hour in all: 260 parallel from 260 addresses gave 200 messages. Existing users still get sign-in codes. A flood stops new registrations for the hour |
| 2 | **Holds.** Only the newest code works; a resend within 60 s is refused |
| 3 | **Fixed.** `+91`, spaces, dashes and brackets reach one account; `+91 0XXXXXXXXXX` is now refused |
| 4 | **Holds.** 5 tries per code, also when parallel; 5 codes an hour per number |
| 5 | **Holds, wording gap.** An expired code is refused with the same "Invalid or expired code" |

### Login and tokens

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `auth/login/` | yes | yes | yes |
| POST `auth/logout/` | yes | yes | **no** |
| POST `auth/refresh-token/` | yes | yes | **no** |

1. [x] Password stuffing from rotating IPs
2. [x] Two tabs refresh at once, reuse detection signs the user out
3. [x] App loses the new refresh token on a dropped reply and is locked out
4. [x] Lost phone stays signed in until someone revokes it
5. [x] Attacker fails logins to exhaust a victim's hourly limit

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Partly.** One account stops at 10 tries an hour from one address and 50 from all. 100 accounts with one password each, from changing addresses: none blocked |
| 2 | **Confirmed.** Two parallel refreshes: one succeeds, then the whole session is revoked (5 of 5) |
| 3 | **Confirmed.** Retrying the old token ends the session; the user can sign in again |
| 4 | **Holds.** Revoking ends access and refresh at once. An unused session lasts 30 days |
| 5 | **Fixed for one address.** 10 wrong passwords block that address only; the owner signs in from elsewhere. 50 an hour from all addresses stops password sign-in, not codes. Still possible: repeated code requests use up a number's codes for the hour |

### Passwords

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `auth/change-password/` | yes | yes | yes |
| POST `auth/forgot-password/` | yes | **no** | **no** |
| POST `auth/reset-password/` | yes | **no** | yes |

1. [x] Recycled phone number takes over the old owner's account
2. [x] Reset used to learn which numbers are registered (timing or wording)
3. [x] Old sessions expected to die after reset
4. [x] Double submit uses the reset code twice
5. [x] Hindi or emoji password typed differently by two keyboards

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Confirmed.** Whoever holds the number can take the old account. By design of phone OTP; an admin has to deactivate the old user |
| 2 | **Fixed.** SMS is sent after the reply: with SMS taking 0.5 s, known and unknown numbers both answer in 6 to 7 ms |
| 3 | **Holds.** Reset ends every session; change-password ends all others |
| 4 | **Holds.** Parallel submits: one 200, one 400 (5 of 5). A weak password does not use up the code |
| 5 | **Fixed.** Passwords are normalised (NFC): both typed forms of accented and Hindi text sign in |

### Profile and sessions

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `auth/permissions/` | yes | yes | **no** |
| GET `auth/profile/` | yes | yes | **no** |
| PUT `auth/profile/update/` | yes | yes | **no** |
| PATCH `auth/profile/update/` | yes | **no** | **no** |
| GET `auth/roles/` | yes | yes | **no** |
| GET `auth/sessions/` | yes | yes | **no** |
| DELETE `auth/sessions/{session_id}/` | yes | yes | **no** |

1. [x] Name set to a formula, HTML or 150 Hindi characters
2. [x] Phone or email sent in the update expecting it to change
3. [x] Revoking the current session by mistake
4. [x] Revoking someone else's session id
5. [x] Permissions cached by the app after an admin removed the role

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** Stored as typed up to 150 characters; CSV and Excel exports neutralise formulas. Newlines and right-to-left marks are accepted. Clients must escape HTML |
| 2 | **Holds.** Phone, email and other extra fields are ignored; the reply still says updated |
| 3 | **Confirmed.** Revoking the current session is allowed and signs out at once |
| 4 | **Holds.** 404, and the other session keeps working |
| 5 | **Holds.** Server side the role is gone at once, on the same token. An app's own cache is its job |

**How M01 was tested:** Daphne with `DEBUG=False`, PostgreSQL, `fakeredis`, a file in place of SMS.
The 42 accounts tests pass. Every private API refuses no token and a junk token with 401.

**Fixed on every API:** a request body over about 2.5 MB, or over 1000 form fields, got 500; it now
gets 413. Other bad bodies get 400. After the fixes: 581 tests pass, and no 500 in 943 live requests.

**Forwarded addresses:** with `--proxy-headers`, Daphne takes the first address in
`X-Forwarded-For`. A proxy that appends to a client's header lets the client dodge the per-address
limit and write a false address into sessions and audit. The proxy must overwrite the header.
Without `--proxy-headers` behind a proxy, all users share one limit of 30 a minute.

Not tried: a real SMS provider, a real Redis server, a real proxy.


## M02

### Organization and platform settings

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `super-admin/organizations/` | yes | yes | **no** |
| GET `super-admin/organizations/{organization_id}/` | **no** | yes | **no** |
| PATCH `super-admin/organizations/{organization_id}/` | yes | yes | **no** |
| GET `super-admin/settings/` | yes | yes | **no** |
| PATCH `super-admin/settings/` | yes | yes | yes |
| GET `system/settings/` | yes | yes | **no** |
| PATCH `system/settings/` | yes | **no** | **no** |

1. [x] Timezone changed mid-month shifts due dates and reports
2. [x] Currency changed after bills exist
3. [x] Unknown or null setting sent by an old app
4. [x] Two admins save settings and one overwrites the other
5. [x] Reminder days set to values that send daily spam

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** A bill's stored due date does not move; the change is audited. Odd names such as `Factory` are accepted |
| 2 | **Holds.** 409 for a society or the organization once money is recorded. **Fixed:** only ISO 4217 currencies are accepted; `ZZZ` gets 400 |
| 3 | **Holds.** Unknown, null and empty settings get 400. **Fixed:** `{"reset": ["timezone"]}` follows the organization again |
| 4 | **Fixed for apps that send `updated_at`.** Different settings saved at once are all kept. A save with an old `updated_at` gets 409 (5 with the same value: one 200). Without it, the last save wins as before |
| 5 | **Holds within limits.** Out of range values get 400 and a second run the same day sends nothing. A repeat of 1 day reminds daily with no end (tried at 40 days late) |

### Societies

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `societies/` | yes | yes | yes |
| POST `societies/` | yes | yes | yes |
| GET `societies/{society_id}/` | yes | yes | **no** |
| PATCH `societies/{society_id}/` | yes | yes | yes |
| DELETE `societies/{society_id}/` | yes | yes | **no** |
| GET `societies/{society_id}/settings/` | yes | yes | **no** |
| PATCH `societies/{society_id}/settings/` | yes | yes | yes |
| GET `super-admin/societies/` | yes | yes | **no** |
| POST `super-admin/societies/` | yes | yes | **no** |
| GET `super-admin/societies/{society_id}/` | **no** | yes | **no** |
| PATCH `super-admin/societies/{society_id}/` | **no** | yes | **no** |
| DELETE `super-admin/societies/{society_id}/` | **no** | yes | **no** |

1. [x] Same society created twice with a slightly different code
2. [x] Deactivating a society with unpaid bills and open payments
3. [x] Society admin PATCHes a field only RWP may change
4. [x] Residents keep using a deactivated society from an open app
5. [x] Guessing another society id in the URL or X-Society-Id

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds for codes** (any case, spaces, 10 at once: one is created). **Fixed:** the same name in the same city gets 409 (10 at once: one created); another city is allowed |
| 2 | **Fixed:** 409 with the counts unless `confirm=true`. **Still so after confirming:** the payer's `verify` gets 403, the webhook still marks the bill paid, and RWP cannot read bills or record cash (404) until reactivating |
| 3 | **Holds.** Name and status get 403, code 400; unknown fields are ignored; delete, create and the super-admin path get 403 |
| 4 | **Holds.** The next request gets 403 and memberships are empty; reactivating restores them. Open sockets not tried |
| 5 | **Holds.** Another society's id and `X-Society-Id` get 403 or 404 for its admin and owner |

### Society admins

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `super-admin/admins/` | yes | yes | yes |
| POST `super-admin/admins/` | yes | yes | yes |
| GET `super-admin/admins/{admin_id}/` | **no** | yes | **no** |
| PATCH `super-admin/admins/{admin_id}/` | yes | yes | yes |
| DELETE `super-admin/admins/{admin_id}/` | yes | yes | **no** |

1. [x] Wrong phone typed, a stranger becomes admin
2. [x] Last admin of a society is removed
3. [x] Admin removes own access
4. [x] Same person added twice from two tabs
5. [x] Removed admin's token still used before it expires

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Partly fixed.** A new or reactivated admin is now messaged. The admin is still active at once, so whoever holds a mistyped number can sign in and read the residents until removed |
| 2 | **Fixed:** 409 unless `confirm=true`. Removing the last two at once: one 200, one 409 (5 of 5). Deactivating the person's account is not covered |
| 3 | **Holds.** A society admin gets 403; the RWP membership is not reachable here (404) |
| 4 | **Holds.** 10 at once: one 201, nine 409, one user (3 of 3) |
| 5 | **Holds.** The same token gets 403 on the society at once |

**How M02 was tested:** Daphne with `DEBUG=False`, PostgreSQL, `fakeredis`, a fake payment gateway.
After the fixes: 588 tests pass and no 500 in 584 live requests (ADR 106). Every API refuses no token (401); super-admin APIs refuse an owner
(403). Bad bodies, bad list parameters and huge ids: no 500. A contact phone of only
symbols (`++++++`) is accepted. Lists filter with `filter_key` and `filter_value`; an unknown query
parameter is ignored and returns everything the caller may see.


## M03

### Roles and permissions

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `system/permissions/` | yes | yes | **no** |
| GET `system/roles/` | yes | yes | **no** |
| POST `system/roles/` | yes | yes | yes |
| GET `system/roles/{role_id}/` | **no** | yes | **no** |
| PATCH `system/roles/{role_id}/` | yes | yes | yes |
| DELETE `system/roles/{role_id}/` | yes | yes | yes |
| POST `system/roles/{role_id}/permissions/` | yes | yes | yes |

1. [x] Custom role given a permission the creator does not hold
2. [x] Role deactivated while people use it
3. [x] Permissions replaced with an empty list
4. [x] Two admins edit one role at once
5. [x] New permission in an update is missing from custom roles so menus vanish

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds** for custom roles: all 10 organization permissions get 400, a mixed list saves nothing, only RWP reaches role APIs. **Fixed:** RWP could give society permissions to `owner` or `guard`, whose holders could then add residents and funds; only `society_admin` and custom roles can be changed now (400 otherwise) |
| 2 | **Holds.** 409 while anyone holds the role, also in a deactivated society; an inactive role cannot be assigned or reactivated onto a member. Assign and deactivate at once, both orders: no member ever held an inactive role |
| 3 | **Holds** for custom roles: the access goes at once. **Fixed:** removing any permission from `society_admin` gets 409 without `confirm=true` |
| 4 | **Fixed for apps that send `updated_at`.** Parallel saves always left one whole set. With one `updated_at`, 5 different saves at once: one 200, four 409 (10 rounds). Without it, the last save wins as before |
| 5 | **Partly holds** (checked in the migrations, not live). No update so far removes or renames a permission, so menus do not vanish; new permissions never reach custom roles until RWP adds them |

A member with no permissions still reads what any member can: the society record, category lists and
service providers with phone and email. Residents' data, the directory, community and chat stayed closed.
1150 live requests in the first run and 109 in the retest, no 500; 591 tests pass.

The new-member message said "administrator" for every role. **Fixed:** it names the role (ADR 107).

## M04

### Buildings, wings, floors, flats

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `units/buildings/` | yes | yes | **no** |
| POST `units/buildings/` | yes | yes | yes |
| GET `units/buildings/{unit_id}/` | **no** | yes | **no** |
| PATCH `units/buildings/{unit_id}/` | yes | yes | yes |
| DELETE `units/buildings/{unit_id}/` | yes | yes | yes |
| GET `units/flats/` | yes | yes | **no** |
| POST `units/flats/` | yes | yes | yes |
| GET `units/flats/{unit_id}/` | yes | yes | **no** |
| PATCH `units/flats/{unit_id}/` | yes | yes | yes |
| DELETE `units/flats/{unit_id}/` | yes | yes | yes |
| GET `units/floors/` | yes | yes | **no** |
| POST `units/floors/` | yes | yes | yes |
| GET `units/floors/{unit_id}/` | **no** | yes | **no** |
| PATCH `units/floors/{unit_id}/` | yes | yes | yes |
| DELETE `units/floors/{unit_id}/` | yes | yes | **no** |
| GET `units/wings/` | yes | yes | **no** |
| POST `units/wings/` | yes | yes | yes |
| GET `units/wings/{unit_id}/` | **no** | **no** | **no** |
| PATCH `units/wings/{unit_id}/` | yes | **no** | yes |
| DELETE `units/wings/{unit_id}/` | yes | **no** | yes |

1. [x] Flat 101 and 101A or lowercase duplicates
2. [x] Flat deactivated while it has residents and dues
3. [x] Flat moved to a wing of another building
4. [x] Area left empty then per-sqft billing runs
5. [x] Two admins add the same flat together

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Fixed** for case, spaces, invisible characters and full-width letters (409). `101 A` and a Cyrillic `А` are still different flats |
| 2 | **Holds for residents:** 409 while anyone lives there, also when moving in and deactivating at once. **Fixed:** a parking allocation blocks deactivation (409) and unpaid bills need `confirm=true`. A pending invitation cannot be accepted (409) |
| 3 | **Holds.** Changing building, wing or floor gets 400, as does a floor with another building's wing. `wingId` (camelCase) is silently ignored |
| 4 | **Holds with a catch.** The flat is left out of per-sqft billing, fixed charges included. A dry run lists it; **fixed:** the daily job now notifies the society admin of those flats, once a month. Any area up to 99999999.99 is accepted |
| 5 | **Holds.** 10 at once: one 201, nine 409, for flats, buildings and floors. Wing against direct floor, and import against import, stayed consistent |



### Bulk import

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `units/bulk-import/` | yes | yes | yes |

1. [x] Excel turns flat numbers into dates or decimals
2. [x] Hindi CSV saved in a non-UTF-8 encoding
3. [x] Half the rows fail and the user re-uploads the whole file
4. [x] Huge or zip-bomb xlsx
5. [x] Columns reordered or renamed by the user

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Fixed.** Excel date, time, true/false, error and decimal cells and CSV values such as `12-Jan`, `1.01E+03` and `101.0` are refused with the row number |
| 2 | **Holds** for UTF-16 and cp1252 (400). **Fixed:** any `?` in a name or number refuses the row (tested with a made file, not one saved from Excel) |
| 3 | **Holds.** Nothing is saved if any row is bad; the fixed file imports; sending it again gets 400. Only the first 100 errors are listed and the reply does not say there are more |
| 4 | **Holds** for the 1 MB, 5000 row and zip bomb limits. **Fixed:** a cell at row 3,000,000 is refused in 1.8 s with memory staying near 138 MB. A 200 MB upload is received before it is refused |
| 5 | **Holds.** Order and letter case are free; renamed, extra or missing columns get 400. Values under an empty header are dropped. **Fixed:** rows past the sheet's declared size are read |

M04 totals: 635 live requests in the first run and 63 in the retest, no 500; access by role and by
society held on every unit API; 600 tests pass. Fixes are recorded in ADR 108.

## M05

### Users

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `users/` | yes | yes | **no** |
| POST `users/` | yes | yes | yes |
| GET `users/{user_id}/` | yes | yes | **no** |
| PATCH `users/{user_id}/` | yes | yes | yes |
| DELETE `users/{user_id}/` | yes | yes | yes |

1. [x] Admin adds a number that already belongs to someone in another society
2. [x] Deactivating a user who is also a provider or guard
3. [x] Typo in phone cannot be corrected later
4. [x] Listing used to harvest phone numbers
5. [x] Deactivated user still holds an open session

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap.** The admin gets the other person's real name, and their email, by adding the number. Renaming is refused (403). The person is not told |
| 2 | **Gap.** Tokens stop at once, but the guard stays on the staff and guard lists, the provider stays active, and RWP can deactivate a society's only admin without `confirm` |
| 3 | **Holds with a catch.** A sign-in phone cannot be changed; remove and add again works. Until then the stranger sees the flat and nobody is told. A deactivated number cannot be used again |
| 4 | **Holds.** A society admin sees only their own society's accounts, others get 404 or 403. 150 fast list calls were not slowed |
| 5 | **Holds.** Access, refresh and OTP tokens get 401 at once, also after reactivation |


### Residents and flats

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `users/residents/` | yes | yes | **no** |
| POST `users/residents/` | yes | yes | yes |
| GET `users/residents/{resident_id}/` | **no** | yes | **no** |
| PATCH `users/residents/{resident_id}/` | yes | **no** | yes |
| DELETE `users/residents/{resident_id}/` | yes | yes | **no** |
| POST `users/residents/{resident_id}/assign-flat/` | yes | yes | **no** |
| GET `users/residents/{resident_id}/family-members/` | yes | **no** | **no** |
| POST `users/residents/{resident_id}/family-members/` | yes | yes | yes |
| POST `users/residents/{resident_id}/leave-flat/` | yes | yes | yes |
| POST `users/residents/{resident_id}/transfer-flat/` | yes | **no** | yes |

1. [x] Tenant added before the owner left, both see bills
2. [x] Transfer or leave dated wrongly changes which bills are visible
3. [x] Move-out with dues unpaid
4. [x] Family member keeps access after the sponsor leaves
5. [x] Double tap assigns the same flat twice

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap.** Both see bills, as planned. The owner cannot then be marked as living elsewhere, so still sees the tenant's visitors and complaints |
| 2 | **Gap.** Future dates and dates before move-in are refused. A start date of 1900 is accepted, shows the earlier tenant's bills and cannot be corrected |
| 3 | **Gap.** Leaving with 5000 unpaid gets 200 with no warning; the former resident can no longer see the bill |
| 4 | **Holds.** Family access ends with the sponsor's, and their pending family invitation gets 409 |
| 5 | **Holds.** 10 at once: one success, nine 409. One new number added by two societies at once: one 201, one 409 |


### Family and invitations

| API | OK | Refused | Invalid |
|---|---|---|---|
| PATCH `users/family-members/{occupancy_id}/` | yes | yes | **no** |
| DELETE `users/family-members/{occupancy_id}/` | yes | yes | **no** |
| GET `users/invitations/` | yes | **no** | **no** |
| POST `users/invitations/` | yes | yes | yes |
| POST `users/invitations/{invitation_id}/accept/` | yes | yes | yes |
| POST `users/invitations/{invitation_id}/resend/` | yes | **no** | yes |
| POST `users/invitations/{invitation_id}/revoke/` | yes | yes | **no** |
| GET `users/my-invitations/` | yes | **no** | **no** |

1. [x] Invitation forwarded to someone else
2. [x] Accepting an expired or revoked invitation
3. [x] Resend pressed repeatedly to spam a number
4. [x] Child given bill payment or visitor approval by mistake
5. [x] Invite to a number that changed owner

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** The message has no link or code; another account sees nothing and gets 404 |
| 2 | **Holds.** 404. Eight accepts at once: one succeeds |
| 3 | **Gap.** 5 messages per number holds, but a resident who invites, revokes and changes number sent 60 of 60. An SMS provider fault gives 500 and leaves the invitation saved |
| 4 | **Holds.** Both flags start off, only the sponsor or admin changes them, and it takes effect at once |
| 5 | **Holds within limits.** Whoever holds the number gets the old account and its flats; this is how phone sign-in works. RWP can deactivate it |


### Flat history and occupancy

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `units/flats/{flat_id}/history/` | yes | yes | **no** |
| GET `units/flats/{flat_id}/residents/` | yes | yes | **no** |
| GET `units/occupancy-summary/` | yes | yes | **no** |

1. [x] New tenant sees previous tenant's details
2. [x] Owner living elsewhere counted wrongly as vacant
3. [x] Back-dated moves rewrite history
4. [x] Resident queries another flat's id
5. [x] Summary disagrees with the dashboard after a same-day move

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap.** A tenant moving in the same day sees the previous tenant's complaint and guest pass (name and phone); any day that month, the month's bill and payments |
| 2 | **As planned:** an owner living elsewhere with no tenant counts as vacant |
| 3 | **Gap.** Overlapping back-dated tenants are accepted |
| 4 | **Holds.** 404 or 403; flatmates see names only |
| 5 | **Holds.** Summary, dashboard and statistics agreed |


### Staff

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `societies/{society_id}/staff/` | yes | yes | **no** |
| POST `societies/{society_id}/staff/` | yes | yes | **no** |
| GET `users/staff/` | yes | yes | **no** |
| POST `users/staff/` | yes | yes | yes |
| GET `users/staff/{staff_id}/` | **no** | yes | **no** |
| PATCH `users/staff/{staff_id}/` | yes | **no** | yes |
| DELETE `users/staff/{staff_id}/` | yes | **no** | **no** |

1. [x] Guard re-hired with the same phone
2. [x] Staff removed mid-shift
3. [x] Removed staff's work orders and complaints left unassigned
4. [x] Shared phone between two staff
5. [x] Salary or personal notes typed into free-text fields

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** New record, same account, access back; the old record is kept |
| 2 | **Gap.** Access and future shifts end, but the current shift stays checked in and nobody can close it |
| 3 | **Holds.** Complaints go back to pending and work orders to approved. Nobody is notified |
| 4 | **Holds.** 409 for the same phone in one society, also 8 at once. Staff without a phone can repeat |
| 5 | **Holds.** There is no salary or notes field and unknown fields are ignored; the name takes any text up to 150 characters |

M05 totals: about 900 live requests; the only 500s are the two from the simulated SMS fault. Module
tests pass.

**Fixed 2026-12-30 (ADR 109), retested live:**

- A resident causes at most 10 messages a day (invitations and family added directly), then 429.
  Invitations are sent after the reply, so an SMS fault no longer gives 500.
- The admin can PATCH a resident with `flat_id` and `lives_here` or `start_date`. An owner living
  elsewhere loses family access to that flat.
- Society staff see the name and contact their own society typed, never another's or the email.
- Deactivating staff, a provider or an only admin needs `confirm=true`, then ends those records.
- A person added today no longer sees records made earlier that day.
- Leaving, transfer or removal with unpaid bills needs `confirm=true`.
- Removing staff closes their open shift and tells the admin what was released.
- A number added directly gets a short notice.

Full suite: 610 tests pass. Live retest: no 500.

**Left as is:** overlapping back-dated tenants are accepted; a wrong start date is corrected by the
admin, not refused. A tenant sees the whole move-in month's bill. A recycled number gets the old
account. An owner elsewhere with no tenant counts as vacant.

## M06

### Funds and opening balance

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `finance/funds/` | yes | yes | **no** |
| POST `finance/funds/` | yes | yes | yes |
| GET `finance/funds/{fund_id}/` | yes | yes | **no** |
| PATCH `finance/funds/{fund_id}/` | yes | **no** | yes |
| POST `finance/funds/{fund_id}/opening-balance/` | yes | yes | yes |
| GET `finance/funds/{fund_id}/transactions/` | yes | yes | **no** |

1. [x] Opening balance entered twice or with a wrong zero
2. [x] Fund deactivated while bills and accounts point to it
3. [x] Two similar funds and money goes to the wrong one
4. [x] Negative or three-decimal amounts
5. [x] Opening balance set after entries exist

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** Second opening gets 409, 10 at once give one. A wrong zero is corrected by reversing and posting again; after money moved out, that movement is reversed first |
| 2 | **Gap.** A fund with unpaid bills and an active plan is deactivated without warning. Cash payment then gets 409, generating bills for the whole society gets 409, and the daily job skips the plan and tells nobody. Online checkout does not check the fund, so the money would be held unapplied (from code, not tried live) |
| 3 | **Gap.** Exact and case duplicates get 409. A double space, an invisible character or full-width letters make a second "Maintenance" |
| 4 | **Holds.** Negative, zero, three decimals, JSON numbers and oversized amounts get 400. `1e2`, `1_000`, `+5` and Devanagari digits are read as numbers |
| 5 | **Gap.** An opening balance can be added after other entries, with any date back to 1900 |

### Transfers and ledger

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `finance/fund-transfers/` | yes | yes | yes |
| GET `finance/ledger/` | yes | yes | **no** |
| GET `finance/ledger/{entry_id}/` | **no** | yes | **no** |
| POST `finance/ledger/{entry_id}/reverse/` | yes | yes | yes |

1. [x] Double tap sends the transfer twice without a key
2. [x] Transfer between the same fund
3. [x] Reversing an entry that a bill payment depends on
4. [x] Two expenses drain a fund at the same moment
5. [x] Back-dated entry changes a month already reported

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** No key gets 400; 10 at once with one key make one transfer. A new key per tap makes two, so the app must reuse the key |
| 2 | **Holds.** 400 |
| 3 | **Holds.** Bill payment and expense entries cannot be reversed here. A transfer is reversed once, both sides, and 409 if the money is spent |
| 4 | **Holds.** 10 transfers and 6 expense approvals at once: one succeeds, never below zero |
| 5 | **Gap.** Money out can be dated before the fund had it: the balance sheet shows -100.00 as of that date. Past months change when back-dated entries are added (no period close, as planned) |

M06 totals: about 400 live requests, no 500. Other societies get 404 and empty lists; owner, guard
and staff get 403; no token gets 401. The database refuses ledger updates and deletes, and stored
balances match the ledger. Finance tests pass.

**Fixed 2026-12-30 (ADR 110), retested live:**

- A fund with unpaid bills, an active plan or an amenity charging a fee cannot be deactivated
  (409). Online checkout refuses a deactivated fund.
- A transfer, expense approval or reversal cannot take money on a date when the fund did not hold
  it (409). An opening balance is accepted only while the fund has no other live entry.
- Fund names are cleaned like flat numbers, with single spaces.

Full suite: 615 tests pass. Live retest: no 500.

**Left as is:** back-dated entries change past months (no period close); money in may still be
dated before the opening balance; names stored before this change are not rewritten.

## M07

### Charge categories and plans

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `maintenance/categories/` | **no** | yes | **no** |
| POST `maintenance/categories/` | yes | **no** | **no** |
| PATCH `maintenance/categories/{category_id}/` | **no** | **no** | **no** |
| DELETE `maintenance/categories/{category_id}/` | yes | **no** | yes |
| GET `maintenance/plans/` | **no** | yes | **no** |
| POST `maintenance/plans/` | yes | yes | yes |
| GET `maintenance/plans/{plan_id}/` | **no** | yes | **no** |
| PATCH `maintenance/plans/{plan_id}/` | yes | **no** | yes |
| DELETE `maintenance/plans/{plan_id}/` | yes | **no** | **no** |

1. [x] Plan edited after this month's bills went out
2. [x] Two plans bill the same flats
3. [x] Issue day 29 to 31 in February
4. [x] Zero or huge rate saved by typo
5. [x] Plan deactivated but auto-generation expected to continue

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** Bills keep the rate they were made with; generating again adds nothing |
| 2 | **As planned:** two plans bill the same flat, with no warning |
| 3 | **Holds.** Days 29, 31 and 0 get 400; 28 is the latest |
| 4 | **Gap.** Zero and over 9999999 get 400, but a 5000000 rate billed and notified at once; bills can only be cancelled one by one |
| 5 | **As planned:** a deactivated plan stops; the daily job says nothing about it |

### Bills and generation

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `maintenance/bills/` | yes | yes | **no** |
| POST `maintenance/bills/` | yes | yes | **no** |
| GET `maintenance/bills/{bill_id}/` | yes | yes | **no** |
| PATCH `maintenance/bills/{bill_id}/` | yes | **no** | yes |
| POST `maintenance/bills/{bill_id}/cancel/` | yes | yes | yes |
| POST `maintenance/bills/generate-monthly/` | yes | yes | yes |

1. [x] Admin presses Generate twice
2. [x] One-off bill submitted twice (no idempotency key)
3. [x] Cancelled bill expected to stay cancelled but manual generation re-creates it
4. [x] Flat added after generation is never billed
5. [x] Edit or cancel while a resident is paying

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** 10 at once: one run, no duplicate |
| 2 | **Gap.** 10 identical one-off bills at once make 10 bills |
| 3 | **Gap.** The daily job leaves it cancelled; manual generation re-creates it and the preview does not say so |
| 4 | **Holds.** The daily job bills a flat added later, for the current month only |
| 5 | **Holds.** Pay against cancel at once: exactly one wins, never a cancelled bill with money |

### Cash payments, receipts

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `maintenance/bills/{bill_id}/payments/` | yes | yes | yes |
| GET `maintenance/bills/{bill_id}/receipt/` | yes | yes | **no** |
| GET `maintenance/payments/` | **no** | yes | **no** |
| GET `maintenance/payments/{payment_id}/` | **no** | yes | **no** |
| GET `maintenance/payments/{payment_id}/receipt/` | yes | yes | **no** |
| POST `maintenance/payments/{payment_id}/reverse/` | yes | yes | yes |

1. [x] Guard or admin records cash that was never received
2. [x] Same cash entered by two admins with different keys
3. [x] Reversal after the money was already spent
4. [x] Wrong flat credited
5. [x] Receipt screenshot shown after reversal

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap.** The payer is told of a payment but not of its reversal. A payment dated year 1, or before the bill existed, is accepted and removes the late fee |
| 2 | **Gap.** Full amount: the second entry gets 409. A part amount entered twice is recorded twice |
| 3 | **Holds with a catch.** 409 while the money is gone. A reversal dated back to before it left is accepted: the fund shows -100.00 on a past date. A reused key after reversal answers "already recorded" |
| 4 | **Holds.** Reverse and record again; 10 reversals at once give one |
| 5 | **Holds within limits.** The receipt then says REVERSED; an earlier screenshot stays |

### Penalties and adjustments

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `maintenance/adjustments/` | yes | yes | **no** |
| POST `maintenance/adjustments/` | yes | **no** | yes |
| GET `maintenance/penalties/` | yes | yes | **no** |
| POST `maintenance/penalties/calculate/` | yes | yes | **no** |

1. [x] Penalty calculated after the resident paid offline but not yet entered
2. [x] Late fee run twice the same day
3. [x] Adjustment larger than the due
4. [x] Waiver by the same person who benefits
5. [x] Grace days changed retroactively

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** Entering the earlier cash removes the fee; reversing it brings it back |
| 2 | **Holds.** 10 runs at once add one fee |
| 3 | **Holds.** 409 for more than the due or the late fees; 10 full discounts at once give one. A charge of 9999999999.99 is accepted |
| 4 | **As planned:** an admin can waive their own flat's bill, alone; the audit log records it |
| 5 | **Holds.** Bills keep their grace days |

### Dues and summaries

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `maintenance/collection-summary/` | yes | yes | **no** |
| GET `maintenance/monthly-summary/` | yes | yes | **no** |
| GET `maintenance/my-bills/` | yes | yes | **no** |
| GET `maintenance/my-dues/` | yes | yes | **no** |
| GET `maintenance/pending-summary/` | yes | yes | **no** |

1. [x] Ex-tenant still sees old dues
2. [x] Owner and tenant both pay the same bill
3. [x] Totals differ from the dashboard around midnight
4. [x] Family member without bill rights calls the URL directly
5. [x] Very long history slows the screen

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** 403 everywhere |
| 2 | **Holds.** The second payment gets 409 |
| 3 | **Holds.** Summaries equal the bills and payments |
| 4 | **Holds.** 403 or 404 |
| 5 | **Holds.** 5000 unpaid bills: `my-dues/` takes 0.16s but returns 1.9 MB, unpaged |

**Server error:** PATCH `bills/{id}/` with a `due_date` near 9999-12-31 on a bill with a late fee
gives 500. A one-off bill accepts a due date of 1900 and a month of 0001-01.

**Names:** charge categories and plans accept look-alikes (invisible characters, full-width).

M07 totals: about 700 live requests. Owners of other flats, guards, staff, another society's admin
and no token are refused on all 30 APIs, apart from the two resident lists for a resident and the
admin's own society's lists. Module tests pass.

**Fixed 2026-12-30 (ADR 111), retested live:**

- Due dates run from 2000 to one year ahead, bill months from 2000, and a payment is dated at
  most 31 days before its bill's month or issue date. The 500 is gone.
- `POST bills/` needs an `Idempotency-Key`. A second identical payment needs `confirm=true`.
- A reversal tells the payers, follows the M06 date rule, and spends its key.
- `POST bills/cancel-month/` cancels a plan's bills for a month, keeping those with money.
- Category and plan names are cleaned like flat numbers.
- Generation leaves cancelled bills cancelled, counts them (`cancelledEarlier`), and re-creates
  them only with `rebill_cancelled=true`.

Full suite: 621 tests pass. Live retest: no 500.

**Left as is:** two plans may bill one flat; an admin may waive their own flat's bill; a
deactivated plan stops silently; a payment back-dated within the allowed month still removes the
late fee.

## M08

### Gateway account

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `payments/account/` | yes | yes | **no** |
| PUT `payments/account/` | yes | yes | yes |

1. [x] Test keys saved in production
2. [x] Key of another society pasted
3. [x] Account changed, old payments become unrefundable
4. [x] Secret sent in a URL or logged by the client
5. [x] Disabled while payments are in flight

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap.** A test key is saved with `DEBUG=False`; keys are never checked with Razorpay, so a wrong key and secret are accepted |
| 2 | **Gap.** Another society saves Green's `key_id` with no warning |
| 3 | **Gap.** Changing `key_id` needs no confirmation. Refunds of old payments are then refused, a payment captured on an open order is never recorded, and the manual reconciliation run returns 502 |
| 4 | **Holds.** Secrets are not returned, stored plain, logged or audited. A secret a client puts in the URL itself reaches the server log |
| 5 | **Holds** for payments in flight: initiate 503, verify still records. **Gap.** A save without `is_active` switches a disabled account back on |

### Online payment

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `payments/initiate/` | yes | yes | yes |
| GET `payments/my-transactions/` | yes | **no** | **no** |
| POST `payments/verify/` | yes | yes | yes |

1. [x] User closes the app after paying, before verify
2. [x] Pay tapped twice, two orders, two debits
3. [x] Cash recorded while the online payment is in progress
4. [x] Forged verify request with another order id
5. [x] Amount or bill changes between initiate and capture

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** The 15-minute job records it. Until then the same payer gets the same order back |
| 2 | **Gap.** 4 parallel taps give 4 orders; owner and tenant each get an order. Both debits are taken, the second is held as unapplied |
| 3 | **Holds** for money (all of it held as unapplied). **Gap.** Neither the payer nor an admin is told |
| 4 | **Holds.** Another order id or secret: 400. Another payment's id, signed: nothing recorded |
| 5 | **Holds.** Cancelled bill, other amount or currency, already paid: held as unapplied; authorised only: nothing recorded |

### Webhook

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `payments/webhook/razorpay/{webhook_ref}/` | yes | yes | yes |

1. [x] Razorpay retries deliver the same event many times
2. [x] Events arrive out of order
3. [x] Forged signature flood
4. [x] Server down during capture
5. [x] Secret rotated in Razorpay but not here

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** 10 parallel copies, new event ids and `order.paid`: one payment |
| 2 | **Holds.** Failed after captured stays paid; captured after failed is recorded |
| 3 | **Holds.** 400, then 429 after 600 a minute from one address. **Gap.** 12 oddly shaped bodies with a valid signature give 500 |
| 4 | **Holds.** Past 6 days the 15-minute job stops asking; the manual run (35 days) records it |
| 5 | **Gap.** Events are refused and nothing shows it to anyone. Re-saving the same new secret drops the old one before its 25 hours end |

### Refunds, transactions, reconciliation

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `finance/reconciliation/` | yes | yes | **no** |
| POST `finance/reconciliation/run/` | yes | yes | **no** |
| GET `payments/refunds/` | **no** | yes | **no** |
| POST `payments/refunds/` | yes | yes | yes |
| GET `payments/refunds/{refund_id}/` | **no** | **no** | **no** |
| GET `payments/transactions/` | yes | yes | **no** |
| GET `payments/transactions/{transaction_id}/` | yes | yes | **no** |
| GET `payments/transactions/{transaction_id}/receipt/` | yes | yes | **no** |
| POST `payments/transactions/{transaction_id}/reconcile/` | yes | yes | **no** |

1. [x] Refund clicked twice
2. [x] Refund when the fund no longer has the money
3. [x] Refund done in Razorpay's dashboard directly
4. [x] Reconcile run repeatedly while settlement is pending
5. [x] Unapplied money forgotten and never returned

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds** with one key (5 parallel: one refund) and for the total. **Gap.** Two identical partial refunds with fresh keys both go |
| 2 | **Holds.** 409, nothing changes |
| 3 | **Gap.** The bill stays paid and the fund unchanged; only a note on the transaction. Refunding here is refused, so it cannot be recorded |
| 4 | **Holds.** One fee expense. **Gap.** One order Razorpay rejects makes the whole run 502; a report row with a text amount gives 500 |
| 5 | **Gap.** No notice or reminder to anyone; found only by filtering transactions on `unapplied` |

M08 totals: about 1,200 live requests against a stand-in gateway. Owners of other flats, another
society's admin and no token were refused; only RWP can set keys. The 42 payment tests pass.
Not tried: the real Razorpay (test mode), and Celery beat (the tasks were run by hand).

**Gaps found:**

1. Two orders can be paid for one bill (double tap, or owner and tenant).
2. Nobody is told about unapplied money or a refund.
3. A refund made in Razorpay's dashboard cannot be recorded.
4. Changing `key_id` needs no confirmation and strands old payments.
5. One rejected order fails the whole reconciliation run.
6. Saving without `is_active` re-enables a disabled account.
7. Two societies can hold one `key_id` with no warning.
8. Keys are not checked on save; test keys are accepted in production.
9. Oddly shaped signed webhook bodies and report rows give 500.
10. Re-saving the same webhook secret ends the old one early.
11. A wrong webhook secret is invisible to staff.
12. Two identical partial refunds need no confirmation.

**Also seen:** a resident who moves out can no longer open their payment list or receipts; the
"settled amount differs" note stays after a later report matches.

**Fixed 2026-12-30 (ADR 112), retested live.** The tables above show what was found before this.

1. `initiate/` first records money already taken on the bill's open orders. A second tap while an
   order is being made is 409; a second resident needs `confirm=true` for 30 minutes.
2. The payer and those with `payment.view` are told of unapplied money, refunds and failed refunds.
3. `POST payments/refunds/` with `razorpay_refund_id` records a dashboard refund after asking
   Razorpay. Admins are told when one arrives by webhook.
4, 7, 8. A changed key with live payments, a key another society uses, and a test key outside
   `DEBUG` need `confirm=true`. Keys are checked with Razorpay before saving.
5. A rejected order or unreadable report row is listed in `differences`; the run goes on.
6. Leaving out `is_active` keeps it.
9. Wrong shapes are 400 and are not marked as seen.
10. The old webhook secret is replaced only when the secret changes.
11. The account shows `lastAcceptedAt` and `lastRejectedAt` (migration `payments/0002`).
12. A repeated refund amount on one payment needs `confirm=true`.

Full suite: 635 tests pass. Live retest: no 500 from the application.

## M09

### Income

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `finance/income/` | yes | yes | **no** |
| POST `finance/income/` | yes | yes | yes |
| GET `finance/income/{income_id}/` | **no** | yes | **no** |
| PATCH `finance/income/{income_id}/` | yes | **no** | yes |
| POST `finance/income/{income_id}/cancel/` | yes | **no** | yes |

1. [x] Same donation entered twice
2. [x] Cancelled after it was spent
3. [x] Date set in the future or last year
4. [x] Fund changed by editing
5. [x] Fake receipt-less cash entry

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds** with one key (5 parallel: one entry). **Gap.** The same payer and cheque number with a new key is recorded again |
| 2 | **Holds.** 409 while the fund lacks the money; 4 parallel cancels: one |
| 3 | **Holds** for the future. **Gap.** Any past date down to 0001-01-01 is accepted, also before the fund's opening balance |
| 4 | **Gap.** Moving, lowering or re-dating old income leaves the fund negative on past dates (-100 five days ago) |
| 5 | **As designed.** Who entered it is kept and audited; no proof can be attached and nobody else is told |

### Expenses and approval

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `finance/expense-categories/` | yes | yes | **no** |
| POST `finance/expense-categories/` | yes | **no** | yes |
| PATCH `finance/expense-categories/{category_id}/` | yes | **no** | **no** |
| DELETE `finance/expense-categories/{category_id}/` | yes | **no** | **no** |
| GET `finance/expenses/` | yes | yes | **no** |
| POST `finance/expenses/` | yes | yes | yes |
| GET `finance/expenses/{expense_id}/` | **no** | yes | **no** |
| PATCH `finance/expenses/{expense_id}/` | yes | **no** | yes |
| DELETE `finance/expenses/{expense_id}/` | yes | yes | yes |
| POST `finance/expenses/{expense_id}/approve/` | yes | yes | yes |
| POST `finance/expenses/{expense_id}/reject/` | yes | yes | yes |
| POST `finance/expenses/{expense_id}/submit/` | yes | yes | **no** |

1. [x] Person approves their own expense
2. [x] Amount split into small expenses to dodge scrutiny
3. [x] Same vendor bill entered twice
4. [x] Approve tapped by two admins together
5. [x] Fund short at approval though fine at submission

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **As decided.** One admin can create, submit and approve |
| 2 | **As designed.** No limit and no notice |
| 3 | **Gap.** Same vendor, invoice number and amount approved twice. `POST expenses/` ignores `Idempotency-Key`: 5 taps, 5 drafts |
| 4 | **Holds.** 6 parallel approvals: one; approve against reject or cancel stays consistent |
| 5 | **Holds.** 409, nothing changes. **Gap.** A fund with a waiting expense can be deactivated, which blocks its approval |

### Expense files

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `finance/expense-files/{token}/` | yes | yes | yes |
| POST `finance/expenses/{expense_id}/attachments/` | yes | yes | yes |
| GET `finance/expenses/{expense_id}/attachments/{file_id}/` | yes | yes | **no** |
| DELETE `finance/expenses/{expense_id}/attachments/{file_id}/` | yes | **no** | yes |

1. [x] Phone photo over the size limit or in HEIC
2. [x] PDF with malware (no virus scan)
3. [x] Download link forwarded within its validity
4. [x] Wrong bill attached after approval
5. [x] Renamed .exe uploaded as .pdf

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** Over 5 MB and HEIC are refused |
| 2 | **As designed.** No virus scan; only the first bytes are checked |
| 3 | **As designed.** A link works without sign-in for 5 minutes; it stops after removal or cancellation |
| 4 | **Holds** after approval (409). **Gap.** While it waits for approval the submitted bill can be removed and replaced |
| 5 | **Holds** for a renamed program. **Gap.** The stored name keeps any extension: a file with a PDF header downloads as `run.exe` or `bill.hta` |

### Finance reports

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `finance/balance-sheet/` | yes | yes | **no** |
| GET `finance/cash-flow/` | yes | yes | **no** |
| GET `finance/dashboard/` | yes | yes | **no** |

1. [x] Huge date range
2. [x] Resident reads staff-only figures
3. [x] Reversals make a month look negative
4. [x] Timezone edge moves entries between months
5. [x] Treasurer compares with bank and unapplied online money is missed

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Holds.** Every range answers; only months with entries are returned |
| 2 | **Holds.** Residents get the dashboard without staff figures; 403 on the other two |
| 3 | **Happens.** A cancellation dated today makes this month negative (other income -300, expense -80) |
| 4 | **Holds.** Dates follow the society's timezone |
| 5 | **Holds.** Unapplied money is shown apart. For a past date, dues and unapplied money are still today's |

**Also found:** an admin can cancel the gateway fee expense. The money returns to the fund although
Razorpay kept it, and reconciliation does not book it again. Category names accept look-alikes
(invisible characters, full-width).

M09 totals: about 750 live requests, no 500. Residents, another society's admin and no token were
refused where they should be. The 44 finance tests pass.

**Gaps found:**

1. Correcting old income can leave a fund negative in its history.
2. The gateway fee expense can be cancelled and is not booked again.
3. Repeated income and vendor bills are not questioned; expense creation ignores `Idempotency-Key`.
4. Income and expense dates have no lower limit.
5. Uploaded file names keep any extension (affects every module that uses `common/files.py`).
6. The bill on a waiting expense can be swapped before approval.
7. A fund with a waiting expense can be deactivated.
8. Expense category names accept look-alikes.

**Fixed 2026-12-30 (ADR 113), retested live.** The tables above show what was found before this.

1. An income correction that would leave the fund short on any day is 409.
2. A gateway fee expense cannot be cancelled.
3. `POST expenses/` needs an `Idempotency-Key`; a repeated vendor bill or income needs `confirm=true`.
4. Income and expense dates start at 2000 and never precede the fund's opening balance.
5. An uploaded name ends with the type found in the content, also on download of older files.
6. A file cannot be removed while the expense waits for approval.
7. A fund with a waiting expense cannot be deactivated, and nothing is submitted into a deactivated fund.
8. Expense category names are cleaned like flat numbers.

Full suite: 642 tests pass. Live retest: no 500.

**Also fixed (found in the retest, user approved):** of parallel edits to one income, the ones that
waited answered 404. All now apply; 643 tests pass.


## M10

### Gates and guards

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `security/gates/` | **no** | yes | **no** |
| POST `security/gates/` | yes | yes | yes |
| PATCH `security/gates/{gate_id}/` | **no** | yes | **no** |
| DELETE `security/gates/{gate_id}/` | yes | **no** | yes |
| GET `security/guards/` | yes | yes | **no** |
| POST `security/guards/` | yes | **no** | **no** |
| GET `security/guards/{guard_id}/` | **no** | yes | **no** |
| PATCH `security/guards/{guard_id}/` | yes | **no** | **no** |
| DELETE `security/guards/{guard_id}/` | yes | **no** | **no** |

1. [x] Gate removed while shifts are scheduled
2. [x] Guard's phone reused by a new guard
3. [x] Removed guard keeps an open app
4. [x] Duplicate gate names
5. [x] Guard listing shares phone numbers

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass. 409 while a shift is ahead; allowed after cancelling, and no new shift can use the gate. 8 delete-against-schedule races left no shift on a removed gate. |
| 2 | **Gap 1.** The new guard gets the old guard's account: sees their shifts and selfie, and the old guard's signed-in app works again. |
| 3 | Pass. Every security, visitor and inbox call answered 403, the old photo link 404, the future shift was cancelled. |
| 4 | **Gap 9.** Same name, other case and trailing space are refused (409). Zero-width, full-width and double-space copies are accepted. |
| 5 | Pass. A guard sees no phone number anywhere; only staff with `staff.view` get them. |

### Shifts and attendance

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `security/attendance/` | yes | yes | **no** |
| GET `security/shifts/` | yes | yes | **no** |
| POST `security/shifts/` | yes | yes | yes |
| GET `security/shifts/{shift_id}/` | yes | yes | **no** |
| PATCH `security/shifts/{shift_id}/` | yes | yes | yes |
| POST `security/shifts/{shift_id}/check-in/` | yes | yes | yes |
| POST `security/shifts/{shift_id}/check-out/` | yes | **no** | yes |
| GET `security/shifts/{shift_id}/photo/` | yes | yes | **no** |

1. [x] Check-in with an old or gallery photo
2. [x] Friend checks in using the guard's phone
3. [x] Night shift crossing midnight
4. [x] Overlapping shifts for one guard
5. [x] Guard forgets to check out for days

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Accepted by design: the server cannot tell an old picture from a live one. The same picture was accepted for another guard and shift, as was an 8-byte file with only a PNG header. Text, PDF, HTML and 6 MB files refused. |
| 2 | Pass as far as the server can tell: another guard's account gets 404. Whoever holds the signed-in phone can check in. Early check-in refused. |
| 3 | Pass. 22:00 to 06:00 is one 8-hour shift on its start date; overlap next morning refused, back to back allowed, a clash in a repeat rejects the whole repeat. Start equal to end makes a 24-hour shift. |
| 4 | Pass within a society, also in 8 create races and 2 moves to one day. The same person can hold the same hours in two societies (201). |
| 5 | **Gaps 2 and 3.** Check-out 3 days late is accepted and records 72 hours. A missed shift can be moved to next week, which removes the absence. The guard dashboard stops showing the unfinished shift. |

### Incidents, handover, guard files

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `security/files/{token}/` | yes | yes | yes |
| GET `security/handover-reports/` | **no** | yes | **no** |
| POST `security/handover-reports/` | yes | yes | yes |
| POST `security/handover-reports/{handover_id}/acknowledge/` | yes | yes | yes |
| GET `security/incidents/` | **no** | yes | **no** |
| POST `security/incidents/` | yes | yes | yes |
| GET `security/incidents/{incident_id}/` | **no** | yes | **no** |
| PATCH `security/incidents/{incident_id}/` | yes | yes | yes |
| POST `security/incidents/{incident_id}/photos/` | yes | **no** | yes |
| GET `security/incidents/{incident_id}/photos/{photo_id}/` | yes | **no** | **no** |
| POST `security/incidents/{incident_id}/resolve/` | yes | yes | yes |

1. [x] Guard floods incidents
2. [x] Incident edited after it is resolved
3. [x] Handover acknowledged without reading or by the writer
4. [x] Offensive or private photo uploaded
5. [x] Upload fails on weak gate network and is retried as a duplicate

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap 6.** 60 reports in a row all accepted. |
| 2 | Pass. Edit, photo and second resolve answer 409; 10 edit-against-resolve races and 5 resolves at once were safe. Another guard can add a photo to my incident but cannot edit it. |
| 3 | Writer refused (409), one acknowledgement wins. A guard with no shift at all can acknowledge. Reading cannot be proved. |
| 4 | **Gap 7.** No way to remove or hide a photo (405 for guard, admin and RWP). Type, size and the 5-photo limit hold, also with 10 uploads at once. |
| 5 | **Gap 6.** The same report sent 3 times with one `Idempotency-Key` made 3 incidents. |

### Guard dashboard and activity

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `security/activity-logs/` | yes | yes | **no** |
| GET `security/dashboard/` | yes | yes | **no** |

1. [x] Dashboard polled every few seconds
2. [x] Guard in two societies sees the wrong one
3. [x] Old handover shown as current
4. [x] Activity used to blame a guard though the phone was shared
5. [x] Clock wrong on the guard's phone confuses shift state

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass. 100 polls, all 200, about 6 ms each. No limit of its own. |
| 2 | Pass. One entry per society, each with its `societyId`; `X-Society-Id` narrows to one. The app has to label them. |
| 3 | **Gap 8.** A 30-day-old unacknowledged report is shown although a newer one was acknowledged. A report can be written 10 days after the shift. |
| 4 | Accepted by design: entries name the account, not the device. |
| 5 | **Gaps 4 and 5.** A time without a zone is read as UTC (5.5 h off in India). An incident time 30 seconds ahead of the server is refused. Shift check-in and check-out use server time. |

M10 totals: about 1,200 live requests. Two caused a 500 (gap 10). Residents, another society's admin
and no token were refused where they should be. The 17 security tests pass. Guard socket events were
not tested (only managers receive them).

**Gaps found:**

1. A reused phone gives the new guard the old guard's shifts and selfies, and revives the old app session.
2. A missed shift can be rescheduled, so the absence disappears.
3. Check-out has no time limit, and the dashboard hides a shift waiting for check-out.
4. Zone-less times in shift corrections and incidents are read as UTC, not society time.
5. A slightly fast phone clock gets an incident refused; an incident dated year 0001 is accepted.
6. Retried incidents are duplicated (`Idempotency-Key` ignored) and there is no rate limit.
7. An offensive or private incident photo cannot be removed or hidden.
8. The dashboard can show an old handover as current; reports can be written long after the shift.
9. Gate names accept look-alikes.
10. A shift date of 9999-12-31 returns 500 (create overnight shift, or move a shift to it).

**Fixed 2026-12-30 (ADR 114), retested live** (no 500; 653 tests pass). The tables above show what
was found before this.


## M11

### Visitor entry

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `visitors/` | yes | yes | **no** |
| POST `visitors/` | yes | yes | yes |
| GET `visitors/{visit_id}/` | yes | yes | **no** |
| PATCH `visitors/{visit_id}/` | yes | **no** | yes |
| POST `visitors/{visit_id}/check-in/` | yes | yes | yes |
| POST `visitors/{visit_id}/check-out/` | yes | **no** | **no** |
| GET `visitors/active/` | yes | yes | **no** |
| GET `visitors/statistics/` | yes | yes | **no** |

1. [x] Guard picks the wrong flat
2. [x] Visitor never checked out, stays active forever
3. [x] Guard lets in a visitor before approval
4. [x] Same visitor entered twice
5. [x] Fake name and phone

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass. The flat cannot be changed; the guard cancels and registers again. |
| 2 | **Gap 2.** Still inside after 90 days, in the active list, and never archived. |
| 3 | Pass for pending and rejected (409). **Gap 1.** A 20-day-old approval still admits. |
| 4 | **Gap 4.** The same phone can be inside twice; 3 retries with one `Idempotency-Key` made 3 visits; 30 re-registrations after rejection sent 30 alerts. |
| 5 | Accepted by design: the flat decides from what the guard typed. |

### Visitor approval

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `visitors/{visit_id}/approve/` | yes | yes | **no** |
| GET `visitors/{visit_id}/history/` | yes | **no** | **no** |
| POST `visitors/{visit_id}/reject/` | **no** | **no** | yes |
| GET `visitors/my-visitors/` | yes | yes | **no** |
| GET `visitors/pending-approvals/` | yes | yes | **no** |

1. [x] Resident has no internet or notifications off
2. [x] Two family members answer differently
3. [x] Approval tapped after the visitor left
4. [x] Ex-resident approves
5. [x] Children approve strangers

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass. Stays pending and in the list after 3 days; no override. |
| 2 | Pass. First answer wins in 8 races. |
| 3 | Pass after a cancel (409). **Gap 1.** An uncancelled visit can be approved and admitted days later. |
| 4 | Pass. After leaving the flat: 403. |
| 5 | Pass. Family without the flag gets 403. |

### Pre-approvals and codes

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `visitors/pre-approvals/` | **no** | yes | **no** |
| POST `visitors/pre-approvals/` | yes | yes | yes |
| GET `visitors/pre-approvals/{invitation_id}/` | yes | **no** | **no** |
| POST `visitors/pre-approvals/{invitation_id}/revoke/` | yes | yes | **no** |
| POST `visitors/verify-code/` | yes | yes | yes |

1. [x] Code forwarded on WhatsApp to strangers
2. [x] Guards guess codes
3. [x] Repeating pass left active after the help is dismissed
4. [x] Code used at midnight in the wrong timezone
5. [x] One-time code used twice at two gates

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Accepted by design: a repeating code admits whoever holds it, under any typed name. |
| 2 | Pass. 20 tries a minute per guard, then 429, also through register. |
| 3 | **Gap 6.** A person added to the flat later cannot see or revoke the pass (404). **Gap 7.** A revoked pass still admits a visit registered before. |
| 4 | **Gap 5.** A window typed without a zone is read as UTC, so it was not usable when expected. |
| 5 | Pass in 8 races. **Gap 7.** A cancelled mistaken entry spends the one-time code. |

### Visitor photos and documents

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `visitors/{visit_id}/documents/{document_id}/` | yes | yes | **no** |
| GET `visitors/{visit_id}/photo/` | yes | yes | **no** |
| POST `visitors/{visit_id}/upload-document/` | yes | **no** | yes |
| POST `visitors/{visit_id}/upload-photo/` | yes | yes | yes |
| POST `visitors/extract-details/` | **no** | yes | **no** |
| GET `visitors/files/{token}/` | yes | yes | **no** |

1. [x] ID card stored though not needed
2. [x] Signed link shared
3. [x] Large photos on 2G time out
4. [x] Non-image renamed
5. [x] Guard uploads a personal photo

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap 9.** A wrong photo or ID cannot be removed or hidden. Keeping IDs is by design (ADR 040). |
| 2 | Accepted by design: a link works 5 minutes for anyone holding it; each document opening is audited. |
| 3 | Pass for limits (5 MB, 3 documents, one photo). Slow networks were not simulated. |
| 4 | Pass. Text, program and 6 MB files refused by content. |
| 5 | **Gap 9.** Cannot be removed. |

### Gate archive

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `visitors/archive/` | yes | yes | **no** |
| GET `visitors/archive/{record_id}/files/{index}/` | yes | yes | **no** |

1. [x] Police request a record older than expected
2. [x] Archive database down or never migrated
3. [x] Broad search exposes many people
4. [x] Admin browses neighbours' history out of curiosity
5. [x] Archive job runs twice

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass. Archived records are kept and searchable; only `visitor.manage`. |
| 2 | **Gap 12.** With the table missing, search returns 500 and `/health/` still 200. The job fails and keeps the record. |
| 3 | Pass with a note: a search without a term lists everything, 100 a page, and each search is audited. |
| 4 | Accepted by design: guards and residents get 403; searches and file openings are audited. |
| 5 | Pass. Two runs at once and a third moved each record once. |

### Deliveries

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `gate-operations/deliveries/` | yes | yes | **no** |
| POST `gate-operations/deliveries/` | yes | yes | yes |
| GET `gate-operations/deliveries/{delivery_id}/` | **no** | yes | **no** |
| POST `gate-operations/deliveries/{delivery_id}/approve/` | yes | yes | yes |
| POST `gate-operations/deliveries/{delivery_id}/check-in/` | yes | yes | yes |
| POST `gate-operations/deliveries/{delivery_id}/check-out/` | yes | **no** | yes |
| POST `gate-operations/deliveries/{delivery_id}/confirm-received/` | yes | yes | yes |
| POST `gate-operations/deliveries/{delivery_id}/leave-at-gate/` | yes | yes | yes |
| POST `gate-operations/deliveries/{delivery_id}/reject/` | yes | **no** | yes |

1. [x] Courier will not wait for approval
2. [x] Left-at-gate parcel disputed or taken by the wrong person
3. [x] Family member confirms receipt they did not get
4. [x] Ten parcels create ten alerts
5. [x] Delivery never checked out

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass. Left at gate from pending; approve then answers 409. |
| 2 | **Gap 8.** The gate confirms receipt with no collector name; who confirmed is shown to nobody. |
| 3 | **Gap 8.** Any flat member can confirm, it cannot be undone, and only the audit log names them. |
| 4 | Accepted by design: 10 parcels, 10 alerts to each approver. |
| 5 | **Gaps 1 to 4.** Stays checked in after 40 days; a 40-day-old approval admits; wrong-flat entries cannot be cancelled; retries duplicate. |

### Vehicles and material

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `gate-operations/material-movements/` | **no** | yes | **no** |
| POST `gate-operations/material-movements/` | yes | **no** | yes |
| GET `gate-operations/material-movements/{movement_id}/` | yes | **no** | **no** |
| POST `gate-operations/material-movements/{movement_id}/approve/` | yes | yes | **no** |
| POST `gate-operations/material-movements/{movement_id}/reject/` | **no** | **no** | yes |
| GET `gate-operations/resident-vehicles/` | yes | **no** | **no** |
| POST `gate-operations/resident-vehicles/` | yes | yes | yes |
| POST `gate-operations/resident-vehicles/{resident_vehicle_id}/remove/` | yes | yes | **no** |
| GET `gate-operations/vehicles/` | yes | yes | **no** |
| POST `gate-operations/vehicles/` | yes | yes | yes |
| GET `gate-operations/vehicles/{vehicle_id}/` | yes | **no** | **no** |
| POST `gate-operations/vehicles/{vehicle_id}/approve/` | yes | yes | yes |
| POST `gate-operations/vehicles/{vehicle_id}/check-in/` | yes | **no** | yes |
| POST `gate-operations/vehicles/{vehicle_id}/check-out/` | yes | **no** | yes |
| GET `gate-operations/vehicles/{vehicle_id}/photo/` | yes | yes | **no** |
| POST `gate-operations/vehicles/{vehicle_id}/reject/` | **no** | **no** | **no** |
| POST `gate-operations/vehicles/{vehicle_id}/upload-photo/` | yes | **no** | yes |

1. [x] Plate typed with spaces or O for 0
2. [x] Tenant moved out but vehicle stays registered
3. [x] Material out approved by someone who is not the owner of the goods
4. [x] Guard allows movement without waiting
5. [x] Same vehicle checked in twice

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass. Spaces, dots and dashes are removed; odd characters refused. O and 0 stay different. |
| 2 | Pass. The registration stops counting and check-in answers 409. |
| 3 | Accepted by design: any approver of the flat, also a tenant. |
| 4 | **Gap 10.** Nothing records that goods actually moved. **Gaps 1 and 3.** A 90-day-old request can be approved and cannot be cancelled. |
| 5 | Pass. One vehicle per plate inside, also at once. **Gap 1.** A 60-day-old approval admits. |

M11 totals: about 800 live requests. 500 only with the archive table or a photo file missing
(gap 12). Residents, another society's admin and no token were refused where they should be. The
37 visitor and gate tests pass. Sockets and push sending were not tested.

**Gaps found:**

1. Requests and approvals never expire (visit, delivery, vehicle, material).
2. A visitor or delivery never checked out stays inside forever and is never archived.
3. Deliveries, vehicles and material movements cannot be cancelled.
4. Retries duplicate entries; the same person can be inside twice; a rejected visitor can be re-registered without limit.
5. Pass times without a zone are read as UTC.
6. Passes made before someone joined the flat cannot be seen or revoked by them.
7. A revoked pass still admits an earlier registration; a cancelled entry spends a one-time code.
8. Parcel receipt has no collector name and the confirming person is not shown.
9. A wrong or private visitor photo or ID cannot be hidden.
10. Nothing records that approved goods actually went in or out.
11. List date filters use UTC days, not the society's (shared code, every module).
12. A missing archive table or stored file returns 500, and `/health/` does not notice the table.

**Fixed 2026-12-30 (ADR 115), retested live** (no 500; 664 tests pass). The tables above show what
was found before this.


## M12

### Categories and providers

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `service-providers/` | yes | yes | **no** |
| POST `service-providers/` | yes | yes | yes |
| GET `service-providers/{provider_id}/` | yes | yes | **no** |
| PATCH `service-providers/{provider_id}/` | yes | yes | yes |
| DELETE `service-providers/{provider_id}/` | yes | yes | **no** |
| GET `service-providers/{provider_id}/services/` | yes | yes | **no** |
| POST `service-providers/{provider_id}/services/` | yes | yes | yes |
| GET `service-providers/categories/` | yes | **no** | **no** |
| POST `service-providers/categories/` | yes | yes | yes |
| GET `service-providers/categories/{category_id}/` | **no** | yes | **no** |
| PATCH `service-providers/categories/{category_id}/` | **no** | yes | **no** |
| DELETE `service-providers/categories/{category_id}/` | yes | yes | **no** |
| PATCH `service-providers/services/{service_id}/` | **no** | yes | **no** |
| DELETE `service-providers/services/{service_id}/` | yes | yes | **no** |

1. [x] Duplicate provider under a second phone
2. [x] Provider deactivated with open bookings
3. [x] Price changed after booking
4. [x] Provider's number is also a resident's
5. [x] Fake providers added by an admin for kickbacks

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap 10.** The same business name is accepted under a second phone without a question. |
| 2 | **Gap 4.** Open bookings stay requested or accepted and the resident is not told. The provider gets 403. |
| 3 | Pass: the booking keeps the price it was made at. **Gap 6** covers a price changed on accept. |
| 4 | The one account is used. **Gap 9.** They can rate their own job. **Gap 1** for the name shown. |
| 5 | Accepted by design: adding is audited, and money moves only when an expense is approved. |

### Service bookings

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `service-providers/{provider_id}/assignments/` | yes | yes | **no** |
| GET `service-providers/bookings/` | yes | **no** | **no** |
| POST `service-providers/bookings/` | yes | yes | yes |
| GET `service-providers/bookings/{booking_id}/` | yes | yes | **no** |
| POST `service-providers/bookings/{booking_id}/accept/` | yes | yes | yes |
| POST `service-providers/bookings/{booking_id}/cancel/` | yes | yes | yes |
| POST `service-providers/bookings/{booking_id}/complete/` | yes | **no** | yes |
| POST `service-providers/bookings/{booking_id}/decline/` | yes | **no** | **no** |
| POST `service-providers/bookings/{booking_id}/record-payment/` | yes | **no** | yes |
| GET `service-providers/my-assignments/` | yes | yes | **no** |

1. [x] Double tap books twice
2. [x] Provider never answers
3. [x] Cancel while provider is on the way
4. [x] Final amount disputed, payment recorded that did not happen
5. [x] Past or absurd preferred time

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap 7.** Two taps at once made two bookings. |
| 2 | **Gap 5.** The request stays open; it could be accepted 30 days after the preferred time. |
| 3 | Pass: cancel works until completion. The provider's notice does not say which booking (**gap 6**). |
| 4 | **Gap 8.** A wrong payment record cannot be corrected (409). Disputes stay outside the platform. |
| 5 | **Gap 2.** A year 9999 time is accepted; a zone-less past time is accepted. |

### Reviews

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `service-providers/{provider_id}/reviews/` | yes | **no** | **no** |
| POST `service-providers/bookings/{booking_id}/review/` | yes | yes | yes |
| POST `service-providers/reviews/{review_id}/hide/` | yes | yes | **no** |

1. [x] Provider asks friends to rate
2. [x] Abusive comment
3. [x] Admin hides every bad review
4. [x] Review posted twice
5. [x] Resident reviews a job never done

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass for friends: only whoever booked can rate, after completion. **Gap 9** for the provider. |
| 2 | Pass: the admin can hide it and it stops counting. The app must show comments as plain text. |
| 3 | **Gap 14.** All can be hidden, without a reason, and there is no unhide. |
| 4 | Pass, also at once (201 and 409). |
| 5 | Pass: 409 until the provider marks the job completed. |

### Provider invoices

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `service-providers/invoice-files/{token}/` | yes | **no** | **no** |
| GET `service-providers/invoices/` | **no** | yes | **no** |
| POST `service-providers/invoices/` | yes | yes | yes |
| GET `service-providers/invoices/{invoice_id}/` | **no** | yes | **no** |
| POST `service-providers/invoices/{invoice_id}/cancel/` | yes | **no** | yes |
| POST `service-providers/invoices/{invoice_id}/create-expense/` | yes | yes | yes |
| GET `service-providers/invoices/{invoice_id}/file/` | yes | **no** | **no** |
| POST `service-providers/invoices/{invoice_id}/upload-file/` | yes | **no** | yes |

1. [x] Same invoice number entered with a space
2. [x] Create-expense pressed twice
3. [x] Invoice cancelled after it was expensed
4. [x] Amount differs from the attached file
5. [x] Provider uploads another society's bill

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap 11.** `INV 9`, `INV9`, `inv 9` and `INV-9` are four invoices; so is one with a hidden character. |
| 2 | Pass, also at once (201 and 409). |
| 3 | Pass: 409 while the expense lives. **Gap 12** for the status after the expense is cancelled. |
| 4 | Accepted by design: the file is not read. **Gap 12** for an expense that differs from the invoice. |
| 5 | Providers cannot upload; another society's admin gets 404. File contents are not checked. |

M12 totals: about 580 live requests, no 500. Another society's admin and provider, other
residents and no token saw nothing of Green's bookings or invoices. Oversized, disguised and empty
invoice files were refused, and a changed download link did not open. The 20 service provider
tests pass. Push sending was not tested.

**Gaps found:**

1. A booking shows the account's own name (`bookedBy`) to providers and managers, so a name typed
   by another society leaks (breaks the M05 rule).
2. A preferred time without a zone is read as UTC (5.5 hours late in India, and past times get
   through). No upper limit.
3. After a resident moves out, their open booking cannot be cancelled by anyone, and the provider
   keeps their name and phone.
4. Deactivating a provider leaves their open bookings open and tells no one.
5. A request never answered stays open, and can be accepted long after the preferred time.
6. A price raised on accept, and the final amount, are not in the resident's notice; a cancel
   notice does not say which booking.
7. A double tap or retry books twice.
8. A wrong payment record cannot be corrected; `paid_on` can be years before the booking.
9. A provider who is also a resident (or the admin) can book and rate themselves.
10. A duplicate provider under a second phone is accepted silently; reactivating the old record
    after that answers a vague 409.
11. Invoice numbers differing only by space, case, dash or a hidden character are all accepted; the
    exact duplicate answers only "conflicts with existing data".
12. The draft expense's amount can be changed (500 to 5000) with the invoice still showing 500;
    after the expense is cancelled the invoice still says `expensed`.
13. An invoice to the society can be linked to a cancelled booking or a resident's own booking.
14. An admin can hide every bad review, with no reason, no count shown and no unhide.

**Fixed 2026-12-30 (ADR 116), retested live** (495 requests, no 500; 677 tests pass). The tables
above show what was found before this. A retry without `Idempotency-Key` still books twice.


## M13

### Complaints

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `complaints/` | yes | yes | yes |
| POST `complaints/` | yes | yes | yes |
| GET `complaints/{complaint_id}/` | yes | yes | yes |
| PATCH `complaints/{complaint_id}/` | yes | yes | yes |
| DELETE `complaints/{complaint_id}/` | yes | yes | yes |
| GET `complaints/categories/` | yes | yes | yes |
| POST `complaints/categories/` | yes | yes | yes |
| PATCH `complaints/categories/{category_id}/` | yes | yes | yes |
| DELETE `complaints/categories/{category_id}/` | yes | yes | yes |
| GET `complaints/my-complaints/` | yes | yes | yes |

1. [x] Same leak reported by ten residents
2. [x] Abusive or personal text in a common-area complaint
3. [x] Edited after work started
4. [x] Raised for a flat the user left
5. [x] Everything marked urgent

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Accepted each time as separate complaints. Common-area ones are visible to all, and an admin can reject the repeats with a reason. |
| 2 | **Gap 3.** After rejection every resident still reads the title and text, and the admin can no longer edit them. |
| 3 | Pass for the resident: 409 once assigned. An admin edit mid-work is not told to the worker (**gap 6**). |
| 4 | Pass: after move-out every complaint call is 403, and the new tenant gets 404. The open complaint stays with the admin. |
| 5 | **Gap 14.** Ten urgent in a row are accepted. An admin can lower each; the list cannot be sorted by priority. |

### Complaint workflow

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `complaints/{complaint_id}/assign/` | yes | yes | yes |
| POST `complaints/{complaint_id}/complete/` | yes | yes | yes |
| POST `complaints/{complaint_id}/confirm/` | yes | yes | yes |
| POST `complaints/{complaint_id}/feedback/` | yes | yes | yes |
| GET `complaints/{complaint_id}/history/` | yes | yes | yes |
| POST `complaints/{complaint_id}/reject/` | yes | yes | yes |
| POST `complaints/{complaint_id}/reopen/` | yes | yes | yes |
| POST `complaints/{complaint_id}/send-back/` | yes | yes | yes |
| POST `complaints/{complaint_id}/start/` | yes | yes | yes |
| GET `complaints/my-assignments/` | yes | yes | yes |

1. [x] Staff marks complete without doing it
2. [x] Admin never confirms, stuck in review
3. [x] Reopen and close loop
4. [x] Assignee removed mid-job
5. [x] Two admins assign different people

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass: it goes to in review, not completed. The resident can reopen after an admin confirms. |
| 2 | **Gap 14.** It was still in review after 40 days with no reminder. |
| 3 | Accepted by design (ADR 074): reopen at any time, even a year later. History keeps the old rating. |
| 4 | Pass for an open job of departed staff. **Gap 4** for one already in review, **gap 5** for a removed admin. |
| 5 | **Gap 6.** Both get 200, the second wins, and the first worker is not told. |

### Complaint files

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `complaints/{complaint_id}/files/{file_id}/` | yes | yes | yes |
| POST `complaints/{complaint_id}/upload-file/` | yes | yes | yes |
| GET `complaints/complaint-files/{token}/` | yes | yes | yes |

1. [x] Video uploaded, rejected
2. [x] Photo shows faces or number plates to all residents
3. [x] Many large photos fill the disk
4. [x] Retry creates duplicates
5. [x] Link forwarded outside the society

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass: 400, only PDF, PNG and JPG. HEIC is refused too, so the app must convert iPhone photos. |
| 2 | Pass: neighbours see no files and get 404. **Gap 13:** a wrong photo cannot be removed. |
| 3 | Pass per complaint (5 files of 5 MB, also under 8 at once). No limit on complaints (**gap 12**). |
| 4 | **Gap 12.** The same file attaches again each time, up to the limit. |
| 5 | Accepted: the link works for anyone holding it for 5 minutes, like other modules. |

### Work orders

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `work-orders/` | yes | yes | yes |
| POST `work-orders/` | yes | yes | yes |
| GET `work-orders/{order_id}/` | yes | yes | yes |
| PATCH `work-orders/{order_id}/` | yes | yes | yes |
| DELETE `work-orders/{order_id}/` | yes | yes | yes |
| POST `work-orders/{order_id}/approve/` | yes | yes | yes |
| POST `work-orders/{order_id}/assign/` | yes | yes | yes |
| POST `work-orders/{order_id}/complete/` | yes | yes | yes |
| POST `work-orders/{order_id}/confirm/` | yes | yes | yes |
| GET `work-orders/{order_id}/history/` | yes | yes | yes |
| POST `work-orders/{order_id}/reject/` | yes | yes | yes |
| POST `work-orders/{order_id}/send-back/` | yes | yes | yes |
| POST `work-orders/{order_id}/start/` | yes | yes | yes |
| GET `work-orders/my-assignments/` | yes | yes | yes |

1. [x] Budget split to stay under the approval limit
2. [x] Work starts before approval
3. [x] Creator approves own order
4. [x] Cancelled while the provider is working
5. [x] Due date passes and nobody notices

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap 11.** Three orders of 900 on one complaint passed a limit of 1000. |
| 2 | Pass: 409 for start and assign. **Gap 8** for a budget raised mid-work. |
| 3 | Accepted by design (ADR 075). |
| 4 | **Gap 9.** The provider gets 409, no reason is kept, and the cost of work done cannot be recorded. |
| 5 | **Gap 14.** A past due date is accepted and nothing marks or lists overdue orders. |

### Work order expenses

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `work-orders/{order_id}/expenses/` | yes | yes | yes |
| POST `work-orders/{order_id}/expenses/` | yes | yes | yes |

1. [x] Same expense linked to two jobs
2. [x] Spend exceeds the approved budget
3. [x] Expense rejected but work shows paid
4. [x] Double submit
5. [x] Wrong fund chosen

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass: one expense belongs to one order. The same bill typed on a second order is accepted as a new draft. |
| 2 | **Gap 10.** An expense of 5000 on a budget of 500 was approved. |
| 3 | Pass: a rejected or cancelled expense is not counted in `spent`. |
| 4 | **Gap 12.** Two submits made two drafts. |
| 5 | Pass: the fund can be changed on a draft in finance, and the draft can be cancelled. |

M13 totals: 744 live requests, no 500. Another society's admin, other residents, unassigned staff,
another provider and no token saw nothing of Green's complaints or work orders, except the account
names in gap 1. Disguised, oversized and empty files were refused, and a changed link did not open.
Push sending and sockets were not tested.

**Gaps found:**

1. Account names leak across societies (breaks the M05 rule): `raisedBy` and complaint history `by`
   (admins and workers), `assignedUser`, and work order `createdBy` show a name another society typed.
2. Whoever worked a complaint keeps the raiser's phone after it is completed, rejected or cancelled.
3. Abusive or personal text in a common-area complaint stays readable by all after rejection, and
   cannot be edited or hidden.
4. A job in review whose worker then leaves can be sent back to that departed worker (complaints and
   work orders).
5. A removed admin stays the assignee of their complaints.
6. A worker is not told when a job is given to someone else, or when an admin changes it mid-work.
7. Work orders and complaints drift apart: one of two orders finishing puts the complaint in review;
   a cancelled or rejected complaint leaves its order running.
8. Rejecting a budget increase mid-work rejects the whole job, and the worker is not told. Putting
   the old budget back resumes it.
9. A cancelled work order keeps no reason, and the cost of work already done cannot be recorded.
10. Spending past the approved budget is approved with no warning.
11. The approval limit can be passed by splitting one job into several orders.
12. A double tap or retry duplicates a complaint, work order, work order expense or file; complaints
    have no rate limit.
13. A file attached by mistake cannot be removed.
14. Nothing chases a complaint left in review or an overdue work order; no overdue filter and no sort
    by priority.

**Fixed 2026-12-30 (ADR 117), retested live** (475 requests plus a short expense retry run, no 500;
695 tests pass). The tables above show what was found before this. A retried complaint, order or
expense without `Idempotency-Key` is still made twice.

## M14

### Inbox and preferences

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `notifications/` | yes | yes | yes |
| GET `notifications/{notification_id}/` | yes | yes | yes |
| DELETE `notifications/{notification_id}/` | yes | yes | yes |
| POST `notifications/{notification_id}/read/` | yes | yes | yes |
| POST `notifications/mark-all-read/` | yes | yes | yes |
| GET `notifications/preferences/` | yes | yes | yes |
| PATCH `notifications/preferences/` | yes | yes | yes |
| GET `notifications/unread-count/` | yes | yes | yes |

1. [x] Thousands of unread rows slow the app
2. [x] Everything turned off then user complains of missed bills
3. [x] Another user's notification id guessed
4. [x] Unread badge out of step across two phones
5. [x] Phone set to another language or timezone

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass: with 30,000 rows the list, count and search answer under 0.02 s; mark-all-read 0.2 s. |
| 2 | Accepted by design: the inbox keeps every message whatever is turned off. |
| 3 | Pass: 404 for another resident, an admin and another society. |
| 4 | Pass for the count, read from the server each time. **Gap 12:** no live update, and mark-all also reads unseen ones. |
| 5 | Pass: times are UTC with a zone for the app to convert. Messages are in English only. |

### Devices and push

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `notifications/devices/` | yes | yes | yes |
| DELETE `notifications/devices/` | yes | yes | yes |

1. [x] Shared family phone receives another person's alerts
2. [x] Token not removed on logout
3. [x] Stale tokens pile up
4. [x] App reinstalled creates many devices
5. [x] Battery saver blocks push

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | Pass: a token moves to whoever registered it last. |
| 2 | Pass: nothing is pushed after sign-out. The row stays (**gap 11**). |
| 3 | Pass for tokens Firebase reports gone. **Gap 11** for ended sign-ins. |
| 4 | **Gap 11.** 60 tokens for one person were all kept. |
| 5 | Not testable here: it depends on the phone. The inbox still has the message. |

### Sending accounts and templates

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `notifications/accounts/` | yes | yes | yes |
| POST `notifications/accounts/` | yes | yes | yes |
| GET `notifications/platform-accounts/` | yes | yes | yes |
| POST `notifications/platform-accounts/` | yes | yes | yes |
| GET `notifications/templates/` | yes | yes | yes |
| POST `notifications/templates/` | yes | yes | yes |
| PATCH `notifications/templates/{template_id}/` | yes | yes | yes |
| DELETE `notifications/templates/{template_id}/` | yes | yes | yes |

1. [x] Wrong SMTP or host saved, all mail fails silently
2. [x] Host pointed at an internal server (SSRF)
3. [x] Template placeholder misspelled
4. [x] Password pasted into the sender field
5. [x] Provider suspends the account for spam

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap 9.** Saved without a try; delivery fails and no admin is told. **Gap 2** for sign-in codes. |
| 2 | Pass: internal addresses are never connected to. They are accepted on save (**gap 9**). **Gap 14.** |
| 3 | Pass for `{nmae}` and `{ name }`. **Gap 10** for the rest. |
| 4 | Pass for the password: never returned. **Gap 13** for a key typed as SMS sender. |
| 5 | Failures are counted on the broadcast only (**gap 9**); sends are not limited (**gap 6**). |

### Broadcast and emergency

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `notifications/broadcast/` | yes | yes | yes |
| POST `notifications/broadcast/` | yes | yes | yes |
| POST `notifications/emergency/` | yes | yes | yes |

1. [x] Guard presses emergency repeatedly (no limit)
2. [x] Sent to the wrong wing
3. [x] Double tap sends to everyone twice
4. [x] False alarm cannot be recalled
5. [x] Huge society times out or delays the send

| # | Result (tested 2026-12-30) |
|---|---|
| 1 | **Gap 6.** Ten in a row by one guard all went to everyone. |
| 2 | **Gap 7.** No recall or correction. An empty wing answers `Sent` to 0 people. |
| 3 | Pass with the same `request_id`, also six at once. **Gap 5** for a reused id. |
| 4 | **Gap 7.** No way to withdraw or mark it false. |
| 5 | 2,006 residents took 1.7 s. **Gap 8:** an emergency sent meanwhile waited for it. |

M14 totals: 380 live requests, no 500. Another society's admin and residents got 403 or 404, and
account passwords were never returned. Push used a file-based stand-in; real Firebase, SMTP, SMS,
Celery and sockets were not tested. SOS is in M21.

**Gaps found:**

1. **Account takeover.** Sign-in codes go through the person's oldest society's mail server. A
   society admin who adds someone with no society (the RWP super admin) or another society's admin
   receives their codes. Shown by which account is chosen; no mail was sent. Needs the society
   account sender (`notifications/otp.AccountOtpSender`) in use.
2. A society's broken sender stops its members' sign-in codes; RWP's is not tried (from the code).
3. `sentBy` and the emergency text show the account name another society typed.
4. Guards are not told of an emergency.
5. A reused `request_id` answers `Already sent` for a different message, even an emergency, which
   is then not sent.
6. No limit on emergencies or broadcasts.
7. A false alarm or a send to the wrong wing cannot be withdrawn or corrected.
8. A large broadcast holds the society lock, so an emergency waits; both also share one send queue
   (the queue from the code).
9. A sender account is saved untried (also with an internal address); failures tell no one.
10. Templates accept an unclosed `{name`, an unknown event, and a placeholder the event lacks (then
    skipped silently).
11. Device rows of ended sign-ins stay, and one person can register any number.
12. Mark-all-read also reads messages not yet seen; other phones are not updated live.
13. A key typed as the SMS or WhatsApp sender is accepted, shown back and audited.
14. The mail host is checked, then looked up again to connect, so a changing DNS answer could reach
    an internal address (from the code, not tried).

**Fixed (ADR 118, 2026-12-30), all fourteen:** sign-in codes go from RWP's account only; senders
are named as this society typed them; guards are told of emergencies; a reused `request_id` for a
different message gets 409; a repeat emergency within 2 minutes needs `confirm=true` and a society
sends 20 broadcasts a day; `broadcast/{id}/withdraw/`; emergencies skip the society lock and use the
`urgent` queue; `accounts/test/`, `platform-accounts/test/` and a notice to admins when sending
fails; templates checked against known events; devices end with the sign-in, 10 a person; mark-all
takes `up_to`; SMS and WhatsApp senders have a fixed shape; mail connects to the checked address.

Checks after the fix: 710 tests pass. Live retest with no 500 and no traceback; a real Celery
worker without `-Q` took both queues. On 2,000 residents an emergency took 1.6 s alone and 2.0 s
with a broadcast running. Not tried live: delivery through a real mail or SMS provider, TLS to a
real mail server on the pinned address, the socket badge update.

## M15

### Announcements, notices, events

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `community/announcements/` | yes | yes | yes |
| POST `community/announcements/` | yes | yes | yes |
| GET `community/announcements/{post_id}/` | yes | yes | yes |
| PATCH `community/announcements/{post_id}/` | yes | yes | yes |
| DELETE `community/announcements/{post_id}/` | yes | yes | yes |
| POST `community/announcements/{post_id}/files/` | yes | yes | yes |
| GET `community/announcements/{post_id}/files/{file_id}/` | yes | yes | yes |
| DELETE `community/announcements/{post_id}/files/{file_id}/` | yes | yes | yes |
| GET `community/community-files/{token}/` | yes | yes | yes |
| GET `community/events/` | yes | yes | yes |
| POST `community/events/` | yes | yes | yes |
| GET `community/events/{post_id}/` | yes | yes | yes |
| PATCH `community/events/{post_id}/` | yes | yes | yes |
| DELETE `community/events/{post_id}/` | yes | yes | yes |
| POST `community/events/{post_id}/files/` | yes | yes | yes |
| GET `community/events/{post_id}/files/{file_id}/` | yes | yes | yes |
| DELETE `community/events/{post_id}/files/{file_id}/` | yes | yes | yes |
| GET `community/events/{post_id}/replies/` | yes | yes | yes |
| POST `community/events/{post_id}/reply/` | yes | yes | yes |
| GET `community/notices/` | yes | yes | yes |
| POST `community/notices/` | yes | yes | yes |
| GET `community/notices/{post_id}/` | yes | yes | yes |
| PATCH `community/notices/{post_id}/` | yes | yes | yes |
| DELETE `community/notices/{post_id}/` | yes | yes | yes |
| POST `community/notices/{post_id}/files/` | yes | yes | yes |
| GET `community/notices/{post_id}/files/{file_id}/` | yes | yes | yes |
| DELETE `community/notices/{post_id}/files/{file_id}/` | yes | yes | yes |

1. [x] Wrong wing chosen, private notice seen widely
2. [x] Event cancelled but reminders or memories remain
3. [x] Attendance replied for a flat by a child
4. [x] Edited notice after people read it
5. [x] Past start time or end before start

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Pass for another society's wing (404) and for the page and file link after correcting it. **Gap 4:** already queued push still goes to the wrong wing, and the inbox keeps it. |
| 2 | Pass: replies are refused after cancelling. **Gap 4:** the "published" push still goes out. **Gap 8** for unannounced events. There are no event reminders. |
| 3 | By design: anyone living in the flat answers, one answer per flat; the admin sees who. Ten at once gave one row. |
| 4 | **Gap 7:** no marker and nobody told. Files can be swapped the same way. |
| 5 | Pass on create. **Gaps 1, 2, 5 and 6.** |

### Polls

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `community/polls/` | yes | yes | yes |
| POST `community/polls/` | yes | yes | yes |
| GET `community/polls/{poll_id}/` | yes | yes | yes |
| POST `community/polls/{poll_id}/close/` | yes | yes | yes |
| GET `community/polls/{poll_id}/results/` | yes | yes | yes |
| POST `community/polls/{poll_id}/vote/` | yes | yes | yes |

1. [x] One flat's two members race to vote
2. [x] Owner elsewhere and tenant disagree over who votes
3. [x] Live results sway late voters
4. [x] Poll closed early by the person who set it
5. [x] Tiny wing poll reveals who voted what

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Pass: ten votes at once from one flat, one counted. |
| 2 | Pass: owners-only and residents-only polls let in exactly the right person. |
| 3 | By design (approved plan): counts show while voting is open. |
| 4 | **Gap 12.** The closing time and time closed are shown; no reason, nobody told. |
| 5 | **Gap 13:** a one-flat wing shows that flat's choice. |

M15 totals: about 950 live requests, every API tried as OK, refused and invalid. The only 500s came
from gap 1. Other societies got 403 or 404, a moved-out resident lost access at once, uploads held
the 5-file limit under 10 parallel requests, and 10 notices at once got 10 different numbers.
The 15 community tests pass.

**Gaps found:**

1. **One edit breaks a society's events (urgent).** Changing an event's start to year 1 answers 500
   but saves. From then on the event list is 500 for its admins and residents, and the event cannot
   be opened, fixed or cancelled through the API.
2. A time sent with a zone is read as India time: `10:00Z` is stored as 10:00 IST, 5.5 hours early
   (events and poll closing). Meetings use the same field (from code, not run).
3. `publishedBy` and `repliedBy` show the account name another society typed (posts, replies, polls).
4. A removed notice, a notice whose wing was corrected, and a cancelled event are still pushed as
   "published" by the next sweep, and stay in the inbox.
5. Moving an event or changing its place tells nobody, and old replies keep counting.
6. An event can be moved into the past, and one already over can be cancelled.
7. An edited notice shows no sign of it.
8. Cancelling an event published with `notify=false` does not tell the flats that replied.
9. An announcement with a past `shows_until` is accepted and notifies everyone of something none
   can open.
10. A double press publishes five announcements or polls, each notifying everyone.
11. A poll published by mistake cannot be removed or corrected.
12. A publisher can close a poll early with no reason, and nobody is told.
13. A poll to a one-flat wing reveals that flat's vote.

**Fixed (ADR 119, 2026-12-31), all thirteen:** years outside 2000 to 2100 are refused and edited
times must be ahead; a stated timezone is kept (meetings too); names are as this society typed
them; removing, cancelling or moving to another wing stops unsent messages and, where the reader
loses access, hides the entry; a moved event is announced; a finished event cannot be moved or
cancelled; `editedAt` shows, with `notify` on edit; cancelling tells repliers of an unannounced
event; a past `shows_until` is refused; `Idempotency-Key` on posts and polls; `polls/{id}/withdraw/`;
closing early takes a reason and is announced; a poll needs 3 eligible flats and hides counts
until 3 have voted.

Checks after the fix: 722 tests pass. Live retest with no 500 and no traceback.

## M16

### Documents

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `documents/` | yes | yes | yes |
| POST `documents/` | yes | yes | yes |
| GET `documents/{document_id}/` | yes | yes | yes |
| PATCH `documents/{document_id}/` | yes | yes | yes |
| DELETE `documents/{document_id}/` | yes | yes | yes |
| GET `documents/{document_id}/download/` | yes | yes | yes |
| GET `documents/categories/` | yes | yes | yes |
| POST `documents/categories/` | yes | yes | yes |
| PATCH `documents/categories/{category_id}/` | yes | yes | yes |
| DELETE `documents/categories/{category_id}/` | yes | yes | yes |
| GET `documents/document-files/{token}/` | yes | yes | yes |
| GET `documents/my-documents/` | yes | yes | yes |

1. [x] Private ownership paper uploaded as visible to all
2. [x] Old version left beside the new one
3. [x] Scanned PDF over 10 MB
4. [x] Download link forwarded
5. [x] Archived document expected to be gone for good

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Hiding it ends the page and file link at once. **Gap 1:** the unsent push still goes and the inbox keeps the description. **Gap 2:** a misspelt or blank `admins_only` publishes to everyone. |
| 2 | **Gap 7:** both stay listed; nothing links a new version to the old one. |
| 3 | Pass: exactly 10 MB accepted; 10 MB + 1 and 25 MB refused with "At most 10 MB". |
| 4 | By design: the link opens without sign-in for 5 minutes, also after sign-out. Access is checked again for its owner, so moving out or archiving ends it. Downloads are not recorded. |
| 5 | By design: archiving hides, nothing is deleted. **Gap 8:** archiving cannot be undone. |

M16 totals: 289 live requests, every API tried as OK, refused and invalid, no 500. Other societies
got 403 or 404, a moved-out resident lost access at once, five same-named categories at once made
one, wrong file types were refused by content, and Hindi file names download correctly. The
documents tests pass.

**Gaps found:**

1. **A hidden document is still announced (urgent).** After a document is made admins-only,
   archived or moved to another wing before the sweep, its title is still pushed to the people who
   lost access, and the inbox keeps its title and description.
2. An upload with `admins_only` misspelt, blank or sent twice is published to every resident,
   without an error.
3. `uploadedBy` shows the account name another society typed.
4. A double press uploads five copies and notifies five times.
5. Residents see every category name, including one that holds only admins-only documents.
6. A document made public later, or given to another wing, tells nobody.
7. A new version does not replace the old one.
8. An archived document cannot be restored.

**Fixed (ADR 120, 2026-12-31), all eight:** hiding, archiving or moving a document to another wing
stops unsent messages and removes the inbox entry; `admins_only` must be sent, once; the uploader
is named as this society typed them; `Idempotency-Key` on upload; residents see only categories
holding a document for them; `notify` on edit; `replaces_id` on upload; `{id}/restore/`.

Checks after the fix: 730 tests pass. Live retest of 337 requests with no 500 and no traceback.

## M17

### Amenities and bookings

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `amenities/` | yes | yes | yes |
| POST `amenities/` | yes | yes | yes |
| GET `amenities/{amenity_id}/` | yes | yes | yes |
| PATCH `amenities/{amenity_id}/` | yes | yes | yes |
| DELETE `amenities/{amenity_id}/` | yes | yes | yes |
| GET `amenities/{amenity_id}/availability/` | yes | yes | yes |
| GET `amenities/bookings/` | yes | yes | yes |
| POST `amenities/bookings/` | yes | yes | yes |
| GET `amenities/bookings/{booking_id}/` | yes | yes | yes |
| PATCH `amenities/bookings/{booking_id}/` | yes | yes | yes |
| POST `amenities/bookings/{booking_id}/approve/` | yes | yes | yes |
| POST `amenities/bookings/{booking_id}/cancel/` | yes | yes | yes |
| POST `amenities/bookings/{booking_id}/reject/` | yes | yes | yes |
| GET `amenities/my-bookings/` | yes | yes | yes |

1. [x] Two flats grab the same slot
2. [x] Slot hoarding then no-show
3. [x] Fee bill paid then booking cancelled
4. [x] Opening hours changed with bookings in place
5. [x] Booking across midnight or daylight edges

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Pass: eight requests at once for one place gave one booking; for two places, two. Back-to-back bookings work. |
| 2 | **Gap 6:** one flat booked all 30 days in full and all 10 places of another amenity. Cancelling is free until the start. After the start nobody can cancel, and the bill stays. **Gap 5:** a request never answered stays pending for ever. |
| 3 | The paid bill stays for a refund, as planned. **Gap 4:** admins are not told, and a part-paid bill still shows 400 of 500 due. |
| 4 | **Gap 8:** hours shrunk, places reduced or amenity deactivated: nobody is told, and pending requests can still be approved. **Gap 9:** making it free and clearing the fund leaves a pending request that cannot be approved. |
| 5 | Bookings past midnight are refused (one day only, as planned) and IST dates filter correctly. **Gap 14:** only for a society set to a daylight-saving time zone. |

### Parking

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `parking/allocations/` | yes | yes | yes |
| POST `parking/allocations/` | yes | yes | yes |
| GET `parking/allocations/{allocation_id}/` | yes | yes | yes |
| PATCH `parking/allocations/{allocation_id}/` | yes | yes | yes |
| DELETE `parking/allocations/{allocation_id}/` | yes | yes | yes |
| GET `parking/slots/` | yes | yes | yes |
| POST `parking/slots/` | yes | yes | yes |
| GET `parking/slots/{slot_id}/` | yes | yes | yes |
| PATCH `parking/slots/{slot_id}/` | yes | yes | yes |
| DELETE `parking/slots/{slot_id}/` | yes | yes | yes |
| GET `parking/vehicles/` | yes | yes | yes |
| POST `parking/vehicles/` | yes | yes | yes |
| PATCH `parking/vehicles/{vehicle_id}/` | yes | yes | yes |
| DELETE `parking/vehicles/{vehicle_id}/` | yes | yes | yes |

1. [x] Two flats allocated one slot
2. [x] Allocation kept after move-out
3. [x] Second car parked in a neighbour's slot
4. [x] Slot deactivated while allocated
5. [x] Plate registered to the wrong flat

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Pass: eight allocations at once for one slot gave one holder. **Gap 12:** one vehicle on two slots and a car on a bike slot are accepted. |
| 2 | By design: the slot stays with the flat. The ex-resident loses access, their plate is hidden, and the flat cannot be deactivated while it holds a slot. |
| 3 | A guard finds the holder by slot number. **Gap 11:** a plate typed with spaces or dashes finds nothing. |
| 4 | Pass: a held slot cannot be deactivated, also when racing an allocation. Its type and number can still be changed (gap 12). |
| 5 | **Gap 10:** two flats can register one plate, and a removed one can be added again at once. **Gap 1:** a plate of only punctuation is accepted. |

M17 totals: about 1,000 live requests, every API tried as OK, refused and invalid, no 500.
Other societies got 403 or 404. The amenities (11) and parking (5) tests pass.

**Gaps found:**

1. **A blank plate opens the gate (urgent).** A resident can register `--`, stored as empty. A
   gate arrival typed `-.` for that flat is then approved without asking. The plate field is
   shared with M11.
2. A resident who moves out keeps their upcoming bookings. They hold the slot, and approving one
   bills the next resident.
3. `bookedBy`, `decidedBy`, `allocatedBy` and a vehicle's `addedBy` show the account name another
   society typed.
4. Cancelling a paid booking tells no admin. Cancelling a part-paid one leaves the rest due.
5. A pending booking whose start has passed cannot be approved, rejected or cancelled.
6. No limit per flat: one flat can take every slot and place, and a double tap with room to
   spare makes five bookings and five bills.
7. A vacant flat with an upcoming booking can be deactivated, and an admin can book for an
   inactive flat.
8. Changing hours or places, or deactivating, warns nobody, and approval does not check the new
   rules.
9. A pending charged booking cannot be approved (404) once the amenity's fund and category are
   cleared.
10. One plate can be registered by two flats. An admin's removal tells nobody.
11. Plate search and filter need the stored form, without spaces or dashes.
12. Allocation accepts a car on a bike slot and one vehicle on two slots, and a held slot's type
    can change.
13. Moving a charged booking, or cancelling its bill directly, leaves the two disagreeing: the
    bill keeps the old date, or the booking stays approved.
14. Daylight-saving time zones only: a skipped hour answers 409 "conflicts with existing data",
    and the repeated hour allows twice the longest booking.

**Fixed (ADR 121, 2026-12-31), all fourteen:** plates need letters or digits and blank
registrations are removed; a stay ending cancels that person's upcoming bookings; names are the
society's own on bookings, allocations and gate records; cancelling writes off what is still due
and tells admins to refund; unanswered requests can be rejected or cancelled late; one flat holds
2 upcoming bookings per amenity (`per_flat_limit`), never two at once; flats with upcoming
bookings are kept, inactive flats cannot book; approval re-checks the rules and stranding changes
need `confirm=true`; fund and category are copied onto the booking; one plate, one flat, and an
admin's removal is told; plate search ignores spaces and dashes; vehicles fit their slot, one slot
each; a move updates the bill line and an upcoming booking's bill cannot be cancelled by itself;
skipped hours are refused and length is real time.

Checks after the fix: 741 tests pass. Live retest of about 1,100 requests with no 500 and no
traceback; both data migrations tried on old-style rows.

Left as it is: a manager booking for a flat is not held to the limit; a shorter "days ahead" does
not undo bookings already made; a plate goes to whichever flat registers it first; a removed
registration can be added again while no other flat holds it; after a refund the admin cancels the
bill.

## M18

### Assets and maintenance

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `assets/` | yes | yes | yes |
| POST `assets/` | yes | yes | yes |
| GET `assets/{asset_id}/` | yes | yes | yes |
| PATCH `assets/{asset_id}/` | yes | yes | yes |
| DELETE `assets/{asset_id}/` | yes | yes | yes |
| POST `assets/{asset_id}/maintenance/` | yes | yes | yes |
| GET `assets/{asset_id}/maintenance-history/` | yes | yes | yes |
| POST `assets/{asset_id}/maintenance/{maintenance_id}/cancel/` | yes | yes | yes |
| POST `assets/{asset_id}/maintenance/{maintenance_id}/done/` | yes | yes | yes |
| GET `assets/categories/` | yes | yes | yes |
| POST `assets/categories/` | yes | yes | yes |
| PATCH `assets/categories/{category_id}/` | yes | yes | yes |

1. [x] Marked done without doing it
2. [x] Repeating job cancelled and never recreated
3. [x] Asset disposed with jobs pending
4. [x] Duplicate assets
5. [x] Due reminders ignored for months

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | **Gap 3:** staff marked a job due in 90 days done with no note, and another with a date in year 1. Admins are not told and it cannot be undone. |
| 2 | **Gap 4:** cancelling a repeating job ends the series without a word, and a job's date cannot be changed. |
| 3 | No reminder is sent for a disposed asset. **Gap 5:** its jobs stay open and staff can still mark them done. |
| 4 | **Gap 6:** the same name and serial number twice, and five on a repeated tap. |
| 5 | **Gap 7:** one reminder, then nothing 120 days later, and no overdue mark. |

### Inventory

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `assets/inventory/` | yes | yes | yes |
| POST `assets/inventory/` | yes | yes | yes |
| GET `assets/inventory/{item_id}/` | yes | yes | yes |
| PATCH `assets/inventory/{item_id}/` | yes | yes | yes |
| POST `assets/inventory/{item_id}/stock-in/` | yes | yes | yes |
| POST `assets/inventory/{item_id}/stock-out/` | yes | yes | yes |
| GET `assets/inventory/transactions/` | yes | yes | yes |

1. [x] Request sent twice is recorded twice (no idempotency)
2. [x] Stock taken without recording
3. [x] Wrong unit, boxes versus pieces
4. [x] Low-stock alert once then forgotten
5. [x] Staff issue stock to themselves

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | **Gap 8:** every repeat is recorded. Stock never went below zero, also with eight issues at once. |
| 2 | **Gap 9:** there is no stock count or adjustment; a loss looks like an ordinary issue. |
| 3 | **Gap 10:** changing boxes to pieces relabels the quantity and the whole history. |
| 4 | Pass: told once as it falls, and again only after a top-up above the minimum. **Gap 11:** an item added already low is not announced, and low items cannot be listed. |
| 5 | **Gap 12:** housekeeping staff issued all the stock with no note; admins were not told. Staff who leave lose access at once. |

M18 totals: about 640 live requests, every API tried as OK, refused and invalid, one 500 (gap 1).
Other societies got 403 or 404, guards and residents got 403, and staff saw no costs. The assets
tests (10) pass.

**Gaps found:**

1. **Server error on large stock (500).** The eleventh receipt of 999999999 overflows the quantity.
2. `doneBy`, `markedBy` and `recordedBy` show the account name another society typed.
3. A job can be marked done far early or with any past date, admins are not told and there is no
   undo. The next job is dated from it, also in year 1.
4. Cancelling a repeating job ends the series silently; a job's date cannot be edited.
5. Disposing an asset leaves its jobs open; they can still be marked done (the series then ends),
   and stock can still be issued against it.
6. Duplicate assets (same serial number) and duplicate open jobs are accepted, also on a double tap.
7. A due job is reminded once. There is no overdue mark and no list of due jobs across assets.
8. A stock request sent twice is recorded twice; `Idempotency-Key` is ignored.
9. There is no way to record a stock count or correction with its reason.
10. An item's unit can be changed after stock has moved, which relabels the history.
11. An item added below its minimum is not announced, and there is no low-stock filter.
12. Staff can issue any quantity with no note or asset.
13. Due dates of year 1 or 9999, a future purchase date and a warranty ending before purchase are
    accepted.

**Fixed (ADR 122, 2026-12-31), all thirteen:** stock cannot pass the largest quantity (409);
names are the society's own; staff mark only jobs due within 30 days, dated at most 7 days back,
admins are told and can reopen; cancelling a repeating job keeps the series unless `stop_series`,
and open jobs can be edited; disposal cancels open jobs after `confirm=true` and nothing more is
recorded against the asset; one asset in use per serial number (without one, per name and place)
and one open job per title; weekly reminders, `isOverdue`, `GET assets/maintenance/overdue/`;
`Idempotency-Key` required on stock-in and stock-out; `inventory/{id}/adjust/` with a reason; the
unit is fixed once stock has moved; a new low item is told and `isLow` filters; staff name a
reason or an asset; dates are bounded.

Checks after the fix: 747 tests pass. Live retest of about 800 requests with no 500 and no
traceback; the data migration tried on an old-style row.

Left as it is: admins are not held to the staff date limits; assets and jobs already duplicated
stay; a low item is told once until topped up.

## M19

### Dashboards

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `reports/dashboard/` | yes | yes | yes |
| GET `societies/{society_id}/dashboard/` | yes | yes | yes |
| GET `societies/{society_id}/statistics/` | yes | yes | yes |
| GET `super-admin/dashboard/` | yes | yes | yes |
| GET `super-admin/dashboard/financial-summary/` | yes | yes | yes |
| GET `super-admin/dashboard/operational-summary/` | yes | yes | yes |
| GET `super-admin/societies/{society_id}/dashboard/` | yes | yes | yes |
| GET `super-admin/societies/{society_id}/financial-summary/` | yes | yes | yes |

1. [x] Hundreds of societies make the RWP page slow
2. [x] Numbers compared across different timezones
3. [x] User with two roles sees mixed sections
4. [x] Refresh hammered
5. [x] Occupancy wrong because lives-here was never set

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Holds with empty societies. At 501 societies the RWP summaries took 0.13 s or less, `reports/dashboard/` 0.56 s (308 KB, not paged) and a consolidated page 0.53 s. Societies with real data were not tried at this count. |
| 2 | Each society uses its own day and month, and currencies stay apart. The summaries and the consolidated report do not say which dates or timezone a society's row covers (gap 8). |
| 3 | Holds. Guard plus resident and admin plus resident see their own sections; an admin of another society who lives here sees only `home`, and the admin dashboard and reports stay 404. |
| 4 | Holds. 120 requests, 40 at a time, on each of the admin, resident and RWP dashboards: all 200, slowest 0.4 s. |
| 5 | Confirmed. An owner added without `lives_here` counts as owner occupied, even if they live elsewhere (gap 7). With `lives_here=false` and no tenant the flat is vacant. |

### Reports and exports

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `reports/amenities/` | yes | yes | yes |
| GET `reports/complaints/` | yes | yes | yes |
| GET `reports/expenses/` | yes | yes | yes |
| GET `reports/export/csv/` | yes | yes | yes |
| GET `reports/export/excel/` | yes | yes | yes |
| GET `reports/export/pdf/` | yes | yes | yes |
| GET `reports/financial/` | yes | yes | yes |
| GET `reports/income/` | yes | yes | yes |
| GET `reports/maintenance/` | yes | yes | yes |
| GET `reports/occupancy/` | yes | yes | yes |
| GET `reports/security/` | yes | yes | yes |
| GET `reports/service-providers/` | yes | yes | yes |
| GET `reports/staff-attendance/` | yes | yes | yes |
| GET `reports/visitors/` | yes | yes | yes |
| GET `super-admin/reports/` | yes | yes | yes |

1. [x] One-year export repeated in parallel exhausts the server
2. [x] Over 10,000 rows and the user cannot split further
3. [x] Exported file with names shared on WhatsApp
4. [x] Formula text reaching Excel
5. [x] Hindi shows broken in an old Excel

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Partly confirmed. 10,000 visits: CSV 0.3 s, Excel 0.7 s, PDF 1.3 s. 10 PDFs at once all succeeded but took up to 13.7 s, the server grew from 164 MB to 613 MB and another user's call took up to 3.5 s. Exports have no rate limit (gap 5). |
| 2 | Confirmed. 10,001 rows gets 400 "Choose a shorter period". The occupancy report ignores the period, so a society with more than 10,000 flats can never export it (gap 3). |
| 3 | No phone, email or account name is added by any report; typed free text is exported as typed. Each export is audited. The file itself does not say who exported it or when (gap 9). |
| 4 | Holds. Text starting `=`, `+`, `-` or `@` is quoted in CSV and Excel; no cell became a formula. |
| 5 | Holds for CSV (byte order mark) and for PDF (looked at one page). Not opened in a real old Excel. |

M19 totals: all 23 APIs called live for OK, refused and invalid cases. No cross-society access found, and the dashboard, the finance dashboard and the reports agreed on the money. The 22 report tests pass. No product code changed.

**Gaps found:**

1. Line breaks in typed text break PDF export (500). A guard's visit purpose, a resident's complaint title or an expense description with many line breaks fails every PDF of a period that holds it. CSV and Excel still work.
2. `to_date=9999-12-31` gives 500 on the amenities, complaints, security, service-provider, staff-attendance and visitor reports, their exports, the consolidated export and `super-admin/reports/`.
3. The occupancy report cannot be exported above 10,000 flats, and the error tells the user to shorten a period that does not apply.
4. A deactivated society disappears from RWP's dashboards and reports: 404 on its own pages, missing from the consolidated report, and the `inactive` count is always 0.
5. Exports have no rate limit (see reports scenario 1).
6. The occupancy export is headed with a period (for example January 2020) but always lists who is there today.
7. `lives_here` defaults to true, so an absent owner added without it counts as owner occupied.
8. The consolidated report and RWP summaries do not show the dates or timezone behind each society's row.
9. An exported file does not say who exported it or when.

**Fixed (ADR 123, 2026-12-31):** all nine; 756 tests pass; retested live, no 5xx or traceback from dashboards or reports.
1: a PDF cell is one run of text cut to what its column holds (CSV and Excel keep everything). 2: dates must be in 2000–2100. 3: `building_id` on the occupancy report and its exports. 4: RWP opens a deactivated society's dashboards and reports; it is counted and kept out of totals, and has a row marked inactive in the consolidated report. 5: 10 exports a minute per user (`THROTTLE_REPORT_EXPORT`), counted atomically; 10 may still run at once. 6: the occupancy report says "As on". 7: `lives_here` is required for an owner (add, assign-flat, invitation). 8: each RWP row carries its timezone and date or period. 9: files say who exported them and when.

**Also fixed (found in the retest):** the maintenance bill PDF (`bills/{id}/receipt/`) gave 500 when a line description had many line breaks. It now uses the same cell rule; 757 tests pass, retested live.

Also seen, not counted: a visit that lapsed after 12 hours still reads `pending` in the visitor report and the visit list, while the dashboard no longer counts it as waiting.

## M20

### Audit and sign-in logs

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `super-admin/audit-logs/` | yes | yes | yes |
| GET `system/activity-logs/` | yes | yes | yes |
| GET `system/audit-logs/` | yes | yes | yes |
| GET `system/audit-logs/{log_id}/` | yes | yes | yes |

1. [x] Table grows for years and filters slow
2. [x] Society admin sees a member's sign-ins from private life
3. [x] Contact details visible inside old values
4. [x] Shared admin login makes entries meaningless
5. [x] Dates misread across timezones

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Holds at 2,000,000 rows (777 MB): first pages and filters 0.2 s or less, page 15,000 0.5 s, sign-in list 0.3 s. |
| 2 | As designed (M20 answer 2): an admin sees every sign-in of a current member, including ones from before they joined or for another society, with address and device. Past members are hidden. |
| 3 | No password, token or code is stored. An emergency contact's name and phone sit in old and new values, readable by the same admin who can see the resident. |
| 4 | Confirmed limit: two people on one login write entries with the same actor, address and device. |
| 5 | Times are returned in UTC with `Z`. The date filter uses the organization's days, so a society in another timezone gets the wrong day (gap 8). |

### Backup status

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `system/backup-status/` | yes | yes | yes |

1. [x] Backup never configured and nobody looks
2. [x] Disk fills
3. [x] Encryption key lost
4. [x] Beat stopped so nothing runs or alerts
5. [x] Restore never practised

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed. With nothing set the daily task says "not configured", records nothing and tells nobody; only the status shows `overdue` (gap 6). |
| 2 | A write that fails part way is recorded, told to RWP and leaves no file. A folder that cannot be created is neither recorded nor told (gap 5). No free-space check. |
| 3 | Without the key nothing opens, with a clear message; an old key listed after a new one still works. Status says `configured` for an unusable key until a run fails (gap 7). |
| 4 | Confirmed. After 3 days without a run `overdue` is true, but nobody is told (gap 6). |
| 5 | A full drill passed: both databases and the uploads restored into empty targets, 109 tables with the same row counts, sign-in and a bill worked on the copy. Non-empty targets, a wrong key and a cut file were refused. |

M20 totals: all 5 APIs called live for OK, refused and invalid cases, plus a backup and restore drill. A society admin could not read another society's entries. The 19 system tests pass. No product code changed.

**Gaps found:**

1. The audit and sign-in lists show a person's account name, which can be the one another society typed (`BlueOnlyName` shown to Green instead of Green's name).
2. `to_date=9999-12-31` gives 500 on `system/audit-logs/`, `super-admin/audit-logs/` and `system/activity-logs/`.
3. A society admin renaming a person is not in their society's audit log unless the `X-Society-Id` header is sent (deactivation uses the same call; read in code, not run).
4. A backup stopped half way leaves its `.part` file for good, and shows `running` until the next run.
5. A backup folder that cannot be created fails with no run recorded and nobody told.
6. Nobody is told when backups are not set up or have stopped running.
7. Backup status looks healthy when the files have been removed from disk, and says `configured` for an unusable key.
8. Log date filters use the organization's timezone, not the society's.
9. RWP gets 404 when filtering the logs by a deactivated society.
10. A wrong sign-in code is not recorded as a failed sign-in; a wrong password is.

**Fixed (ADR 124, 2026-12-31):** all ten; 768 tests pass; retested live, no 5xx or traceback.
1: a society reads the name it typed; RWP reads the account's. 2: dates must be in 2000–2100. 3: a rename or deactivation is recorded in each of the caller's societies the person belongs to, with that society's old name. 4: the next run keeps a complete set left by a stopped run and removes a partial one. 5: an unusable folder is a recorded, reported failure. 6: RWP's dashboard carries `backup` flags. 7: status says `filesMissing` and `keyUsable`. 8: one society is read in its own timezone. 9: RWP can filter by a deactivated society. 10: a wrong sign-in code is `login_failed`, counted tries only.

Also seen, not counted: a society admin sees the address and device of an RWP admin on entries about their society.

## M21

Coverage here was recorded on 2026-12-31 from a run of all 768 automated tests. Paths are under
`api/v1/`, except `ws/chat/`. Break tests run on a local server on 2026-12-31; results are under each group.

### Directory

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `directory/` | yes | yes | **no** |

1. [x] Asks for another society's id
2. [x] Keeps reading after moving out
3. [x] A provider's personal number is listed as the business number
4. [x] Staff who left are not marked as left and stay listed
5. [x] A very large society returns every staff member and provider in one unpaged response

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Holds. Another or a missing society gets 404, junk ids 400. |
| 2 | Holds. After moving out the same session gets 403. |
| 3 | As designed: the number listed is the one the provider signs in with. The contact person's name is not shown. |
| 4 | Holds for someone marked as left: they drop off at once. Someone never marked as left stays listed. |
| 5 | Not paged. With 5,000 staff the reply was 259 KB and came back at once. |

### Emergency contacts: list and add

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `directory/emergency-contacts/` | yes | **no** | **no** |
| POST `directory/emergency-contacts/` | yes | yes | yes |

1. [x] A wrong number is typed and nobody verifies it
2. [x] The same contact is added twice (no uniqueness)
3. [x] No contacts are ever added
4. [x] A double tap creates duplicates (no idempotency key)
5. [x] Text of only symbols such as `+++` passes the phone rule

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed limit: any 3 to 20 digits and symbols are stored; nothing verifies a number. |
| 2 | Confirmed: the same contact is stored twice (gap 7). |
| 3 | The list is empty; nothing seeds it or reminds an admin. |
| 4 | Confirmed: 5 simultaneous requests made 5 contacts (gap 7). |
| 5 | Confirmed: `+++`, `(((` and `---` are accepted as phone numbers (gap 6). |

### Emergency contacts: change and remove

| API | OK | Refused | Invalid |
|---|---|---|---|
| PATCH `directory/emergency-contacts/{contact_id}/` | yes | yes | **no** |
| DELETE `directory/emergency-contacts/{contact_id}/` | yes | yes | **no** |

1. [x] Two admins edit at once and the later one wins
2. [x] The only ambulance number is removed
3. [x] A removed contact is re-added as new instead of reactivated
4. [x] A guard tries to correct a wrong number and cannot
5. [x] A phone app shows a cached old number

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed: both edits succeed and the later one stays. |
| 2 | Allowed with no warning. |
| 3 | Adding again makes a new row. The old one can be reactivated with PATCH. |
| 4 | As designed: guards, residents and another society are refused. |
| 5 | Not testable on the server. The reply carries no cache header. |

### Resident SOS

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `notifications/sos/` | yes | yes | yes |

1. [x] Pressed by a child or by mistake, with no cancel
2. [x] Pressed every minute as a prank
3. [x] A tenant not marked as living in the flat is refused when it matters
4. [x] No guard has the app open and push is not set up, so nobody sees it
5. [x] The phone has no network and nothing tells the resident to call instead

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed: there is no way to cancel. |
| 2 | One alert per flat per minute and no other cap; each one alerts guards and admins. A second press within the minute is 429, also for a family member. |
| 3 | Confirmed: a resident not marked as living in the flat gets 404. |
| 4 | Guards, admins and the household get an inbox entry. With no guard account the reply is still "Help has been called" (`told: 1`, gap 12). Real push not tried. |
| 5 | Not testable on the server. With Redis down the alert was still accepted in under half a second. |

### Staff attendance: mark in and lists

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `attendance/staff/` | yes | **no** | yes |
| POST `attendance/staff/` | yes | yes | yes |
| GET `attendance/staff/roster/` | yes | **no** | **no** |

1. [x] Guard forgets to mark out and the person stays "in" for days
2. [x] Wrong person marked with no way to cancel
3. [x] Marking is done later from memory
4. [x] An overnight stay counts only on the day it began
5. [x] The roster is unpaged

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed: still "in" three days later, and cannot be marked in again (gap 3). |
| 2 | Confirmed: a mark cannot be cancelled or deleted (gap 4). |
| 3 | The time is always the moment of the request; a time sent with it is ignored (gap 4). |
| 4 | Confirmed: an overnight stay is in the report on the day it began only. |
| 5 | Confirmed in code: the roster is not paged. Not tried at volume. |

### Staff attendance: mark out

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `attendance/staff/{attendance_id}/check-out/` | yes | **no** | yes |

1. [x] Double tap returns an error the app shows as a failure
2. [x] Never pressed
3. [x] Pressed for the wrong row
4. [x] No way to correct the time
5. [x] The staff member left the job while still marked in

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | The second press gets 409 "already marked out"; the app should treat it as done. |
| 2 | The row stays open with no limit (gap 3). |
| 3 | A wrong mark-out cannot be undone (gap 4). |
| 4 | Confirmed: no correction of either time (gap 4). |
| 5 | The row stays open and the person leaves the roster, so the gate cannot find it there (gap 13). Marking out by id still works. |

### Domestic workers: list and add

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `attendance/workers/` | yes | **no** | yes |
| POST `attendance/workers/` | yes | yes | yes |

1. [x] Same person added under two phone numbers
2. [x] A mistyped phone joins another worker's profile
3. [x] No way to edit a wrong name or kind
4. [x] A resident tries phone numbers to learn workers' names
5. [x] A worker without a phone cannot be added

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed: two phone numbers make two profiles. |
| 2 | Confirmed: the flat gets the other worker under the stored name, not the typed one (gap 1). |
| 3 | Confirmed: no edit route (405) (gap 5). |
| 4 | Confirmed: adding a known number returns that worker's name and kind, and opens the photo (gap 1). |
| 5 | As designed: a phone is required. Five simultaneous adds made one link. |

### Domestic workers: remove and block

| API | OK | Refused | Invalid |
|---|---|---|---|
| DELETE `attendance/workers/{worker_id}/` | yes | yes | **no** |
| POST `attendance/workers/{worker_id}/block/` | yes | yes | **no** |
| POST `attendance/workers/{worker_id}/unblock/` | yes | **no** | **no** |

1. [x] Resident expects "block" to stop the worker society-wide
2. [x] An admin's block is forgotten
3. [x] A family member undoes another's block
4. [x] The worker is removed while inside
5. [x] No reason is recorded for a block

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | As designed: one flat's block does not stop entry for the others. |
| 2 | An admin's block stays until lifted; nothing expires or reminds. |
| 3 | Confirmed: any resident of the flat can lift it. |
| 4 | Allowed. The worker stays "inside" with no flat, and check-out still works. |
| 5 | Confirmed: no reason is stored; the flat sees only `blocked: true`. |

### Worker gate entry

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `attendance/workers/{worker_id}/check-in/` | yes | yes | yes |
| POST `attendance/workers/{worker_id}/check-out/` | yes | **no** | yes |

1. [x] Guard picks the wrong worker with the same name
2. [x] Lets someone in without the app
3. [x] Forgets check-out, so the next check-in is refused
4. [x] Presses twice on a slow network
5. [x] The switch is turned off while workers are inside

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Two workers with one name differ by phone and flat in the guard's list. |
| 2 | Not testable on the server. |
| 3 | Confirmed: five days later check-in is 409 "already inside" (gap 3). |
| 4 | Six simultaneous check-ins made one entry, the other five 409. Same for check-out. |
| 5 | Confirmed: check-out is refused while switched off, and they are still inside when it is switched on (gap 3). |

### Worker photo

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `attendance/workers/{worker_id}/photo/` | yes | yes | yes |
| GET `attendance/workers/{worker_id}/photo/` | yes | **no** | **no** |
| GET `attendance/files/{token}/` | yes | **no** | **no** |

1. [x] A wrong face is uploaded and the flat cannot replace it
2. [x] A large camera photo exceeds 5 MB
3. [x] IPhone HEIC is refused
4. [x] The link is shared within its five minutes
5. [x] No photo at all, so identity is not checked

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed: the flat gets 409 on a second photo. An admin can replace it; nobody can remove it (gap 5). |
| 2 | As designed: 400 over 5 MB. |
| 3 | As designed: HEIC, PDF, text and empty files are 400. |
| 4 | The link works without sign-in for five minutes, stops when the flat's link ends, and a changed link is 400. Location data inside a JPG is served unchanged (gap 2). |
| 5 | Confirmed: check-in works with no photo. |

### Worker history

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `attendance/workers/{worker_id}/history/` | yes | yes | **no** |

1. [x] Read as proof of hours for pay although check-outs are missed
2. [x] A resident expects visits from before they added the worker
3. [x] Dates read in the wrong timezone
4. [x] A removed flat expects its old history
5. [x] The admin reads a very long unfiltered list

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | A missed check-out leaves `outAt` empty or a days-long visit (gap 3). |
| 2 | Holds: a flat added later sees none of the earlier visits. |
| 3 | Holds: an entry at 20:00 UTC is found under the next day in India. |
| 4 | Holds: a removed flat gets 404. |
| 5 | Holds: paged, 10 by default and 100 at most. |

### Meetings: list and create

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `meetings/` | yes | **no** | **no** |
| POST `meetings/` | yes | yes | yes |

1. [x] Double tap calls two meetings (no idempotency key)
2. [x] "all residents" chosen by mistake and everyone is told
3. [x] The wrong year is typed
4. [x] A new resident never sees an all-residents meeting
5. [x] Two meetings booked in the same hall at once

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed: two meetings (gap 7). Four simultaneous requests made four. |
| 2 | Everyone is told at once. If `resident_ids` are sent along with `all_residents`, the ids are silently ignored. |
| 3 | A past year or one after 2100 is refused; 2036 and 2099 are accepted. |
| 4 | Confirmed: a new resident gets 404 on an upcoming all-residents meeting (gap 10). |
| 5 | Accepted; places are free text and nothing checks them. |

### Meetings: read, change and cancel

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `meetings/{meeting_id}/` | yes | yes | **no** |
| PATCH `meetings/{meeting_id}/` | yes | **no** | yes |
| DELETE `meetings/{meeting_id}/` | yes | yes | yes |

1. [x] Every small edit notifies everyone
2. [x] Removed invitees are not told
3. [x] Two admins edit and the later wins
4. [x] Cancelled by mistake with no undo
5. [x] Details changed after the meeting took place

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Adding a full stop to the title notified everyone. |
| 2 | Confirmed: a removed invitee gets no notice and can no longer open it (gap 9). |
| 3 | Confirmed: both edits succeed and the later one stays. |
| 4 | Confirmed: cancel cannot be undone. |
| 5 | Confirmed: place, title and invitees of a past meeting can be changed, with a "Meeting changed" notice (gap 8). |

### Minutes

| API | OK | Refused | Invalid |
|---|---|---|---|
| PUT `meetings/{meeting_id}/minutes/` | yes | yes | yes |
| POST `meetings/{meeting_id}/minutes/publish/` | yes | **no** | yes |
| POST `meetings/{meeting_id}/minutes/amend/` | yes | **no** | yes |

1. [x] Published too early with mistakes
2. [x] A long draft lost because saving replaces all of it
3. [x] Minutes never published
4. [x] Amendments pile up and contradict
5. [x] Private matters written where all invitees read

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Publishing before the start is 409. After publishing, only amendments. |
| 2 | Confirmed: saving replaces the whole draft. |
| 3 | The draft stays hidden from invitees; nothing reminds the admin. |
| 4 | 110 amendments were accepted, each with a notice, and the meeting reply grew to 206 KB. Ten at once were all kept. |
| 5 | As designed: every invitee reads published minutes; the draft is not shown to them. |

### Meeting files

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `meetings/{meeting_id}/files/` | yes | yes | **no** |
| GET `meetings/{meeting_id}/files/{file_id}/` | yes | yes | **no** |
| DELETE `meetings/{meeting_id}/files/{file_id}/` | **no** | **no** | **no** |
| GET `meetings/meeting-files/{token}/` | yes | yes | **no** |

1. [x] A file with personal data attached to an all-residents meeting
2. [x] Over 10 MB or a Word or Excel file is refused
3. [x] A file added after publishing without notice
4. [x] A link shared within its five minutes
5. [x] A wrong file not removable after publishing

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Allowed with no warning; every invitee can download it. |
| 2 | As designed: Word, Excel and files over 10 MB are 400. Eight simultaneous uploads stopped at five. |
| 3 | Confirmed: accepted with no notice (gap 11). |
| 4 | Works without sign-in for five minutes; a removed file's link stops at once. |
| 5 | Confirmed: after publishing it cannot be removed, including one added after publishing (gap 11). |

### Meeting reminders

A scheduled job, not an API; `ReminderTests` covers it.

1. [x] Beat is not running and nobody is reminded
2. [x] A resident muted society notices
3. [x] A meeting moved twice reminds twice
4. [x] The server is down through the 24 hours
5. [x] The society timezone is set wrong so the shown time is off

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Not tried with a real beat. The task run by hand reminds once. |
| 2 | A resident can turn society push off; the inbox entry is still made. |
| 3 | Moving it to a new time sends a new reminder, as designed. |
| 4 | Confirmed: a meeting whose start passed is never reminded. |
| 5 | The notice shows the time in the society's set timezone, so a wrong setting shows a wrong time. |

M21 totals: all 33 APIs called on a running server (PostgreSQL, Daphne, `fakeredis`), about 800
requests, no 500 and no traceback. Another society could not read or change any of it, staff and
provider sign-ins got no directory, and odd list input (including year 0001 and 9999) gave 400 or 200.
The reminder job was run by hand. No product code changed.

**Gaps found:**

1. Adding a worker by phone number returns the stored worker's name and kind and opens their photo, to any flat that types the number. A mistyped number silently joins a stranger's profile.
2. A worker photo keeps the data inside the file, including GPS location, and serves it to every flat that employs the worker.
3. A missed check-out (worker or staff) stays open with no limit and blocks the next check-in. Switching the feature off makes check-out impossible.
4. A staff attendance mark cannot be cancelled or corrected.
5. A worker's name and kind cannot be edited, and a photo cannot be removed.
6. `+++`, `(((` and `---` are accepted as emergency phone numbers.
7. A repeated request makes a second emergency contact or a second meeting.
8. A meeting that has already happened can be changed, and the invited are told it changed.
9. A person removed from a meeting is not told.
10. A resident who joins later does not see an upcoming meeting called for all residents.
11. A file can be added after the minutes are published, with no notice, and then never removed.
12. An SOS in a society with no guard account still answers "Help has been called" with no warning.
13. A staff member who leaves while marked in keeps an open attendance row that the roster no longer shows.

**Fixed (ADR 125, 2026-12-31):** all thirteen; 782 tests pass; retested live, no 500 or traceback.
The result tables above describe the behaviour before the fixes. 1: a number registered under
another name is refused with 409 and shows nothing. 2: worker photos and meeting pictures are
redrawn without their hidden data. 3: a guard or admin can give the real `out_at` when closing an
entry, also while the feature is off. 4: `DELETE attendance/staff/{id}/` cancels a mark (a guard
only their own open one) and `PATCH` lets an admin correct the times. 5: an admin has `PATCH
attendance/workers/{id}/` and `DELETE …/photo/`. 6: a phone needs three digits. 7: a repeated
contact or meeting is 409. 8: a started meeting's details are fixed. 9: a removed person is told.
10: a new resident is added to coming meetings for all residents. 11: a file added after
publishing is announced and can be removed. 12: the SOS reply carries `guardsTold` and says when
it is zero. 13: leaving marks the person out.

The new operations and `DELETE meetings/{meeting_id}/files/{file_id}/` now have automated tests.

## M22

Coverage here was recorded on 2026-12-31 from a run of all 768 automated tests. Paths are under
`api/v1/`, except `ws/chat/`. Break tests run on a local server on 2026-12-31; results are under each group.

### Messages

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `chat/messages/` | yes | yes | yes |
| POST `chat/messages/` | yes | yes | yes |

1. [x] Abuse or rumours posted before an admin sees them
2. [x] Phone numbers or ID cards shared as text or photo
3. [x] A slow network retry posts twice (no idempotency key)
4. [x] A new tenant reads old disputes
5. [x] 20 a minute each is still a flood

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed: a message is seen as soon as it is sent; removal and muting come after. Script and markup are stored as typed, so the app must show text as plain text. |
| 2 | Confirmed: a phone number and an ID number are accepted as typed. |
| 3 | Confirmed: the same text sent 5 times at once made 5 messages (gap 6). |
| 4 | As designed: a new tenant reads the whole history. |
| 5 | The limit holds per person (40 at once: 20 accepted). There is no limit for the room: 5 people sent 100 in a minute. |

### Removing and reporting

| API | OK | Refused | Invalid |
|---|---|---|---|
| DELETE `chat/messages/{message_id}/` | yes | yes | yes |
| POST `chat/messages/{message_id}/report/` | yes | **no** | yes |
| GET `chat/reports/` | yes | yes | **no** |

1. [x] Read already by everyone before removal
2. [x] A push keeps the text on lock screens
3. [x] A sender who moved out cannot remove their own
4. [x] No admin is alerted to a report
5. [x] One person reports many messages to bury real ones

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Removal cannot undo reading. Live clients get a removal event; readers then see empty text, admins the original. |
| 2 | Confirmed: the push carries the text and nothing is sent to recall it. |
| 3 | Confirmed: after moving out, removing their own message is 403, as is reading. An admin can remove it. As designed. |
| 4 | Confirmed: a report adds no inbox entry and sends no push (gap 4). |
| 5 | Confirmed: one person reported 60 messages with no limit (gap 5). The same message twice is 409; five admin removals at once made one. |

### Muting

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `chat/mutes/` | yes | **no** | **no** |
| POST `chat/mutes/` | yes | yes | yes |
| DELETE `chat/mutes/{mute_id}/` | yes | **no** | **no** |

1. [x] A muted person still reads and gets pushes
2. [x] A family member's account posts instead
3. [x] The admin mutes a critic unfairly
4. [x] No expiry, so a mute is forgotten
5. [x] Admins cannot be muted

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed: a muted person reads, gets pushes, can report and can delete their own message. Sending is 403. |
| 2 | Confirmed: a mute is on one account; another person of the flat can still post. |
| 3 | A mute stores no reason, and the muted person has no way to contest it in the app. It is in the audit log. |
| 4 | Confirmed: a mute 300 days old still holds, until an admin lifts it. |
| 5 | As designed: muting an admin is 400. |

### Read position and chat pushes

| API | OK | Refused | Invalid |
|---|---|---|---|
| POST `chat/read/` | yes | **no** | **no** |
| PUT `chat/notifications/` | yes | **no** | **no** |

1. [x] Unread count differs across two phones
2. [x] A new member shows the whole history as unread
3. [x] Chat pushes turned off in the phone settings also silence SOS
4. [x] The switch is per society, not per phone
5. [x] Marked read without being seen

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Holds: the read position is kept per account, so two phones agree. An older id does not move it back. |
| 2 | Confirmed: a new member had 199 unread (gap 7). |
| 3 | The server sends chat and SOS as different events, and SOS still reached a person with chat pushes off. What the phone settings do depends on the app. |
| 4 | As designed: the switch is per person per society and covers all their phones. |
| 5 | The server accepts whatever message id the app sends as read; marking without seeing is up to the app. |

### Chat photos

| API | OK | Refused | Invalid |
|---|---|---|---|
| GET `chat/messages/{message_id}/photo/` | yes | yes | **no** |
| GET `chat/files/{token}/` | yes | yes | **no** |

1. [x] Offensive photo seen before removal
2. [x] Over 5 MB or HEIC refused
3. [x] Location data inside the photo is not stripped
4. [x] Screenshots outlive removal
5. [x] Link shared within five minutes

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | Confirmed: visible as soon as sent. After removal residents' links stop at once; admins still open it. |
| 2 | As designed: HEIC, over 5 MB, PDF and empty files are 400. |
| 3 | Confirmed: camera data is served unchanged to other flats, and a broken JPG is accepted (gap 2). |
| 4 | Cannot be prevented by the server. |
| 5 | Works without sign-in for five minutes; stops on removal or moving out; a changed link is 400. |

### Live delivery and push

| API | OK | Refused | Invalid |
|---|---|---|---|
| WS `ws/chat/` | yes | **no** | **no** |

1. [x] A dropped socket misses messages unless the app fetches `after_id`
2. [x] A busy room checks access for every socket on every message
3. [x] Thousands of pushes queue behind other jobs
4. [x] Redis down means no live delivery
5. [x] An admin switches the chat off while people are typing

| # | Result (tested 2026-12-31) |
|---|---|
| 1 | `after_id` returns the missed messages, but not the removal of an older one, so it stays on that phone (gap 3). |
| 2 | Holds in this test: 100 sockets all received one message in 0.4 s. |
| 3 | 20 messages to about 200 phones took the one worker 112 s at an assumed 20 ms a push, on the queue other alerts use (gap 9). An SOS push went out after 7 s on its own queue. |
| 4 | Confirmed: without Redis the message is saved (201 in 0.4 s), but no socket gets it and no push is queued. |
| 5 | Sending is 409 and open sockets get nothing; the same socket works again when switched on. While off, admins cannot remove or mute (gap 8). |

M22 totals: all 12 HTTP operations and `ws/chat/` called on a running server (PostgreSQL, Daphne, a
Celery worker, `fakeredis`, a file in place of Firebase), no 500. Another society, guards and
signed-out or moved-out people were kept out, also on open sockets. No product code changed.

**Gaps found:**

1. Chat shows a person's account name, which can be the one another society typed (`BlueOnlyName` shown in Green instead of Green's name): on messages, in "reported by" and in the mute list.
2. A chat photo keeps its camera data, including location, and a broken picture is accepted.
3. A phone that was offline is never told that a message was removed.
4. An admin is not told about a report.
5. No limit on how many messages one person can report.
6. A repeated send makes two messages.
7. A new member sees the whole history as unread.
8. While chat is switched off an admin cannot remove messages or mute, though the history comes back when it is switched on.
9. Chat pushes share the default queue, so visitor and other alerts wait behind them.

**Fixed (ADR 126, 2026-12-31):** all nine; 790 tests pass; retested live, no 5xx or traceback.
The result tables above describe the behaviour before the fixes. 1: chat shows the name this
society typed. 2: a photo is redrawn without its hidden data; an unreadable one is 400. 3: with
`after_id` the reply carries `removedIds`. 4: admins get one inbox alert on a message's first
report. 5: 10 reports an hour per person. 6: a repeat with the same `Idempotency-Key` returns the
first message. 7: unread is counted from when the person first opens the chat. 8: while the chat is
off admins can read, remove, mute and unmute; nobody can send. 9: chat pushes use a `chat` queue.
With a worker for it, during 20 messages to about 200 phones at an assumed 20 ms a push, an SOS
push left after 0.3 s and a meeting notice after 6 s, while chat pushes ran for 98 s.
