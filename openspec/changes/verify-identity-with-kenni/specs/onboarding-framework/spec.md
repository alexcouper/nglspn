# Spec Delta

## MODIFIED Requirements

### Requirement: Me endpoint includes onboarding state
`GET /api/auth/me` SHALL include a `pending_onboarding_steps` field in the response. This field SHALL be a list of step identifiers (strings) representing the onboarding steps the user has not yet completed, in priority order. If the user has completed all steps, the list SHALL be empty. `GET /api/auth/me` SHALL answer a user who is not identity-verified, so that the web UI can route them to onboarding.

#### Scenario: Verified user with no pending steps
- **WHEN** a user with a verified email, a verified identity and a complete profile calls `GET /api/auth/me`
- **THEN** the response SHALL include `"pending_onboarding_steps": []`

#### Scenario: Unverified user
- **WHEN** a user who has not verified their email, but is identity-verified and has a complete profile, calls `GET /api/auth/me`
- **THEN** the response SHALL include `"pending_onboarding_steps": ["verify-email"]`

#### Scenario: New user with Kenni configured
- **WHEN** a newly registered user with names but no verified email and no verified identity calls `GET /api/auth/me` while `KENNI_ISSUER` is set
- **THEN** the response SHALL include `"pending_onboarding_steps": ["verify-email", "verify-identity"]`

#### Scenario: Multiple pending steps
- **WHEN** a user has two incomplete onboarding steps
- **THEN** the response SHALL include both step identifiers in priority order
