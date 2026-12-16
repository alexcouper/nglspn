## Purpose

Provide a draft-and-publish lifecycle for projects. Owners create and shape a project privately in `DRAFT` status, and the explicit act of publishing is the single moment when the project becomes reviewable, is tied to a submission month, opens a moderation queue item (which emails the moderators), and receives its permanent slug and publish timestamp. Drafts can only be deleted or published, and the `DRAFT → PENDING` transition is one-way.
## Requirements
### Requirement: Projects are created in draft status

The system SHALL create new projects in a `DRAFT` status that is private to the project's contributors, and SHALL require only a website URL at creation. Project creation SHALL also create one or more `ProjectContributor` rows in the same transaction:

- If the request omits `community_owned` or sets it to `False`, exactly one row is created: the calling user as `OWNER` with `full_edit = True`.
- If the request sets `community_owned = True`, two rows are created: the Community/Unowned seed user as `OWNER` with `full_edit = True`, and the calling user as `SUGGESTER` with `full_edit = True`.

In both cases the project's `creator` field is set to the calling user (the original submitter, regardless of ownership shape).

#### Scenario: Self-owned create produces one OWNER contributor

- **WHEN** an authenticated user submits `POST /api/my-projects` with only `website_url`
- **THEN** a project is created with `status = DRAFT` and `creator` set to the calling user
- **AND** its `title` is auto-derived from the URL
- **AND** its `description`, `tagline`, `long_description`, `slug`, `published_at`, and `submission_month` are empty/null
- **AND** no moderation queue item is opened and no moderator email is enqueued
- **AND** no competition is auto-assigned
- **AND** a single `ProjectContributor` row exists for the project: the calling user as `OWNER`, `full_edit = True`

#### Scenario: Community-owned create produces OWNER + SUGGESTER contributors

- **WHEN** an authenticated user submits `POST /api/my-projects` with `community_owned = True` and a `website_url`
- **THEN** a project is created with `status = DRAFT` and `creator` set to the calling user
- **AND** two `ProjectContributor` rows exist for the project: the Community/Unowned seed user as `OWNER` with `full_edit = True`, and the calling user as `SUGGESTER` with `full_edit = True`
- **AND** no moderation queue item is opened and no moderator email is enqueued
- **AND** no competition is auto-assigned

#### Scenario: Draft projects are excluded from public listings

- **WHEN** any public Django endpoint (`GET /api/projects`, `GET /api/projects/featured`, `GET /api/projects/new-arrivals`, `GET /api/projects/winners`, `GET /api/projects/most-discussed`, `GET /api/projects/by-category/*`) returns results
- **THEN** projects with `status = DRAFT` MUST NOT appear

#### Scenario: Draft projects are visible to contributors with full edit

- **WHEN** a user with a `ProjectContributor` row on the draft (where `full_edit = True`) fetches `GET /api/my-projects` or `GET /api/my-projects/{id}`
- **THEN** the draft is returned

### Requirement: Draft projects have a restricted lifecycle

The system SHALL only allow draft projects to transition to `PENDING` via the publish endpoint, or to be deleted by a contributor with `full_edit = True`.

#### Scenario: Draft cannot be approved, rejected, or iced

- **WHEN** an admin or handler attempts to set `status` from `DRAFT` directly to `APPROVED`, `REJECTED`, or `ICE_BOX`
- **THEN** the operation MUST be rejected with an error

#### Scenario: Published project cannot return to draft

- **WHEN** a handler attempts to set `status` from any non-draft state back to `DRAFT`
- **THEN** the operation MUST be rejected with an error

#### Scenario: Contributor with full edit deletes a draft

- **WHEN** a user with a `ProjectContributor` row on the project where `full_edit = True` sends `DELETE /api/my-projects/{id}` for a project with `status = DRAFT`
- **THEN** the project is deleted (unchanged delete behavior)

### Requirement: Publishing validates preconditions and is authoritative

The Django backend SHALL expose `POST /api/my-projects/{id}/publish` for any contributor with `full_edit = True`. The endpoint SHALL validate that the project has a non-empty `title`, a non-empty `description`, and at least one uploaded image with `is_main = True`. If any precondition is unmet, the endpoint SHALL return `400` with a response body containing a `detail` message and a `missing` array enumerating the failed fields. The set of missing field identifiers SHALL be drawn from `title`, `description`, `main_image`.

