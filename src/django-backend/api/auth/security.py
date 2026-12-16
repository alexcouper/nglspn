from typing import TYPE_CHECKING

from django.http import HttpRequest
from ninja.errors import AuthorizationError
from ninja.security import HttpBearer

from services import HANDLERS

from .jwt import get_user_from_token

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

    from apps.users.models import User


ONBOARDING_REFUSALS = {
    "verify-email": "Verify your email address to continue.",
    "verify-identity": "Verify your identity to continue.",
}


class OnboardingIncompleteError(AuthorizationError):
    """A logged-in user who still owes an onboarding step that gates the API.

    `api/main.py` answers it with 403 and the step's id, so the client can
    tell it from any other 403 and send the user to that step.
    """

    def __init__(self, step_id: str) -> None:
        self.step_id = step_id
        super().__init__(
            message=ONBOARDING_REFUSALS.get(step_id, "Finish onboarding to continue.")
        )

    def body(self) -> dict[str, str]:
        return {"detail": self.message, "onboarding_step": self.step_id}


def blocking_onboarding_step(user: "User") -> str | None:
    """The id of the first pending step that keeps `user` out of the API."""
    for step in HANDLERS.registration.get_pending_steps(user):
        if step.gates_api:
            return step.id
    return None


class JWTAuth(HttpBearer):
    """Bearer-token auth that also refuses users with unfinished onboarding.

    `allow_onboarding=True` opts a route out of the onboarding check. Only the
    routes a user needs to finish onboarding take it, so a new route is gated
    unless it says otherwise.
    """

    def __init__(self, *, allow_onboarding: bool = False) -> None:
        super().__init__()
        self.allow_onboarding = allow_onboarding

    def authenticate(
        self,
        request: HttpRequest,
        token: str,
    ) -> "AbstractUser | None":
        user = get_user_from_token(token)
        if user is None:
            return None
        if not self.allow_onboarding:
            step_id = blocking_onboarding_step(user)
            if step_id is not None:
                raise OnboardingIncompleteError(step_id)
        return user


# Every authenticated route uses `auth`. `onboarding_auth` is for the few a
# user needs while onboarding; the set is pinned by a test in
# api/auth/test_onboarding_gate.py.
auth = JWTAuth()
onboarding_auth = JWTAuth(allow_onboarding=True)


def require_admin(user: "AbstractUser | None") -> bool:
    """Check if user is admin/superuser."""
    return bool(user and user.is_superuser)


def require_moderator(user: "User | None") -> "User | tuple[int, dict[str, str]]":
    """The user, if a moderator; otherwise 404.

    404 rather than 403, so moderation endpoints reveal nothing to anyone else.
    Used like the `_helpers` resolvers: return the tuple when one comes back.
    """
    if user is None or not user.is_moderator:
        return 404, {"detail": "Not found"}
    return user
