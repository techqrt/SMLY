# Architecture Decisions
Status: Accepted (from the brief) · Proposed (needs user approval)

| ID | Status | Decision | Why |
|---|---|---|---|
| 001 | Accepted | Modular DRF monolith, PostgreSQL, Redis, Celery, WebSockets, FCM, cloud media | Brief |
| 002 | Accepted | Spec REST paths under `/api/v1/` | Brief; PMS uses verb paths |
| 003 | Accepted | Keep PMS layering: controller → view → model, request/response serializers, dataclasses, shared envelope | User asked to follow PMS |
| 004 | Accepted | Code in `backend/`, packages `smly` and `smly_apps` | Mirrors `pms`/`pms_apps` |
| 005 | Accepted | One shared response mapper without pandas, keeping camelCase keys and `values` | PMS repeats a pandas mapper per module |
| 006 | Accepted | Organization → Society; scoped querysets; memberships decide scope; a society header may only select among the user's own | Isolation |
| 007 | Accepted | Custom user (phone/email) set as `AUTH_USER_MODEL`; Role, Permission, Membership(user, society, role) tables | One person may hold roles in several societies |
| 008 | Accepted | SimpleJWT short access + rotating refresh with blacklist; session table per device | Spec needs session list/revoke |
| 009 | Accepted | Decimal money, append-only ledger, row locks, idempotency keys | Brief |
| 010 | Accepted | Audit writer in M00; audit read APIs in M20 | P0 actions must be audited, audit module is P2 |
| 011 | Accepted | Minimal push/WebSocket dispatcher in M11; full notifications in M14 | Visitor approval (P0) needs notifications (P1) |
| 012 | Accepted | Django 5.2 LTS | Matches PMS; supported to April 2028 |
| 013 | Accepted | Django Channels with Redis channel layer | Spec says WebSockets, names no library |
| 014 | Accepted | Soft delete / deactivate; spec `DELETE` means deactivate | Traceability |

004–014 approved by the user 2026-12-28.

| ID | Status | Decision | Why |
|---|---|---|---|
| 015 | Accepted | Marketplace: residents and society admins browse and book providers | User, 2026-12-28 |

| 016 | Built in M00 | Errors go through DRF `EXCEPTION_HANDLER`, not a decorator on each view method | Also covers auth and permission errors; views cannot forget it. Deviates from PMS |
| 017 | Accepted | Local tests use `pgserver` (bundled PostgreSQL 16.2) and `fakeredis` | User: test without installing services |
| 018 | Accepted | Marketplace bookings are not paid through the platform; keep records only | User, 2026-12-28 |

Changes approved 2026-12-28 with M01:

| ID | Status | Decision | Why |
|---|---|---|---|
| 019 | Accepted | Replaces 008's blacklist: `user_sessions` holds the current refresh id; reuse revokes the session | Reuse detection with one table |
| 020 | Accepted | Phones stored as `+<country><number>`; 10 digits get `DEFAULT_COUNTRY_CODE` (+91) | One account per person |
| 021 | Accepted | Open self-registration; no role or access until invited | Spec lists `register/` |

| 022 | Accepted | RWP is the only organization; schema keeps the `organization` column | User, 2026-12-28 |

| 023 | Built in M02 | Settings resolve as defaults, then organization, then society; keys are declared in code | Organization settings act as society defaults |
| 024 | Accepted | Society admins edit only address and contacts; settings are timezone and currency | User, 2026-12-28 |

| 025 | Accepted | Only RWP manages roles; RWP may edit the society admin's permissions; custom roles are shared by all societies | User, 2026-12-28 |
| 026 | Built in M03 | Custom roles are society level only; the super admin holds every permission implicitly | No escalation, no lockout |

| 027 | Accepted | Occupancy, flat residents, history and summary are built in M05 with `assign-flat` | User, 2026-12-28 |
| 028 | Accepted | Wings are optional; a building has either wings or floors directly; guards may view units | User, 2026-12-28 |
| 029 | Accepted | Import takes CSV and `.xlsx` (`openpyxl`, `defusedxml`), all or nothing, within the request | User, 2026-12-28 |

| 030 | Accepted | Direct registration gives access at once; only invitations wait for acceptance | User, 2026-12-29 |
| 031 | Accepted | Family permissions: approve visitors, pay bills (stored; enforced in M11 and M08) | User, 2026-12-29 |
| 032 | Accepted | Society admins may view and rename accounts of their society (part B); create and deactivate stay with RWP | User, 2026-12-29 |
| 033 | Built in M05 | Flat access comes from a current occupancy; resident roles are kept in step with occupancies | One source of truth |

