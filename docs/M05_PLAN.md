# M05 Residents, family, staff, invitations: Plan (2026-12-29)

Status: **approved** (2026-12-29). Both parts built. As in M04, two M03 test
expectations gained the society admin's new default permissions.

## 1. Requirement
A society records who owns, rents and lives in each flat, lets residents add their family,
keeps its staff list, and invites people to join. This gives residents their first access.

## 2. What exists
Flats (M04), one account per phone or email, OTP sign-in, `memberships` with the seeded roles
`owner`, `tenant`, `family_member`, `guard`. Profile updates cannot change phone or email.
Residents and staff have no tables. `societies/{id}/staff/` was moved here from M02.

## 3. PMS reference (`PMS_extracted/PMS/pms_apps/`)
It has one profile table per job role (`hr`, `supervisor`, `owner`, ...) and rental
assignments linked to sales leads. It has no family members or invitations. Nothing is copied.

## 4. Who is who
- **Resident:** one person in one society.
- **Occupancy:** that resident's link to one flat as `owner`, `tenant` or `family`, with a start
  and end date. An empty end date means current. Ended rows are the flat's history.
- **Family:** belongs to an owner who lives there, or to a tenant, and ends when that link ends.
- **Staff:** a person the society employs. Only guards get a sign-in role.

## 5. Database
| Table | Fields |
|---|---|
| `residents` | user, emergency contact name and phone; one per user and society |
| `occupancies` | resident, flat, relation, lives_here, start_date, end_date, sponsor (family only), can_approve_visitors, can_pay_bills |
| `staff` | user (guards only), name, phone, staff_type (`guard`, `housekeeping`, `maintenance`, `other`), joined_on, left_on |
| `invitations` | phone or email, name, kind (resident, family, staff), flat or staff details, invited_by, status, expires_at |

All carry organization, society and timestamps. The database allows one current occupancy per
resident and flat, and one pending invitation per identifier, society and target.

## 6. Endpoints (`/api/v1/`)
| Endpoint | Who |
|---|---|
| `GET users/`, `users/{id}/` | `user.view`: society admins see their own society's people, RWP everyone |
| `PATCH users/{id}/` (name only) | `user.edit`, same reach |
| `POST users/`, `DELETE users/{id}/` (create, deactivate) | RWP (`user.manage`) |
| `users/residents/`, `{id}/` | `resident.view` to read, `resident.manage` to change |
| `POST users/residents/{id}/assign-flat/`, `transfer-flat/` | `resident.manage` |
| `GET, POST users/residents/{id}/family-members/`; `PATCH, DELETE users/family-members/{id}/` | `resident.manage`, or the owner or tenant for their own family |
| `users/staff/`, `{id}/`; `GET, POST societies/{id}/staff/` | `staff.view`, `staff.manage` |
| `users/invitations/`, `{id}/resend/`, `{id}/revoke/` | `resident.manage` or `staff.manage`, by kind; residents for their own family |
| `GET users/my-invitations/`, `POST users/invitations/{id}/accept/` (not in the spec) | The invited, signed-in person |
| `GET units/flats/{id}/residents/` | `resident.view`, or a current resident of that flat (names and relation only) |
| `GET units/flats/{id}/history/`, `GET units/occupancy-summary/` | `resident.view` |
| `GET units/flats/`, `units/flats/{id}/` | As in M04, and residents see their own flats only |

New permissions: `resident.view`, `resident.manage`, `staff.view`, `staff.manage` (society
level, default society admin), `user.view`, `user.edit` (society level, default society admin)
and `user.manage` (organization level, RWP).

## 7. Rules
- **Direct registration** by an admin gives access at once. The person signs in by OTP.
- **Invitation** gives nothing until accepted. It can be accepted only by an account that has
  verified the invited phone or email by OTP. It expires after 7 days; resend is rate limited.
- A society admin can correct the name of a person in their society, except an RWP admin.
  One account serves every society, so the new name shows in all of them.
- Nobody can change another person's phone or email: whoever holds it can sign in as them.
- Roles follow occupancies: a resident holds `owner`, `tenant` or `family_member` only while a
  current occupancy needs it. Flat access always comes from the occupancy itself.
- Flats must be active. A flat with current occupants can no longer be deactivated (409).
- Several owners or tenants of one flat are allowed. Dates cannot be in the future.
- Transfer ends the old occupancy and starts the new one in one transaction; family moves too.
- Removing a resident ends their occupancies and their family's. Nothing is deleted.
- Flat status: **rented** if it has a current tenant, else **owner occupied** if an owner lives
  there, else **vacant**.
- Every write takes the society lock (M04) and is audited.
- `can_approve_visitors` and `can_pay_bills` are stored now and enforced by M11 and M08.

## 8. Not included
Vehicles (M17), documents (M16), shifts and attendance (M10), real SMS and email delivery
(messages go to the development console sender until a provider is chosen).

## 9. Files
New `backend/smly_apps/residents/` (residents, occupancies, invitations) and `staff/`, each
with the usual layers, migrations and tests. Modify: permission registry, a seed migration,
`units` (flat access and deactivation rule), `organizations` URLs, `smly` settings and URLs.
No new dependencies.

## 10. Tests
Each endpoint by role; another society's ids; a resident reaching another flat; family
removal cascading; role added and removed with occupancies; transfer; status counts;
invitation accept by the wrong account, unverified, expired, revoked and twice; parallel
assignment; earlier tests.

## 11. Delivery
Part A: residents, occupancies, family, flat views, occupancy summary.
Part B: staff, `users/`, invitations. Each part is tested and reported before the next.

Added after part A (user, 2026-12-29): `POST users/residents/{id}/leave-flat/` ends one of a
resident's flats, and residents see only the name and contact typed when someone was added.

Added in part B: RWP may reactivate an account (`PATCH is_active`); invitations are limited
to 5 sends each, 5 messages per identifier per day and 10 open ones per resident's flat.

Changed after part B (user, 2026-12-29): a society admin renames only accounts that belong to
their own society and no other; RWP renames any.

## 12. Answers (user, 2026-12-29)
1. Direct registration gives access at once; only invitations wait for acceptance.
2. Two family permissions: approve visitors and pay bills.
3. Society admins, not only RWP, may view and edit accounts of people in their society.
   Read as: view and name edit. Create and deactivate stay with RWP.
4. Build in two parts.