**BREAKING**: publishing SHALL NOT enter the project into any competition, under any circumstances. The endpoint SHALL create no `CompetitionEntry` and SHALL leave `project.competitions` untouched. This replaces the previous behaviour, where a successful publish added a non-community-owned project to the competition with `status = ACCEPTING_APPLICATIONS` and the most recent `start_date`. Whether the project is community-owned no longer affects publishing at all; it is an input to competition eligibility, which is evaluated by the competition entry capability.

The endpoint's request and response shapes are unchanged. A caller that publishes and expects entry SHALL now call `POST /api/my-projects/{id}/competition-entry` afterwards, naming the competition.

The web UI SHALL offer competition entry after a successful publish rather than confirming it beforehand; see the `competition-entry` capability's **Publishing offers entry once it has succeeded** requirement.

#### Scenario: Publish succeeds when preconditions are met

- **WHEN** a contributor with `full_edit = True` POSTs to `/api/my-projects/{id}/publish` for a `DRAFT` project with title, description, and a main uploaded image
- **THEN** the endpoint returns `200` with the updated project
- **AND** the project's `status` is `PENDING`
- **AND** `published_at` is set to the current time
- **AND** `submission_month` is set to the current year-month (`YYYY-MM`)
- **AND** `slug` is populated
- **AND** an open `ModerationItem` with reason `project_review` is created for the project, whatever the author's trust level
- **AND** the moderator notification email is enqueued after the transaction commits

#### Scenario: Publish enters no competition even when a round is open

- **WHEN** a contributor POSTs to `/api/my-projects/{id}/publish` for a publishable `DRAFT` project while a competition has `status = ACCEPTING_APPLICATIONS`
- **THEN** the endpoint returns `200`
- **AND** no `CompetitionEntry` is created
- **AND** the project's `competition_standing` reports an eligible opportunity for that competition, so it can be entered by a subsequent request

#### Scenario: Publish behaves identically for a community-owned project

- **WHEN** a contributor with `full_edit = True` POSTs to `/api/my-projects/{id}/publish` for a `DRAFT` project that has a system-user OWNER (the Community/Unowned seed) and the project meets all publish preconditions
- **THEN** the endpoint returns `200` with the updated project
- **AND** `published_at`, `submission_month`, and `slug` are populated as for any other publish
- **AND** an open `ModerationItem` with reason `project_review` is created for the project, whatever the author's trust level
- **AND** the moderator notification email is enqueued after the transaction commits
- **AND** no `CompetitionEntry` is created — as for every publish

#### Scenario: Web UI redirects to user's project list after publish

- **WHEN** a contributor clicks "Publish" on `/my-projects/[id]`, the backend returns `200`, and any competition entry prompt has been resolved or dismissed
- **THEN** the web UI navigates to `/my-projects`
- **AND** not to `/projects/{slug}`, because the project is still `PENDING` (not yet approved) and the public page would return 404 for a server-side fetch with no auth context

#### Scenario: Publish rejects a project missing required fields

- **WHEN** a contributor with `full_edit = True` POSTs to `/api/my-projects/{id}/publish` for a `DRAFT` project whose `description` is empty
- **THEN** the endpoint returns `400`
- **AND** the response body contains `missing` including `"description"`
- **AND** the project status remains `DRAFT`
- **AND** no moderation queue item is opened and no email is enqueued
- **AND** no competition entry prompt is shown

#### Scenario: Publish rejects a project with no main image

- **WHEN** a contributor with `full_edit = True` POSTs to `/api/my-projects/{id}/publish` for a `DRAFT` project with no image where `is_main = True` and `upload_status = UPLOADED`
- **THEN** the endpoint returns `400` with `missing` containing `"main_image"`
- **AND** the project status remains `DRAFT`

#### Scenario: Publish rejects a non-draft project

- **WHEN** a contributor with `full_edit = True` POSTs to `/api/my-projects/{id}/publish` for a project with any status other than `DRAFT`
- **THEN** the endpoint returns `400` with an `InvalidProjectStateError`
- **AND** the project is unchanged

#### Scenario: Publish rejects a request from a non-contributor

