# M20 Audit Logs, Settings and Backup: Plan (2026-12-30)

Status: part A approved and built 2026-12-30; part B waits for approval.

## 1. Requirement
Track financial changes, user actions, approvals and admin changes, and let them be read.
"Maintain automated database backups and recovery procedures." This is the last module.

## 2. What exists
- Audit entries are written from M00 onwards, append-only, with secrets redacted. Nothing reads them.
- Built already, so not part of M20: roles and permissions under `system/` (M01), sessions
  (`auth/sessions/`), organization settings (`super-admin/settings/`), society settings,
  `health/`, guard activity (`security/activity-logs/`).
- No backup of any kind.
- Sign-in entries (login, logout, failed login, password change, session revoked, profile
  change) carry no organization or society, because an account can belong to several.

## 3. PMS reference
No backup scripts or audit APIs to reuse were found. Nothing is copied.

## 4. Two parts, each reviewed and committed separately
- **A:** audit logs, activity logs, system settings.
- **B:** database backup, backup status, and a restore drill.

## 5. API
| Endpoint | Part | Who |
|---|---|---|
| `system/audit-logs/`, `{id}/` | A | RWP all; society admin their society |
| `super-admin/audit-logs/` | A | RWP, all societies |
| `system/activity-logs/` | A | RWP all; society admin their society's members |
| `system/settings/` GET, PATCH | A | RWP: the same organization settings as `super-admin/settings/`, not a second copy |
| `system/backup-status/` | B | RWP |

Audit and activity logs filter by date, action, person, record type and society, and are
paginated. There is no way to change or delete an entry.

## 6. Database
- A: indexes on `audit_logs` for organization, actor and action. No new table.
- B: one table, `backup_runs` (started, finished, result, size, file name, error type).

## 7. Rules
- A reader sees only their own societies. Another society's entry gives 404.
- Activity logs find people through their current membership, then read their sign-in entries.
  A society admin therefore sees all of a member's sign-ins, with IP address and device, even
  if that person also belongs to another society. Never another society's records or names.
- Old and new values are checked again for secrets before being returned. The build reviews
  every audit call for personal data that should not be stored.
- Audit entries are kept for good; nothing purges them.
- Backup covers the main and the archive database, using `pg_dump`. Files are encrypted, never
  downloadable through the API, and old ones are removed only after a newer one succeeds.
- A failed backup is recorded and RWP is told.
- Uploaded files (`private_media/`) are not in a database backup; they are copied with it.
- Restore is a written command-line procedure, never an API.

## 8. Files and dependencies
New: `smly_apps/system` (views over the audit log, backup command, daily task), one access
migration (`audit.view`), a restore guide. Modify: permission registry, `urls`, settings,
`.env.example`. No new package (`cryptography` is already there). The server needs `pg_dump`.

## 9. Failure cases and tests
Another society 404; resident and guard refused; filters and paging; no secret in any
response; entries cannot be changed; backup failure recorded and alerted; a restore into an
empty database gives the same row counts; schema.

## 10. Out
`ws/dashboard/` (dashboards refresh on open), audit-log export, point-in-time recovery,
choosing the hosting provider.

## 11. Answers (user, 2026-12-30)
1. Audit logs: RWP, and a society admin for their own society.
2. Sign-in history: RWP, and a society admin for people who belong to their society.
3. The app makes the backups, into an encrypted folder that is set in configuration.
4. Daily, and 30 copies are kept.

## 12. Spec features no module covers
Meeting management, emergency contacts, frequent visitors and a society directory are in the
context but have no endpoints in the spec, and M20 does not include them.
