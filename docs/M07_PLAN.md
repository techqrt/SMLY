# M07 Maintenance bills: Plan (2026-12-29)

Status: **approved and built** (2026-12-29). Added while building: a payment dated today may
include a late fee the daily job has not added yet; one-off bills have no idempotency key.

## 1. Requirement
Each society sets its charges, gets a bill per flat every month, adds late fees to overdue
bills, records what was paid (in full or in part), corrects bills with a trail, and residents
see their bills, dues and receipts.

## 2. What exists
Flats (type, area), occupancies with `can_pay_bills`, funds and the ledger (M06), society
dates and currency, permissions, audit log, society lock, Celery configured but never run
against real Redis.

## 3. PMS reference
PMS has no maintenance billing. Its `maintenance` app is staff roles. Rent late-fee and
maintenance-charge fields exist as stored values; no calculation was found. Nothing is copied.

## 4. Scope
In: categories, plans, bills, monthly generation, late fees, adjustments, cancellation,
offline payments, PDF bill and receipt, resident views, collection summaries.
Out: Razorpay, online payment and refunds (M08); expenses and dashboard (M09); reminders and
notifications (M14).

## 5. Database (all carry organization and society; money is `Decimal(14,2)`)
| Table | Fields |
|---|---|
| `charge_categories` | name (unique per society, ignoring case), description, is_active |
| `maintenance_plans` | name, fund, issue_day, due_days, applies_to (all flats, flat types, or listed flats), late_fee_type (none, fixed, percent), late_fee_value, late_fee_repeat (once, monthly), grace_days, auto_generate, is_active |
| `plan_charges` | plan, category, basis (per flat, per sq ft), rate |
| `bills` | number (per society), flat, plan (empty for a one-off bill), fund, period (month), issue_date, due_date, charges_total, penalty_total, adjustment_total, paid_total, status (unpaid, part_paid, paid, cancelled), notes |
| `bill_lines` | bill, category, description, basis, rate, quantity, amount |
| `bill_penalties` | bill, sequence, amount, applied_on, removed_at |
| `bill_adjustments` | bill, amount (plus adds, minus waives), kind, reason, created_by |
| `bill_payments` | bill, amount, paid_on, method (cash, cheque, bank transfer, UPI, other), reference, ledger_entry, reversed_at, idempotency_key, request_hash |

Rules in the database: one live bill per flat, plan and month; one penalty per bill and
sequence; due amount never below zero; unique payment key per society.

## 6. Endpoints (`/api/v1/maintenance/`)
| Endpoint | Needs |
|---|---|
| `GET categories/`, `plans/`, `plans/{id}/`, `bills/`, `bills/{id}/`, `payments/`, `payments/{id}/`, `penalties/`, `adjustments/`, the three summaries | `maintenance.view` |
| `POST/PATCH/DELETE categories`, `plans` (DELETE deactivates) | `maintenance.manage` |
| `POST bills/`, `bills/generate-monthly/`, `PATCH bills/{id}/` (due date and notes), `penalties/calculate/` | `maintenance.manage` |
| `POST bills/{id}/payments/` *, `payments/{id}/reverse/` * | `maintenance.collect` |
| `POST adjustments/`, `bills/{id}/cancel/` | `maintenance.adjust` |
| `GET my-bills/`, `my-dues/` | resident of the flat |
| `GET bills/{id}/receipt/` (bill PDF), `payments/{id}/receipt/` * | `maintenance.view` or resident of the flat |

\* not in the spec. All four permissions are society level and go to the society admin by
default; RWP holds them; a custom role such as treasurer or collector can be given any.

## 7. Rules
- Bills do not touch the ledger. Money received does: a payment adds a `bill_payment` entry to
  the plan's fund, in the same transaction, with bill and fund locked.
- A payment needs an `Idempotency-Key`. Repeating it returns the first one; different details
  are 409. Paying more than is due is refused.
- A wrong or bounced payment is reversed, never edited. If the fund no longer holds the money
  (it was transferred out), the reversal is refused until it is moved back.
- `ledger/{id}/reverse/` keeps refusing bill entries; they are reversed through `payments/`.
- Generation is safe to repeat. It takes a `dry_run` to preview, covers the current or next
  month, bills vacant flats, skips inactive ones, and lists flats it could not bill (for
  example per sq ft with no area).
- A bill keeps the rates it was made with. Changing a plan affects later bills only.
- A flat may be in several plans (for example maintenance and a reserve contribution), with
  one bill per plan.
- Late fee: after due date plus grace, on unpaid charges only (no fee on a fee), once or every
  month. Recording an earlier-dated payment removes fees that should not have applied.
- Amounts round half up to 2 places. `overdue` is worked out from the due date, not stored.
- A bill with a live payment cannot be cancelled. Bills are never deleted.
- Old dues from before SMLY are entered as one-off bills.
- A society's currency is also fixed once it has bills.
- Every change is audited.

## 8. Jobs
A daily Celery task generates bills on each plan's issue day and applies late fees. Both are
safe to run twice, and both can be run by hand through the endpoints.

## 9. Files
New `backend/smly_apps/maintenance/` in the usual layers, with `billing.py` (amounts and
status), tasks, PDF, migrations and tests. Modify: finance ledger entry types, currency check,
permission registry, a seed migration, settings and URLs. New dependency: `reportlab` (PDF),
pinned when built. PDFs print the currency code, not the rupee sign.

## 10. Failure cases and tests
Each endpoint by role; another society's flat, plan, bill and fund in path and body; a tenant
against bills from before they moved in; exact decimals; generation repeated and in parallel;
two payments on one bill at once; overpayment; repeated key; reversal once, and with the money
gone; late fee repeated, partial payment, earlier-dated payment; cancel with payments; ledger
still matches fund balances; large generation timed.

## 11. Answers (user, 2026-12-29)
1. M07 records cash, cheque, bank transfer and UPI payments.
2. Bills by relation: owners see all of their flat's bills; tenants from the month they moved
   in; family with `can_pay_bills` what their sponsor sees; nobody after moving out.
3. Payment above the due amount is refused; advance credit may come later.
4. PDF bill and payment receipts are built in M07.
