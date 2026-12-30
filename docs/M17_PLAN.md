# M17 Amenities and Parking: Plan (2026-12-30)

Status: parts A and B approved and built 2026-12-30 (469 tests).

## 1. Requirement
Residents reserve the clubhouse, pool, gym or hall. Admins set when each is open, what it costs
and the limits, and approve bookings. Admins also keep the parking slots and who holds each.

## 2. What exists
Resident vehicles are already registered and remembered at the gate (M11,
`gate-operations/resident-vehicles/`), and visitor vehicles are recorded there. One-off bills with
cash and online payment exist (M07, M08). There are no amenities, bookings or parking slots.

## 3. PMS reference
PMS has no amenity, booking or parking model. Nothing to compare or copy.

## 4. Two parts, each reviewed and committed separately
- **A:** amenities, availability and bookings.
- **B:** parking slots, allocations and the vehicle endpoints.

Out: deposits, automatic refunds, waiting lists, repeating bookings, giving visitors a slot at
the gate, usage reports (M19).

## 5. Database
| Table | Part | Fields |
|---|---|---|
| `amenities` | A | society, name, description, opening and closing time, bookings allowed at once, longest booking, days ahead, needs approval, fee, fund, charge category, active |
| `amenity_bookings` | A | amenity, flat, booked by, start, end, status (pending, approved, rejected, cancelled), decided by, reason, fee, bill |
| `parking_slots` | B | society, number (unique), for car or bike, place, active |
| `parking_allocations` | B | slot, flat, vehicle (optional), from, ended at and by |

Vehicles stay in the existing table; `parking/vehicles/` reads and writes the same rows.

## 6. API
| Endpoints | Part | Who |
|---|---|---|
| `amenities/` list, get, `{id}/availability/` | A | `amenity.view`; residents (active ones) |
| `amenities/` create, change, deactivate | A | `amenity.manage` (society admin) |
| `amenities/bookings/` list, get | A | `amenity.view`; residents their flats' |
| `amenities/bookings/` create | A | a resident for their flat; `amenity.manage` for any flat |
| `bookings/{id}/approve/`, `reject/`, change | A | `amenity.manage` |
| `bookings/{id}/cancel/` | A | whoever booked, or `amenity.manage` |
| `amenities/my-bookings/` | A | the signed-in resident |
| `parking/slots/`, `parking/allocations/` read | B | `parking.view` (society admin, guard); residents their flats' allocations |
| `parking/slots/`, `parking/allocations/` write | B | `parking.manage` (society admin) |
| `parking/vehicles/` | B | as resident vehicles today; `parking.manage` may change the type or remove, not register |

## 7. Rules
- A flat's owner and tenant may both book for it, the owner even when living elsewhere, and so
  may family living there. Each sees the flat's bookings.
- A fee is billed to the flat, not to the person, so it shows in the flat's dues. The flat's
  tenant sees a bill raised by the landlord's booking, as they see its other bills.
- A booking lies on one day, within opening hours and the longest allowed, in the future and no
  further ahead than the amenity allows. Times are the society's clock.
- No more bookings may overlap than the amenity allows at once. Pending and approved ones both
  hold the place, and two requests at the same moment cannot take the last one.
- Each amenity either needs approval or confirms at once.
- A charged booking raises a one-off bill to the flat when it is confirmed, so cash and online
  payment, receipts and the fund work as for any bill. The fee is copied onto the booking.
- Cancelling is allowed until the start. An unpaid bill is cancelled with it; a paid one stays,
  and the admin refunds it through payments.
- "Change" moves the time of a booking before it starts, under the same checks. The fee and bill
  do not change.
- Deactivating an amenity stops new bookings; existing ones stay.
- A slot has one holder at a time. A flat may hold several. Ending an allocation keeps its history.
- A slot goes with the flat, so it stays when the residents change.
- Booking, deciding, cancelling and allocating are audited. Residents are told of approval,
  rejection and cancellation by the admin; admins are told of a request waiting.

## 8. Files and dependencies
New: `smly_apps/amenities`, `smly_apps/parking`, their tests, one access migration for each.
Modify: permission registry, `urls`, settings, notification categories, `maintenance` (bill
creation callable from another module), `gate_operations` (vehicle change). No new packages.

## 9. Failure cases and tests
Another society gives 404; another flat's booking; outside opening hours, too long, too far,
in the past; overlap up to the limit and over it; two at once; approve twice; bill raised once;
cancel paid and unpaid; inactive amenity; slot already taken; vehicle of another flat; role
isolation; notification fault; schema.

## 10. Answers (user, 2026-12-30)
1. A booking fee is raised as a bill to the flat.
2. Each amenity is set to need approval or to confirm at once.
3. The owner and the tenant may both book.
4. Parking is not charged.