| 034 | Accepted | `leave-flat/` (not in the spec) ends one occupancy and its family | User, 2026-12-29 |
| 035 | Accepted | Residents see the typed name and contact (`entered_*`), never the account's; staff see the account | A phone number must not reveal its holder |

| 036 | Built in M05 | Invitations match a verified phone or email, last 7 days, and are send-limited; creating one never looks up an account | No tokens to leak, no account probing, no message spam |
| 037 | Built in M05 | RWP may reactivate accounts; guards sign in, other staff have no account | A deactivation must be reversible |

| 038 | Accepted | Replaces the reach of 032: society admins rename only accounts that belong to no society outside their own | User, 2026-12-29 |
| 039 | Accepted | Each society has its own Razorpay account; RWP never holds the money | User, 2026-12-29 |

| 040 | Accepted | M11 stores visitors' ID photos and car or bike photos with number plate, with no auto-delete; old records move to a separate archive database outside daily queries | User, 2026-12-29 |
| 041 | Accepted | Spec features without endpoints are proposed in the related module's plan | User, 2026-12-29 |

040: the user states they have legal permission to store these records (2026-12-29). Purpose:
residents' safety, so that past visitors (for example last month's) can be checked after a
crime. M11 plan: propose keeping the last month in the main database and older records in the
archive, with access limited and audited.

| 042 | Accepted | One ledger per fund (not double-entry); funds never negative; one person may transfer; residents see totals in M09 | User, 2026-12-29 |
| 043 | Built in M06 | Money is sent and returned as strings; a society's currency is fixed once its ledger has entries | No floats; amounts carry no currency |

| ID | Status | Decision | Why |
|---|---|---|---|
| 044 | Built in M07 | Bills do not touch the ledger; only money received does. Offline payments are recorded in M07; paying above the due amount is refused | User, 2026-12-29 |
| 045 | Built in M07 | Bills by relation: owner all, tenant from the move-in month, family with `can_pay_bills` as their sponsor, nobody after moving out | User, 2026-12-29 |
| 046 | Built in M07 | Late fees are recomputed from dates and payments, on unpaid charges only; a fee already paid or waived is never taken back | Safe to rerun; corrects late data entry |
| 047 | Built in M07 | PDFs use `reportlab` and print the currency code | User, 2026-12-29 |
| 048 | Built in M07 | Society, fund and bill locks are `FOR NO KEY UPDATE` | Generation and payments would otherwise deadlock through foreign keys |

| ID | Status | Decision | Why |
|---|---|---|---|
| 049 | Accepted | Online payment is optional and always for the full due; cash is the main way residents pay and stays as built | User, 2026-12-29 |
| 050 | Accepted | Money that no longer fits its bill is held as unapplied, outside the ledger, until staff refund it; the Razorpay fee is recorded and booked in M09 | User, 2026-12-29 |
| 051 | Accepted | Only RWP enters a society's Razorpay keys; secrets are encrypted with a key from the environment | User, 2026-12-29 |
| 052 | Built in M08 | A refund leaves the fund when requested and returns if it fails; the webhook address carries a per-society reference | Money cannot be spent twice; secret found without trusting the body |

| ID | Status | Decision | Why |
|---|---|---|---|
| 053 | Accepted | Anyone holding `expense.approve` may approve, own expenses included; money leaves the fund at approval | User, 2026-12-29 |
| 054 | Accepted | Residents with a current flat see every approved expense with its bills, plus fund balances and monthly totals | User, 2026-12-29 |
| 055 | Built in M09 | An income correction posts the new entry, then a reversal dated like the old one; a cancel reverses with today's date | Monthly figures stay right; spent money cannot be withdrawn |
| 056 | Built in M09 | Gateway fee expenses are system entries with no user, booked at reconciliation and retried while the fund is short | Nobody typed them; a fund never goes negative |
| 057 | Built in M09 | Attachments open through a 5-minute signed link that rechecks access; type is decided by content | Private files without a storage service |

| ID | Status | Decision | Why |
|---|---|---|---|
| 058 | Accepted | Check-in needs a selfie; kept with no automatic delete; no face matching | User, 2026-12-29 (retention as planned) |
| 059 | Accepted | Shifts are single or repeated daily (at most 31 days); incidents are staff only; each guard signs in as themselves | User, 2026-12-29 |
| 060 | Built in M10 | Guards are staff records; attendance is the two times on a shift; activity is read from the audit log | No duplicate data |
| 061 | Built in M10 | `ws/guard-activity/` and pending visitors in handovers ship with M11 | They need the visitor dispatcher (ADR 011) |

