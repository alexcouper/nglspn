from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from django.conf import settings

if TYPE_CHECKING:
    from collections.abc import Callable

    from apps.users.models import User


def _identity_verified_or_kenni_off(user: User) -> bool:
    # Without Kenni configured nobody can verify, so nobody is asked to.
    return not settings.KENNI_ISSUER or user.is_identity_verified


@dataclass(frozen=True)
class OnboardingStep:
    id: str
    priority: int
    check: Callable[[User], bool]
    # While pending, the API refuses the user everything outside onboarding
    # (`api/auth/security.py`).
    gates_api: bool = False


ONBOARDING_STEPS: list[OnboardingStep] = [
    OnboardingStep(
        id="verify-email",
        priority=100,
        check=lambda user: user.is_verified,
        gates_api=True,
    ),
    OnboardingStep(
        id="verify-identity",
        priority=150,
        check=_identity_verified_or_kenni_off,
        gates_api=True,
    ),
    OnboardingStep(
        id="complete-profile",
        priority=200,
        check=lambda user: bool(user.first_name.strip())
        or bool(user.last_name.strip()),
    ),
]
