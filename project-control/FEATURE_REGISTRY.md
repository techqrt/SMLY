# Feature Registry
Status: Not started · Planned · In progress · Verified

| ID | Pri | Module (spec base path) | Scope | Depends on | Status |
|---|---|---|---|---|---|
| M00 | P0 | Foundation | Project skeleton, common layer, tenancy base, audit writer, storage, Celery, `/health/` (`docs/M00_PLAN.md`) | — | Verified 2026-12-28 (54 tests); real Redis and Celery worker not tried |
| M01 | P0 | `auth/` | User, login, OTP, JWT refresh, password recovery, sessions, profile (`docs/M01_PLAN.md`) | M00 | Verified 2026-12-28 (86 tests total); production OTP sender missing |
| M02 | P0 | `super-admin/`, `societies/` | Organization, societies, settings, society admins (`docs/M02_PLAN.md`) | M01 | Verified 2026-12-28 (114 tests total) |
| M03 | P0 | Roles & permissions (`system/roles`, `permissions`) | Data-driven RBAC, memberships, `GET auth/permissions/` (moved from M01) (`docs/M03_PLAN.md`) | M02 | Verified 2026-12-28 (129 tests total) |
| M04 | P0 | `units/` | Building, wing, floor, flat, occupancy, bulk import | M03 | Verified 2026-12-28 (157 tests total) |
| M05 | P0 | `users/` | Occupancy, flat residents and history, occupancy summary (from M04), residents, family access, staff, invitations | M04 | Verified 2026-12-29 (198 tests total) |
| M06 | P0 | `finance/` core | Funds, ledger, fund transfers | M05 | Verified 2026-12-29 (218 tests total) |
| M07 | P0 | `maintenance/` | Categories, plans, bills, monthly generation, penalties, adjustments | M06 | Verified 2026-12-29 (251 tests total) |
| M08 | P0 | `payments/` | Razorpay, webhooks, receipts, refunds, reconciliation | M07 | Built 2026-12-29 (291 tests total); not tried against Razorpay |
| M09 | P0 | `finance/` rest | Income, expenses and approval, dashboard, statements (`docs/M09_PLAN.md`) | M08 | Verified 2026-12-29 (313 tests total) |
| M10 | P0 | `security/` | Guards, gates, shifts, attendance, incidents, handover (`docs/M10_PLAN.md`) | M05 | Verified 2026-12-29 (330 tests total); `ws/guard-activity/` moves to M11 |
| M11 | P0 | `visitors/`, `gate-operations/` | Visitors, approvals, pre-approval codes, OCR (optional), deliveries, vehicles, material; minimal push + WebSocket (`docs/M11_PLAN.md`) | M10 | Verified 2026-12-29 (367 tests total); real push and OCR provider missing |
| M12 | P1 | `service-providers/` | Categories, providers, services, reviews, invoices, marketplace browse and book (no platform payment, ADR 018) | M09 | Verified 2026-12-29 (387 tests total) |
| M13 | P1 | `complaints/`, `work-orders/` | Lifecycle, assignment, approval, expenses, feedback | M12 | Built 2026-12-29 (parts A and B; 411 tests total) |
| M14 | P1 | `notifications/` | Preferences, templates, broadcast, SMS, WhatsApp, email | M11 | Built 2026-12-29 (434 tests total); SMS and WhatsApp await a provider |
| M15 | P1 | `community/` | Announcements, notices, events, polls (`docs/M15_PLAN.md`) | M14 | Built 2026-12-30 (449 tests total) |
| M16 | P1 | `documents/` | Categories, upload, authorized download (`docs/M16_PLAN.md`) | M05 | Built 2026-12-30 (454 tests total) |
| M17 | P2 | `amenities/`, `parking/` | Booking, slots, allocations, resident vehicles (`docs/M17_PLAN.md`) | M08 | Built 2026-12-30 (469 tests total) |
| M18 | P2 | `assets/` | Assets, maintenance history, inventory (`docs/M18_PLAN.md`) | M05 | Built 2026-12-30 (479 tests total) |
| M19 | P2 | `reports/` | Dashboards, analytics, PDF/Excel/CSV (`docs/M19_PLAN.md`) | all above | Built 2026-12-30 (500 tests total) |
| M20 | P2 | `system/` | Audit-log APIs, settings, backup status, backup/restore drill (`docs/M20_PLAN.md`) | M00 | Built 2026-12-30 (518 tests total) |

WebSockets (`ws/notifications|visitors|visitor-approvals|guard-activity|dashboard|complaints/`)
ship with the module that produces their events.

## Context features without spec endpoints (decided 2026-12-30)
- Built in M21 part A: society directory, emergency contacts, resident SOS.
- Built in M21 part B: staff attendance, domestic workers (frequent visitors).
- Built in M21 part C: meeting management.
- Built in M22 (`docs/M22_PLAN.md`, not in the spec): one common chat per society.
- Already built: resident service booking, marketplace listing and booking, provider sign-in (M12);
  emergency alert by admins and guards (M14); repeating passes (M11).
