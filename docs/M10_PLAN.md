# M10 Guards, gates, shifts and incidents: Plan (2026-12-29)

Status: approved and built 2026-12-29 (330 tests).

## 1. Requirement
A society lists its guards and gates, plans duty shifts, records when a guard starts and ends
duty, records incidents with photos, and passes open matters to the next shift.

## 2. What exists
Guards are staff records with `staff_type=guard` (M05). Hiring a guard creates the sign-in and
the guard role; leaving removes the role. The guard role holds only `unit.view`. M09 has the
upload check and signed download that incident photos need.

## 3. PMS reference
A search of PMS models found no gate, duty roster, attendance or incident records; a
supervisor has a free-text shift name. Nothing is copied.

## 4. Scope
In: guards, gates, shifts, attendance, incidents, activity log, handover, guard dashboard.
Out: visitors, deliveries, vehicles, material (M11); live updates on `ws/guard-activity/`
(M11, with the push and WebSocket dispatcher of ADR 011); reports (M19); attendance of
housekeeping and other staff; salary.

## 5. Database (all carry organization and society)
| Table | Fields |
|---|---|
| `gates` | name (unique per society), description, is_active |
| `guard_shifts` | staff (guard), gate, starts_at, ends_at, checked_in_at, check_in_photo (private), checked_out_at, cancelled_at, correction_reason, created_by |
| `incidents` | number, kind (suspicious, accident, security, other), title, description, place, gate, occurred_at, status (open, resolved), reported_by, resolution, resolved_by, resolved_at |
| `incident_photos` | incident, file (private), name, type, size, uploaded_by |
| `handover_reports` | shift, notes, open incidents at that moment, created_by, acknowledged_by, acknowledged_at |

No new table for guards (they are staff), attendance (it is the two times on a shift) or
activity (it is read from the audit log).

## 6. Endpoints (`/api/v1/security/`)
| Endpoint | Needs |
|---|---|
| `GET guards/`, `guards/{id}/` | `staff.view` |
| `POST guards/`, `PATCH/DELETE guards/{id}/` | `staff.manage` |
| `GET gates/` | `security.view` |
| `POST gates/`, `PATCH/DELETE gates/{id}/` | `security.manage` |
| `GET shifts/`, `shifts/{id}/`, `attendance/` | `security.view`; a guard sees their own |
| `POST shifts/`, `PATCH shifts/{id}/` | `security.manage` |
| `POST shifts/{id}/check-in/`, `check-out/` | `security.duty`, and it must be your shift |
| `GET shifts/{id}/photo/` * | `security.manage`, or your own shift |
| `GET incidents/`, `incidents/{id}/` | `security.view` |
| `POST incidents/`, `POST incidents/{id}/photos/` *, `GET .../photos/{photo}/` * | `security.view` |
| `PATCH incidents/{id}/`, `POST incidents/{id}/resolve/` | `security.manage` |
| `GET activity-logs/` | `security.manage` |
| `GET handover-reports/` | `security.view` |
| `POST handover-reports/`, `POST handover-reports/{id}/acknowledge/` * | `security.duty` |
| `GET dashboard/` | `security.view` |

\* not in the spec. Defaults: society admin gets `security.view` and `security.manage`; the
guard gets `security.view` and `security.duty`.

`guards/` is another door to the staff records, with the same rules as `users/staff/`.

## 7. Rules
- A shift has a start and an end time, read in the society's timezone. An end at or before the
  start means the next day. A shift is at most 24 hours.
- `POST shifts/` makes one shift, or with `repeat_until` the same timing every day up to that
  date (at most 31 days). If any day overlaps, none is created.
- A guard cannot have two shifts that overlap. Two guards may share a gate.
- Check-in is allowed from 30 minutes before the start until the end, once, and needs a selfie
  (JPG or PNG checked by content, at most 5 MB). Check-out needs a check-in, once, and no
  photo. The server sets both times.
- The selfie is private, opened by an expiring signed link, and kept with no automatic delete.
  The server cannot tell a live selfie from an old picture; the guard app must open the camera,
  and an admin checks by looking. No face matching.
- A time corrected by an admin has no selfie and shows as corrected.
- A missed check-in or check-out is corrected by `security.manage` through `PATCH`, with a
  reason. The old values stay in the audit log.
- A shift with a check-in cannot be moved to another guard or gate. `PATCH` with
  `cancelled: true` cancels a shift that has not started.
- Late, missed and on-duty are worked out when read; no scheduled task.
- When a guard leaves, their future shifts are cancelled, by either door.
- A gate with future shifts cannot be deactivated.
- A resolved incident cannot be edited. Photos: JPG or PNG checked by content, at most 5 MB
  and 5 per incident, private, signed link that expires.
- A handover belongs to your own checked-in shift and lists the incidents open at that moment.
  Another guard acknowledges it. Pending visitors are added in M11.
- The activity log shows guards' actions in the society: who, what, on what, when. It does not
  return stored old and new values.
- Every change is audited.

## 8. Files
New app `backend/smly_apps/security/`. Modify: `staff/employment.py` (cancel shifts on
leaving), move the upload check and signed link from `finance` to `common`, permissions, a
seed migration, settings, URLs. No new dependencies.

## 9. Failure cases and tests
Each endpoint by role and society; a guard of two societies; checking in to another guard's
shift; early, late and repeated check-in; two shifts created at once; night shift across
midnight; guard removed with future shifts; missing, wrong or oversized selfie; another guard's selfie; a repeat that overlaps on one day;
wrong or oversized incident photo; edit after resolve;
acknowledging your own handover.

## 10. Answers (user, 2026-12-29)
1. Shifts are created one at a time or repeated daily over several days.
2. Check-in needs a selfie.
3. Residents do not see incidents.
4. Each guard signs in as themselves.
