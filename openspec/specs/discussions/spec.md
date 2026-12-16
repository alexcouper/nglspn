## ADDED Requirements

### Requirement: Auto-expanding textareas for discussion input

All discussion and reply textareas SHALL auto-expand as the user types, growing to fit content up to a maximum height of `12rem`. Beyond the maximum height, the textarea SHALL scroll. The textarea SHALL also shrink when content is deleted. The minimum size SHALL be the original row count (3 rows for new discussions, 2 rows for replies).

#### Scenario: Textarea grows as user types
- **WHEN** a user types text that exceeds the visible rows of a discussion or reply textarea
- **THEN** the textarea height increases to fit the content without scrolling

#### Scenario: Textarea stops growing at max height
- **WHEN** the content height exceeds `12rem`
- **THEN** the textarea height is capped at `12rem` and the content scrolls within it

#### Scenario: Textarea shrinks when content is deleted
- **WHEN** a user deletes text so the content fits in fewer rows
- **THEN** the textarea height decreases to fit the content, but not below the minimum row count

### Requirement: Discussion response includes is_edited field

The `DiscussionResponse` and `ReplyResponse` API schemas SHALL include an `is_edited` boolean field indicating whether the post has been modified after creation.

#### Scenario: Discussion response shape includes is_edited
- **WHEN** a discussion or reply is returned from any API endpoint
- **THEN** it SHALL include `is_edited` (boolean) alongside id, body, created_at, author, and replies

### Requirement: Discussion model with threaded replies

The system SHALL store discussions in a single model with a self-referential parent foreign key. A discussion with no parent is a root discussion (tied to a project). A discussion with a parent is a reply. Both require a project foreign key and an author foreign key. Replies-of-replies are not supported: a reply MUST have a root discussion (parent.parent_id is null) as its parent.

Each discussion SHALL have: id (UUID), project (FK), author (FK to User), parent (nullable FK to self), body (text), moderation_state (`visible` | `pending` | `rejected`, default `visible`), notified_at (nullable datetime), content_edited_at, created_at, and updated_at. `content_edited_at` moves only when the author changes the body; moderation reads it for "edited since review". `notified_at` records when the discussion's reply notifications went out; it is null while they are held.

#### Scenario: Create a root discussion on a project
- **WHEN** an authenticated user submits a new discussion with a body and project ID
- **THEN** the system creates a discussion with the given project, the user as author, parent as null, and the provided body

#### Scenario: Reply to an existing discussion
- **WHEN** an authenticated user submits a reply with a body and a parent discussion ID
- **THEN** the system creates a discussion with the same project as the parent, the user as author, and the parent set to the referenced discussion

#### Scenario: Reply inherits project from parent
- **WHEN** a reply is created referencing a parent discussion
- **THEN** the reply's project SHALL be set to the parent's project regardless of any project value provided in the request

#### Scenario: Reply to a reply is rejected
- **WHEN** an authenticated user submits a reply whose parent is itself a reply
- **THEN** the API responds with 422 and the reply is not created

### Requirement: Discussions Django app

The system SHALL have a dedicated Django app at `apps/discussions/` with its own models, admin registration, and migrations. The app SHALL be registered in Django settings.

#### Scenario: App is registered
- **WHEN** Django starts
- **THEN** the `apps.discussions` app is loaded and its models are available

### Requirement: Discussions service layer

The system SHALL expose discussion operations through a service layer following the established handler/query pattern. The service SHALL be registered in `services/__init__.py` on both `HANDLERS` and `REPO`.

The handler interface SHALL support:
- `create_discussion(project_id, author_id, body, parent_id=None)` — creates a discussion or reply
- `delete_discussion(discussion_id, requesting_user_id)` — deletes a discussion if the requesting user is the author

The query interface SHALL support:
- `list_for_project(project_id, viewer_id)` — returns the root discussions on a project that the viewer may read, with the replies the viewer may read
- `get_for_viewer(discussion_id, viewer_id)` — returns a single discussion with its replies, under the same rule

#### Scenario: Service is accessible via HANDLERS and REPO
- **WHEN** code imports `from services import HANDLERS, REPO`
- **THEN** `HANDLERS.discussions` and `REPO.discussions` are available

### Requirement: Discussions API endpoints

The system SHALL expose discussions through Django Ninja API endpoints requiring JWT authentication. The router SHALL be registered on the API at an appropriate path.

Endpoints:
- `GET /projects/{project_id}/discussions` — list root discussions with replies for a project
- `POST /projects/{project_id}/discussions` — create a new root discussion
- `POST /projects/{project_id}/discussions/{discussion_id}/replies` — reply to a discussion
- `DELETE /projects/{project_id}/discussions/{discussion_id}` — delete a discussion (author only)

#### Scenario: List discussions for a project
- **WHEN** an authenticated user sends GET to `/projects/{project_id}/discussions`
- **THEN** the system returns a list of root discussions with their replies, ordered by creation date

#### Scenario: Create a new discussion
- **WHEN** an authenticated user sends POST to `/projects/{project_id}/discussions` with a body
- **THEN** the system creates a root discussion and returns it with 201 status

#### Scenario: Reply to a discussion
- **WHEN** an authenticated user sends POST to `/projects/{project_id}/discussions/{discussion_id}/replies` with a body
- **THEN** the system creates a reply under the given discussion and returns it with 201 status

