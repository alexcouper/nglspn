# Spec Delta

## Purpose

Defines how an account proves a real Icelandic kennitala once, through Kenni,
and what an account that has not proven one may do. Email and password remain
the login; this is a one-time verification step.

## ADDED Requirements

### Requirement: Identity verification state on the user
`User` SHALL have `identity_verified_at` (datetime, null) and
`identity_verified_by` (`"kenni"` or `"staff"`, blank when unverified). An
account is identity-verified when `identity_verified_at` is set. `is_verified`
SHALL keep its meaning of email verified. `kennitala` SHALL stay
`unique, null=True` and SHALL be written only by the Kenni callback.
`REQUIRED_FIELDS` SHALL NOT include `kennitala`.

#### Scenario: New account starts unverified
- **WHEN** a user registers
- **THEN** `identity_verified_at` is null, `identity_verified_by` is blank and `kennitala` is null

### Requirement: Existing active accounts are staff-verified on deploy
A data migration SHALL mark every active account that is not
identity-verified as verified by `staff`, without changing its `kennitala`.
Inactive accounts SHALL stay unverified. An account already verified SHALL
keep its verification.

#### Scenario: Existing active account at deploy
- **WHEN** the change is deployed and an active account has no `identity_verified_at` and a self-typed kennitala
- **THEN** `identity_verified_at` is set, `identity_verified_by` is `staff` and the kennitala is unchanged

#### Scenario: Existing inactive account at deploy
- **WHEN** the change is deployed and an inactive account has no `identity_verified_at`
- **THEN** the account is not identity-verified

### Requirement: Kenni start endpoint
`POST /api/auth/kenni/start` SHALL require a logged-in user and SHALL be
rate-limited. It SHALL create a state, a nonce and a PKCE S256 verifier, store
them bound to the user's id for 10 minutes, and return an `authorize_url`
requesting exactly the scopes `openid national_id audkenni_name`. A user SHALL
have at most one outstanding state, enforced by the database; a new `start`
SHALL replace the earlier one.

#### Scenario: Start returns an authorize URL
- **WHEN** a logged-in user calls `POST /api/auth/kenni/start`
- **THEN** the response contains an `authorize_url` with a state, a nonce, an S256 code challenge and scope `openid national_id audkenni_name`

#### Scenario: Second start replaces the first
- **WHEN** a user calls `start` twice
- **THEN** only the state from the second call is outstanding

#### Scenario: Start without a login
- **WHEN** `POST /api/auth/kenni/start` is called with no access token
- **THEN** it responds HTTP 401

### Requirement: Kenni callback endpoint validates the response
`POST /api/auth/kenni/callback` SHALL require a logged-in user, SHALL run the
same cross-site check as login, and SHALL take `code` and `state`. It SHALL
refuse a state that is unknown, expired or bound to another user. It SHALL
exchange the code at the token endpoint with the client secret and the
verifier, validate the ID token's signature (issuer JWKS), `iss`, `aud`, `exp`
and `nonce`, read `national_id`, discard all tokens, and return the updated
user.

#### Scenario: State belongs to another user
- **WHEN** user B posts a `code` and a `state` that `start` issued to user A
- **THEN** the callback is refused and user B is not verified

#### Scenario: Expired state
- **WHEN** the callback is posted more than 10 minutes after `start`
- **THEN** the callback is refused and the user is not verified

#### Scenario: Unknown state
- **WHEN** the callback is posted with a state that `start` never issued
- **THEN** the callback is refused and the user is not verified

#### Scenario: Bad nonce
- **WHEN** the ID token's `nonce` does not match the one stored with the state
- **THEN** the callback is refused and the user is not verified

#### Scenario: Bad signature
- **WHEN** the ID token is not signed by a key in the issuer's JWKS
- **THEN** the callback is refused and the user is not verified

#### Scenario: Cross-site callback
- **WHEN** the callback receives a request with `Sec-Fetch-Site: cross-site`
- **THEN** it responds HTTP 403

