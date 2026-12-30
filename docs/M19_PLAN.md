# M19 Reports and Analytics: Plan (2026-12-30)

Status: part A approved and built 2026-12-30; part B waits for approval.

## 1. Requirement
Dashboards for RWP, society admins and residents; reports on money, occupancy, visitors,
complaints, providers, security, attendance and amenities; export as PDF, Excel and CSV.

## 2. What exists
`finance/dashboard/`, `cash-flow/`, `balance-sheet/` (M09) and `security/dashboard/` (M10).
`openpyxl` and `reportlab` are already dependencies. The dashboards the spec lists under
`super-admin/` and `societies/{id}/` are not built.

## 3. PMS reference
No reusable reporting or export code was found in PMS. Nothing is copied.

## 4. Two parts, each reviewed and committed separately
- **A:** dashboards: `reports/dashboard/` by role, the RWP and society dashboards, statistics.
- **B:** the reports and the three export formats.

Out: live dashboard updates (`ws/dashboard/`), audit-log APIs (M20), scheduled or emailed reports, custom report builder, charts inside
exported files, "project" analysis (no project record exists beyond work orders).

## 5. Database
No new tables. Reports are calculated from the existing ones when asked for.

## 6. API
| Endpoints | Part | Who |
|---|---|---|
| `reports/dashboard/` | A | the caller's role decides what is in it |
| `super-admin/dashboard/`, `financial-summary/`, `operational-summary/` | A | RWP |
| `super-admin/societies/{id}/dashboard/`, `financial-summary/`; `super-admin/reports/` | A, B | RWP |
| `societies/{id}/dashboard/`, `statistics/` | A | society admin, RWP |
| `reports/` `financial`, `maintenance`, `expenses`, `income`, `occupancy` | B | society admin, RWP |
| `reports/` `visitors`, `complaints`, `service-providers`, `security`, `staff-attendance`, `amenities` | B | society admin, RWP |
| `reports/export/pdf/`, `excel/`, `csv/` with the report name and dates | B | as the report itself |

## 7. Rules
- A caller sees only their societies. RWP totals are grouped by currency, never added across.
- Money figures come from the same calculations as the finance dashboard, so they agree.
- "Collection efficiency" is money received against bills of the period, divided by their total.
- Attendance comes from guard shift check-ins; no attendance is recorded for other staff.
- A report covers at most one year, and an export at most 10,000 rows; beyond that it says so.
- Exports are built on request and not stored. Each is audited with report, dates and who.
- Text starting with `=`, `+`, `-` or `@` is neutralised in Excel and CSV, so a typed value
  cannot run as a formula.
- Visitor, occupancy and similar reports show names and flat numbers, never phone numbers,
  email addresses or identity details.
- PDFs show English, Hindi and Hinglish. Hinglish is Latin script and already works; Hindi in
  Devanagari needs a font and text shaping, because the built-in fonts have neither. This also
  applies to the existing bill and receipt PDFs. Other Indian scripts are not covered.

## 8. Files and dependencies
New: `smly_apps/reports`, its tests, one access migration for `report.view`. Modify: permission
registry, `urls`, settings, `maintenance/pdf.py` and other PDF writers. New: the `uharfbuzz`
package (ReportLab's shaping extra) and a Devanagari font file added to the repository under
its open licence.

## 9. Failure cases and tests
Another society gives 404; resident and guard refused reports; RWP totals by currency; empty
period; Hindi text in a PDF; no phone numbers in any export; dates reversed or over a year; row limit; formula injection; export matches the report;
schema.

## 10. Answers (user, 2026-12-30)
1. Reports and exports show names, not phone numbers.
2. Dashboards refresh when opened; no live updates.
3. PDFs must show English, Hindi and Hinglish.
