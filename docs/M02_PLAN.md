# M02 Organization, Societies and Society Admins: Plan (2026-12-28)

Status: **approved and built** (2026-12-28). Results: `project-control/IMPLEMENTATION_STATUS.md`.

## 1. Requirement
RWP, the only organization, manages its details and settings, creates and deactivates
societies, and appoints an independent admin to each. Society admins see and maintain their
own society only.

## 2. What exists
`Organization`, `Society`, `Membership` and seeded roles (no APIs); `has_role` scoping;
`create_rwp_admin`; OTP and password login; audit writer; list and mapper helpers.

## 3. PMS reference (`PMS_extracted/PMS/pms_apps/`)
`legal/` manager and employee slice (controller, view, model methods, list) and
`property/models/property.py` (`is_active` instead of delete). PMS has no tenancy, so access
rules come from M00.

## 4. One organization
- No `POST` or `DELETE organizations/`: there is nothing to create, and deactivating it would
  lock everyone out. List, retrieve and update only.
- `create_rwp_admin` refuses a second organization name.
- Tables keep their `organization` column, and isolation tests still use two.

## 5. Endpoints (`/api/v1/`)
| Endpoint | Access |
|---|---|
| `GET super-admin/organizations/`, `GET/PATCH …/{id}/` | RWP admin |
| `GET/PATCH super-admin/settings/` | RWP admin |
| `GET/POST super-admin/societies/`, `GET/PATCH/DELETE …/{id}/` | RWP admin |
| `GET/POST super-admin/admins/`, `GET/PATCH/DELETE …/{id}/` | RWP admin |
| `GET societies/` | Any member: own societies |
| `POST societies/`, `DELETE societies/{id}/` | RWP admin |
| `GET societies/{id}/` | Any member of it |
| `PATCH societies/{id}/` | RWP admin; its society admin for address and contacts |
| `GET/PATCH societies/{id}/settings/` | RWP admin; its society admin |

`super-admin/societies/` and `societies/` share one implementation. A society outside the
caller's reach is 404.

**Later:** dashboards, summaries, statistics and reports go to M19, when there is data to
report; `audit-logs/` to M20; `{society_id}/staff/` to M05.

## 6. Society admins
- `POST admins/` takes a society, a name, and a phone or email.
- An existing account gets the role; its name and password are not changed.
- A new account has no password. The person signs in by OTP or sets one with
  `forgot-password/`. Until a real OTP provider exists, this works only locally.
- `{id}` is the assignment (one person, one society), so a person may admin several.
- `DELETE` deactivates that assignment only, and takes effect on the next request.
  `PATCH` can reactivate it. The user edits their own name in their profile.

## 7. Database
| Table | Added |
|---|---|
| `organizations` | address, contact phone and email, `settings` (JSON) |
| `societies` | address, city, state, pincode, contact phone and email, `settings` (JSON) |

`settings` accepts only keys declared in code, each with a type. M02 declares `timezone`
(`Asia/Kolkata`) and `currency` (`INR`); later modules add their own.

## 8. Rules and failures
| Case | Result |
|---|---|
| Society code already used | 409 |
| Changing a society's code after creation | Not allowed |
| Deactivated society | Members lose access; data is kept; RWP still sees it and can reactivate |
| Admin already assigned there | 409 |
| Previously removed admin added again | The old assignment is reactivated |
| Deactivated user, or inactive society, when assigning | 400 |
| Unknown settings key or wrong type | 400 |

RWP queries filter by organization, not by the active-society scope, so that deactivated
societies remain visible to them. Create, update, deactivate, admin and settings changes are
audited with old and new values. Lists are paginated with sort and filter allowlists.

## 9. Files
In `backend/smly_apps/organizations/`: `urls/`, `controllers/`, `views/`, `serializers/`,
`dataclasses/`, `settings_registry.py`, `tests/`, one migration.
Modify: `smly/urls.py`, `access/models.py`, `create_rwp_admin`. No new dependencies.

## 10. Tests
Every endpoint with: no token, each wrong role, another society's id, another organization's
id. Plus each row in section 8, admin removal taking effect at once, a new admin signing in
by OTP, society admin limited to address and contacts, allowlists, and audit entries.

## 11. Questions (my proposal in brackets)
1. May a society admin edit their society's address and contacts, but not its name or
   status? [Yes.]
2. Are `timezone` and `currency` enough settings for now? [Yes; others arrive with their
   modules.]