### Requirement: Callback refuses a user already verified
The callback SHALL re-read the user under a row lock when it saves, and SHALL
refuse a user who is already identity-verified with HTTP 400 "Identity already
verified", changing no account. The web UI SHALL send a user it finds
identity-verified after a refused callback past the step, not to an error.

#### Scenario: User verified since start
- **WHEN** the callback is posted for a user who became identity-verified after `start`
- **THEN** it responds HTTP 400 "Identity already verified" and neither the user nor any other account changes

### Requirement: Kenni returns to the web UI
Kenni SHALL redirect to the web UI at `/verify-identity/callback`, not to the
backend. That page SHALL post `code` and `state` to
`POST /api/auth/kenni/callback` with the user's access token.

#### Scenario: Web UI completes the round trip
- **WHEN** Kenni redirects the browser to `/verify-identity/callback?code=…&state=…`
- **THEN** the page posts `code` and `state` to `POST /api/auth/kenni/callback` and, on success, continues onboarding

#### Scenario: Refusal shown
- **WHEN** the callback endpoint refuses the number because another verified account holds it
- **THEN** the page shows "This kennitala already has an account."

### Requirement: Callback saves an unclaimed kennitala
When the ID token's `national_id` is on no other account, the callback SHALL
save it on this account, overwriting any kennitala already there without error
or flag, and SHALL set `identity_verified_at` to now and
`identity_verified_by` to `kenni`.

#### Scenario: Number on no other account
- **WHEN** the callback receives a valid `national_id` that no other account holds
- **THEN** it is saved on the user, `identity_verified_at` is set and `identity_verified_by` is `kenni`

#### Scenario: Own typed number differs
- **WHEN** the user had typed a different kennitala at registration
- **THEN** Kenni's number replaces it and the callback succeeds

### Requirement: Callback refuses a kennitala held by a Kenni-verified account
When the `national_id` is on another account verified by Kenni
(`identity_verified_by=kenni`), the callback SHALL refuse with "This kennitala
already has an account.", change neither account, and log the pair of user ids
without the number.

#### Scenario: Number on another Kenni-verified account
- **WHEN** the callback receives a `national_id` held by another account verified by Kenni
- **THEN** the callback is refused with "This kennitala already has an account."
- **AND** neither account changes
- **AND** the log line names both user ids and not the number

### Requirement: A proven kennitala wins over a typed one
When the `national_id` is on another account that is not identity-verified, or
was verified by staff, the callback SHALL clear it on that account, save it on
this one, verify this one as for an unclaimed number, and log the pair of user
ids without the number. Staff verification does not prove the number, so the
other account keeps its staff verification and loses only the kennitala.

#### Scenario: Number typed on another unverified account
- **WHEN** the callback receives a `national_id` that another account typed and never proved
- **THEN** the other account's kennitala is cleared, the number is saved on this account and this account is verified
- **AND** the event is logged without the number

#### Scenario: Number typed on a staff-verified account
- **WHEN** the callback receives a `national_id` held by another account that staff marked identity-verified
- **THEN** the other account's kennitala is cleared and its staff verification kept, the number is saved on this account and this account is verified
- **AND** the log names both user ids and not the number

### Requirement: Callback refuses company and invalid numbers
The callback SHALL refuse a `national_id` that fails the kennitala checksum or
whose first digit is 4, 5, 6 or 7.

#### Scenario: Company number
- **WHEN** the `national_id` starts with 4, 5, 6 or 7
- **THEN** the callback is refused and the user is not verified

#### Scenario: Bad checksum
- **WHEN** the `national_id` fails the kennitala checksum
- **THEN** the callback is refused and the user is not verified

### Requirement: Blank names are filled from Kenni
On a successful callback, if the user's `first_name` and `last_name` are both
blank, they SHALL be filled from `audkenni_name`. Otherwise the names SHALL
NOT change.

#### Scenario: Blank names filled from Kenni
- **WHEN** the user has blank `first_name` and `last_name` and the ID token carries `audkenni_name`
- **THEN** the names are filled from `audkenni_name`

#### Scenario: Existing names kept
- **WHEN** the user has a non-blank `first_name` or `last_name`
- **THEN** the names are not changed by the callback