- **WHEN** an authenticated user who has no `ProjectContributor` row on the project (or whose row has `full_edit = False`) POSTs to `/api/my-projects/{id}/publish`
- **THEN** the endpoint returns `404` (not found) — consistent with other `/api/my-projects` endpoints

### Requirement: Publish is a one-way transition

The system SHALL NOT expose any endpoint that returns a published project to the `DRAFT` state. Once published, the only removal path is deletion.

#### Scenario: No unpublish endpoint exists

- **WHEN** reviewing the API surface
- **THEN** there is no endpoint that transitions a project from `PENDING`, `APPROVED`, `REJECTED`, or `ICE_BOX` to `DRAFT`

### Requirement: Project creation no longer triggers side effects

The system SHALL NOT open a moderation queue item, email the moderators, assign a competition, or stamp a `submission_month` when a project is created. Those side effects SHALL occur only on publish.

#### Scenario: Creating a project does not email the moderators

- **WHEN** a user creates a project via `POST /api/my-projects`
- **THEN** no moderation queue item is opened and no moderator email is enqueued

#### Scenario: Creating a project does not assign a competition

- **WHEN** a user creates a project while a competition has `status = ACCEPTING_APPLICATIONS`
- **THEN** the new draft is not added to that competition

### Requirement: Project model records the publish timestamp

The system SHALL persist a `published_at` datetime on the project, set to the moment of publish. It SHALL be null for drafts and non-null for every non-draft project.

#### Scenario: Drafts have no publish timestamp

- **WHEN** a project has `status = DRAFT`
- **THEN** `published_at` is `null`

#### Scenario: Published projects carry a publish timestamp

- **WHEN** a project has been published
- **THEN** `published_at` is set to the time of the publish call and is not modified thereafter

### Requirement: Existing projects are backfilled as already published

The system SHALL, during migration, treat every existing non-draft project as already published: `slug` is generated, and `published_at` is set to `approved_at` if present, otherwise `created_at`.

#### Scenario: Approved project backfilled with published_at = approved_at

- **WHEN** the data migration runs against an `APPROVED` project whose `approved_at` is set
- **THEN** its `published_at` equals its `approved_at`
- **AND** its `slug` is generated from its `title`

#### Scenario: Non-approved existing project backfilled with published_at = created_at

- **WHEN** the data migration runs against a `PENDING`, `REJECTED`, or `ICE_BOX` project
- **THEN** its `published_at` equals its `created_at`
- **AND** its `slug` is generated from its `title`


### Requirement: Project review goes through the moderation queue

Every transition into `PENDING` — publish, `POST /api/my-projects/{id}/resubmit`, and an owner's update of a `REJECTED` project — SHALL open a `ModerationItem` with reason `project_review` in the same transaction, unless one is already open. Trust level does not exempt a project from review.

Approval and rejection SHALL be `HANDLERS.project.approve` / `reject`, reached through `HANDLERS.moderation.accept` / `reject` so every decision leaves a resolved `ModerationItem` naming who decided. Accept moves `PENDING` or `REJECTED` to `APPROVED` and stamps `approved_by`; reject moves `PENDING` or `APPROVED` to `REJECTED` and stores the moderator's note as `rejection_reason`. The Django admin Approve and Reject actions, and choosing Approved or Rejected in the change form, SHALL call the moderation handler; the Reject action SHALL ask for a reason first. A draft SHALL NOT be approved or rejected.

The approval email SHALL be enqueued on a project's first approval only, after commit. A project approved again after a rejection keeps its first `approved_at` and sends nothing.

#### Scenario: Resubmitting reopens review

- **GIVEN** a `REJECTED` project
- **WHEN** a contributor resubmits it, or saves an edit to it
- **THEN** it is `PENDING` and has an open `project_review` item

#### Scenario: Admin rejection records the reason

- **WHEN** an admin runs the Reject action on a `PENDING` project and gives the reason "Not a project"
- **THEN** the project is `REJECTED` with `rejection_reason = "Not a project"`
- **AND** its item is resolved as `rejected` with that note and the admin as `resolved_by`

#### Scenario: Re-approval sends no second email

- **GIVEN** a project that was approved, then rejected
- **WHEN** a moderator accepts it again
- **THEN** it is `APPROVED` and no approval email is enqueued
