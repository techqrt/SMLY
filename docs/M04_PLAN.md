# M04 Units (buildings, wings, floors, flats): Plan (2026-12-28)

Status: **approved and built** (2026-12-28). One change from section 11: two M03 test
expectations gained `unit.view` and `unit.manage`, the new default grants of the society admin.

## 1. Requirement
A society admin records the society's buildings, wings, floors and flats, by hand or from a
file. Each flat has a unique number. Later modules (residents, bills, visitors) attach to flats.

## 2. What exists
Societies, roles and permissions, `SocietyScopedModel` (organization and society on every row),
audit writer, list paging. No unit tables.

## 3. PMS reference (`PMS_extracted/PMS/pms_apps/property/`)
PMS has one rental `Property` table: block, building and floor are free text, the flat number
is an integer with no uniqueness rule, and there is no hierarchy or bulk import. Only the habit
of creating related rows in one transaction carries over.

## 4. Scope
Occupancy depends on residents, which the spec puts in M05. So M04 builds the structure and
the import. M05 builds the occupancy table together with `assign-flat`, and with it
`units/flats/{id}/residents/`, `units/flats/{id}/history/` and `units/occupancy-summary/`.

## 5. Endpoints (`/api/v1/units/`)
| Endpoint | Needs |
|---|---|
| `GET buildings/`, `wings/`, `floors/`, `flats/` and each `{id}/` | `unit.view` |
| `POST` on the four lists | `unit.manage` |
| `PATCH`, `DELETE` on each `{id}/` | `unit.manage` |
| `POST bulk-import/` | `unit.manage` |

`DELETE` deactivates. `PATCH` with `is_active: true` reactivates.
Lists filter by society, building, wing, floor and active state; flats are searched by number.

## 6. Database
| Table | Fields | Unique (ignoring case) |
|---|---|---|
| `buildings` | name | name per society |
| `wings` | building, name | name per building |
| `floors` | building, wing (optional), number, name (optional) | number per wing, or per building without wings |
| `flats` | building, wing (optional), floor, number, flat_type, area_sqft (optional) | number per wing, or per building without wings |

All four also carry organization, society, is_active and timestamps.
`number` of a floor is an integer (basement -1, ground 0); of a flat, text ("A-101", "12B").
`area_sqft` is a positive decimal, for per-area charges in M07.
A flat copies building and wing from its floor, so the database can enforce uniqueness.

## 7. Permissions
| Code | Level | Default holders |
|---|---|---|
| `unit.view` | society | Society admin, guard |
| `unit.manage` | society | Society admin |

RWP holds both. Custom roles can be given either. Owners and tenants get neither; M05 gives
them access to their own flat only.

## 8. Rules
- `society_id` is given only when creating a building (and on import). Wings, floors and flats
  take the society from their parent. A parent or object outside the caller's scope is 404.
- A record cannot be moved to another parent.
- A building has either wings or floors directly, never both.
- Nothing is created or reactivated under a deactivated parent.
- A record with active children cannot be deactivated (409).
- A deactivated flat keeps its number; reactivate it instead of creating it again.
- Duplicates are 409, including two requests at the same time (database constraint).
- Every change is audited; an import writes one entry with the counts.

## 9. Bulk import
CSV (UTF-8) or Excel `.xlsx` (first sheet), with a header row and one row per flat:
`building,wing,floor,flat_number,flat_type,area_sqft` (`wing`, `flat_type`, `area_sqft` may be blank).
- Missing buildings, wings and floors are created; existing ones are reused.
- All or nothing: any bad row means nothing is saved, and the response lists row numbers and reasons.
- A flat that already exists, or appears twice in the file, is a bad row.
- `dry_run=true` checks the file and returns the counts without saving.
- Limits: 5,000 rows and 1 MB, processed within the request.
- Excel: a whole number becomes text ("101", not "101.0"); formula cells are bad rows; `.xls`
  is refused. A number typed as a number loses leading zeros in Excel, so type "007" as text.
- Excel safety: an `.xlsx` is zipped XML, so the unzipped size is capped too, and `defusedxml`
  is installed to block XML expansion attacks.

## 10. Files
New `backend/smly_apps/units/`: models, `urls.py`, controllers, views, serializers,
dataclasses, the import parser, tests, a schema migration.
Modify: `access/permission_registry.py`, a seed migration in `access`, `smly/settings.py`,
`smly/urls.py`. New dependencies: `openpyxl==3.1.5` and `defusedxml==0.7.1` (`csv` is in the standard library).

## 11. Tests
Each endpoint by super admin, society admin, guard, a custom role and a user with no role;
another society's ids in the path, body and filters; duplicates and parallel creates; the
wing rule; deactivate and reactivate order; import success, dry run, bad rows leaving no data,
limits and wrong encoding; the same cases from `.xlsx`, formula cells and an oversized zip; audit entries; earlier tests unchanged.

## 12. Answers (user, 2026-12-28)
1. Residents, history and occupancy summary move to M05: yes.
2. Wings are optional: yes.
3. Import accepts CSV and Excel `.xlsx`.
4. Guards may see the flat list: yes.
