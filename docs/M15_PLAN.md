# M15 Community: Plan (2026-12-29)

Status: parts A and B approved and built 2026-12-30 (449 tests).

## 1. Requirement
Society admins publish announcements, notices and events, and run polls. Residents read what is
meant for them, are told when something new is posted, reply to events and vote.

## 2. What exists
M14 broadcasts send a message once; it cannot be edited, has no attachment and leaves only an
inbox entry that disappears after 30 days. There is no lasting notice board, event list or poll.
M15 reuses `publish` (inbox and delivery), the private upload helpers (`common/files.py`), the
audit writer and the tenancy scope.

## 3. PMS reference
PMS has no announcement, notice, event or poll feature. Nothing to compare or copy.

## 4. Two parts, each reviewed and committed separately
- **A:** announcements, notices and events.
- **B:** polls and voting.

Out: document repository (M16), meeting management (no endpoints in the spec), comments and
reactions, guest lists, event reminders, paid events, scheduled publishing.

## 5. Database
| Table | Part | Fields |
|---|---|---|
| `community_posts` | A | society, kind (announcement, notice, event), title, body, audience (society or wings), pinned, shown until, event start, end and place, published by, cancelled or removed at |
| `community_post_files` | A | post, file, name, type |
| `event_replies` | A | event, flat, coming or not, number of people, who replied, when (one per flat per event) |
| `polls` | B | society, question, details, audience, who votes, closes at, closed at and by |
| `poll_options` | B | poll, text, position, vote count |
| `poll_ballots` | B | poll, flat, who voted, when (one per flat per poll) |

One table serves the three post kinds, since they differ by a few fields.

## 6. API (under `api/v1/community/`)
| Endpoints | Part | Who |
|---|---|---|
| `announcements/`, `notices/`, `events/`: list, get | A | `community.view`; residents in the audience |
| the same: create, change, deactivate or cancel, files | A | `community.manage` (society admin) |
| `events/{id}/reply/` | A | a resident in the audience, for their flat |
| `events/{id}/replies/` | A | `community.manage`: flats, answers and headcount |
| `polls/`: list, get, results | B | `community.view`; residents in the audience |
| `polls/` create, `{id}/close/` | B | `community.manage` |
| `polls/{id}/vote/` | B | an eligible resident |

The file, file-link and reply routes are additions to the spec. An attached file can be removed
with `DELETE` on its link route; the row is kept.

## 7. Rules
- **Announcement:** short news; may be pinned and may stop showing after a date.
- **Notice:** the official record, usually with a PDF; numbered per society; removing one hides
  it from residents and keeps it for admins.
- **Event:** has a start, end and place; `DELETE` cancels it and tells those who were told of it.
- **Event reply:** one per flat, coming or not, with the number of people (1 to 20). Anyone
  living in the flat can give or change it until the event starts. The admin sees each flat's
  answer and the total; residents see only their own flat's.
- **Owner and tenant both see:** a rented flat's tenant and its owner see the same posts,
  whether or not the owner lives there. There are no owners-only posts.
  A tenant on rent and a tenant on lease are the same here: both are recorded as `tenant`.
- A post goes to the whole society or to chosen wings. A resident sees posts for a flat they
  currently hold, including ones published before they moved in. Moved-out residents, other
  societies, guards, staff and service providers see nothing.
- Publishing notifies the audience unless the admin turns that off. Edits do not notify again.
  Messages go out through the 5-minute sweep (ADR 082).
- A poll has 2 to 10 options, one choice each, and a closing time. It cannot be edited once
  published; to correct one, close it and publish another. A submitted vote cannot be changed.
- **One vote per flat.** For each poll the admin picks who may cast it: the flat's owners, or
  anyone living in the flat (owner, tenant or family). Owners and tenants in the audience see
  every poll and its counts, including those they cannot vote in. Two people trying at the same moment give one vote.
- **Secret, with live results.** Anyone who can see the poll sees the counts while it is open.
  Admins also see how many flats have voted, not which. A ballot records only that
  the flat voted and the choice adds to the option's count, so no row ties a voter to a choice.
  Someone with direct database access could still work out the latest voter of an option from
  PostgreSQL's internal transaction ids. In a small poll, someone watching the counts
  as a neighbour votes could still work out that choice.
- Publishing, changing, removing and closing are audited. Votes are not logged.

## 8. Files and dependencies
New: `smly_apps/community`, its tests, one access migration for `community.view` and
`community.manage`. Modify: permission registry, `urls`, settings, notification categories.
No new packages.

## 9. Failure cases and tests
Another society gives 404; wing audiences; owner and tenant of one flat see the same; moved-out resident excluded;
publishing notifies once; reply after the start, from outside the audience or changed by a
second family member; a notification fault does not fail the post; wrong file type and size;
expired file link; second vote from the same flat; two votes at once; vote after closing;
ineligible person; option from another poll; results name no voter; schema.

## 10. Answers (user, 2026-12-29)
1. One vote per flat; the admin picks per poll whether owners or any resident may cast it.
2. Voting is secret and results are visible while the poll is open.
3. Residents reply to events. Counting one reply per flat with a number of people is my
   choice, to stop two family members counting twice.
4. First answered: the admin can limit a post to owners. Changed the same day: the tenant and
   the owner both see, so there are no owners-only posts.
