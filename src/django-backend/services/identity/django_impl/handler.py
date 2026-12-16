from __future__ import annotations

import logging
import secrets
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.users.models import IdentityVerifier, KenniAuthorization
from services.identity.exceptions import (
    AlreadyIdentityVerifiedError,
    InvalidKennitalaError,
    InvalidStateError,
    KenniDisabledError,
    KenniRejectedError,
    KennitalaTakenError,
)
from services.identity.handler_interface import IdentityHandlerInterface
from services.identity.kenni import KenniClient, KenniConfig
from services.identity.kennitala import is_personal_kennitala

if TYPE_CHECKING:
    from collections.abc import Iterable

    from apps.users.models import User

logger = logging.getLogger(__name__)

AUTHORIZATION_LIFETIME = timedelta(minutes=10)
NAME_MAX_LENGTH = 50


def _kenni_client() -> KenniClient:
    if not settings.KENNI_ISSUER:
        raise KenniDisabledError
    return KenniClient(
        KenniConfig(
            issuer=settings.KENNI_ISSUER,
            client_id=settings.KENNI_CLIENT_ID,
            client_secret=settings.KENNI_CLIENT_SECRET,
            redirect_uri=settings.KENNI_REDIRECT_URI,
        )
    )


def _consume_authorization(user: User, state: str) -> KenniAuthorization:
    authorization = KenniAuthorization.objects.filter(state=state).first()
    if authorization is None:
        msg = "Unknown or already used state"
        raise InvalidStateError(msg)
    if authorization.user_id != user.id:
        # Left in place: whoever replays another user's state must not be able
        # to burn it.
        logger.warning(
            "Kenni state presented by the wrong user",
            extra={
                "user_id": str(user.id),
                "state_user_id": str(authorization.user_id),
            },
        )
        msg = "State belongs to another user"
        raise InvalidStateError(msg)
    # The delete is the claim: of two concurrent callbacks, one deletes it.
    deleted, _ = KenniAuthorization.objects.filter(state=state).delete()
    if not deleted:
        msg = "State already used"
        raise InvalidStateError(msg)
    if authorization.expires_at <= timezone.now():
        msg = "State expired"
        raise InvalidStateError(msg)
    return authorization


def _split_name(full_name: str) -> tuple[str, str]:
    parts = full_name.split()
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0][:NAME_MAX_LENGTH], ""
    first = " ".join(parts[:-1])[:NAME_MAX_LENGTH]
    return first, parts[-1][:NAME_MAX_LENGTH]


class DjangoIdentityHandler(IdentityHandlerInterface):
    def is_enabled(self) -> bool:
        return bool(settings.KENNI_ISSUER)

    def start_kenni_verification(self, user: User) -> str:
        client = _kenni_client()
        if user.is_identity_verified:
            raise AlreadyIdentityVerifiedError

        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        code_verifier = secrets.token_urlsafe(64)
        # Discovery first, so an outage leaves no row behind.
        url = client.authorize_url(
            state=state, nonce=nonce, code_verifier=code_verifier
        )

        now = timezone.now()
        KenniAuthorization.objects.filter(expires_at__lte=now).delete()
        # The row is keyed by user, so this replaces any earlier attempt. Two
        # concurrent starts meet at the primary key: the loser's insert raises
        # IntegrityError, which update_or_create catches and turns into an
        # update, so the later write wins and one state stays live.
        KenniAuthorization.objects.update_or_create(
            user=user,
            defaults={
                "state": state,
                "nonce": nonce,
                "code_verifier": code_verifier,
                "created_at": now,
                "expires_at": now + AUTHORIZATION_LIFETIME,
            },
        )
        return url

    def complete_kenni_verification(self, user: User, *, code: str, state: str) -> User:
        client = _kenni_client()
        authorization = _consume_authorization(user, state)
        claims = client.verified_claims(
            code=code,
            code_verifier=authorization.code_verifier,
            nonce=authorization.nonce,
        )
        national_id = claims.get("national_id")
        if not isinstance(national_id, str) or not national_id:
            msg = "ID token has no national_id"
            raise KenniRejectedError(msg)
        if not is_personal_kennitala(national_id):
            logger.warning(
                "Kenni returned a kennitala that is not a person's",
                extra={"user_id": str(user.id)},
            )
            msg = "Not a personal kennitala"
            raise InvalidKennitalaError(msg)

        return self._apply_kennitala(user, national_id, claims)

    def _apply_kennitala(
        self, user: User, national_id: str, claims: dict[str, Any]
    ) -> User:
        try:
            self._save_kennitala(user, national_id, claims)
        except IntegrityError as exc:
            # Another account verified the same number between our read and
            # our write.
            logger.warning(
                "Kenni verification lost a race for the kennitala",
                extra={"user_id": str(user.id)},
            )
            raise KennitalaTakenError from exc

        logger.info("Kenni verification succeeded", extra={"user_id": str(user.id)})
        return user

    def _save_kennitala(
        self, user: User, national_id: str, claims: dict[str, Any]
    ) -> None:
        user_model = get_user_model()
        with transaction.atomic():
            # Re-read under a lock: a callback from another tab may have
            # verified this account since the request began.
            caller = user_model.objects.select_for_update().get(pk=user.pk)
            if caller.is_identity_verified:
                logger.warning(
                    "Kenni verification refused: account already verified",
                    extra={"user_id": str(user.id)},
                )
                raise AlreadyIdentityVerifiedError
            holder = (
                user_model.objects.select_for_update()
                .filter(kennitala=national_id)
                .exclude(pk=user.pk)
                .first()
            )
            # Only Kenni proves a kennitala. Staff verification vouches for the
            # person, not for the number they typed, so it does not protect it.
            if (
                holder is not None
                and holder.identity_verified_by == IdentityVerifier.KENNI
            ):
                logger.warning(
                    "Kenni verification refused: kennitala held by an account "
                    "Kenni verified",
                    extra={"user_id": str(user.id), "holder_id": str(holder.id)},
                )
                raise KennitalaTakenError
            if holder is not None:
                holder.kennitala = None
                holder.save(update_fields=["kennitala", "updated_at"])
                logger.info(
                    "Kenni verification took an unproven kennitala from another "
                    "account",
                    extra={"user_id": str(user.id), "holder_id": str(holder.id)},
                )

            user.kennitala = national_id
            user.identity_verified_at = timezone.now()
            user.identity_verified_by = IdentityVerifier.KENNI
            update_fields = [
                "kennitala",
                "identity_verified_at",
                "identity_verified_by",
                "updated_at",
            ]
            if not user.first_name.strip() and not user.last_name.strip():
                audkenni_name = claims.get("audkenni_name")
                if isinstance(audkenni_name, str):
                    user.first_name, user.last_name = _split_name(audkenni_name)
                    update_fields += ["first_name", "last_name"]
            user.save(update_fields=update_fields)

    def mark_verified_by_staff(self, users: Iterable[User]) -> int:
        user_model = get_user_model()
        return user_model.objects.filter(
            pk__in=[user.pk for user in users], identity_verified_at__isnull=True
        ).update(
            identity_verified_at=timezone.now(),
            identity_verified_by=IdentityVerifier.STAFF,
        )