| ID | Status | Decision | Why |
|---|---|---|---|
| 062 | Accepted | Only a resident of the flat approves a visitor or material: no guard or admin override | User, 2026-12-29 |
| 063 | Accepted | Regular visitors use a repeating pass (at most a year); no OCR provider yet | User, 2026-12-29 |
| 064 | Built in M11 | Once a visit is answered only the gate can be changed; a pass dies when its maker can no longer approve | The approval was for that person |
| 065 | Built in M11 | Sockets authenticate in the first message, only push, and recheck access on every event | No token in addresses; access ends at once |
| 066 | Built in M11 | A push device is tied to its sign-in session | Signing out stops push |

| ID | Status | Decision | Why |
|---|---|---|---|
| 067 | Built in M11 | One `archived_records` table in a second database, moved after 30 days; residents lose sight of records then; only `visitor.manage` searches | ADR 040 |
| 068 | Replaced by 069 | Deliveries and vehicles without a linked visit need no approval; material movement needs a resident's | The approved plan; change if the user wants |
| 069 | Built in M11 | Deliveries and vehicles need a resident's approval; a resident's registered vehicle is approved on arrival while they still answer for the flat; the archive runs at 02:00 India time; a guard may hold a delivery at the gate without approval | User, 2026-12-29 |
| 070 | Built in M12 | Each society keeps its own provider list; a provider's phone is their sign-in and the role follows the active record | User, 2026-12-29 |
| 071 | Accepted | Bookings go straight to the provider; a provider invoice creates a draft expense | User, 2026-12-29 |
| 072 | Built in M12 | A provider may decline an accepted booking; an invoice gets a new expense only after the old one is cancelled | So a provider can back out, and a rejected expense (still editable) cannot be duplicated |
| 073 | Built in M13 | All staff with a phone sign in; the `staff` role reaches only assigned work | User, 2026-12-29 |
| 074 | Built in M13 | An assignee's "finished" goes to in review for an admin; an admin's own completes; reopen at any time; all residents see common-area complaints without names | User, 2026-12-29 |

| ID | Status | Decision | Why |
|---|---|---|---|
| 075 | Built in M13 | A work order above the society's `work_approval_limit`, or any order when no limit is set, needs `work.approve`; the creator may approve; raising above the approved amount asks again | User, 2026-12-29 |
| 076 | Built in M13 | A work order moves no money: its expenses are drafts that follow the M09 approval, and "spent" counts approved ones | One money path |
| 077 | Built in M13 | Whoever does the work sees the job, not the budget, expenses or account of who approved | The society's figures are not the worker's business |
| 078 | Built in M13 | Work order changes are sent on `ws/complaints/` to the society's admin group | The plan gave M13 one socket; residents are not in that group |

| ID | Status | Decision | Why |
|---|---|---|---|
| 079 | Accepted, OTP part replaced by 118 | Each society sends from its own accounts; OTP uses the person's society account, else RWP's. Emergency and visitor approval messages cannot be turned off; admins and guards raise emergencies; each society sets its reminder days | User, 2026-12-29 |
| 080 | Built in M14 | `publish` stores the inbox entry and a delivery per channel; a delivery is claimed (`sending`) before it is sent, swept every 5 minutes, tried 4 times in all, and dropped after a day | No lost or double sends |
| 081 | Built in M14 | A society's mail server must resolve to public addresses and use port 25, 465, 587 or 2525; a saved password is not reused for a changed server | A typed host must not reach our network or leak the password |
| 082 | Built in M14 | Bulk bill and reminder messages wait for the sweep | One broker call per bill would stall a large run when the broker is down |

| ID | Status | Decision | Why |
|---|---|---|---|
| 083 | Built in M14 | SMS and WhatsApp providers are a class named by `SMS_SENDER` / `WHATSAPP_SENDER`; none is chosen, so both record "skipped" | Provider not decided |
| 084 | Built in M14 | An emergency goes by every channel, except WhatsApp to people who never opted in | WhatsApp requires opt-in |
| 085 | Built in M14 | Broadcasts and emergencies fail loudly if they cannot be stored, unlike other notifications | Their whole point is to reach people |
| 086 | Built in M14 | OTP send failures are logged by type and not reported to the caller | An error would reveal which accounts exist |

