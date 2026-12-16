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
Kenni redirects to the web UI at `/verify-identity/callback?code&state`, which
posts both to `POST /api/auth/kenni/callback` with the bearer token. The
backend checks the state belongs to this user, exchanges the code with the
client secret and verifier, validates the ID token (signature via JWKS,
`iss`, `aud`, `exp`, `nonce`), reads `national_id`, discards the tokens, and
applies the rules below.

Both endpoints require a logged-in user. `start` is rate-limited; `callback`
runs `reject_cross_site` like `login`. Scopes are exactly
`openid national_id audkenni_name`; no `offline_access`.

Alternatives: an OIDC library. Not needed for one token exchange;
`pyjwt[crypto]` (`PyJWKClient`) is already a dependency.

### Callback rules

| Case | Result |
|------|--------|
| `national_id` on no other account | Save it, set `identity_verified_at`, `identity_verified_by=kenni` |
| On another **verified** account | Refuse: "This kennitala already has an account." Log the user id pair, no number |
| On another **unverified** account | Clear it there, save it here, verify. Log it |
| Fails the kennitala checksum, or first digit 4–7 (company) | Refuse |

The proven number wins over a typed one because the typed one was never
proven and carries no information. A mismatch between the user's own typed
number and Kenni's is not an error and not flagged; Kenni's overwrites it.
The checksum/company check should never fire with Kenni and is cheap.

If both `first_name` and `last_name` are blank, fill them from
`audkenni_name`.

### Gate in the auth layer, opt-out per route

The onboarding redirect is a UI check; a bot skips it. So the identity check
lives once in `api/auth/security.py`: an authenticated request from a user
without `identity_verified_at` gets 403. The allowlisted routes (`/me`,
`/refresh`, `/logout`, `/verify-email`, `/resend-verification`, Kenni
`start` and `callback`) carry an opt-out flag. A new endpoint is blocked by
default, and a test walks the Ninja router to prove it.

Alternative: a check in each router. Rejected: every new endpoint would have
to remember it.

### Kenni off when unconfigured

`KENNI_ISSUER` unset → the `verify-identity` step is not registered as
pending and the identity check passes. Production refuses to start without
it. This keeps dev, CI and e2e free of a Kenni account.

### Staff marking

`UserAdmin` action "Mark identity verified" sets `identity_verified_at=now`,
`identity_verified_by=staff`, and does not touch `kennitala`. It is also the
only route for someone without electronic ID. `create_superuser` sets
`identity_verified_by=staff`; `REQUIRED_FIELDS = ["kennitala"]` goes.

### Register without kennitala

`kennitala` leaves `/register` and `UserCreate` (**BREAKING**, regenerate
OpenAPI). The register form does not mention Kenni.

### Existing typed kennitalas stay

They stay in place, unverified, until Kenni overwrites them or another
account proves the same number. No data migration clears them.

### Kennitala is PII

Only in the owner's own `/me` response (today `/me` does not return it at
all; this permits, it does not require), never in logs, including the
callback's own log lines. `/privacy` gets a paragraph: what Kenni is, that we
store the kennitala and nothing else from it, and why.

## Risks / Trade-offs

- [Gating locks out every existing unverified user, staff included] → mark
  known users in admin before step 4 ships; superusers are marked by
  `create_superuser` only from step 1 on, so existing ones need marking too.
- [Kenni down] → unverified accounts cannot get past onboarding; verified
  ones are unaffected because it is not a login method. Accepted.
- [Someone has a kennitala but no electronic ID] → staff marking.
- [Typed number on an unverified account silently cleared] → intended: it was
  never proven, and clearing it is what frees the real owner.
- [One verification fee per account, not per login] → about 26 kr each on
  Grow.

## Migration Plan

Build order from the design doc:

1. Fields, migration, admin action, `create_superuser` change. Mark known
   users.
2. Kenni client, `start` and `callback`, rules, tests. Config off by default.
3. Onboarding step and callback page in the web UI.
4. Identity check in the auth layer, with the allowlist.
5. Drop kennitala from `/register` and `UserCreate`; regenerate OpenAPI.
   Privacy text.
6. Register the Kenni app, set secrets in `naglasupan-hq`, turn it on.

Step 1 and the marking of known users must land before step 4 ships, or
they are locked out.

## Open Questions

- **Production start-up vs build order.** "Production must refuse to start
  without `KENNI_ISSUER`" and "config off by default" in step 2 clash if steps
  2–5 deploy before step 6 sets the secrets: prod would fail to boot. Decide
  whether the start-up check lands with step 6.
- **Email verification in the same gate.** The design says the check *can*
  also require `is_verified`, closing the gap in
  [moderation and user trust](../../../docs/2026-12-16-moderation-and-user-trust.md#related-gap-found-while-surveying).
  Not decided; the specs here gate on identity only.
- **Public routes with an optional viewer.** Routes that call
  `get_optional_user` are not "authenticated" in Ninja's sense. Does an
  unverified viewer get 403 there, get treated as anonymous, or pass as
  today? "A logged-in, unverified user sees only onboarding" suggests the UI
  hides them, but the server behaviour is not stated.
- **`/me` allowlist and methods.** `PUT /api/auth/me` is what
  `complete-profile` posts to. The allowlist names `/me` without a method;
  since `verify-identity` (150) runs before `complete-profile` (200) and
  `audkenni_name` usually fills the names, it matters only when it does not.
- **`/logout` is already unauthenticated** (keep-users-logged-in), so
  allowlisting it has no effect. Harmless.
- **Rate limit on `start`.** No figure given.
- **Splitting `audkenni_name`** into `first_name` / `last_name`. Not
  specified.
- **Callback for an already verified user.** Not covered by the rules table:
  re-verify, refuse, or no-op.
- **`create_superuser` and `identity_verified_at`.** The design sets only
  `identity_verified_by=staff`; the step and gate read
  `identity_verified_at`. Presumably both, as the admin action does.
- **403 body.** The gate's error shape, and whether the web UI reacts to it
  (e.g. sends the user to `/onboarding`), is not stated.