### Requirement: verify-identity onboarding step
The onboarding registry SHALL include a `verify-identity` step at priority 150,
after `verify-email` (100) and before `complete-profile` (200). Its check SHALL
pass when the user is identity-verified. The web UI SHALL map
`verify-identity` to a step component that starts the Kenni flow. Its strings
SHALL live in `src/i18n/auth/en.json`.

#### Scenario: New user after email verification
- **WHEN** a user has verified their email but is not identity-verified
- **THEN** `pending_onboarding_steps` contains `verify-identity`

#### Scenario: Step order
- **WHEN** a user has `verify-email`, `verify-identity` and `complete-profile` pending
- **THEN** they are returned in that order

#### Scenario: Unverified user at login
- **WHEN** an account that is not identity-verified (one reactivated after the rollout, say) logs in
- **THEN** the web UI routes it to `/onboarding`, which renders the `verify-identity` step

#### Scenario: Verified user
- **WHEN** an identity-verified user calls `GET /api/auth/me`
- **THEN** `pending_onboarding_steps` does not contain `verify-identity`

#### Scenario: Step component starts Kenni
- **WHEN** the user activates the step's action
- **THEN** the web UI calls `POST /api/auth/kenni/start` and redirects the browser to the returned `authorize_url`

### Requirement: Authenticated endpoints require identity verification
Every authenticated endpoint SHALL respond HTTP 403 to a logged-in user who is
not identity-verified or has not verified their email, unless the endpoint is
on the allowlist. The check SHALL be made once in the authentication layer
(`api/auth/security.py`), so an endpoint added later is blocked unless it
opts out. Requests without a login SHALL behave as before.

#### Scenario: Unverified user calls a protected endpoint
- **WHEN** a logged-in user who is not identity-verified calls an authenticated endpoint outside the allowlist
- **THEN** it responds HTTP 403

#### Scenario: Verified user is unaffected
- **WHEN** an identity-verified user calls any authenticated endpoint
- **THEN** the identity check does not refuse it

#### Scenario: Every route is covered
- **WHEN** a test walks every authenticated route of the Ninja API as a user who is not identity-verified
- **THEN** every route outside the allowlist responds HTTP 403

#### Scenario: Unverified email
- **WHEN** a logged-in user who has not verified their email calls an authenticated endpoint outside the allowlist, whether or not Kenni is configured
- **THEN** it responds HTTP 403 with `"onboarding_step": "verify-email"`

#### Scenario: Logged-out visitor
- **WHEN** a visitor with no access token reads a public page
- **THEN** it behaves as before this change

### Requirement: Gate refusal names the step owed
The gate's 403 body SHALL be `{"detail": ..., "onboarding_step": ...}`, naming
the first gated step the user owes (`verify-email` or `verify-identity`).

#### Scenario: Refusal body
- **WHEN** a logged-in user who has verified their email but not their identity calls a gated endpoint
- **THEN** the 403 body has `"onboarding_step": "verify-identity"`

### Requirement: Optional viewer who owes a gated step is anonymous
A public endpoint that resolves an optional viewer SHALL treat a user who owes
a gated onboarding step as an anonymous visitor, not refuse them.

#### Scenario: Unverified viewer on a public page
- **WHEN** a logged-in user who is not identity-verified reads a public endpoint that has an optional viewer
- **THEN** it responds as to an anonymous visitor

### Requirement: Identity-check allowlist
These endpoints SHALL opt out of the identity check, declared on the route,
and SHALL behave for an unverified user as for any user:
`GET /api/auth/me`, `/api/auth/verify-email`,
`/api/auth/resend-verification`, `/api/auth/kenni/start` and
`/api/auth/kenni/callback`. `/api/auth/refresh` and `/api/auth/logout` take
no access token and so never meet the check.

#### Scenario: Unverified user reads /me
- **WHEN** a logged-in user who is not identity-verified calls `GET /api/auth/me`
- **THEN** it responds as for any user, including `pending_onboarding_steps`

