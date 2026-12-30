# M21 Directory, SOS, Attendance and Meetings: Plan (2026-12-30)

Status: approved. Part A built and committed 2026-12-30. Part B built and committed 2026-12-30. Part C built and committed 2026-12-30.

## 1. Requirement
Features named in the product context that have no endpoints in the spec: society directory,
emergency contacts, frequent visitors and domestic workers, staff attendance, meeting management,
and an emergency alert raised by residents. The endpoints below are new designs.

## 2. Already built, so not part of M21
- Resident service booking and the provider marketplace (M12): each society's own provider list,
  direct booking. Providers are added by the admin and sign in by phone; they do not self-register.
- Emergency alert by admins and guards (M14).
- Repeating visitor passes of up to a year (M11); guard shift check-in (M10).

## 3. Three parts, each reviewed and committed separately
### A. Directory, emergency contacts, resident SOS
| Endpoint (`api/v1/`) | Who |
|---|---|
| `directory/` | current residents, guards, admins of the society |
| `directory/emergency-contacts/` GET, POST; `{id}/` PATCH, DELETE | read as above; write: admin |
| `notifications/sos/` POST | a current resident, for their own flat |

- Directory: emergency numbers, society staff (name, work, phone), active providers (business,
  services, phone). Residents are not listed.
- SOS goes to the society's guards and admins and the other members of that flat, with the flat
  number. One per flat per minute.

### B. Attendance and domestic workers
| Endpoint | Who |
|---|---|
| `attendance/staff/` mark in, mark out, list | guard, admin |
| `attendance/workers/` add, list, remove, block | resident (own flat), admin |
| `attendance/workers/{id}/check-in/`, `check-out/` | guard |
| `attendance/workers/{id}/history/` | the flats that employ the worker, admin |

- Two society settings an admin switches on or off: `staff_attendance` (on by default) and
  `domestic_workers` (off by default). Switched off, the endpoints refuse and history is kept.
- A worker has one profile per society (name, phone, photo, kind of work) and may serve several
  flats. Entry needs no approval each time; the flats get a notification.
- A blocked worker cannot be checked in. A worker with no flat left cannot be checked in.
- The staff attendance report (M19) gains these entries; guards keep using their shifts.

### C. Meetings
| Endpoint | Who |
|---|---|
| `meetings/` GET, POST; `{id}/` GET, PATCH, DELETE | admin writes; invited people read |
| `meetings/{id}/minutes/` PUT, publish | admin |
| `meetings/{id}/files/` | admin adds; invited people download |

- The admin chooses the invited people, or all current residents, for each meeting.
- Agenda and minutes are seen only by those invited and by admins. Reminder before the meeting;
  notice on change, cancellation and published minutes. Published minutes are not edited, only
  amended with a note.

## 4. Database
New tables: `emergency_contacts`, `staff_attendance`, `domestic_workers`, `worker_flats`,
`worker_entries`, `meetings`, `meeting_invitees`, `meeting_files`. All society scoped.

## 5. Permissions
New: `directory.manage`, `attendance.manage`, `attendance.record`, `meeting.manage`.

## 6. Tests
Another society 404; wrong role refused; toggle off refuses; blocked worker; double check-in;
SOS from a flat the caller does not live in; SOS limit; uninvited person cannot read a meeting.

## 7. Out
Resident-to-resident directory, biometric or face attendance, salary and payments to workers,
police verification, video meetings, voting in meetings (polls exist).

## 8. Answers (user, 2026-12-30)
1. Meetings are built in full; the admin chooses who is invited each time.
2. The directory shows emergency numbers, staff and providers.
3. Worker profiles and gate entry are optional per society; staff attendance is the default.
4. Residents can raise an SOS to guards and admins.
5. Residents and admins add workers; no approval at each entry, only a notification.
