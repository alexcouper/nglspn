# Moderation and user trust

The first article by a stranger was posted by a bot, and nobody was told. Today
the only checks are a boolean `User.article_trust` (default `True`, so the bot's
article went straight out) and Django admin actions. This design replaces the
boolean with three trust levels, adds a moderator role, a review queue, and
pages to work the queue.

Status: design, not started. It becomes an OpenSpec change when work begins.

## What exists today

| Content | Check today | Gap |
|---------|-------------|-----|
| Article | `article_trust=False` → `global_visibility=pending`, approved in Django admin (`services/articles/django_impl/handler.py:73`) | Trusted is the default; no one is notified |
| Project | Always `pending` until approved in Django admin; one email to `NEW_PROJECT_NOTIFICATION_EMAIL` | Reject action is a bulk `update()`: no reason, no email (`apps/projects/admin.py:344`) |
| Discussion | None. No status field, no way to hide one except delete in admin | Fully open |
| Tag suggestion, avatar, profile text | Tags have pending/approve in admin; the rest none | Not covered by this design |

There is no moderator role. Admin checks are inline and mixed (`is_superuser` in
some routers, `is_staff` in `api/routers/tags.py`). `/api/auth/me` already
returns `groups`, which nothing reads.

## Trust levels

`User.trust_level` replaces `User.article_trust`.

| Level | On publish | Moderators |
|-------|------------|------------|
| `distrusted` | Hidden from everyone but the author until accepted | Emailed; item in the **Flagged** queue |
| `assumed` (default) | Visible at once | Emailed; item in the **Recent** queue |
| `trusted` | Visible at once | Nothing |

"Flagged" means hidden until a moderator accepts it. That is what
`article_trust=False` does to articles now, so the meaning does not change.

Migration: `article_trust=True` → `assumed`, `False` → `distrusted`, superusers →
`trusted`. Then drop `article_trust`.

Changing a user's level affects only what they post afterwards. Existing content
is handled through the queue.

## Moderators

A moderator is a member of the Django group `moderators`, or a superuser. No new
model: the group table exists, it is editable in Django admin, and it is already
in the `/me` response.

- A data migration creates the group and adds every superuser to it.
- `require_moderator(user)` goes in `api/auth/security.py` next to the unused
  `require_admin`. Every moderation endpoint calls it and returns 404 otherwise.
- `UserResponse` gains `is_moderator: bool`, so the web UI does not need to know
  the group name.

Moderators are added and removed in Django admin. No UI for that in this change.

## Review queue

New app `apps/moderation`, one model:

```
ModerationItem
  article | project | discussion   exactly one FK set, same pattern as FeedEvent
  author        FK User
  reason        distrusted_author | new_content | external_source | project_review
  status        open | accepted | rejected
  note          text, set on reject
  resolved_by   FK User, null
  resolved_at   datetime, null
  created_at
```

At most one open item per subject.

Items are created in the service layer, not by signals, at the three publish
points that already exist:

| Hook | Trust rule applies | Hidden state used |
|------|--------------------|-------------------|
| `HANDLERS.articles.publish` | Yes | `global_visibility=pending` (exists) |
| `HANDLERS.discussions.create_discussion` | Yes | New `Discussion.moderation_state`: `visible` \| `pending` \| `rejected` |
| `HANDLERS.project.publish` and `resubmit` | No. Every project still goes to `pending`, for every trust level | `status=pending` (exists) |

Projects keep their approve-everything rule; they only move into the same queue
so that approval leaves Django admin.

Discussions need the new field because they have nothing to hide with. The list
query (`services/discussions/django_impl/query.py:20`) shows `visible` rows plus
the viewer's own. Reply notifications for a `pending` discussion wait until it is
accepted, as article fan-out already does.

### Accept and reject

`HANDLERS.moderation.accept(item, moderator)` and
`reject(item, moderator, note, distrust_author)`:

| Subject | Accept | Reject |
|---------|--------|--------|
| Article | `pending` → `approved` via `set_global_visibility`; `auto` stays `auto` | → `demoted` |
| Discussion | → `visible`, send held notifications | → `rejected` |
| Project | → `approved`, stamps `approved_by`, sends the approval email | → `rejected` with `rejection_reason=note` |