#### Scenario: Unverified user verifies email
- **WHEN** a logged-in user who is not identity-verified calls `POST /api/auth/verify-email` with a valid code
- **THEN** the email is verified as before

#### Scenario: Unverified user starts Kenni
- **WHEN** a logged-in user who is not identity-verified calls `POST /api/auth/kenni/start`
- **THEN** it is not refused by the identity check

### Requirement: Kenni disabled when unconfigured
When `KENNI_ISSUER` is unset, the `verify-identity` step SHALL NOT be pending
for any user and the identity check SHALL pass every user. Production SHALL
refuse to start when `KENNI_ISSUER` is unset. Configuration SHALL be read from
`KENNI_ISSUER`, `KENNI_CLIENT_ID`, `KENNI_CLIENT_SECRET` and
`KENNI_REDIRECT_URI`.

#### Scenario: Dev without Kenni
- **WHEN** `KENNI_ISSUER` is unset and a user who is not identity-verified logs in
- **THEN** `pending_onboarding_steps` does not contain `verify-identity`
- **AND** authenticated endpoints do not refuse the user for lack of identity verification

#### Scenario: Production without Kenni
- **WHEN** the backend starts in production with `KENNI_ISSUER` unset
- **THEN** it refuses to start

### Requirement: Staff can mark an account identity-verified
`UserAdmin` SHALL offer an action "Mark identity verified" that sets
`identity_verified_at` to now and `identity_verified_by` to `staff` on the
selected users without changing `kennitala`. `UserAdmin` SHALL offer a list
filter on `identity_verified_by`. A superuser created through
`create_superuser` SHALL have `identity_verified_by=staff`, and
`createsuperuser` SHALL NOT ask for a kennitala.

#### Scenario: Staff marks a user
- **WHEN** staff run "Mark identity verified" on an unverified user
- **THEN** `identity_verified_at` is set, `identity_verified_by` is `staff` and `kennitala` is unchanged
- **AND** the user no longer has `verify-identity` pending

#### Scenario: Filter by route
- **WHEN** staff filter the user list by `identity_verified_by = staff`
- **THEN** only staff-marked users are listed

#### Scenario: createsuperuser
- **WHEN** an operator runs `createsuperuser`
- **THEN** it does not prompt for a kennitala and the new user has `identity_verified_by=staff`

### Requirement: Registration does not collect a kennitala
`POST /api/auth/register` and `UserCreate` SHALL NOT have a `kennitala`
field, and the `/register` form SHALL NOT show one. The form SHALL NOT mention
Kenni.

#### Scenario: Register without kennitala
- **WHEN** a visitor submits `/register` with email, password and names
- **THEN** the account is created with `kennitala` null

#### Scenario: Form has no kennitala field
- **WHEN** a visitor opens `/register`
- **THEN** no kennitala input and no mention of Kenni is shown

#### Scenario: Contract updated
- **WHEN** `make extra-tests` runs in `src/django-backend/`
- **THEN** the committed `backend-openapi.json` has no `kennitala` in `UserCreate`

### Requirement: Kennitala is handled as PII
A kennitala SHALL NOT appear in any API response other than the owner's own
`GET /api/auth/me`, and SHALL NOT be written to logs. Nothing from Kenni other
than the kennitala SHALL be stored; tokens SHALL be discarded after the
callback and `offline_access` SHALL NOT be requested. The `/privacy` page
SHALL say what Kenni is, that the kennitala and nothing else from it is
stored, and why.

#### Scenario: Another user's profile
- **WHEN** any user fetches another user's data through any endpoint
- **THEN** the response contains no kennitala

#### Scenario: Refusal and conflict logs
- **WHEN** the callback refuses a number or clears it from another account
- **THEN** the log lines contain user ids and no kennitala

#### Scenario: Nothing else kept from Kenni
- **WHEN** a callback succeeds
- **THEN** no access, ID or refresh token from Kenni is stored, and the only fields changed are `kennitala`, the two verification fields and, if they were blank, the names

#### Scenario: Privacy page
- **WHEN** a visitor opens `/privacy`
- **THEN** it explains what Kenni is, that only the kennitala is stored from it, and why
