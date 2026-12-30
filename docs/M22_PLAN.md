# M22 Society Common Chat: Plan (2026-12-30)

Status: approved. Built and committed 2026-12-30.

## 1. Requirement
One common chat room per society (user, 2026-12-30). It is not in the spec. Broadcast (M14) stays:
it is one-way, from the admin to residents.

## 2. Proposed behaviour
- One room per society, on by default; the society admin can switch it off (`common_chat`).
  Off means the endpoints refuse and history is kept.
- Current residents and society admins read and write. Moving out ends access.
- A message shows the sender's name and flat, or "Admin". Never a phone number or email.
- Messages are sent over HTTP and arrive live over a socket. Text up to 2,000 characters,
  or a photo (PNG or JPG, 5 MB, private, opened through a short-lived link).
- Every new message sends a phone push to the others. Each person can turn chat pushes off.
  Push only: no SMS, email or WhatsApp, and no entry in the notification inbox, or the chat would
  bury everything else there.
- A sender deletes their own message. An admin removes any message and can mute a person.
  Removed text is hidden from readers but kept for admins and the audit trail.
- A resident can report a message; admins see the reports.
- Limit: 20 messages a minute per person.

## 3. Endpoints (`api/v1/chat/`)
| Endpoint | Who |
|---|---|
| `messages/?society_id=` GET (older pages), POST | residents, admins |
| `messages/{id}/` DELETE | sender, admin |
| `messages/{id}/report/` POST | residents |
| `messages/{id}/photo/` GET; `files/{token}/` | residents, admins |
| `notifications/` PUT (own chat pushes on or off) | residents, admins |
| `read/` POST (marks read; unread count comes with GET) | residents, admins |
| `mutes/` GET, POST; `mutes/{id}/` DELETE | admin |
| `reports/?society_id=` GET | admin |
| `ws/chat/` | residents, admins |

## 4. Database
`chat_messages`, `chat_reports`, `chat_mutes`, `chat_members` (read position and push choice). All society scoped.

## 5. Permission
New: `chat.moderate` (society admin).

## 6. Tests
Another society 404; moved-out resident refused; guard refused; switch off refuses; muted person
cannot send; removed text and photos hidden; push off is respected; no inbox entries; send limit; a socket receives only its own society.

## 7. Risks
- Residents can post abuse or private details; moderation is after the fact.
- A push for every message can be many: 200 people and 100 messages a day is about 20,000
  pushes a day for that society, and people who find it noisy may turn off the app's
  notifications altogether, including SOS and visitor alerts.
- On by default, so a society gets an open room before its admin has decided to moderate it.
- Live delivery needs Redis, which has not been tried yet.

## 8. Out
Private one-to-one chat, several groups, voice and video, reactions, editing a sent message.

## 9. Answers (user, 2026-12-30)
1. Residents and the society admin; not guards, staff or providers.
2. Text and photos.
3. A push for every message.
4. On by default.
