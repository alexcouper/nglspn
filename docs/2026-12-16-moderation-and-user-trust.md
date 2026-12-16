# Moderation and user trust

The first article by a stranger was posted by a bot, and nobody was told. Today
the only checks are a boolean `User.article_trust` (default `True`, so the bot's
article went straight out) and Django admin actions. This design replaces the
boolean with three trust levels, adds a moderator role, a review queue, pages
to work the queue, and a content view where a moderator can find anything
already live or already decided and change the decision.

Status: built, not yet merged or deployed. All six steps of the build order are
done, one jj change each. The landed behaviour is recorded in `openspec/specs/`
(articles, discussions, project-draft-publish, community-submissions,
notifications, latest-feed). Where the build differs from the text below, see
[What was built differently](#what-was-built-differently).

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

At most one open item per subject. A subject can have many resolved items: the
rows are also the decision history.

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

Decisions are made on the subject, not on the item, so they work for content
that never had an item (a `trusted` author, or anything published before this
change) and for content that was decided before:

`HANDLERS.moderation.accept(subject, moderator)` and
`reject(subject, moderator, note, distrust_author)`.

Each call resolves the open item if there is one. If there is none it writes a
new item that is already resolved, with reason `moderator_action`. Either way
every decision leaves a row saying who, when and why.

| Subject | Accept, from | Reject, from |
|---------|--------------|--------------|
| Article | `pending` or `demoted` → `approved`; `auto` stays `auto` | `auto`, `pending` or `approved` → `demoted` |
| Discussion | `pending` or `rejected` → `visible` | `visible` or `pending` → `rejected` |
| Project | `pending` or `rejected` → `approved`, stamps `approved_by` | `pending` or `approved` → `rejected` with `rejection_reason=note` |

Side effects fire once, on the first acceptance only: the project approval
email, article fan-out to followers, held discussion notifications. Accepting
again after a reject does not resend them.

Feed entries need no extra work: `FeedEvent.renderable()` re-checks the
subject's visibility, so an entry drops out on reject and returns on accept.

Project approve and reject move out of `ProjectAdmin` into
`HANDLERS.project.approve` / `reject`, and the admin actions call them. This
fixes the silent bulk reject.

`distrust_author=true` on reject sets the author to `distrusted` in the same
transaction. That is the one-click answer to the bot case.

### Content view

The queue shows only what is waiting. The content view shows everything that
has been published or submitted, whether or not it was ever queued: articles
with `state=published`, all discussions, projects in any status except `draft`.
Drafts are never listed.

It is a query over the three content tables, not over `ModerationItem`. Filters:
type, author, text search on title and body, and state:

| State filter | Shows |
|--------------|-------|
| Live | Visible to the public now |
| Hidden | Pending or rejected |
| Edited since review | Live, and `content_edited_at` is later than the last decision |

Each row shows the last decision (who, when, note) or "never reviewed", and has
the same Accept and Reject buttons as the queue.

**Edits.** "Edited since review" needs a timestamp that only the author's edits
move. `updated_at` will not do: it is `auto_now` on all three models, so the
moderation save itself bumps it. Add `content_edited_at` to `Article`,
`Discussion` and `Project`, set in the owner-facing update handlers only.

This does not re-queue or email on edit. It gives a moderator one filter that
lists what changed after it was last looked at. Content that was never reviewed
(a `trusted` author's) is not in that filter; sort the Live list by
`content_edited_at` to see those.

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
| `GET /api/moderation/items?queue=flagged\|recent\|resolved` | Paged queue. `flagged` = open items whose subject is hidden; `recent` = open items whose subject is live |
| `GET /api/moderation/content?type=&state=&author=&q=` | Paged content view, newest `content_edited_at` first |
| `POST /api/moderation/{type}/{id}/accept` | Accept. `type` is `article`, `discussion` or `project` |
| `POST /api/moderation/{type}/{id}/reject` | Body: `note`, `distrust_author` |
| `GET /api/moderation/{type}/{id}/history` | The subject's resolved items, newest first |
| `GET /api/moderation/users?q=` | Search users; returns trust level and open-item count |
| `PUT /api/moderation/users/{id}/trust` | Body: `trust_level` |

Accept and reject are keyed by subject so the queue and the content view share
them.

Queue and content rows have the same shape and carry enough to judge a subject
without opening it: type, title or first 300 characters, link, current state,
author name, author trust level, author join date, last decision. Changing the API means regenerating `backend-openapi.json`.

## Web UI

- **Menu.** A "Moderation" item in `UserMenu.tsx`, and in the mobile copy in
  `Navigation.tsx`, shown when `user.is_moderator`. Label in
  `common/en.json` → `nav.moderation`.
- **`/moderation`.** Three tabs: Flagged, Recent, Resolved. One row per item with
  Accept and Reject buttons. Reject opens a `Dialog` with a note field and a
  "Also distrust this author" checkbox. The author's name opens a small panel
  with a trust-level select, so trust can be changed without leaving the queue.
- **`/moderation/content`.** The content view: filters on top, the same row
  component and the same Reject dialog. A row expands to show its decision
  history.
- **`/moderation/users`.** Search box and a list with the same trust-level select.
- **Guard.** `useRequireModerator`, built on `useRequireAuth`; non-moderators get
  the not-found page. This only hides the pages. The API is the real check.
- **Strings.** New area `src/i18n/moderation/en.json`, imported in
  `src/i18n/messages.ts`.

There is no row-action list in the UI yet, so the queue row is a new component.
`Dialog`, the `badge-*` classes and `useToasts` are reused.

## What was built differently

- **Backfill.** A migration opens an item for every article and project that was
  already pending, with no email.
- **Moderator preview.** The public pages fetch without a token, so a hidden
  article or project 404s even for a moderator. `/moderation/preview/[type]/[id]`
  renders it client-side with the token. Hidden discussions show their full text
  in the row.
- **Republish.** Publishing an already-published article changes nothing. Before,
  it recomputed visibility, so an author could undo a rejection.
- **Article re-accept re-runs fan-out.** Accepting a demoted article goes through
  the existing `set_global_visibility`: nobody is notified twice, but followers
  gained since are notified and the article moves back up the front page.
  Projects and discussions fire their side effects once, as designed.
- **`Discussion.notified_at`.** New field; it is how held discussion
  notifications are sent exactly once.
- **Threads.** A discussion is live only if its parent is. Rejecting a thread
  hides its replies; replying to a hidden thread is refused for everyone but its
  author. A notification already sent for a discussion that is later rejected
  drops out of the bell and digests, but an email already delivered cannot be
  recalled.
- **Drafts cannot be moderated.** Accept and reject refuse them.
- **`content_edited_at` is also set on publish**, and is not moved by project
  gallery image changes. A project whose only change is an image does not show
  under "Edited since review".
- **`ModerationItem.author` is nullable.** External articles may have no user.
- **Author filter** in the content view is a text search on name or email.
- **New superusers start `trusted`**, not only those present at migration time.
- **Deploy repo.** `NEW_PROJECT_NOTIFICATION_EMAIL` is unused; remove it from
  `naglasupan-hq`. Someone must be in the `moderators` group, or be a superuser,
  for any email to go out.

## Not in this change

- Reports from ordinary users ("flag this post").
- Automatic re-review when accepted content is edited. An edit does not hide the
  content, re-queue it or send an email. The "Edited since review" filter is how
  a moderator finds such edits.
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
3. Should an edit by an `assumed` author open a new Recent item and email
   moderators? The content view makes edits findable; this would make them
   pushed. Not in this design.

## Build order

1. `trust_level` field, migration, article publish rule. Removes `article_trust`;
   updates `openspec/specs/articles`, `author-articles`, `user-following`.
2. `moderators` group, `require_moderator`, `is_moderator` in `/me`.
3. `ModerationItem`, hooks for articles and projects, moderator email.
4. Moderation API, queue and users pages, menu item.
5. `content_edited_at`, the content endpoint and `/moderation/content`.
6. `Discussion.moderation_state` and the discussion hook.

Steps 1 to 4 cover the bot-article case. Steps 5 and 6 can ship after, in
either order; until step 6 the content view lists discussions but cannot hide
them.
