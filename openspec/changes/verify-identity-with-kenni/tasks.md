# Tasks

Specs: [`specs/identity-verification/spec.md`](specs/identity-verification/spec.md),
[`specs/onboarding-framework/spec.md`](specs/onboarding-framework/spec.md).
Design: [`design.md`](design.md).

Tasks marked **(manual)** are for an operator, not an agent. 1.5 must be done
before section 4 ships, or known users are locked out.

## 1. Data model and admin

- [ ] 1.1 `apps/users/models.py`: add `identity_verified_at` (datetime, null)
  and `identity_verified_by` (`kenni` | `staff`, blank). Remove
  `REQUIRED_FIELDS = ["kennitala"]`. Add the migration; verify
  `uv run python manage.py makemigrations --check --dry-run` is clean.
- [ ] 1.2 `create_superuser` sets `identity_verified_by=staff` (and
  `identity_verified_at`, see design open questions). Test that
  `createsuperuser` does not prompt for a kennitala.
- [ ] 1.3 `apps/users/admin.py`: "Mark identity verified" action (sets
  `identity_verified_at=now`, `identity_verified_by=staff`, leaves
  `kennitala`) and a list filter on `identity_verified_by`. Tests for both.
- [ ] 1.4 Run `make lint` and `make test` in `src/django-backend/`.
- [ ] 1.5 **(manual)** After 1.1–1.3 deploy, mark known users (including
  existing superusers and staff) verified in Django admin. Must be done before
  section 4 ships.

## 2. Backend: Kenni client and endpoints

- [ ] 2.1 Settings `KENNI_ISSUER`, `KENNI_CLIENT_ID`, `KENNI_CLIENT_SECRET`,
  `KENNI_REDIRECT_URI`, all unset by default. With `KENNI_ISSUER` unset the
  feature is off.
- [ ] 2.2 Kenni client: discovery from `.well-known/openid-configuration`,
  authorize URL (scope `openid national_id audkenni_name`, S256 PKCE, state,
  nonce), token exchange with client secret and verifier, ID token
  validation with `PyJWKClient` (signature, `iss`, `aud`, `exp`, `nonce`).
  Tokens are discarded after reading `national_id` and `audkenni_name`.
- [ ] 2.3 `POST /api/auth/kenni/start`: logged-in only, rate-limited, stores
  state/nonce/verifier bound to `user.id` for 10 minutes, returns
  `authorize_url`.
- [ ] 2.4 `POST /api/auth/kenni/callback` `{code, state}`: logged-in only,
  `reject_cross_site`, checks the state belongs to this user, applies the
  rules table (design → Callback rules), fills blank names from
  `audkenni_name`, returns `UserResponse`. Log user ids only, never the
  kennitala.
- [ ] 2.5 Kennitala validation: checksum and first digit 4–7 refused.
- [ ] 2.6 Tests against a stubbed token endpoint and a test JWKS: one per row
  of the rules table, plus bad state, state of another user, expired state,
  bad nonce, bad signature, blank names filled, existing names kept, own
  typed number overwritten, no kennitala in log output.
- [ ] 2.7 `make extract-openapi`, commit `src/web-ui/backend-openapi.json`;
  verify `make lint`, `make extra-tests` and `make test`.

## 3. Web UI: onboarding step and callback page

- [ ] 3.1 Backend: register `verify-identity` at priority 150 in
  `services/registration/steps.py`, check `identity_verified_at` set, not
  pending when `KENNI_ISSUER` is unset. Tests for order and for Kenni off.
- [ ] 3.2 `npm run generate-types`.
- [ ] 3.3 Step component that calls `start` and redirects to `authorize_url`;
  map `verify-identity` to it in `src/components/onboarding/steps.ts`.
- [ ] 3.4 Page `/verify-identity/callback`: posts `code` and `state` to the
  callback, continues onboarding on success, shows the refusal message
  otherwise.
- [ ] 3.5 Strings in `src/i18n/auth/en.json`; none in components.
- [ ] 3.6 Vitest tests for the step and the callback page with the API
  mocked: success, "already has an account" refusal, other refusal.
- [ ] 3.7 Verify `make lint` and `make test` in `src/web-ui/`.

## 4. Backend: gate in the auth layer

- [ ] 4.1 `api/auth/security.py`: authenticated users without
  `identity_verified_at` get 403, unless the route opts out. Passes everyone
  when `KENNI_ISSUER` is unset.
- [ ] 4.2 Opt the allowlist out: `/me`, `/refresh`, `/logout`,
  `/verify-email`, `/resend-verification`, `kenni/start`, `kenni/callback`.
- [ ] 4.3 Test that walks every authenticated route of the Ninja router as an
  unverified user and asserts 403 outside the allowlist, and the allowlist
  works. Test that Kenni off passes everyone.
- [ ] 4.4 Production refuses to start with `KENNI_ISSUER` unset (see the
  design open question on when this lands relative to section 6).
- [ ] 4.5 Verify `make lint` and `make test` in `src/django-backend/`.

## 5. Register form and privacy

- [ ] 5.1 Remove `kennitala` from `UserCreate`, the register router and
  `services/users/` (handler data and the uniqueness check). Update tests.
- [ ] 5.2 `make extract-openapi`, commit `src/web-ui/backend-openapi.json`
  (**BREAKING**); `npm run generate-types`.
- [ ] 5.3 Remove the kennitala field from `/register`; no mention of Kenni.
  Update tests and e2e helpers that fill it.
- [ ] 5.4 `/privacy`: paragraph on what Kenni is, that only the kennitala is
  stored from it, and why. Strings in i18n.
- [ ] 5.5 Check no response other than the owner's `/me` contains
  `kennitala`.
- [ ] 5.6 Verify `make lint`, `make extra-tests` and `make test` in both
  services.

## 6. Turn it on

- [ ] 6.1 **(manual)** Register the Kenni app (type Web) on the Development
  plan; register redirect URIs for local
  (`http://localhost:3000/verify-identity/callback`) and production
  (`https://naglasupan.is/verify-identity/callback`).
- [ ] 6.2 **(manual)** Verify against real Kenni locally with a team member's
  own eID: new account, existing unverified account, refusal of a number
  already verified elsewhere.
- [ ] 6.3 **(manual)** Move to the Grow plan; set `KENNI_*` in
  `naglasupan-hq` and deploy.
- [ ] 6.4 Update the design doc's status line to say the change has landed;
  archive this change.