#### Scenario: Delete own discussion
- **WHEN** the author of a discussion sends DELETE to `/projects/{project_id}/discussions/{discussion_id}`
- **THEN** the system deletes the discussion and returns 204 status

#### Scenario: Cannot delete another user's discussion
- **WHEN** a user who is not the author sends DELETE to `/projects/{project_id}/discussions/{discussion_id}`
- **THEN** the system returns 403 status

#### Scenario: Unauthenticated access is rejected
- **WHEN** an unauthenticated user sends any request to a discussions endpoint
- **THEN** the system returns 401 status

### Requirement: Async notification trigger on comment creation

When a visible discussion or reply is created, the discussions service SHALL enqueue an async task, after the transaction commits, to create notifications. The task SHALL NOT block the API response. A `pending` discussion's notifications SHALL be held until it is first accepted.

The task SHALL create notifications only for a discussion that is live (visible, and its thread visible) and whose `notified_at` is null, and SHALL set `notified_at` as it does, so a discussion's notifications go out at most once.

#### Scenario: Discussion creation triggers notification task
- **WHEN** a new visible discussion is created via the service
- **THEN** the service enqueues a `create_discussion_notifications` task with the discussion ID

#### Scenario: Reply creation triggers notification task
- **WHEN** a new visible reply is created via the service
- **THEN** the service enqueues a `create_discussion_notifications` task with the reply ID

#### Scenario: A pending discussion notifies nobody until accepted
- **GIVEN** a discussion posted by a `distrusted` author
- **WHEN** it is created
- **THEN** no notification is created
- **AND** when a moderator first accepts it, its notifications are created

#### Scenario: Notifications go out once
- **GIVEN** a discussion whose notifications have gone out
- **WHEN** a moderator rejects it and accepts it again
- **THEN** no further notifications or emails are sent

#### Scenario: A reply in a hidden thread waits for the thread
- **GIVEN** a visible reply in a thread that is pending
- **WHEN** a moderator accepts the thread
- **THEN** the notifications of the thread and of the reply are created

### Requirement: Discussion moderation

Creating a discussion or reply SHALL apply the author's trust level, inside the create transaction, through `HANDLERS.moderation.submit_discussion`:

| Trust level | moderation_state | Moderation item |
|-------------|------------------|-----------------|
| `distrusted` | `pending` | open, reason `distrusted_author` |
| `assumed` | `visible` | open, reason `new_content` |
| `trusted` | `visible` | none |

`HANDLERS.moderation.accept` moves `pending` or `rejected` to `visible`; `reject` moves `visible` or `pending` to `rejected`. A decision SHALL NOT change `updated_at` or `content_edited_at`. An author editing their own discussion SHALL NOT change its `moderation_state`.

A discussion is live when it is `visible` and, for a reply, its parent is `visible`: hiding a thread hides its replies.

#### Scenario: Distrusted author's discussion is held
- **WHEN** a `distrusted` user posts a discussion or reply
- **THEN** it is stored `pending` with an open item in the Flagged queue

#### Scenario: Rejecting a visible discussion hides it
- **GIVEN** a visible discussion
- **WHEN** a moderator rejects it
- **THEN** it is `rejected` and no one but its author is sent it

### Requirement: Discussion visibility

Every read of discussions SHALL apply moderation: a viewer is sent live discussions and their own, whatever their state. A root that the viewer may not read hides its whole thread. Moderators read hidden discussions in the moderation pages, not in the thread. Replying to a root that is not `visible` SHALL be refused with 404 for anyone but its author.

#### Scenario: Pending thread shown to its author only
- **GIVEN** a `pending` discussion
- **WHEN** its author lists the project's discussions
- **THEN** it is included with `moderation_state` "pending"
- **AND** when any other user, a moderator included, lists them it is not included

#### Scenario: Reply to a hidden thread
- **GIVEN** a `pending` or `rejected` root discussion
- **WHEN** a user other than its author replies to it
- **THEN** the API responds 404 and no reply is created

### Requirement: Discussion response includes author info

Discussion API responses SHALL include the author's id, first name, and last name so the frontend can display attribution, and the discussion's `moderation_state`. Only the author is ever sent a state other than "visible".

#### Scenario: Discussion response shape
- **WHEN** a discussion is returned from any API endpoint
- **THEN** it SHALL include: id, body, created_at, author (with id, first_name, last_name), moderation_state, and replies (list of discussions, for root discussions)

### Requirement: Discussion count annotation for project queries

The system SHALL support annotating project querysets with a top-level discussion count, counting discussions whose parent is null and whose `moderation_state` is `visible`. This annotation SHALL be used by the most-discussed endpoint and category view sort. Replies and hidden discussions are excluded.

#### Scenario: Project with discussions and replies
- **WHEN** a project has 3 top-level discussions and 7 replies across them
- **THEN** the discussion_count annotation returns 3

#### Scenario: Hidden discussions are not counted
- **WHEN** a project has 1 visible and 1 pending top-level discussion
- **THEN** the discussion_count annotation returns 1

#### Scenario: Project with no discussions
- **WHEN** a project has no discussions
- **THEN** the discussion_count annotation returns 0

#### Scenario: Discussion count used in most-discussed sort
- **WHEN** the most-discussed endpoint queries projects
- **THEN** projects are annotated with discussion_count and ordered by it descending