| ID | Status | Decision | Why |
|---|---|---|---|
| 087 | Accepted | Polls: one vote per flat, admin picks owners or residents; secret, results live. Events take one reply per flat. Owner and tenant both see every post and poll; no owners-only posts | User, 2026-12-29 |
| 088 | Built in M15 | One `community_posts` table for announcements, notices and events; the kind comes from the path. Reading uses any current occupancy, not `viewer_occupancies`; replying needs living in the flat | A landlord elsewhere must see posts (user, 2026-12-29) |
| 089 | Built in M15 | A vote adds to a count on the option; the ballot holds only poll, flat and person | A votes table written with the ballot shares its transaction id, which would link voter and choice |
| ID | Status | Decision | Why |
|---|---|---|---|
| 090 | Accepted | Documents are society documents only, PDF/PNG/JPG up to 10 MB; admins upload (resident uploads undecided) | User, 2026-12-30 |
| ID | Status | Decision | Why |
|---|---|---|---|
| 091 | Accepted | Amenity fees are one-off bills to the flat; approval is set per amenity; owner and tenant may both book; parking is not charged | User, 2026-12-30 |
| 092 | Built in M17 | Booking writes lock the society, then the booking, then the bill; a resident sees a flat's bookings from the day they moved in; an admin's booking is approved at once | No double booking; a new occupant does not see earlier ones |
| 093 | Built in M17 | `parking/vehicles/` uses the gate's resident vehicles; an admin may change or remove one, never add one | Only a resident lets a vehicle in unasked (ADR 069) |
| ID | Status | Decision | Why |
|---|---|---|---|
| 094 | Accepted | Asset maintenance is a repeating schedule with reminders; staff may mark it done and record stock issued; items have a minimum with a low-stock alert | User, 2026-12-30 |
| 095 | Built in M18 | The `staff` role holds `asset.record`: assets without costs, open jobs, marking them done | User, 2026-12-30; the one thing staff open beyond assigned work |
| ID | Status | Decision | Why |
|---|---|---|---|
| 096 | Accepted | Reports show names, not phones; dashboards are not live; PDFs must render English, Hindi and Hinglish | User, 2026-12-30 |
| 097 | Accepted | PDFs use Noto Sans Devanagari with uharfbuzz; non-English table cells are paragraphs, because ReportLab misplaces Hindi vowel signs in plain cells | Checked by rendering, 2026-12-30 |
| 098 | Accepted | Society admins read their society's audit logs and their members' sign-ins; the app makes daily encrypted backups and keeps 30 | User, 2026-12-30 |
| 099 | Accepted | Backups are encrypted as they are written and include the uploads; restore is a command into empty targets, never an API | M20 plan, 2026-12-30 |
| 100 | Accepted | M21: full meetings with chosen invitees; directory of emergency numbers, staff, providers; staff attendance on and domestic workers off by default, per society; resident SOS to guards and admins | User, 2026-12-30 |

## Open questions (with the module that needs the answer)
1. Answered 2026-12-29: see 039.
2. M01/M14: SMS, WhatsApp and email providers?
3. M00: cloud storage provider and hosting target?
4. M11: OCR provider? Storage and retention answered 2026-12-29: see 040.
6. Features with no endpoints: answered 2026-12-29, see 041.

## ADR 101 — Directory and resident SOS (2026-12-30)
- The directory lists emergency numbers, current staff and active providers; never residents.
  Readers: current residents, guards, holders of `directory.manage`; anyone else gets 404.
- Emergency numbers are text (3 to 20 characters), because 100 and 108 are valid numbers.
- SOS needs a flat the caller lives in. It reaches holders of `notification.emergency` (guards and
  admins) and the others living in the flat; a landlord living elsewhere is not told.
- One SOS per flat per minute, counted from the audit log under a lock on the flat, so a cache
  outage cannot block a call for help. The note goes in the message, not in the audit log.

## ADR 102 — Staff attendance and domestic workers (2026-12-30)
- Two society settings: `staff_attendance` (default on), `domestic_workers` (default off). Off
  means the endpoints answer 409; records are kept and the attendance report still shows them.
- Guards are not marked here; their shifts are their attendance.
- One worker profile per phone in a society. A second flat adding that phone joins the existing
  profile and sees its stored name.
- A resident removes or blocks a worker for their own flat only; a society-wide block is the
  admin's. A blocked flat is not notified; entry is refused when every employing flat blocked.
- When nobody living in a flat remains, its worker links end, so the next household inherits
  nothing. A flat sees entries made since it took the worker on; the admin sees all.
