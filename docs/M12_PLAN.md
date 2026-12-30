# M12 Service providers: Plan (2026-12-29)

Status: approved and built 2026-12-29 (part A 375 tests, part B 387). Part B additions: a
provider can also decline an accepted booking; `reviews/{id}/hide/`; provider ratings.

## 1. Requirement
A society keeps its service providers (plumber, electrician, cleaner and so on) with their
services and prices. Residents and society admins browse them and book. A provider answers the
booking and does the work. The one who booked rates it. Providers' invoices to the society are
tracked. No booking is paid through the platform; only a record is kept (ADR 018).

## 2. What exists
A `service_provider` role (society level) with no permissions yet. Expenses with approval, funds
and a free-text `vendor` (M09). Sign-in and account reuse by phone. Push and device tokens
(M11). Private uploads and signed links.

## 3. PMS reference
PMS has employee records for maintenance and IT technicians only; no provider, service or
booking records that we found. Nothing is copied.

## 4. Two parts, each reviewed and committed separately
- **A:** categories, providers, services, provider sign-in.
- **B:** bookings, reviews, invoices.

Out: assigning providers to complaints and work orders (M13, which also adds them to
`my-assignments/`); performance reports (M19); online payment of bookings.

## 5. Database (all carry organization and society)
| Table | Part | Fields |
|---|---|---|
| `service_categories` | A | name, is_active |
| `service_providers` | A | business name, contact person, phone, email, address, service area, user, is_active |
| `provider_services` | A | provider, category, name, description, price (optional), price unit, is_active |
| `service_bookings` | B | provider, service, flat (empty for the society's own), booked_by, preferred time, notes, status, quoted price, final amount, paid on, paid by what means, answered_at, completed_at |
| `service_reviews` | B | booking (one each), rating 1 to 5, comment, hidden_at, hidden_by |
| `provider_invoices` | B | provider, booking (optional), invoice number, date, amount, description, file (private), status, expense |

## 6. Endpoints (under `/api/v1/service-providers/`)
| Endpoint | Part | Needs |
|---|---|---|
| `GET categories/`, `{id}/` | A | any member of the society |
| `POST categories/`, `PATCH`, `DELETE {id}/` | A | `provider.manage` |
| `GET /`, `{id}/`, `{id}/services/` | A | any member of the society; residents see active ones |
| `POST /`, `PATCH`, `DELETE {id}/`, service add, change, deactivate | A | `provider.manage` |
| `GET bookings/`, `{id}/` * | B | `provider.view`; residents their flat's; a provider their own |
| `POST bookings/` * | B | someone living in the flat, or `provider.manage` for the society |
| `bookings/{id}/accept/`, `decline/`, `complete/` * | B | that provider |
| `bookings/{id}/cancel/`, `record-payment/` * | B | whoever booked |
| `bookings/{id}/review/` * | B | whoever booked, after completion |
| `GET {id}/reviews/` | B | any member of the society |
| `GET {id}/assignments/` | B | `provider.view` |
| `GET my-assignments/` | B | a signed-in provider |
| `invoices/...` * | B | `provider.manage` |

\* not in the spec. Default: society admin gets `provider.view` and `provider.manage`.

## 7. Rules
- Deactivate, never delete. A deactivated provider takes no new booking and cannot sign in as
  that society's provider; their history stays.
- A booking goes: requested, then accepted or declined, then completed. It can be cancelled
  until it is completed. Only the provider accepts, declines or completes.
- A booking does not open the gate. The provider is admitted like any visitor, with a
  resident's approval or a pass the resident makes.
- A provider sees only their own bookings, with the flat number and the name and phone of the
  person who booked, and nothing else about the society.
- Residents see reviews without names (as ADR 035). `provider.manage` can hide a review; it is
  not deleted and its rating no longer counts.
- A provider invoice moves no money by itself. It becomes a draft expense, and money moves
  when that expense is approved (M09 rules). One invoice makes one expense.
- Money is `Decimal`. Every change is audited. Booking changes send a push to the other side.

## 8. Files and dependencies
New app `service_providers`. Modify: permissions (registry and a seed migration), URLs,
constants, `finance` (draft expense from an invoice). No new packages.

## 9. Failure cases and tests
Each endpoint by role, flat and society; another society's provider, booking and invoice give
404; a provider of two societies sees each separately; booking an inactive provider or service;
accept and cancel at once; review twice or before completion; family member moved out;
disguised or oversized invoice file; the same invoice turned into an expense twice.

## 10. Answers (user, 2026-12-29)
1. Each society keeps its own provider list.
2. Providers sign in and answer their bookings.
3. A resident's booking goes straight to the provider; admins can see all bookings.
4. A provider invoice creates a draft expense.
