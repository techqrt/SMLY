# M03 Roles and Permissions: Plan (2026-12-28)

Status: **approved and built** (2026-12-28). Results: `project-control/IMPLEMENTATION_STATUS.md`.

## 1. Requirement
What each role may do is data, not code: RWP can create roles (for example treasurer), choose
their permissions and give them to people.

## 2. What exists
`roles` (7 seeded), `memberships`, scope built per request, and endpoints gated by role name
(`has_role`). No permission tables.

## 3. PMS reference (`PMS_extracted/PMS/pms_apps/`)
`common/models/permissions.py` (one table per module, one boolean each) and
`authentication/authentication.py` (permission decided from URL text). Neither is copied.

## 4. Endpoints (`/api/v1/`)
| Endpoint | Needs |
|---|---|
| `GET system/permissions/` | `role.view` |
| `GET system/roles/`, `GET system/roles/{id}/` | `role.view` |
| `POST system/roles/`, `PATCH/DELETE system/roles/{id}/` | `role.manage` |
| `POST system/roles/{id}/permissions/` (replaces the role's set) | `role.manage` |
| `GET auth/permissions/` | Signed in: own permissions per society |

`system/` audit logs, activity logs, settings and backup status stay in M20.

**Assigning a custom role:** the spec has no endpoint for it, so `POST super-admin/admins/`
gets an optional `role_id` (default: society admin) and its list shows the role. Without this
a custom role could not be given to anyone until M05.

## 5. Database
| Table | Fields |
|---|---|
| new `permissions` | code (unique), name, module, level |
| new `role_permissions` | role, permission (unique together) |
| `roles` | add organization (null for built-in roles), description |

Permission codes are declared in code and seeded by migration. Each later module adds its own.

## 6. Permissions for what exists today
| Code | Level | Default holder |
|---|---|---|
| `organization.view`, `organization.manage` | organization | RWP |
| `society.create`, `society.manage`, `society.deactivate` | organization | RWP |
| `admin.manage`, `role.view`, `role.manage` | organization | RWP |
| `society.update_contact` | society | Society admin |
| `society_settings.manage` | society | Society admin |

Reading one's own society stays open to any member.

## 7. Rules
- `has_permission(code)` limits the scope to societies where a role grants the code.
- The RWP super admin always holds everything and cannot be edited, so no lockout.
- A society role can never receive an organization permission.
- Built-in roles cannot be renamed or deactivated.
- A custom role still assigned to someone cannot be deactivated (409).
- Changes take effect on the next request and are audited.

## 8. Existing endpoints
M02 endpoints move from role names to permission codes. With default grants they behave the
same, so the M02 tests must pass unchanged. `super-admin/admins/` gains `role_id` and `role`.

## 9. Files
In `backend/smly_apps/access/`: `permission_registry.py`, `urls/`, `controllers/`, `views/`,
`serializers/`, `dataclasses/`, two migrations. Modify: `common/permissions.py`,
`common/tenancy.py`, the organizations controllers and admin view, `accounts` URLs,
`smly/urls.py`. No new dependencies.

## 10. Tests
Each endpoint by each role; a custom role granting and then losing a permission; no
cross-society carry-over; escalation attempts (society role with organization permission,
editing super admin); deactivation rules; registry matches the table; M02 tests unchanged.

## 11. Questions (my proposal in brackets)
1. Who manages roles and permissions? [RWP only, so nobody can raise their own access.]
2. May RWP change what the built-in society admin role can do? [Yes.]
3. Are custom roles shared by all societies, not made per society? [Yes.]
