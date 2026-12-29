# M11 Visitors and gate operations: Plan (2026-12-29)

Status: approved and built 2026-12-29 (part A 351 tests, part B 367 after section 11).

## 1. Requirement
A guard records who comes to a flat, the residents approve or reject, entry and exit times are
kept, and residents can invite visitors in advance. The gate also records deliveries, vehicles
and material going in or out.

## 2. What exists
Flats and occupancies with the family flag `can_approve_visitors` (ADR 031). Guards, gates,
shifts and handovers (M10). Private uploads and signed links (`common/files.py`). Celery is set
up but a worker has never been run. No Channels or Firebase code yet.

## 3. PMS reference
PMS has reception employee and manager tables only; no visitor, delivery or gate-pass records.
Nothing is copied.

## 4. Two parts, each reviewed and committed separately
- **A:** visitors, invitations, photos, push and WebSocket, pending visitors in handovers.
- **B:** deliveries, vehicles, material movement, archive database, OCR.

Out: SMS, WhatsApp, email and notification preferences (M14); emergency contacts (M15);
emergency broadcast (M14); reports and exports (M19).

## 5. Database (all carry organization and society unless said)
| Table | Part | Fields |
|---|---|---|
| `visits` | A | flat, gate, name, phone, purpose, people, status, invitation, registered_by, decided_by, decided_at, checked_in_at, checked_out_at, photo |
| `visit_documents` | A | visit, file (private), type, size, uploaded_by |
| `invitations_to_visit` | A | flat, created_by, name, phone, valid_from, valid_until, single_use, code_hash, revoked_at, used_at |
| `devices` (no society) | A | user, push token, platform, last_seen_at |
| `deliveries` | B | flat, gate, company, person, phone, kind (food, courier, parcel), status, check-in and check-out times, received_by, received_at |
| `vehicle_entries` | B | flat, visit, plate, type, driver, photo (private), check-in and check-out times |
| `material_movements` | B | flat, direction (in, out), items, carrier, vehicle plate, status, approved_by, approved_at |
| `archived_*` in a second database | B | copies of old visits, deliveries and vehicle entries with names written out |

## 6. Endpoints
| Endpoint | Needs |
|---|---|
| `GET visitors/`, `{id}/`, `{id}/history/`, `active/` | `visitor.view`; residents their flat's |
| `POST visitors/`, `PATCH {id}/`, `upload-photo/`, `upload-document/`, `check-in/`, `check-out/`, `verify-code/`, `extract-details/` (B) | `visitor.register` |
| `GET my-visitors/`, `pending-approvals/`; `POST {id}/approve/`, `reject/` | a resident who may approve for that flat |
| `GET statistics/` | `visitor.manage` |
| `POST pre-approvals/`, `GET`, `{id}/revoke/` | a resident, for their own flat |
| photo and document links * | photo: gate staff and the flat; document: `visitor.manage` |
| `gate-operations/deliveries/...`, `vehicles/...` | view and register as above |
| `deliveries/{id}/confirm-received/` | a resident of the flat, or `visitor.register` |
| `material-movements/...`, `approve/`, `reject/` * | register: `visitor.register`; decide: a resident who may approve for that flat |
| `POST/DELETE notifications/devices/` * | any signed-in user |
| `ws/visitors/`, `ws/visitor-approvals/`, `ws/guard-activity/` | same access as the matching `GET` |

\* not in the spec. Defaults: guard gets `visitor.view` and `visitor.register`; society admin
gets `visitor.view` and `visitor.manage`.

## 7. Rules
- Status: pending, approved or rejected, then checked in, then checked out. Only an approved
  visit can be checked in. The server sets the times.
- Nobody but a resident approves: not the guard, not an admin. Without an answer the visit
  stays pending. A guard can cancel it through `PATCH` when the visitor leaves. A flat with no
  current resident cannot receive a recorded entry.
- A single-use invitation admits one visit. A repeating pass (maid, driver, tutor) admits any
  number between its two dates until revoked; each entry is its own visit, approved by the pass.
- Material movement is approved or rejected by a resident of the flat, like a visitor.
- `extract-details/` answers that OCR is not set up, until a provider is chosen.
- Who may approve: current occupants of the flat who live there (owner or tenant), and family
  members with `can_approve_visitors`. The first answer counts.
- A resident sees visits to their flat from their move-in date, and nothing after moving out.
- An invitation code is random, shown once and stored only as a keyed hash. The app may draw it
  as a QR code. Code checks are rate-limited.
- Visitor photos and ID documents are checked by content, private, and opened by expiring
  links. Every opening of an ID document is audited. No auto-delete (ADR 040).
- Archive: records older than 30 days move by a daily task to the second database. Only
  `visitor.manage` can search them, and each search is audited. A record is removed from the
  main database only after its copy is confirmed.
- Push and WebSocket messages carry an id and a short line; the app reads details over REST.
  A failed send never fails the request, and `pending-approvals/` works without either.
- WebSocket: the access token goes in the first message, not the address. Access is checked
  again when each event is sent. Approving is done over REST, not over the socket.
- Every change is audited.

## 8. Files and dependencies
New apps `visitors`, `gate_operations`, `notifications` (devices and sending only). Modify:
ASGI setup, settings, `security` (pending visitors in handovers, guard activity), permissions,
`local.py` (second database).

New packages: `channels` 4.3.2, `channels-redis` 4.3.0, `daphne` 4.2.3, `google-auth` (FCM
HTTP v1 sign-in).

Needed from you before real push works: a Firebase project and its service-account key, in the
environment, never in chat or git. Until then tests use a fake sender.

## 9. Failure cases and tests
Each endpoint by role, flat and society; approval by a non-resident, a family member without the
flag, and twice at once; check-in before approval; code reuse, expiry, revocation and guessing;
moved-out resident; wrong, oversized and disguised uploads; socket without or with a revoked
token; send failure; archive interrupted halfway.

## 10. Answers (user, 2026-12-29)
1. With no answer the visitor is not let in; there is no override.
2. Regular visitors use a repeating pass.
3. A resident of the flat approves material movement.
4. No OCR provider yet.

## 11. Changes after part B review (user, 2026-12-29)
1. A resident of the flat approves every delivery and vehicle before entry; no staff override.
2. A resident registers their own vehicle once; it then enters without asking. The
   registration stops counting when that resident no longer answers for the flat.
3. A visitor's vehicle takes the answer given to the visit.
4. The archive runs at night in India (20:30 UTC).
5. A guard can mark a delivery "left at gate" without approval (not a rejected one). Everyone
   living in the flat is told; an uncollected item is not archived.