- A worker's photo is added once by an employing flat or the admin; only the admin replaces it.
- Added beyond the plan: `attendance/staff/roster/` (the gate needs staff ids) and guards may
  list workers (they need to find one to check in).

## ADR 103 — Meetings (2026-12-30)
- Invitees are residents. "All residents" is taken as those current when it is saved; someone who
  moves in later is added by saving it again. An invited person who moves out loses access.
- Residents see the agenda, published minutes and files of meetings they were invited to, not the
  list of invitees. Draft minutes are for holders of `meeting.manage`.
- Published minutes are amended with a note, never edited; the meeting then cannot be changed or
  cancelled, and its files cannot be removed (files can still be added).
- Minutes are published only after the start time. Cancelling keeps the record.
- Notices: invitation, change, cancellation, published or amended minutes, and one reminder within
  24 hours. A meeting called or moved inside that day gets no extra reminder. The message carries
  title, time and place, not the agenda.

## ADR 104 — Society common chat (2026-12-30)
- One room per society, on by default (`common_chat`). Members are those currently living in or
  owning a flat there and holders of `chat.moderate`; guards, staff and providers are not.
- The sender's name and flat are stored with the message; no account ids or phones are sent out,
  and an admin mutes a person by pointing at one of their messages.
- Messages go over HTTP; the socket carries only ids, and clients fetch with `after_id`.
- A push for every message, sent by its own task to devices: no inbox entry or delivery row, so it
  is not retried. A lost queue loses the alert, not the message.
- Removed text and photos are hidden from residents and kept for admins; the audit log records who
  removed, not the words.
- A new member sees the earlier history. 20 messages a minute per person.

