# Identity verification with Kenni

Anyone can sign up today and type any ten digits as their kennitala. Nothing
checks it, and the field is `unique`, so a stranger can squat a real person's
number. This design makes a new account prove a real Icelandic kennitala once,
through [Kenni](https://www.kenni.is) (rafræn skilríki / Auðkennisappið). Until
it has, the account can do nothing but finish onboarding.

Status: in progress as OpenSpec change
[`verify-identity-with-kenni`](../openspec/changes/verify-identity-with-kenni/proposal.md).

## Scope

- Kenni is a **one-time verification step**, not a login method. Email and
  password stay the way people log in.
- It runs once per account, right after sign-up.
- Accounts that exist and are active at rollout skip it: a data migration marks
  them staff-verified. Their self-typed kennitalas stay stored and unproven;
  whoever proves one of those numbers through Kenni takes it over (rules
  below).
- Staff can mark an account verified by hand in Django admin. This is the only
  route for someone with a kennitala but no electronic ID.
- No minimum age.

"Log in with Kenni" instead of a password is a possible later change. It is not
in this one.

## Kenni in brief

From [developers.kenni.is](https://developers.kenni.is/docs), December 2026:

- Plain OpenID Connect, Authorization Code + PKCE (S256). Issuer
  `https://idp.kenni.is/<team-domain>`; endpoints come from
  `.well-known/openid-configuration`.
- Scope `national_id` gives claim `national_id` (the kennitala), with no consent
  screen. `audkenni_name` gives the name from the eID.
- No birthdate or age claim. A company cannot log in as itself without the
  paid delegation add-on and `prompt=delegation`, so a plain login is always a
  person.
- Application type "Web": confidential client with a secret. Redirect URIs are
  exact matches, one per environment.

Cost, per [the pricing page](https://www.kenni.is/pricing):

| Plan | Monthly | Per eID login | Notes |
|------|---------|---------------|-------|
| Development | 0 | 0 for team members (20 included) | Only team members can sign in. Enough for local dev |
| Grow | 500 kr | 26 kr | Enough for production |
| Pro | 5,000 kr | 10,4 kr | Adds test users |

We pay once per verified account, not per login. Pro only pays off above about
290 verifications a month. Start on Grow.

## Data model

`User` gets:

```
identity_verified_at   datetime, null
identity_verified_by   "kenni" | "staff", blank
```

`is_verified` keeps its current meaning (email verified). Renaming it is out of
scope; the new name says what it checks.

`kennitala` stays `unique, null=True`, but is only written by the Kenni
callback. `REQUIRED_FIELDS = ["kennitala"]` goes, so `createsuperuser` stops
asking for it.

Existing self-typed kennitalas stay in place, unverified. Kenni's value
overwrites them on verification. A mismatch is not an error and is not flagged:
the typed number was never proven, so it carries no information worth keeping.
Overwriting it also frees it, so the person whose number it really was can
register.

## Flow

```
web-ui                         backend                         Kenni
  │ POST /api/auth/kenni/start ──▶│ make state, nonce, PKCE verifier
  │◀── { authorize_url } ─────────│ store them, bound to user.id (10 min)
  │ redirect ─────────────────────────────────────────────────▶│ eID login
  │◀── /verify-identity/callback?code&state ───────────────────│
  │ POST /api/auth/kenni/callback {code, state} ─▶│
  │                               │ check state belongs to this user
  │                               │ POST token endpoint (secret + verifier)
  │                               │ validate ID token: sig (JWKS), iss, aud,
  │                               │   exp, nonce
  │                               │ read national_id, discard tokens
  │◀── UserResponse ──────────────│ apply rules below, save
```

Both endpoints need a logged-in user. The callback lands on a web-ui page, not
the backend, because auth is a bearer token in the browser, not a Django
session. `start` is rate-limited, `callback` runs `reject_cross_site` like
`login`.

Request only `openid national_id audkenni_name`. No `offline_access`: we keep
nothing from Kenni except the kennitala.

ID token checks use `pyjwt[crypto]` (`PyJWKClient`), already a dependency. No
OIDC library needed for one token exchange.

### Rules on callback

| Case | Result |
|------|--------|
| `national_id` not on any other account | Save it, set `identity_verified_at`, `identity_verified_by=kenni` |
| Same number on another account **verified by Kenni** | Refuse: "This kennitala already has an account." Log the user id pair, no number |
| Same number on another account **unverified or staff-verified** (typed, never proven) | The proven one wins: clear it on the other account (a staff verification stays), save it here. Log the user id pair, no number |
| Fails kennitala checksum, or first digit 4–7 (company) | Refuse. Should not happen with Kenni; cheap to check |

If the user's first and last name are blank, fill them from `audkenni_name`.

## Gating

- **Onboarding.** New step in `services/registration/steps.py`:
  `verify-identity`, priority 150, between email (100) and profile (200). The
  web UI already sends users with `pending_onboarding_steps` to `/onboarding`
  after login (`lib/auth-routing.ts`, `hooks/useRequireAuth.ts`), so an
  unverified user hits the step at login with no extra login code. Existing
  active users are already staff-verified by the rollout migration; an inactive
  account reactivated later is the case that meets it.
  The step component goes in `components/onboarding/steps`.
- **Server.** The onboarding redirect is only a UI check; a bot calling the API
  skips it. So every authenticated endpoint refuses (403) a user who is not
  identity-verified, except an allowlist: `/me`, `/refresh`, `/logout`,
  `/verify-email`, `/resend-verification`, and the two Kenni endpoints. Do it
  once, in the auth layer (`api/auth/security.py`), with the allowlist as an
  opt-out flag on those routes, not as a check sprinkled into each router; a
  new endpoint is then blocked by default. The same check can require
  `is_verified`, which closes the email-verification gap noted in
  [moderation and user trust](2026-12-16-moderation-and-user-trust.md#related-gap-found-while-surveying).
- **Register form.** The kennitala field goes from `/register` and from
  `UserCreate`. `BREAKING` for the API: regenerate `backend-openapi.json`. The
  form does not mention Kenni; the user meets it as the next onboarding step.

A logged-in, unverified user sees only onboarding. Logged-out visitors read
public pages as today.

## Admin

- `UserAdmin` action "Mark identity verified": sets `identity_verified_at=now`,
  `identity_verified_by=staff`. Does not touch `kennitala`.
- List filter on `identity_verified_by`.
- Superusers created by `create_superuser` get `identity_verified_by=staff`.

## Config

```
KENNI_ISSUER          https://idp.kenni.is/<team-domain>
KENNI_CLIENT_ID       @<team-domain>/web
KENNI_CLIENT_SECRET   secret, in naglasupan-hq
KENNI_REDIRECT_URI    https://naglasupan.is/verify-identity/callback
```

Register one redirect URI per environment (prod, local
`http://localhost:3000/...`). If `KENNI_ISSUER` is unset the step is hidden
and never pending, so `blocking_onboarding_step` (the `gates_api` check that
every route not on `onboarding_auth` runs) does not refuse for it; dev, CI and
e2e run without Kenni.
Production must refuse to start without it.

## Privacy

Kennitala is PII. It never goes into a response other than the owner's own
`/me`, never into logs, and the `/privacy` page needs a paragraph: what Kenni
is, that we store the kennitala and nothing else from it, and why.
The email to users about the policy change is drafted in
[2026-12-16-privacy-policy-update-email.md](2026-12-16-privacy-policy-update-email.md).

## Tests

- Backend: callback against a stubbed token endpoint and a test JWKS, one test
  per row of the rules table, plus bad state, wrong user for state, expired
  state, bad nonce, bad signature.
- Gating: walk the Ninja router's routes and assert every authenticated one
  returns 403 for an unverified user, except the allowlist. That catches new
  endpoints without a test of their own.
- Web UI: the onboarding step and the callback page, with the API mocked.
- Real Kenni by hand on the Development plan with a team member's own eID.

## Relation to trust levels

Independent. An unverified account cannot post, so it never reaches the
moderation queue. Verification does not change `trust_level`; a verified
account still starts at `assumed`.

## Build order

1. Fields, migration, admin action, `create_superuser` change. Data migration
   `0024_mark_active_users_staff_verified` marks every active user
   staff-verified; inactive users stay unverified.
2. Kenni client, `start` and `callback`, rules, tests. Config off by default.
3. Onboarding step and callback page in the web UI; strings in
   `src/i18n/auth/en.json`.
4. The identity check in the auth layer, with the allowlist.
5. Drop kennitala from `/register` and `UserCreate`; regenerate the OpenAPI
   spec. Privacy page text.
6. Register the Kenni app, set secrets in `naglasupan-hq`, turn it on.

Step 1, with its data migration, must ship before step 4, or existing users get
locked out.
