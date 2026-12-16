from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from apps.users.models import User


class IdentityHandlerInterface(ABC):
    @abstractmethod
    def is_enabled(self) -> bool:
        """Whether Kenni is configured. Off, nobody is asked to verify."""

    @abstractmethod
    def start_kenni_verification(self, user: User) -> str:
        """Record a fresh state, nonce and PKCE verifier for `user` and return
        the Kenni URL to send the browser to.

        Raises `KenniDisabledError`, `AlreadyIdentityVerifiedError`, or
        `KenniUnavailableError` when discovery fails.
        """

    @abstractmethod
    def complete_kenni_verification(self, user: User, *, code: str, state: str) -> User:
        """Redeem `code` for the user's kennitala and mark them verified.

        The state is consumed whatever the outcome. Raises `KenniDisabledError`,
        `KenniUnavailableError`, `AlreadyIdentityVerifiedError` if the user was
        verified since `start`, or an `IdentityVerificationError` subclass.
        """

    @abstractmethod
    def mark_verified_by_staff(self, users: Iterable[User]) -> int:
        """Mark the not-yet-verified among `users` as verified by staff.
        Leaves `kennitala` alone. Returns how many changed."""
