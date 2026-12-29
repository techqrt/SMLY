# M09 Income, expenses, dashboard and statements: Plan (2026-12-29)

Status: approved and built 2026-12-29 (313 tests).

## 1. Requirement
A society records money it receives besides maintenance, records what it spends (what, when,
where, why, how much) with approval, and sees collections, expenses, dues and balances.

## 2. What exists
Funds, ledger, transfers, reversals (M06); bills and offline payments (M07); online payments,
refunds and the Razorpay fee per transaction (M08). Decided earlier: residents see totals on
this dashboard (ADR 042); the gateway fee is booked as an expense here (ADR 050).

## 3. PMS reference
No income or expense records were found in PMS. Nothing is copied.

## 4. Scope
In: other income, expense categories, expenses with approval, gateway fees, dashboard,
balance sheet, cash flow.
Out: PDF, Excel and CSV reports (M19); provider invoices (M12); work-order expenses (M13);
separate "cash in hand" and "in bank" balances.

## 5. Database (all carry organization and society)
| Table | Fields |
|---|---|
| `incomes` | number, fund, amount, received_on, source, received_from, method, reference, notes, ledger_entry, cancelled_at, idempotency key |
| `expense_categories` | name (unique per society), description, is_active |
| `expenses` | number, category, fund, amount, expense_date, vendor, description, place, method, reference, status (draft, submitted, approved, rejected, cancelled), created_by, submitted_by, decided_by, decided_at, reason, ledger_entry, gateway_transaction |
| `expense_attachments` | expense, file (private), name, type, size, uploaded_by |

Ledger entry types added: `income`, `expense`.

## 6. Endpoints (`/api/v1/finance/`)
| Endpoint | Needs |
|---|---|
| `GET income/`, `income/{id}/`, `expense-categories/`, `balance-sheet/`, `cash-flow/` | `finance.view` |
| `GET expenses/`, `expenses/{id}/`, `expenses/{id}/attachments/{file}/` * | `finance.view`, or a resident (approved only) |
| `POST/PATCH income/`, `POST income/{id}/cancel/` *, `POST/PATCH/DELETE expense-categories` | `finance.manage` |
| `POST/PATCH/DELETE expenses`, `expenses/{id}/submit/`, `expenses/{id}/attachments/` * | `expense.create` |
| `expenses/{id}/approve/`, `reject/` | `expense.approve` |
| `GET dashboard/` | `finance.view`, or a resident (balances and monthly totals) |

\* not in the spec. `expense.create` and `expense.approve` go to the society admin by default;
a treasurer or accountant role can be given either.

## 7. Rules
- Money moves only through the ledger, atomically, with the fund locked. No fund goes below
  zero.
- `income/` is money other than maintenance. Maintenance collections are already in the
  ledger and show in cash flow and the dashboard.
- Changing an income's amount, fund or date reverses the old entry and posts a new one.
  `POST income/` needs an `Idempotency-Key`.
- Expense: draft, submitted, then approved or rejected. Only draft and rejected ones can be
  edited. Approval posts to the ledger.
- `DELETE expenses/{id}/` cancels. Cancelling an approved expense needs `expense.approve`
  and reverses the entry. Nothing is removed.
- Gateway fee: when the settlement report gives a payment's fee (Razorpay's `fee` already
  includes GST), one approved expense is made from the fund that received the payment. If the
  fund lacks the money, it is retried later.
- Anyone holding `expense.approve` may approve any expense, their own included. Who entered
  and who approved are both recorded.
- Residents: everyone with a current flat in the society sees every approved expense with its
  category, vendor, description, place, amount, date and attached bills, plus fund balances
  and monthly totals. Not drafts, submitted or rejected ones, and no income names.
- Attachments: JPG, PNG or PDF checked by content, at most 5 MB, stored privately, served
  through a signed link that expires in minutes, after an access check. None can be added or
  removed once the expense is approved.
- Cash flow groups ledger entries by month and kind; a reversal counts against the kind it
  reverses; transfers between funds net to zero.
- Balance sheet: fund balances (as of a date), maintenance dues and unapplied online money
  as they are now. It is a position summary, not double-entry accounts (ADR 042).
- Amounts of different currencies are never added.
- Every change is audited.

## 8. Files
Extend `backend/smly_apps/finance/` (models, ledger types, views, urls, tests), with a small
upload check and signed download. Modify: the settlement step in `payments`, permissions, a
seed migration, settings. No new dependencies.

## 9. Failure cases and tests
Each endpoint by role and society; approval by the wrong person; approve twice and in
parallel; approve with too little money; edit after approval; cancel and reverse; repeated
income key; fee booked once; dashboard and cash flow against the ledger; a resident sees only
what is allowed; wrong, oversized and disguised uploads; another society's file.

## 10. Answers (user, 2026-12-29)
1. Anyone with the approve permission may approve, their own expenses included.
2. Bill photos and PDFs are attached in M09.
3. Residents see every approved expense.
4. Money leaves the fund at approval.
