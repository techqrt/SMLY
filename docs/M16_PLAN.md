# M16 Documents: Plan (2026-12-30)

Status: approved and built 2026-12-30 (454 tests). Resident uploads still undecided.

## 1. Requirement
Society admins keep the society's rules, policies, meeting minutes and other important documents
in one place. Residents download the ones meant for them.

## 2. What exists
Private storage, type checks by file content and 5-minute signed links (`common/files.py`), used
for complaint, post and visitor files. There is no document library or category.

## 3. PMS reference
PMS has no document model or file upload field. Nothing to compare or copy.

## 4. One part
Out: per-flat papers (NOCs, agreements, ownership documents), resident uploads, meeting
management (no endpoints in the spec), e-signatures, approval of documents,
folders inside folders, search inside file contents, virus scanning (open for all uploads).

## 5. Database
| Table | Fields |
|---|---|
| `document_categories` | society, name (unique per society), active |
| `documents` | society, category, title, description, wings, admins only, file, file name, type, size, uploaded by, archived at and by |

## 6. API (under `api/v1/documents/`)
| Endpoints | Who |
|---|---|
| `categories/` list | `document.view`; residents |
| `categories/` create; change or deactivate | `document.manage` (society admin) |
| `GET /`, `{id}/` | `document.view`; a resident sees only what is meant for them |
| `POST /`, `PATCH {id}/`, `DELETE {id}/` (archive) | `document.manage` |
| `{id}/download/` | whoever may see it; returns a link valid for 5 minutes (served by `document-files/{token}/`) |
| `my-documents/` | the signed-in resident: what goes to their societies and wings |

## 7. Rules
- A document goes to the whole society or to chosen wings; owners and tenants both see it. An
  admin can keep one for admins only.
- Moving out ends access, including to links already made.
- Only admins upload. PDF, PNG and JPG, at most 10 MB.
- The file of a document cannot be swapped: upload the new one and archive the old.
- Archiving hides it from residents. Nothing is deleted.
- Uploading, changing and archiving are audited.
- Residents of the audience are told of a new document unless the admin turns that off.
- Guards, staff and service providers see nothing.

## 8. Files and dependencies
New: `smly_apps/documents`, its tests, one access migration for `document.view` and
`document.manage`. Modify: permission registry, `urls`, settings, notification categories,
`common/files.py` (a size limit that a caller may raise). No new packages.

## 9. Failure cases and tests
Another society gives 404; wing audience; owner and tenant see the same; admins-only; moved-out
resident; link after access ends; wrong type and size; archived document; inactive category;
notification fault; schema.

## 10. Answers (user, 2026-12-30)
1. Society documents only; no per-flat papers for now.
2. Resident uploads: "decide later". The plan has admins only; still open.
3. PDF and images, at most 10 MB.
