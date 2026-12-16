from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any
from uuid import UUID

from django.contrib.auth import authenticate
from django.http import HttpRequest, HttpResponse, JsonResponse
from ninja import Router

from api.auth.cookies import (
    clear_refresh_cookie,
    read_refresh_cookie,
    set_refresh_cookie,
)
from api.auth.cross_site import reject_cross_site
from api.auth.jwt import (
    create_access_token,
    create_refresh_token,
    create_reset_token,
    verify_refresh_token,
    verify_token,
)
from api.auth.security import auth, onboarding_auth
from api.rate_limit import check_rate_limit
from api.schemas.article import ArticleOut, OwnArticleCreate, OwnArticleResponse
from api.schemas.auth import (
    AccessToken,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    ForgotPasswordVerifyError,
    ForgotPasswordVerifyRequest,
    ForgotPasswordVerifyResponse,
    KenniCallbackRequest,
    KenniStartResponse,
    LoginRequest,
    ResendVerificationResponse,
    ResetPasswordRequest,
    ResetPasswordResponse,
    Token,
    VerifyEmailRequest,
    VerifyEmailResponse,
)
from api.schemas.errors import Error
from api.schemas.project import ImageUploadCompleteRequest, PresignedUploadResponse
from api.schemas.user import (
    AvatarUploadRequest,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from api.tasks import email as email_tasks
from services import HANDLERS, REPO
from services.identity.exceptions import (
    AlreadyIdentityVerifiedError,
    IdentityVerificationError,
    KenniDisabledError,
    KennitalaTakenError,
    KenniUnavailableError,
)
from services.images.exceptions import ImageError
from services.images.handler_interface import FileMeta
from services.users.exceptions import (
    CodeExhaustedError,
    EmailAlreadyRegisteredError,
    RateLimitError,
    UserNotFoundError,
)
from services.users.handler_interface import RegisterUserInput

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

    from apps.articles.models import Article

logger = logging.getLogger(__name__)
router = Router()

VERIFICATION_CODE_EXPIRY_MINUTES = 15


@router.post(
    "/register",
    response={201: UserResponse, 400: Error, 429: Error},
    tags=["Authentication"],
)
def register(
    request: HttpRequest,
    payload: UserCreate,
) -> tuple[int, AbstractUser | Error]:
    rate_limit_response = check_rate_limit(request, "register", "5/m")
    if rate_limit_response:
        return rate_limit_response

    try:
        user = HANDLERS.users.register(
            RegisterUserInput(
                email=payload.email,
                password=payload.password,
                first_name=payload.first_name,
                last_name=payload.last_name,
            )
        )
    except EmailAlreadyRegisteredError:
        return 400, Error(
            detail="Registration failed. Please check your information and try again."
        )

    # Send verification email
    try:
        verification = HANDLERS.users.create_verification_code(
            user, VERIFICATION_CODE_EXPIRY_MINUTES
        )
        email_tasks.send_verification_email.enqueue(
            str(user.id), verification.code, VERIFICATION_CODE_EXPIRY_MINUTES
        )
    except Exception:
        logger.exception("Failed to send verification email during registration")

    return 201, user


@router.post(
    "/login",
    response={200: Token, 401: Error, 403: Error, 429: Error},
    tags=["Authentication"],
)
def login(
    request: HttpRequest,
    response: HttpResponse,
    payload: LoginRequest,
) -> dict[str, Any] | tuple[int, dict[str, str]]:
    # Sets a cookie, so a forged cross-site request must not get this far.
    cross_site_response = reject_cross_site(request)
    if cross_site_response:
        return cross_site_response

    rate_limit_response = check_rate_limit(request, "login", "5/m")
    if rate_limit_response:
        return rate_limit_response

    user = authenticate(request, username=payload.email, password=payload.password)

    if not user or user.is_system_user:
        return 401, {"detail": "Invalid credentials"}

    # Send verification email if user is not verified
    if not user.is_verified:
        try:
            verification = HANDLERS.users.create_verification_code(
                user, VERIFICATION_CODE_EXPIRY_MINUTES
            )
            email_tasks.send_verification_email.enqueue(
                str(user.id), verification.code, VERIFICATION_CODE_EXPIRY_MINUTES
            )
        except RateLimitError:
            pass  # Ignore rate limit - user already has a recent code
        except Exception:
            logger.exception("Failed to send verification email during login")

    set_refresh_cookie(response, create_refresh_token(user))

    return {
        "access_token": create_access_token(user.id),
        "token_type": "bearer",
        "is_verified": user.is_verified,
    }


@router.post(
    "/refresh",
    response={200: AccessToken, 401: Error, 403: Error},
    tags=["Authentication"],
)
def refresh_token_endpoint(
    request: HttpRequest,
    response: HttpResponse,
) -> dict[str, str] | tuple[int, dict[str, str]]:
    cross_site_response = reject_cross_site(request)
    if cross_site_response:
        return cross_site_response

    token = read_refresh_cookie(request)
    token_payload = verify_token(token) if token else None

    if not token_payload or token_payload.get("type") != "refresh":
        return 401, {"detail": "Invalid or expired refresh token"}

    try:
        user = REPO.users.get_by_id(UUID(token_payload["user_id"]))
    except UserNotFoundError:
        return 401, {"detail": "User not found"}

    if not user.is_active or user.is_system_user:
        return 401, {"detail": "Account is inactive"}

    auth_time = verify_refresh_token(token, user)
    if auth_time is None:
        return 401, {"detail": "Invalid or expired refresh token"}

    # Sliding expiry: the new token gets a fresh idle lifetime but keeps the
    # original login time. The old one is not revoked and dies at its own
    # expiry, so two tabs refreshing with the same token both succeed.
    set_refresh_cookie(response, create_refresh_token(user, auth_time=auth_time))

    return {"access_token": create_access_token(user.id), "token_type": "bearer"}


@router.post("/logout", response={204: None, 403: Error}, tags=["Authentication"])
def logout(
    request: HttpRequest, response: HttpResponse
) -> tuple[int, None] | JsonResponse:
    cross_site_response = reject_cross_site(request)
    if cross_site_response:
        return cross_site_response

    # No auth: an expired access token must not stop someone logging out. The
    # token itself is not revoked (nothing is stored to revoke); this only
    # removes it from the browser, which a script cannot do to an HttpOnly
    # cookie.
    clear_refresh_cookie(response)
    return 204, None


@router.get(
    "/me",
    response={200: UserResponse, 401: Error},
    auth=onboarding_auth,
    tags=["Authentication"],
)
def get_current_user_info(request: HttpRequest) -> AbstractUser:
    return request.auth


@router.put(
    "/me",
    response={200: UserResponse, 400: Error, 401: Error},
    auth=auth,
    tags=["Authentication"],
)
def update_current_user(
    request: HttpRequest,
    payload: UserUpdate,
) -> AbstractUser | tuple[int, Error]:
    user = request.auth

    # Update only provided fields
    for field, value in payload.dict(exclude_unset=True).items():
        setattr(user, field, value)

    # Reject if both names would be empty after update
    if not user.first_name.strip() and not user.last_name.strip():
        return 400, Error(detail="At least one name (first or last) is required")

    user.save()
    return user


# ----------------------------------------------------------------------
# Avatar. The same reserve → PUT → complete flow as project images, scoped
# to the caller; see services/users for the lifecycle.
# ----------------------------------------------------------------------


@router.post(
    "/me/avatar/upload-url",
    response={200: PresignedUploadResponse, 400: Error, 401: Error},
    auth=auth,
    tags=["Authentication"],
)
def get_avatar_upload_url(
    request: HttpRequest,
    payload: AvatarUploadRequest,
) -> PresignedUploadResponse | tuple[int, Error]:
    try:
        prepared = HANDLERS.users.create_avatar_upload(
            request.auth,
            FileMeta(
                filename=payload.filename,
                content_type=payload.content_type,
                file_size=payload.file_size,
            ),
        )
    except ImageError as exc:
        return 400, Error(detail=str(exc))

    return PresignedUploadResponse(
        image_id=prepared.image.id,
        upload_url=prepared.upload_url,
        method=prepared.method,
        headers=prepared.headers,
        storage_key=prepared.storage_key,
    )


@router.post(
    "/me/avatar/{image_id}/complete",
    response={200: UserResponse, 400: Error, 401: Error, 404: Error},
    auth=auth,
    tags=["Authentication"],
)
def complete_avatar_upload(
    request: HttpRequest,
    image_id: UUID,
    payload: ImageUploadCompleteRequest,
) -> AbstractUser | tuple[int, Error]:
    avatar = REPO.users.get_pending_avatar(request.auth, image_id)
    if avatar is None:
        return 404, Error(detail="Avatar upload not found")

    try:
        return HANDLERS.users.complete_avatar_upload(
            request.auth, avatar, width=payload.width, height=payload.height
        )
    except ImageError as exc:
        return 400, Error(detail=str(exc))


@router.delete(
    "/me/avatar",
    response={200: UserResponse, 401: Error},
    auth=auth,
    tags=["Authentication"],
)
def remove_avatar(request: HttpRequest) -> AbstractUser:
    return HANDLERS.users.remove_avatar(request.auth)


# ----------------------------------------------------------------------
# Author-owned articles. The caller's own writing, with no project behind it.
# Here beside /me/avatar rather than under /api/users/me, which would have to
# be registered ahead of `{user_id: UUID}` and read as a trick.
# ----------------------------------------------------------------------


@router.post(
    "/me/articles",
    response={201: ArticleOut, 401: Error},
    auth=auth,
    tags=["Authentication"],
)
def create_own_article(
    request: HttpRequest,
    payload: OwnArticleCreate,
) -> tuple[int, Article]:
    """A draft published under the caller's own name. No channel to choose:
    publish attaches the caller's personal one. System users and inactive
    accounts never get here: `auth` resolves tokens through
    `get_active_by_id`, which excludes both."""
    article = HANDLERS.articles.create_draft(
        author_id=request.auth.id, title=payload.title, body=payload.body
    )
    return 201, article


@router.get(
    "/me/articles",
    response={200: list[OwnArticleResponse], 401: Error},
    auth=auth,
    tags=["Authentication"],
)
def list_own_articles(request: HttpRequest) -> list[Article]:
    """Everything the caller wrote, of both kinds and in every state — the
    owner's profile list, with what its badges need."""
    return list(REPO.users.list_own_articles_for(request.auth.id))


@router.post(
    "/verify-email",
    response={200: VerifyEmailResponse, 400: Error, 401: Error, 429: Error},
    auth=onboarding_auth,
    tags=["Authentication"],
)
def verify_email(
    request: HttpRequest,
    payload: VerifyEmailRequest,
) -> VerifyEmailResponse | tuple[int, Error]:
    rate_limit_response = check_rate_limit(request, "verify_email", "5/m")
    if rate_limit_response:
        return rate_limit_response

    user = request.auth

    if user.is_verified:
        return VerifyEmailResponse(
            message="Email already verified",
            is_verified=True,
        )

    if HANDLERS.users.verify_code(user, payload.code):
        return VerifyEmailResponse(
            message="Email verified successfully",
            is_verified=True,
        )

    return 400, Error(detail="Invalid or expired verification code")


@router.post(
    "/resend-verification",
    response={200: ResendVerificationResponse, 400: Error, 401: Error},
    auth=onboarding_auth,
    tags=["Authentication"],
)
def resend_verification(
    request: HttpRequest,
) -> ResendVerificationResponse | tuple[int, Error]:
    user = request.auth

    if user.is_verified:
        return 400, Error(detail="Email already verified")

    try:
        verification = HANDLERS.users.create_verification_code(
            user, VERIFICATION_CODE_EXPIRY_MINUTES
        )
        email_tasks.send_verification_email.enqueue(
            str(user.id), verification.code, VERIFICATION_CODE_EXPIRY_MINUTES
        )
        return ResendVerificationResponse(message="Verification email sent")
    except RateLimitError:
        msg = "Please wait before requesting another verification code"
        return 400, Error(detail=msg)
    except Exception:
        logger.exception("Failed to send verification email")
        return 400, Error(detail="Failed to send verification email")


# ----------------------------------------------------------------------
# Identity verification with Kenni. `start` hands the browser the URL to
# log in at; Kenni sends it back to a web-ui page, which posts the code and
# state to `callback`. See docs/2026-12-16-kenni-identity-verification.md.
# ----------------------------------------------------------------------

KENNI_UNAVAILABLE = "Kenni is not responding. Please try again in a moment."


@router.post(
    "/kenni/start",
    response={
        200: KenniStartResponse,
        400: Error,
        401: Error,
        404: Error,
        429: Error,
        503: Error,
    },
    auth=onboarding_auth,
    tags=["Authentication"],
)
def start_kenni_verification(
    request: HttpRequest,
) -> KenniStartResponse | tuple[int, Error] | JsonResponse:
    rate_limit_response = check_rate_limit(request, "kenni_start", "5/m")
    if rate_limit_response:
        return rate_limit_response

    try:
        url = HANDLERS.identity.start_kenni_verification(request.auth)
    except KenniDisabledError as exc:
        return 404, Error(detail=str(exc))
    except AlreadyIdentityVerifiedError as exc:
        return 400, Error(detail=str(exc))
    except KenniUnavailableError:
        logger.exception("Kenni unavailable on start")
        return 503, Error(detail=KENNI_UNAVAILABLE)
    return KenniStartResponse(authorize_url=url)


@router.post(
    "/kenni/callback",
    response={
        200: UserResponse,
        400: Error,
        401: Error,
        403: Error,
        404: Error,
        409: Error,
        503: Error,
    },
    auth=onboarding_auth,
    tags=["Authentication"],
)
def complete_kenni_verification(  # noqa: PLR0911 - one return per refusal
    request: HttpRequest,
    payload: KenniCallbackRequest,
) -> AbstractUser | tuple[int, Error] | JsonResponse:
    cross_site_response = reject_cross_site(request)
    if cross_site_response:
        return cross_site_response

    try:
        return HANDLERS.identity.complete_kenni_verification(
            request.auth, code=payload.code, state=payload.state
        )
    except KenniDisabledError as exc:
        return 404, Error(detail=str(exc))
    except KennitalaTakenError:
        return 409, Error(detail="This kennitala already has an account.")
    except AlreadyIdentityVerifiedError as exc:
        return 400, Error(detail=str(exc))
    except IdentityVerificationError as exc:
        # The reason is ours to read, not the client's; it never holds the
        # kennitala.
        logger.warning(
            "Kenni verification failed: %s",
            exc,
            extra={"user_id": str(request.auth.id)},
        )
        return 400, Error(detail="Identity verification failed. Please try again.")
    except KenniUnavailableError:
        logger.exception("Kenni unavailable on callback")
        return 503, Error(detail=KENNI_UNAVAILABLE)


RESET_CODE_EXPIRY_MINUTES = 15
FORGOT_RESET_GENERIC_MESSAGE = (
    "If an account exists with that email, we've sent a reset code"
)


@router.post(
    "/forgot-password",
    response={200: ForgotPasswordResponse},
    tags=["Authentication"],
)
def forgot_password(
    request: HttpRequest,
    payload: ForgotPasswordRequest,
) -> ForgotPasswordResponse:
    try:
        reset_code = HANDLERS.users.create_password_reset_code(
            payload.email, RESET_CODE_EXPIRY_MINUTES
        )
        if reset_code:
            email_tasks.send_password_reset_email.enqueue(
                str(reset_code.user.id),
                reset_code.code,
                RESET_CODE_EXPIRY_MINUTES,
            )
    except RateLimitError:
        pass  # Silently ignore — don't reveal rate limiting
    except Exception:
        logger.exception("Failed to process forgot password request")

    return ForgotPasswordResponse(message=FORGOT_RESET_GENERIC_MESSAGE)


@router.post(
    "/forgot-password/verify",
    response={200: ForgotPasswordVerifyResponse, 400: ForgotPasswordVerifyError},
    tags=["Authentication"],
)
def forgot_password_verify(
    request: HttpRequest,
    payload: ForgotPasswordVerifyRequest,
) -> ForgotPasswordVerifyResponse | tuple[int, ForgotPasswordVerifyError]:
    try:
        result = HANDLERS.users.verify_password_reset_code(payload.email, payload.code)
    except CodeExhaustedError:
        return 400, ForgotPasswordVerifyError(
            detail="Too many failed attempts. Please request a new code.",
            attempts_remaining=0,
        )

    if result.user is None:
        return 400, ForgotPasswordVerifyError(
            detail="Invalid or expired code",
            attempts_remaining=result.attempts_remaining,
        )

    reset_token = create_reset_token(result.user.id)
    return ForgotPasswordVerifyResponse(reset_token=reset_token)


@router.post(
    "/reset-password",
    response={200: ResetPasswordResponse, 400: Error},
    tags=["Authentication"],
)
def reset_password(
    request: HttpRequest,
    payload: ResetPasswordRequest,
) -> ResetPasswordResponse | tuple[int, Error]:
    token_payload = verify_token(payload.reset_token)

    if not token_payload:
        return 400, Error(detail="Invalid or expired reset token")

    if token_payload.get("type") != "reset":
        return 400, Error(detail="Invalid token type")

    try:
        user = REPO.users.get_by_id(UUID(token_payload["user_id"]))
    except UserNotFoundError:
        return 400, Error(detail="Invalid or expired reset token")

    if user.is_system_user:
        return 400, Error(detail="Invalid or expired reset token")

    HANDLERS.users.reset_password(user, payload.new_password)
    return ResetPasswordResponse(message="Password updated successfully")