Project approve and reject move out of `ProjectAdmin` into
`HANDLERS.project.approve` / `reject`, and the admin actions call them. This
fixes the silent bulk reject.

`distrust_author=true` on reject sets the author to `distrusted` in the same
transaction. That is the one-click answer to the bot case.

### Email

Creating an item enqueues `send_moderation_notification(item_id)` (`django_tasks`,
like the other mail). It goes to every active moderator, with the title, the
author, the reason, and a link to `/moderation`. One email per item.

This replaces `send_new_project_notification` and the
`NEW_PROJECT_NOTIFICATION_EMAIL` setting.

A bot that posts 100 discussions would send 100 emails. Guard: skip the email if
the same author already has an open item created in the last hour. The item
still appears in the queue.

## API

New router `api/routers/moderation.py`. All routes need a moderator.

| Route | Does |
|-------|------|
| `GET /api/moderation/items?queue=flagged\|recent\|resolved` | Paged list. `flagged` = open items whose subject is hidden; `recent` = open items whose subject is live |
| `POST /api/moderation/items/{id}/accept` | Accept |
| `POST /api/moderation/items/{id}/reject` | Body: `note`, `distrust_author` |
| `GET /api/moderation/users?q=` | Search users; returns trust level and open-item count |
| `PUT /api/moderation/users/{id}/trust` | Body: `trust_level` |

Each item in the list carries enough to judge it without opening it: subject
type, title or first 300 characters, link, author name, author trust level,
author join date. Changing the API means regenerating `backend-openapi.json`.

## Web UI

- **Menu.** A "Moderation" item in `UserMenu.tsx`, and in the mobile copy in
  `Navigation.tsx`, shown when `user.is_moderator`. Label in
  `common/en.json` → `nav.moderation`.
- **`/moderation`.** Three tabs: Flagged, Recent, Resolved. One row per item with
  Accept and Reject buttons. Reject opens a `Dialog` with a note field and a
  "Also distrust this author" checkbox. The author's name opens a small panel
  with a trust-level select, so trust can be changed without leaving the queue.
- **`/moderation/users`.** Search box and a list with the same trust-level select.
- **Guard.** `useRequireModerator`, built on `useRequireAuth`; non-moderators get
  the not-found page. This only hides the pages. The API is the real check.
- **Strings.** New area `src/i18n/moderation/en.json`, imported in
  `src/i18n/messages.ts`.

There is no row-action list in the UI yet, so the queue row is a new component.
`Dialog`, the `badge-*` classes and `useToasts` are reused.

## Not in this change

- Reports from ordinary users ("flag this post").
- Re-review when accepted content is edited. An `assumed` author can publish
  something harmless and edit it later; so can a project owner after approval.
  Known hole, same as today.
- Tag suggestions, avatars, profile text.
- Deactivating accounts from the moderation pages. `is_active` stays in Django
  admin.
- Telling a distrusted author why their post is not visible (open follow-up in
  [article launch follow-ups](2026-08-19-article-launch-followups.md)).

## Related gap, found while surveying

Email verification is not enforced on the server. No content router checks
`is_verified`; only the web UI redirects to onboarding. A bot calling the API
directly can post without verifying. A `require_verified` check on the create
and publish endpoints is a small separate change and would stop the cheapest
bots before they reach the queue.

## Open questions

1. Should `trusted` authors skip project approval too? This design says no.
2. One email per item, or a daily digest once volume grows?
3. Should rejecting an article also retire its feed event explicitly, or is the
   existing visibility check in `FeedEvent.renderable()` enough?

## Build order

1. `trust_level` field, migration, article publish rule. Removes `article_trust`;
   updates `openspec/specs/articles`, `author-articles`, `user-following`.
2. `moderators` group, `require_moderator`, `is_moderator` in `/me`.
3. `ModerationItem`, hooks for articles and projects, moderator email.
4. Moderation API and pages, menu item.
5. `Discussion.moderation_state` and the discussion hook.

Steps 1 to 4 cover the bot-article case. Step 5 can ship after.
