# M06 Funds, ledger, fund transfers: Plan (2026-12-29)

Status: **approved and built** (2026-12-29). As before, two M03 test expectations gained the
society admin's new default permissions.

## 1. Requirement
Each society keeps separate funds (maintenance, reserve, special contributions), can move money
between them, and has a ledger that shows every change and cannot be edited.

## 2. What exists
Societies with a `currency` setting, permissions, append-only audit log with a database
trigger, society lock. No money tables.

## 3. PMS reference (`PMS_extracted/PMS/pms_apps/`)
PMS has no funds or ledger, only running totals on staff profiles (for example
`total_budget_managed`). Nothing is copied.

## 4. Scope
M06 is the base that records money. Bills are M07, online payments and refunds M08, income,
expenses, dashboard, balance sheet and cash flow M09. Until then money enters a fund only as
an opening balance.

## 5. Database
| Table | Fields |
|---|---|
| `funds` | name (unique per society, ignoring case), fund_type (`maintenance`, `reserve`, `special`, `other`), description, balance, is_active |
| `ledger_entries` | fund, amount (positive in, negative out), balance_after, entry_type (`opening`, `transfer`, `reversal`; later modules add theirs), entry_date, description, transfer, reverses, created_by, created_at |
| `fund_transfers` | from_fund, to_fund, amount, transfer_date, reason, idempotency_key, request_hash, created_by |

All carry organization and society. Money is `Decimal(14,2)`.
Database rules: amount is not zero, fund balance is not below zero, a transfer's two funds
differ, an entry is reversed at most once, one idempotency key per society, and ledger rows
cannot be updated or deleted (trigger).

## 6. Endpoints (`/api/v1/finance/`)
| Endpoint | Needs |
|---|---|
| `GET funds/`, `funds/{id}/`, `funds/{id}/transactions/` | `finance.view` |
| `POST funds/` (with optional `opening_balance`), `PATCH funds/{id}/` | `finance.manage` |
| `POST funds/{id}/opening-balance/` (not in the spec) | `finance.manage` |
| `POST fund-transfers/` | `finance.transfer` |
| `GET ledger/`, `ledger/{id}/` | `finance.view` |
| `POST ledger/{id}/reverse/` (not in the spec) | `finance.transfer` |

The two extra endpoints are how mistakes are corrected: reverse the entry, then post again.
All three permissions are society level and go to the society admin by default. RWP holds them,
and a custom role such as treasurer can be given any of them.

## 7. Money rules
- Amounts are sent and returned as strings ("1500.00"), so nothing passes through a float.
- A balance changes only by adding a ledger entry, in the same transaction, with the fund row
  locked. Two funds are locked in id order, so opposite transfers cannot deadlock.
- A fund cannot go below zero (409).
- `POST fund-transfers/` requires an `Idempotency-Key` header. Repeating it returns the first
  transfer; reusing it with different details is 409.
- Reversing a transfer reverses both of its entries. Only M06 entry types can be reversed here.
- A fund has one live opening balance. A fund with a balance cannot be deactivated, and a
  deactivated fund takes no entries.
- Dates may be in the past, not the future (society's timezone). `balance_after` follows the
  order of posting, not the date.
- A society's currency cannot change once it has ledger entries.
- Every change is audited.
- A command, `check_fund_balances`, compares each stored balance with the sum of its entries.

## 8. Files
New `backend/smly_apps/finance/` with the usual layers, migrations (including the trigger),
the command and tests. Modify: permission registry, a seed migration, the society settings
update (currency rule), `smly` settings and URLs. No new dependencies.

## 9. Tests
Each endpoint by role; another society's funds in path and body; exact decimal results;
overdraw; repeated and conflicting keys; parallel transfers from one fund and in opposite
directions; reversal once only; ledger update and delete refused by the database; stored
balances equal the ledger; currency rule.

## 10. Answers (user, 2026-12-29)
1. One ledger per fund, not full double-entry.
2. A fund cannot go below zero.
3. One authorised person is enough for a transfer.
4. Residents see fund totals on the M09 dashboard; nothing for them in M06.
