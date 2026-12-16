# Proposal: verify identity with Kenni

Design doc: [`docs/2026-12-16-kenni-identity-verification.md`](../../../docs/2026-12-16-kenni-identity-verification.md).
It holds the background (what Kenni is, its claims, pricing); this change is
the plan of record.

## Why

Anyone can sign up and type any ten digits as their kennitala. Nothing checks
it, and `User.kennitala` is `unique`, so a stranger can squat a real person's
number and lock them out of registering. Accounts are also free to create in
bulk: the onboarding redirect is a UI check, and a client that calls the API
directly skips it.

## What Changes

- **One-time identity verification through Kenni** (rafræn skilríki /
  Auðkennisappið, OpenID Connect). Not a login method: email and password stay
  the way people log in. Runs once per account, right after sign-up.
- **Existing active accounts are staff-verified on deploy** by a data
  migration, so they never meet the step. Their self-typed kennitalas stay
  stored and unproven. Inactive accounts stay unverified.
- **The kennitala comes only from Kenni.** `User` gains
  `identity_verified_at` and `identity_verified_by` (`kenni` | `staff`). The
  Kenni callback is the only writer of `kennitala`; a proven number overwrites
  a self-typed one, and frees it on any other unverified account that typed
  it. A number already on another verified account is refused.
- **New onboarding step `verify-identity`**, between `verify-email` and
  `complete-profile`. An unverified user who logs in (an account reactivated
  after the rollout, say) meets it through the existing onboarding redirect.
- **Server-side gating.** Every authenticated endpoint returns 403 to a user
  who is not identity-verified, except an allowlist (`/me`, `/refresh`,
  `/logout`, `/verify-email`, `/resend-verification`, the two Kenni
  endpoints). Enforced once in the auth layer, so a new endpoint is blocked by
  default.
- **Staff can mark an account verified in Django admin.** The route for people
  without electronic ID. Superusers are marked on
  creation; `createsuperuser` stops asking for a kennitala.
- **Kenni off when unconfigured.** With `KENNI_ISSUER` unset the step is hidden
  and gating passes, so dev, CI and e2e run without Kenni. Production refuses
  to start without it.
- **BREAKING**: `/register` and `UserCreate` lose the `kennitala` field. The
  web UI is the only client and changes in the same change. Regenerate
  `backend-openapi.json`. The form does not mention Kenni; the user meets it
  as the next onboarding step.
- **Kennitala PII rules.** Never in a response other than the owner's own
  `/me`, never in logs. The `/privacy` page says what Kenni is, that we store
  the kennitala and nothing else from it, and why.

Out of scope: "Log in with Kenni" instead of a password; renaming
`is_verified` (it keeps meaning email verified); any minimum age; any change
to `trust_level` (a verified account still starts at `assumed`).

## Capabilities

### New Capabilities

- `identity-verification`: the Kenni start/callback flow and its rules,
  the `verify-identity` onboarding step and its component, server-side
  gating with its allowlist, behaviour with Kenni unconfigured, staff marking
  in admin, the register form without kennitala, and the kennitala PII rules.

### Modified Capabilities

- `onboarding-framework`: `GET /api/auth/me` can now report `verify-identity`
  among the pending steps; the "unverified user" scenario no longer holds
  as written once Kenni is on.

`mandatory-profile-names` is unchanged: its check still decides
`complete-profile`; a name filled from Kenni simply satisfies it.
`system-users` is unchanged: the seed user cannot authenticate, so gating
never reaches it, and its sentinel `7777777777` is a company-range number the
callback would refuse anyway.

## Impact

**Backend** (`src/django-backend/`)

- `apps/users/models.py`: two new fields; `REQUIRED_FIELDS = ["kennitala"]`
  goes; `create_superuser` marks `identity_verified_by=staff`. **Migration**
  required, plus a data migration that marks active users staff-verified.
- `apps/users/admin.py`: "Mark identity verified" action, list filter on
  `identity_verified_by`.
- New Kenni client (token exchange, ID token validation with
  `pyjwt[crypto]`'s `PyJWKClient`, already a dependency), and
  `POST /api/auth/kenni/start`, `POST /api/auth/kenni/callback`.
- `services/registration/steps.py`: `verify-identity` at priority 150.
- `api/auth/security.py`: identity check in the auth layer with an opt-out
  flag for the allowlisted routes.
- `api/schemas/user.py`, `api/routers/auth.py`, `services/users/`: kennitala
  leaves `UserCreate` and the register path.
- `project_showcase/settings.py`: `KENNI_ISSUER`, `KENNI_CLIENT_ID`,
  `KENNI_CLIENT_SECRET`, `KENNI_REDIRECT_URI`.
- **OpenAPI**: `make extract-openapi` and commit
  `src/web-ui/backend-openapi.json`, or `make extra-tests` fails.

**Web UI** (`src/web-ui/`)

- New onboarding step component registered in
  `src/components/onboarding/steps.ts`; new page
  `/verify-identity/callback`.
- `/register` loses the kennitala field.
- Strings in `src/i18n/auth/en.json`; privacy text on `/privacy`.
- `npm run generate-types` after the OpenAPI change.

**Infra** (`naglasupan-hq`): Kenni app registration, `KENNI_*` secrets, one
redirect URI per environment.

**Rollout hazard**: gating would lock out every existing account not yet
verified. Data migration `0024` marks every active account staff-verified in
the same deploy, so none is. An inactive account reactivated later meets the
Kenni step, or staff mark it in admin.