## ADR 105 — Sign-in limits and code delivery (2026-12-30)
- Password attempts: 10 an hour per number and address, 50 per number from all addresses. Code and
  reset requests have their own counter, so wrong passwords never block them (user's choice).
- Registration codes: 200 an hour across the platform (`OTP_MAX_REGISTRATIONS_PER_HOUR`), known
  numbers included so a full cap shows nothing. Sign-in codes are not counted (user's choice).
- Codes are sent from a thread pool after the reply, not through Celery, so no code is written to the
  broker. A restart drops unsent codes; the user asks again. A real sender needs its own timeout.
- Passwords are NFC normalised. `+91 0…` is refused.

## ADR 106 — Safety checks on societies, settings and admins (2026-12-30)
- A new or reactivated society admin is messaged through the OTP sender, after the reply.
- Deactivating a society with unpaid or part-paid bills, online payments started in the last day,
  payments to refund or pending refunds, and removing its last society admin, need `confirm=true`.
- Currencies are ISO 4217 codes with a minor unit, fund codes left out (`currencies.py`).
- `reset` in a settings save stops storing those keys. `null` was not used: for
  `work_approval_limit` it already means "every work order".
- A society name is unique per city within the organization, checked under the organization lock;
  no database constraint, so older duplicates stay.
- Society, organization and settings saves may send the `updatedAt` they loaded as `updated_at`;
  a mismatch is 409. Optional, so a client that does not send it can still overwrite.

## ADR 107 — Role changes are limited and confirmed (2026-12-30, user approved)
- Permissions can be changed only on `society_admin` and custom roles. The other built-in roles
  are shared by every society, so one change would widen access everywhere.
- Removing any permission from `society_admin` is 409 without `confirm=true`.
- Role saves may send `updated_at` (PATCH and permissions); a mismatch is 409. Optional.
- The new-admin message names the role instead of saying "administrator".

## ADR 108 — Unit import and flat safety (2026-12-30, user approved)
- The importer reads row by row, ignores the sheet's declared size and stops past Excel's row limit.
- It refuses date, time, true/false, error and fraction cells, date- or number-like flat numbers
  (`12-Jan`, `101.0`) and any `?` in names, numbers or types.
- Building and wing names and flat numbers are stored NFKC-normalised without invisible
  characters; Hindi joiners stay. Look-alikes across alphabets and spacing stay distinct.
- A flat with a parking allocation cannot be deactivated; with unpaid bills it needs `confirm=true`.
- The daily job tells holders of `maintenance.manage` which flats had no area, once a month.

## ADR 109 — Resident, account and staff safeguards (2026-12-30, user approved)
- A resident may cause 10 messages a day (counted from the audit log), sent after the reply.
- Society staff see names and contacts as their society typed them; RWP sees the account.
- Deactivating staff, a provider or a society's only admin needs `confirm=true` and ends those
  records; so does leaving a flat with unpaid bills (warn, not block).
- A person added the same day they move in sees only records made after they were added.
- The admin corrects `lives_here` and `start_date` per flat; no one else.
- Removal closes an open shift and notifies holders of the complaint or work permissions.

## ADR 110 — Fund safeguards (2026-12-30, user approved)
- A fund is not deactivated while unpaid bills, active plans or fee-charging amenities use it
  (refused, no `confirm`: money would get stuck). The society is locked, then the fund.
- Money out dated by a person (transfer, expense approval, ledger reversal) needs the fund to have
  held it from that date until now (`ledger.require_held`). Automatic corrections, refunds and
  gateway fees are not checked, so real payments and fixes are always recorded.
- An opening balance comes before any other live entry. A fund that already took money cannot get
  one; reverse the entries first where the type allows it.
- Fund names use `LabelField`.

## ADR 111 — Billing safeguards (2026-12-30, user approved)
- Dates are bounded: due 2000 to one year ahead, month from 2000, payment from 31 days before the
  earlier of the bill's month and issue date.
- One-off bills from the API carry an `Idempotency-Key`; bills raised by other modules do not.
- A payment matching a live one (amount, date, method, reference) needs `confirm=true`.
- Reversals notify (`payment_reversed`) and check `require_held`; a reversed payment's key is 409.
- `bills/cancel-month/` needs `maintenance.adjust` and never cancels a bill holding money.
- Generation re-creates cancelled bills only when asked. This replaces the M07 rule that manual
  generation always did.

## ADR 112 — Online payment safeguards (2026-12-30, user approved)
- Before a new order, money taken on the bill's open orders is recorded. Another resident's order
  from the last 30 minutes needs `confirm=true`. Two orders can still both be paid after a
  confirm or after 30 minutes; the second is held as unapplied.
- A refund made in Razorpay's dashboard is recorded by its id, checked with Razorpay, and takes
  money from the fund like any refund.
- Saving keys asks Razorpay to accept them. Risky saves need one `confirm=true` that covers every
  warning shown.
- Held money and refunds notify the payer and `payment.view` holders (`payments/notices.py`).
- The account records when a webhook was last accepted and last refused. Anyone who knows the
  address can set the refused time, so it is a hint, not proof of a wrong secret.

## ADR 113 — Income, expense and upload safeguards (2026-12-30, user approved)
- Correcting income checks the fund's history (`ledger.require_history`).
- Money entered by date uses `ledger.book_date`: not ahead, not before 2000, not before the fund's
  opening balance. A society that dates its opening balance today cannot enter older records.
- Expenses from the API carry an `Idempotency-Key`; those raised by other modules do not.
- "The same" is amount, vendor and reference; without a reference also date and description.
  For income: amount, source, payer and reference; without a reference also date and method.
- Gateway fee expenses are never cancelled.
- Submitted expenses keep their files and hold their fund open.
- `common/files.safe_name` ends every upload and download name with the detected type.
- A row lock does not join a row that the same edit replaces (income and its ledger entry).

## ADR 114 — Guard duty safeguards (2026-12-30, user approved)
- Leaving a job signs the account out when it has no other active role; a guard sees only the
  shifts of a current job.
- An ended shift cannot be moved. The guard may check out up to 4 hours after the end; later an
  admin records the time with a reason.
- A time without a zone (shift correction, incident) is the society's wall clock.
- An incident may be 5 minutes ahead (stored as now) and at most 30 days before its report.
- `POST incidents/` honours an optional `Idempotency-Key` per reporter; without `security.manage`,
  20 reports an hour.
- An admin hides an incident photo with a reason (`.../photos/{id}/hide/`); the file is kept.
- A handover is written within 12 hours of the shift; the dashboard shows the newest one.
- Gate names use `units/labels.LabelField`; shifts are planned at most a year ahead.

## ADR 115 — Gate record safeguards (2026-12-30, user approved)
- A visit, delivery, vehicle entry or material request lapses 12 hours after registration unless
  it has already happened (`visitors/expiry.py`). Status is kept; rows carry `expired`. Resident
  vehicle registrations do not lapse.
- Visits and deliveries inside for 24 hours are checked out automatically and marked
  (`visitors/closing.py`; hourly task, and before the archive job).
- The gate may cancel a delivery, vehicle or movement that has not happened; goods are recorded
  as moved in a step of their own.
- The four registrations honour `Idempotency-Key`. A phone already waiting or inside needs
  `confirm=true`; three rejections of one visitor by a flat stop registration for an hour.
- A pass is checked again at entry; cancelling before entry returns a one-time code. Whoever may
  approve for a flat sees every pass of it that still admits.
- Parcel receipt names a collector; the confirming account is shown to staff only.
- `visitor.manage` hides a visitor photo or document; the file is kept and not archived as visible.
- A list date on a stored moment means the society's day (default timezone across societies).
- A missing archive table answers 503 and fails `/health/`; a missing file answers 404.

## ADR 116 — Service provider safeguards (2026-12-30, user approved)
- A booking shows the name and contact its own society typed. A provider sees them only while the
  booking is open or completed.
- Preferred times without a zone are the society's; at most one year ahead.
- A request lapses at its preferred time, or after 7 days without one (accept refused; hourly task).
  Move-out and provider deactivation cancel open bookings and tell the other side.
- Bookings honour `Idempotency-Key`. Payment records are corrected with `confirm=true`, audited.
- A provider cannot review their own work. A repeated business name needs `confirm=true`.
- Invoice numbers are compared without case, spaces, dashes or hidden characters. No invoice for
  a resident's own, cancelled or declined booking.
- An expense made from an invoice keeps its amount; cancelling it reopens the invoice.
- Hiding a review needs a reason, can be undone, and the hidden count is shown.

## ADR 117 — Complaint and work order safeguards (2026-12-30, user approved)

- A society shows the name it typed (`common/names.known_as`); `Membership.entered_name` holds an
  admin's. With nothing typed and the account known elsewhere, it shows "Society admin".
- A worker sees the raiser's phone only while the complaint is open.
- Admins hide a complaint from neighbours (`hide`, `unhide`); files are removed by marking them.
- Leaving or removal also covers jobs in review; sending one back then returns it to the admin.
- A complaint goes to review when its last running order ends; closing one marks its orders.
- Rejecting a budget increase keeps the approved budget. Orders on one complaint count together
  against the limit.
- Expenses stop at the approved budget; a `work.approve` holder may pass it with `confirm=true`.
- Cancelling started work needs `reason`; its cost can still be recorded.
- `Idempotency-Key` is optional on complaints, orders and order expenses. A resident raises at most
  `COMPLAINT_MAX_PER_DAY` (20) complaints in 24 hours.
- A daily task chases complaints in review for over a day and overdue orders.

## ADR 118 — Notification and broadcast safeguards (2026-12-30, user approved)
- Sign-in codes go from RWP's account only. A society's mail server is its admin's to run, so a
  code sent through it could be read there. This replaces that part of ADR 079; a society's
  `otp_template_id` is now unused.
- Guards are told of emergencies, and senders are named as the society typed them.
- A repeat emergency within 2 minutes needs `confirm=true`; 20 broadcasts a society a day
  (`BROADCAST_MAX_PER_DAY`).
- A sent message can be withdrawn with a reason; a guard only their own alarm.
- Emergencies take their sender's lock, not the society's, and go to the `urgent` queue. A worker
  started without `-Q` takes it too; a second worker with `-Q urgent` is recommended.
- Accounts have a test send, and admins are told once a day when sending fails.
- Templates name a known event and only its placeholders. Devices are removed at sign-out.
- Mail connects to the address that was checked, with TLS still verifying the host name.

## ADR 119 — Community safeguards (2026-12-31, user approved)
- Typed times are limited to 2000 to 2100: a year-1 time saved as a date the database could not
  read back. A time without a zone is the society's clock; a stated zone is kept.
- Removing or cancelling a post, or changing its wings, stops unsent messages; entries are hidden
  from those who can no longer see it. Unsent messages take the corrected words.
- A moved event or a changed place is announced. A finished event keeps its time and place and
  cannot be cancelled.
- Edits show `editedAt`; other edits are announced only with `notify=true`. This replaces "edits
  do not notify again" in the M15 plan.
- Optional `Idempotency-Key` on posts and polls.
- A mistaken poll is withdrawn with a reason; closing early takes a reason and is announced.
- A poll needs 3 flats that may vote, and counts stay hidden until 3 have voted. This limits the
  live results the M15 plan accepted.

## ADR 120 — Document safeguards (2026-12-31, user approved)
- Hiding, archiving or redirecting a document stops unsent messages and hides the inbox entry.
- `admins_only` is required on upload: a misspelt field must not publish to everyone.
- A resident sees a category only when it holds a document they can see.
- A new version names the old one (`replaces_id`), which is archived in the same step. An
  archived document can be restored. Nothing is deleted.
- Edits are announced only with `notify=true`; optional `Idempotency-Key` on upload.

## ADR 121 — Booking and parking safeguards (2026-12-31, user approved)
- A plate needs letters or digits. One plate belongs to one flat of a society (same account excepted).
- A flat holds `per_flat_limit` (default 2) upcoming bookings per amenity and never two at one
  time; a manager booking for a flat is held only to the second rule.
- A person's stay ending cancels their upcoming bookings for that flat.
- A cancelled booking's unpaid bill is cancelled. With money on it, the unpaid part is written off
  as a correction and admins are asked to refund, then cancel the bill. No automatic refund.
- An amenity change that strands upcoming bookings needs `confirm=true`; they stay unless cancelled.
- Fund and charge category are copied onto the booking with the fee.
- A bike goes on a bike slot and nothing else does; a vehicle holds one slot.

## ADR 122 — Asset and stock safeguards (2026-12-31, user approved)
- Staff mark only jobs due within 30 days, dated at most 7 days back; admins are told and may
  reopen. Reopening cancels the job that followed, unless that one is already done.
- Cancelling one turn of a repeating job keeps the series; `stop_series=true` ends it.
- Disposing of an asset cancels its open jobs after `confirm=true`.
- One asset in use per serial number, or per name and place without one; one open job per title.
- Stock-in and stock-out require an `Idempotency-Key`. A count is a separate admin adjustment
  with a reason. An item's unit is fixed once stock has moved.
- Overdue jobs are reminded weekly.

## ADR 123 — Dashboard and report limits (2026-12-31, user approved)
- A PDF table cell of typed text is one run, cut to what its column holds (`common/pdf.fitted`), in
  reports and bills; stored text, CSV and Excel keep all of it.
- Report dates are between 2000 and 2100.
- The occupancy report takes a `building_id`, and says "As on" today instead of a period.
- RWP reads a deactivated society's dashboards and reports. It is counted as inactive and left out
  of totals and summaries; the consolidated report keeps its row, marked inactive.
- 10 report files a minute per user, counted with an atomic `incr`. This bounds the rate, not how
  many are built at once.
- `lives_here` is required when adding, assigning or inviting an owner; clients must send it.
- RWP rows say their timezone and date or period; files say who exported them and when.

## ADR 124 — Log and backup visibility (2026-12-31, user approved)
- In logs a society reads the name it typed for a person; RWP reads the account's name.
- A rename or deactivation is recorded once in each of the caller's societies the person belongs
  to, each with only that society's old name.
- Log dates are between 2000 and 2100, read in the society's timezone when one society is read.
- Backup problems show on RWP's dashboard, because a stopped scheduler cannot send anything.
- A stopped run's complete set is kept and marked completed (a restored database shows the run it
  came from as unfinished); a partial set is removed.
- A wrong sign-in code is recorded as `login_failed`, once per counted try.

## ADR 125 — Directory, attendance and meeting safeguards (2026-12-31, user approved)
- A worker's phone number joins a flat to a profile only when the typed name matches the stored
  one. A refusal shows nothing about the worker.
- Worker photos and meeting pictures are redrawn with Pillow (now pinned), dropping hidden data.
  Unreadable pictures and those over 50 megapixels are refused.
- A forgotten check-out is closed with a given time between entry and now, also with the feature
  off. A mistaken staff mark is cancelled, never deleted; only an admin corrects times.
- Only an admin edits a worker's name or kind, or removes a photo. A phone is not edited.
- A started meeting's title, agenda, place and times are fixed. Invitees may still change, unannounced.
- New residents join coming meetings that are for all residents.
- An SOS is always accepted; the reply says when no guard account was reached.

## ADR 126 — Common chat safeguards (2026-12-31, user approved)
- Chat shows people by the name the society typed (ADR 035), on messages, reports and mutes.
- Chat photos are redrawn like other kept pictures (ADR 125).
- `after_id` replies list, in `removedIds`, up to 500 earlier messages removed since that one.
- A message's first report puts one alert, without its text, in each admin's inbox.
- A person may report 10 messages an hour in a society.
- `Idempotency-Key` on sending is optional; the same key with other content is 409.
- Unread starts when the person first opens the room.
- A switched-off room stays open to its admins for reading and moderating, not for sending.
- Chat pushes have their own `chat` queue. A worker started without `-Q` takes it; production
  should run one worker for `-Q chat` and another for `-Q celery,urgent`.
