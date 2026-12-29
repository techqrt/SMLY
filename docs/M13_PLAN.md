# M13 Complaints and work orders: Plan (2026-12-29)

Status: part A approved and built 2026-12-29 (399 tests). Part B not started. An admin assignee
is sent as `admin_id` (`user_id` is reserved for the caller).

## 1. Requirement
Residents raise complaints and repair requests, for their flat or a common area, with photos
and documents. An admin assigns each one to an admin, a staff member or a service provider and
follows it to completion. The resident rates the result. Admins run work orders (painting,
plumbing, repairs) with a budget, an approval above a set limit, expenses and a progress history.

## 2. What exists
Service providers who sign in and see their bookings (M12). Staff records; today only guards
sign in (M10). Expenses with approval (M09). Society settings (M01). Push, WebSocket and private
uploads (M11).

## 3. PMS reference
PMS has maintenance employee, manager and technician records; we found no complaint or work
order records. Nothing is copied.

## 4. Two parts, each reviewed and committed separately
- **A:** staff sign-in, complaint categories, complaints, files, assignment, review, history,
  feedback, `ws/complaints/`.
- **B:** work orders, budget approval, linked expenses, history, work in `my-assignments/`.

Out: complaint and provider reports (M19); announcements (M15).

## 5. Database (all carry organization and society)
| Table | Part | Fields |
|---|---|---|
| `complaint_categories` | A | name, is_active |
| `complaints` | A | number, flat (empty for common area), category, title, description, place, priority, status, raised_by, assigned user, staff or provider, completed_at, rating, feedback |
| `complaint_files` | A | complaint, file (private), type, size, uploaded_by |
| `complaint_events` | A | complaint, what happened, note, by whom, when |
| `work_orders` | B | number, complaint (optional), title, description, place, budget, status, assigned staff or provider, start and due dates, approved_by |
| `work_order_events` | B | work order, what happened, note, by whom, when |
| `work_order_expenses` | B | work order, expense |

## 6. Endpoints
| Endpoint | Needs |
|---|---|
| `complaints/categories/...` | read: members; write: `complaint.manage` |
| `GET complaints/`, `{id}/`, `{id}/history/` | `complaint.view`; residents as in section 7; an assigned provider their own |
| `POST complaints/`, `PATCH`, `DELETE {id}/`, `GET my-complaints/` | the raiser; `complaint.manage` |
| `complaints/{id}/upload-file/`, file links * | the raiser and `complaint.manage`; the assignee reads |
| `{id}/assign/`, `reject/` | `complaint.manage` |
| `{id}/start/`, `complete/` | `complaint.manage` or the assignee |
| `{id}/confirm/`, `send-back/` * | `complaint.manage`: close reviewed work, or return it |
| `GET complaints/my-assignments/` * | a signed-in staff member or provider |
| `{id}/reopen/`, `feedback/` | the raiser |
| `work-orders/` list, create, change, cancel, `assign/` | `work.view` to read, `work.manage` to write |
| `work-orders/{id}/approve/`, `reject/` | `work.approve` |
| `work-orders/{id}/start/`, `complete/` | `work.manage` or the assignee |
| `work-orders/{id}/confirm/`, `send-back/` * | `work.manage` |
| `GET work-orders/my-assignments/` * | a signed-in staff member or provider |
| `work-orders/{id}/expenses/`, `history/` | read `work.view`; add `work.manage` and `expense.create` |

\* not in the spec. Default: society admin gets all five permissions.

## 7. Rules
- Complaint status: pending, assigned, in progress, in review, completed or rejected; cancelled
  by the raiser only before work starts. A rejection needs a reason.
- **Review:** when an assignee finishes, the complaint or work order goes to in review. An admin
  confirms it (completed) or sends it back with a note (in progress). An admin who finishes work
  themselves completes it directly. Rating and reopening start at completed.
- A resident sees their flat's complaints from their move-in date and nothing after moving out.
- Every resident of the society sees common-area complaints and their status, without the
  raiser's name.
- The raiser can reopen a completed complaint at any time. A reopened complaint is rated again
  after its next completion; the earlier rating stays in the history.
- An assigned provider sees the raiser's name, flat and phone.
- **Staff sign-in:** every current staff member with a phone signs in with it, under a new
  `staff` role that reaches only their own assigned work. The phone then cannot be changed
  (as for guards). Guards keep their guard role. Staff already on record get sign-in when this
  is deployed; anyone without a phone has progress recorded by the admin.
- When a staff member leaves or a provider is deactivated, their unfinished work returns to
  unassigned for the admin.
- One rating per completion, by the raiser.
- A work order within the society's budget limit starts without approval; above it, or with no
  limit set, it needs `work.approve` (anyone who holds it, the creator included). Raising the
  budget above what was approved asks again.
- A work order moves no money. Its expenses are ordinary expenses (M09) and need approval as
  usual. The order shows budget against spent.
- A finished work order sends its complaint to in review too; the admin confirms each.
- History is added to, never edited. Residents see it without account names (ADR 035).
- Files: checked by content, 5 MB, at most 5, private, opened by expiring links. Every change
  is audited. Status changes send a push and a socket message.

## 8. Files and dependencies
New apps `complaints`, `work_orders`. Modify: permissions (registry and a seed migration),
society settings (budget limit), `notifications` (one socket), `service_providers`
(assignments). No new packages.

## 9. Failure cases and tests
Each endpoint by role, flat and society; another society's assignee or category gives 404;
state order; two answers at once; a moved-out resident; disguised or oversized files; approval
skipped by editing the budget; the same expense linked twice; a removed provider loses access.

## 10. Answers (user, 2026-12-29)
1. All residents see common-area complaints.
2. Anyone with the approve right may approve a work order, the creator included.
3. A resident can reopen a completed complaint at any time.
4. An assigned provider sees name, flat and phone.
5. Staff sign in (changes the first draft).
6. With no budget limit set, every work order needs approval.
7. Finished work goes to in review for an admin to confirm.
