# M18 Assets and Inventory: Plan (2026-12-30)

Status: part A approved and built 2026-12-30 (474 tests). Part B not started. A
`{id}/maintenance/{entry}/cancel/` route was added for a job scheduled by mistake.

## 1. Requirement
Society admins keep a register of lifts, generators, pumps, CCTV and other assets with their
maintenance history, and track the stock of spare parts and consumables.

## 2. What exists
Work orders (M13) cover assigning a job to staff or a provider, its approval and its expenses.
Daily scheduled jobs and notifications exist (M14). There is no asset or inventory record.

## 3. PMS reference
PMS has no asset or inventory model (its `store_manager` is only a user profile). Nothing to
compare or copy.

## 4. Two parts, each reviewed and committed separately
- **A:** asset categories, assets, maintenance schedule and history.
- **B:** inventory items, stock in and out, transaction history.

Out: depreciation, barcodes, purchase orders and vendors, reports (M19).

## 5. Database
| Table | Part | Fields |
|---|---|---|
| `asset_categories` | A | society, name, active |
| `assets` | A | society, category, name, place, serial number, bought on, cost, warranty until, notes, active |
| `asset_maintenance` | A | asset, what, due on, repeats every N months, done on, done by (text), cost, note, work order |
| `inventory_items` | B | society, name, unit, quantity, minimum quantity, place, active |
| `inventory_transactions` | B | item, in or out, quantity, balance after, note, asset (optional), by, when |

## 6. API (under `api/v1/assets/`)
The endpoints of spec section 18, plus `{id}/maintenance/{entry}/done/` to record that a
scheduled job was carried out. `asset.view` reads and `asset.manage` writes, both society admin. Signed-in staff (the `staff`
role) get a new `asset.record` permission: read assets, their scheduled maintenance and items,
mark maintenance done, and record stock issued.

## 7. Rules
- A maintenance entry is scheduled with a due date, then marked done with its date, cost and
  note. One that repeats creates the next entry when marked done.
- An entry may name an existing work order, which carries the assignment, approval and money.
- Admins are reminded once when an entry falls due.
- Costs here are records. They do not reach the funds or ledger; money is paid through expenses.
- Stock never goes below zero, and two issues at once cannot take the same stock. Transactions
  are never edited; a mistake is corrected by another transaction.
- When stock falls to the minimum, admins are told once until it is topped up.
- Deactivating keeps the history. Every change is audited.
- Staff see no costs or purchase details, and cannot add or change assets, schedules or items,
  or record stock received. This widens what the `staff` role opens (until now only assigned
  work).
- Residents, guards and service providers see nothing.

## 8. Files and dependencies
New: `smly_apps/assets`, its tests, one access migration. Modify: permission registry, `urls`,
settings, notification categories, Celery schedule. No new packages.

## 9. Failure cases and tests
Another society gives 404; wrong role; what staff may and may not do; repeat creates one next entry; done twice; work order of
another society; reminder run twice sends once; stock below zero; two issues at once; low-stock
told once; inactive item; schema.

## 10. Answers (user, 2026-12-30)
1. A maintenance schedule that repeats, with reminders; a work order can be linked.
2. Admins and staff record. Staff: maintenance done and stock issued.
3. A low-stock alert, with a minimum per item.
