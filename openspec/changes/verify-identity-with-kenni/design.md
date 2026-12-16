# Design: verify identity with Kenni

## Context

See [`proposal.md`](proposal.md) for motivation. Background on Kenni (OIDC
endpoints, the `national_id` and `audkenni_name` claims, no age claim, plain
logins are always a person, Web client type) and the pricing that sets the
plan (Grow; Pro only above ~290 verifications a month) is in the
[design doc](../../../docs/2026-12-16-kenni-identity-verification.md#kenni-in-brief);
not repeated here.

The mechanics that shape the decisions:

- Auth is a bearer token held by the browser, not a Django session
  ([keep-users-logged-in](../keep-users-logged-in/design.md)). A redirect back
  to the backend would arrive without the user.
- Onboarding steps are a registry in `services/registration/steps.py`
  (`verify-email` 100, `complete-profile` 200), evaluated live against the
  user; `/me` returns `pending_onboarding_steps`, and the web UI routes users
  with pending steps to `/onboarding` (`lib/auth-routing.ts`,
  `hooks/useRequireAuth.ts`). Step components are mapped in
  `src/components/onboarding/steps.ts`.
- `api/auth/security.py` has one `JWTAuth` instance used by every
  authenticated route. Some public routes resolve the viewer themselves with
  `get_optional_user` (`api/routers/_helpers.py`).
- `User.kennitala` is `unique, null=True`, written today from `UserCreate` at
  `/register` and checked for uniqueness in `services/users/`.

## Goals / Non-Goals

**Goals:**

- A kennitala on an account is proven, or absent.
- A logged-in account that has not proven one can do nothing through the API
  but finish onboarding.
- Dev, CI and e2e keep running with no Kenni account.

**Non-Goals:**

- Kenni as a login method. Possible later; not here.
- Renaming `is_verified` (stays "email verified").
- Age checks. Kenni has no age claim and there is no minimum age.
- Changing `trust_level`. Independent: an unverified account cannot post, so
  it never reaches the moderation queue.

## Decisions

### Verification, not login

Kenni runs once per account and leaves email and password as the login. We
pay per eID login, so once per account is also what keeps cost flat.

### Two fields, `is_verified` untouched

`identity_verified_at` (datetime, null) and `identity_verified_by`
(`"kenni"` | `"staff"`, blank). The step and the gate check
`identity_verified_at`. `by` records the route so staff-marked accounts are
visible in admin.

### Backend does the exchange; the callback lands on the web UI

`POST /api/auth/kenni/start` makes state, nonce and a PKCE (S256) verifier,
stores them bound to `user.id` for 10 minutes, and returns `authorize_url`.
They are stored in a table, `KenniAuthorization`, not the cache: production's
cache is per process, so a callback served by another worker would not find
them. One outstanding attempt per user, enforced by keying the row on the
user: a second `start` overwrites it. The callback deletes the row it uses.
Kenni redirects to the web UI at `/verify-identity/callback?code&state`, which
posts both to `POST /api/auth/kenni/callback` with the bearer token. The
backend checks the state belongs to this user, exchanges the code with the
client secret and verifier, validates the ID token (signature via JWKS,
`iss`, `aud`, `exp`, `nonce`; 30 s clock leeway), reads `national_id`,
discards the tokens, and applies the rules below. A JWKS with no usable signing
key is Kenni's fault (503); a key that does not verify the signature is a bad
token (400).

Both endpoints require a logged-in user. `start` is rate-limited to 5 a
minute and refuses (400) a user who is already identity-verified. The callback
re-reads the user under a row lock when it saves and refuses (400) one
verified since `start`, so an account verified in another tab cannot be
re-verified or have its kennitala changed. `callback` runs
`reject_cross_site` like `login`. Scopes are exactly
`openid national_id audkenni_name`; no `offline_access`.

Alternatives: an OIDC library. Not needed for one token exchange;
`pyjwt[crypto]` (`PyJWKClient`) is already a dependency.

### Callback rules

| Case | Result |
|------|--------|
| `national_id` on no other account | Save it, set `identity_verified_at`, `identity_verified_by=kenni` |
| On another account **verified by Kenni** | Refuse: "This kennitala already has an account." Log the user id pair, no number |
| On another account that is **unverified or staff-verified** | Clear it there (staff verification stays), save it here, verify. Log the user id pair, no number |
| Fails the kennitala checksum, or first digit 4–7 (company) | Refuse |

The proven number wins over a typed one because the typed one was never
proven and carries no information. Staff marking vouches for the person, not
the number they typed, so it does not protect the number; otherwise a typed
number on a staff-marked account would lock out its real owner for good. A mismatch between the user's own typed
number and Kenni's is not an error and not flagged; Kenni's overwrites it.
The checksum/company check should never fire with Kenni and is cheap.

If both `first_name` and `last_name` are blank, fill them from
`audkenni_name`: the last word is `last_name`, the rest `first_name`.

### Gate in the auth layer, opt-out per route

The onboarding redirect is a UI check; a bot skips it. So the check lives once
in `api/auth/security.py`: an authenticated request from a user who still owes
`verify-email` or `verify-identity` gets 403 with
`{"detail": "...", "onboarding_step": "verify-email" | "verify-identity"}`,
naming the first step owed. Email verification is gated too, closing the gap
in [moderation and user trust](../../../docs/2026-12-16-moderation-and-user-trust.md#related-gap-found-while-surveying);
it is gated with Kenni off as well. The 403 is not in the OpenAPI spec.

Routes opt out with `onboarding_auth`: `GET /me` (not `PUT`, which
`complete-profile` uses and which comes after `verify-identity`),
`/verify-email`, `/resend-verification`, Kenni `start` and `callback`.
`/refresh` and `/logout` take no access token, so the gate never sees them. A
new endpoint is blocked by default, and a test walks the Ninja router to prove
it.

Public routes that resolve an optional viewer (`get_optional_user`) treat a
viewer who owes a gated step as anonymous: no 403, nothing a logged-in viewer
would see.

The web UI's API client raises an event on a 403 with `onboarding_step`;
`AuthProvider` reloads `/me` and sends the user to `/onboarding` if a step is
pending. `/me` is opted out, so the reload cannot raise the event again.
Notifications are not polled while a step is pending.

Alternative: a check in each router. Rejected: every new endpoint would have
to remember it.

### Kenni off when unconfigured

`KENNI_ISSUER` unset → the `verify-identity` step is not registered as
pending and the identity check passes. This keeps dev, CI and e2e free of a
Kenni account.

Production refuses to start without it through a gunicorn `on_starting` hook
(`gunicorn.conf.py`); dev, CI and e2e do not run gunicorn. So the `KENNI_*`
secrets (Migration Plan step 6) must exist before this change deploys.

### Staff marking

`UserAdmin` action "Mark identity verified" sets `identity_verified_at=now`,
`identity_verified_by=staff`, and does not touch `kennitala`. It is also the
only route for someone without electronic ID. `create_superuser` sets
`identity_verified_at=now` and `identity_verified_by=staff`;
`REQUIRED_FIELDS = ["kennitala"]` goes. The kennitala is read-only in admin.

### Register without kennitala

`kennitala` leaves `/register` and `UserCreate` (**BREAKING**, regenerate
OpenAPI). The register form does not mention Kenni.

### Existing active accounts are staff-verified

Data migration `0024_mark_active_users_staff_verified` sets
`identity_verified_at=now`, `identity_verified_by=staff` on every
`is_active` user not yet verified, in one `UPDATE`. They never meet the Kenni
step. Inactive accounts are left unverified; if reactivated they meet the step
or staff mark them.

Their self-typed kennitalas stay in place, unproven, until Kenni overwrites
them or another account proves the same number (staff verification does not
protect the number, see Callback rules). No migration clears them.

### Kennitala is PII

Only in the owner's own `/me` response (today `/me` does not return it at
all; this permits, it does not require), never in logs, including the
callback's own log lines. `/privacy` gets a paragraph: what Kenni is, that we
store the kennitala and nothing else from it, and why.

## Risks / Trade-offs

- [Gating locks out every existing unverified user, staff included] → the
  data migration marks every active account staff-verified, in step 1.
- [Existing accounts keep unproven kennitalas] → accepted; the first person
  to prove the number through Kenni takes it from them.
- [Kenni down] → unverified accounts cannot get past onboarding; verified
  ones are unaffected because it is not a login method. Accepted.
- [Someone has a kennitala but no electronic ID] → staff marking.
- [Typed number on an unverified account silently cleared] → intended: it was
  never proven, and clearing it is what frees the real owner.
- [One verification fee per account, not per login] → about 26 kr each on
  Grow.

## Migration Plan

Build order from the design doc:

1. Fields, migration, admin action, `create_superuser` change. Data
   migration marking active users staff-verified.
2. Kenni client, `start` and `callback`, rules, tests. Config off by default.
3. Onboarding step and callback page in the web UI.
4. Identity check in the auth layer, with the allowlist.
5. Drop kennitala from `/register` and `UserCreate`; regenerate OpenAPI.
   Privacy text.
6. Register the Kenni app, set secrets in `naglasupan-hq`, turn it on.

Step 1, including the data migration, must land before step 4 ships, or
existing users are locked out. The start-up hook means step 6's secrets
must be set before steps 2–5 deploy, or production does not boot.

## Open Questions

None.
