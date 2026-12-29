# M08 Payments (Razorpay): Plan (2026-12-29)

Status: **approved and built** (2026-12-29), tested with a fake Razorpay only. As built:
settlement differences are returned by `reconciliation/run/` and logged by the daily job, not
stored; a refund made outside SMLY is flagged and moves no money in the ledger.

## 1. Requirement
Residents pay maintenance bills online into their society's own Razorpay account. The money
is recorded once, however many times it is reported; authorised staff can refund it and match
it against Razorpay.

Online payment is optional: most residents are expected to pay in cash (user, 2026-12-29).
Cash, cheque, bank transfer and UPI recording (M07) stays as it is, part payments included,
and a society with no Razorpay account works fully without one.

## 2. What exists
Bills, offline payments and PDF receipts (M07), fund ledger (M06), resident bill visibility
(ADR 045), audit, throttles, Celery (never run for real). ADR 039: one Razorpay account per
society.

## 3. PMS reference
No gateway integration was found in PMS. Nothing is copied.

## 4. Razorpay facts this relies on (official docs, read 2026-12-29)
- Order amounts are whole paise, at least 100; `receipt` is unique, up to 40 characters.
- Checkout signature: HMAC-SHA256 of `order_id|payment_id` with the key secret, using the
  order id we stored, not the one the browser returns.
- Webhooks: HMAC-SHA256 of the raw body with the webhook secret (`X-Razorpay-Signature`).
  Delivery is at least once, in any order; `x-razorpay-event-id` marks repeats, but a manual
  resend gets a new id. Answer within 5 seconds; after 24 hours of failures the webhook is
  disabled.
- Capture can be set to automatic on each order.
- Refunds come from the merchant's balance and can be refused for low balance. The
  `X-Refund-Idempotency` header makes a retry safe. A refund ends `processed` or `failed`.
- The settlement report gives fee, tax, settlement id and UTR per payment and refund.

Pages: [checkout](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps),
[webhooks](https://razorpay.com/docs/webhooks/validate-test),
[orders](https://razorpay.com/docs/api/orders/create),
[capture](https://razorpay.com/docs/payments/payments/capture-settings/api),
[refunds](https://razorpay.com/docs/api/refunds/normal-refunds-idempotent),
[settlement report](https://razorpay.com/docs/api/settlements/fetch-recon).

## 5. Database (all carry organization and society)
| Table | Fields |
|---|---|
| `gateway_accounts` | one per society: key_id, key_secret and webhook_secret (encrypted), previous webhook secret, webhook_ref (random), is_active |
| `gateway_transactions` | bill, payer, amount, order_id, payment_id, status (created, paid, failed, unapplied), bill_payment, settlement_id, utr, fee, tax |
| `refunds` | transaction, amount, reason, status (pending, processed, failed), refund_id, ledger entry, idempotency key |
| `webhook_events` | account, event id (unique), type, received_at |
| `bill_payments` (change) | method adds `online`; received_by may be empty; refunded_amount |

No card, bank, UPI or payer contact details are stored, and webhook bodies are not kept.

## 6. Endpoints (`/api/v1/payments/`)
| Endpoint | Needs |
|---|---|
| `POST initiate/`, `POST verify/`, `GET my-transactions/` | resident who can see the bill |
| `POST webhook/razorpay/{webhook_ref}/` | signature only, rate limited |
| `GET transactions/`, `{id}/`, `GET refunds/`, `{id}/` | `payment.view` |
| `GET transactions/{id}/receipt/` | `payment.view` or the resident |
| `POST refunds/` | `payment.refund` |
| `POST transactions/{id}/reconcile/`, `GET/POST /api/v1/finance/reconciliation/[run/]` | `payment.reconcile` |
| `GET/PUT account/` * (never returns a secret) | `payment.configure` (RWP only) |

\* not in the spec. The webhook path gains `{webhook_ref}` so each society's secret is found
without trusting the body.

## 7. Rules
- Money is recorded only when the server has confirmed with Razorpay that the payment is
  captured, for our order and amount. Verify, webhook and reconcile all use one function,
  which records a given Razorpay payment once.
- A confirmed payment creates a `bill_payment`, posts to the bill's fund and updates the bill,
  all in one transaction. Late fees are recomputed as in M07.
- Status only moves forward, so late or repeated events change nothing.
- Calls to Razorpay happen outside database locks.
- Online payments cannot use M07's `reverse/`; they are refunded.
- A refund takes the money from the fund when requested (refused if the fund lacks it) and
  makes the bill due again. A failed refund puts both back. Partial refunds are allowed.
- INR only. A society with another currency cannot pay online.
- Online payment is always for the full amount due, set by the server; the resident cannot
  choose it. A due below INR 1 is paid offline. If the due grows while the resident is paying
  (a late fee), the payment is recorded and the difference stays due. If it shrinks below the
  payment, or the bill is cancelled, the whole payment is held as `unapplied`, outside the
  ledger, until staff refund it.
- The fee is stored on the transaction and booked as an expense in M09. The fund shows the
  gross amount, so it is higher than the bank receives by the fees until then.
- Keys are encrypted with `PAYMENT_ENCRYPTION_KEY` from the environment. Secrets are never
  returned or logged. Changing keys is audited.
- Disputes (chargebacks) are flagged on the transaction for staff; nothing moves by itself.

## 8. Jobs
A scheduled task re-checks unfinished payments and pending refunds, so a missed webhook or a
closed browser does not lose money. A daily task reads the settlement report, fills in fee,
tax and UTR, and lists differences.

## 9. Files and dependencies
New `backend/smly_apps/payments/` in the usual layers, with a small Razorpay client (standard
library), a fake client for tests, tasks, migrations and tests. Modify: maintenance payment
model and late fees, finance entry types, permissions, seed migration, settings, URLs.
New dependency: `cryptography` (encrypting keys), pinned when built.

## 10. Failure cases and tests
Cash recording with no gateway account set up; each endpoint by role and society; wrong signature; repeated and out-of-order events; verify
and webhook at the same moment; two payments for one bill; bill cancelled or paid in cash
while paying; Razorpay down or timing out; refund above the amount, repeated, failed, or with
the fund empty; secrets absent from every response, log and audit row; ledger matches funds.
Tests use the fake client. A real test-mode run needs a society's test keys in the local
environment (never in chat or git) and a public address for webhooks.

## 11. Answers (user, 2026-12-29)
1. Money that no longer fits its bill is held as `unapplied` for staff to refund.
2. Only RWP enters a society's Razorpay keys.
3. The fee is recorded now and booked as an expense in M09; the society bears it.
4. Online payment is for the full due only; part payment stays offline.
