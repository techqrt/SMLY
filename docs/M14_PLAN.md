# M14 Notifications: Plan (2026-12-29)

Status: parts A and B approved and built 2026-12-29 (434 tests). No SMS or WhatsApp provider is
connected yet.

## 1. Requirement
People see what happened in an in-app inbox and choose how they are told: push, email, SMS or
WhatsApp. Residents are told about bills, payments and overdue dues. Admins send messages to
the society, a wing or chosen flats, and urgent alerts to everyone. Every message's delivery is
tracked.

## 2. What exists
M11 built one `publish` call that every module uses for sockets and push, plus device
registration. Nothing is stored: a missed push is gone, and a push that cannot be queued is
lost. There is no inbox, preference, email, SMS or WhatsApp. Bills and payments notify nobody.
OTPs only print to the console, which is refused when `DEBUG` is off, so **nobody can sign in by
OTP in production until an SMS provider is connected**.

## 3. PMS reference
PMS sends its OTP by SMS from one function. It has no inbox, preferences or templates. Nothing
is copied.

## 4. Two parts, each reviewed and committed separately
- **A:** inbox, preferences, delivery tracking and retry, push and email, `ws/notifications/`,
  bill, payment and reminder messages.
- **B:** broadcasts and emergency alerts, templates, SMS (OTP included) and WhatsApp.

Out: announcements, notices, events and polls (M15); delivery receipts from providers (added
once a provider is chosen); marketing messages.

## 5. Database
| Table | Part | Fields |
|---|---|---|
| `notifications` | A | person, society, category, event, title, body, data, read at, hidden at |
| `notification_deliveries` | A | notification, channel, status (queued, sent, failed, skipped), attempts, reason, sent at |
| `notification_preferences` | A | person, category, channel, on or off |
| `broadcasts` | B | society, title, body, audience (society, wing, flats), urgent, sent by, request id |
| `notification_templates` | B | society, event, channel, subject, body, provider's template id, active |
| `channel_accounts` | A email, B SMS and WhatsApp | society (none = RWP's fallback), channel, sender, secrets (encrypted), active |

Categories: gate and visitors, billing and payments, complaints and work, bookings, society
messages, emergency.

## 6. API (under `api/v1/notifications/`)
| Endpoints | Part | Who |
|---|---|---|
| `GET /`, `{id}/`, `{id}/read/`, `mark-all-read/`, `unread-count/`, `DELETE {id}/` | A | the signed-in person, own only |
| `preferences/` read and change | A | the signed-in person |
| `devices/` | built | the signed-in person |
| `broadcast/` send, list, delivery counts | B | `notification.broadcast` (society admin) |
| `emergency/` send an urgent alert | B | `notification.emergency` (society admin, guard) |
| `templates/` list, create, change, deactivate | B | `notification.manage` (society admin) |
| `accounts/` set up the society's senders; secrets are never read back | A, B | `notification.manage`; RWP for the fallback |
| `societies/{id}/settings/` reminder days (existing) | A | as today |

## 7. Rules
- `publish` stays the one entry point: it stores the inbox entry with the change that caused it,
  then queues delivery. A notification fault never fails the request.
- A queued delivery that was never picked up is sent by a sweep every 5 minutes. A failure is
  retried 3 times. One delivery per notification and channel, so a retry cannot send twice.
- "Sent" means the provider accepted it, not that it reached the phone.
- The inbox shows the last 30 days, the same window residents have for gate records (ADR 067).
  It shows nothing from a society the person can no longer reach.
- Each society sends from its own email, SMS and WhatsApp accounts. Secrets are stored
  encrypted with the key from the environment, as the gateway secrets are (M08). A society
  without an account for a channel records "skipped"; there is no fallback for notifications.
- OTP only: it goes through the person's society account, and through RWP's account when the
  person has no society or none of theirs has SMS set up. With several, the first society that
  has one, oldest membership first.
- Emergency alerts and visitor approval requests cannot be turned off. An emergency alert uses
  every channel the society has set up, whatever the person chose. Every guard and society
  admin can send one; it is audited and the society admins are told who sent it.
- Reminder days are a society setting: days before the due date, and every how many days while
  unpaid. Until a society changes it: 3 days before, on the day, then every 7 days. It can be
  switched off.
- Defaults: inbox and push on; email on for billing when an address is on record; SMS and
  WhatsApp off until the person turns them on. WhatsApp needs that opt-in. The inbox itself
  cannot be turned off.
- A channel with no provider configured records "skipped"; nothing else is affected.
- OTPs never enter the inbox, a delivery record or a log.
- A broadcast reaches current residents of the chosen audience once each. Sending the same
  request twice sends once. Broadcasts are audited.
- SMS in India: the sender, header and each message template must be registered on a DLT portal,
  and messages that match no template are not delivered. WhatsApp messages that start a
  conversation must use an approved template. So SMS and WhatsApp send only events that have an
  active template with the provider's id.

## 8. Files and dependencies
Also the society settings (reminder days).

Modify: `notifications`, permissions (registry and a seed migration), `maintenance` and
`payments` (publish bill, payment and reminder events), Celery schedule, `accounts` (OTP sender).
No new packages for part A; email uses Django's own mail support. A provider's package may be
needed in part B.

## 9. Failure cases and tests
Another person's notification gives 404; a moved-out resident and another society are excluded;
preference honoured per channel; retry does not send twice; broker down then swept; a request
succeeds when notification storage fails; reminder job run twice sends once; broadcast by role
and audience; repeated broadcast request; OTP absent from storage and logs.

## 10. Answers (user, 2026-12-29)
1. Each society uses its own SMS, WhatsApp and email accounts.
2. Emergency alerts and visitor approval requests cannot be turned off.
3. Society admins and guards can send an emergency alert.
4. Each society sets its own reminder days.
5. OTPs use the person's society account, else RWP's.

Still open: which providers. Part A needs none for push and inbox; email works with any SMTP
account. An SMS provider is needed before part B can send, OTPs included.
