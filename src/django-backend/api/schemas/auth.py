from ninja import Schema
from pydantic import Field


class Token(Schema):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    is_verified: bool


class AccessToken(Schema):
    access_token: str
    token_type: str = "bearer"  # noqa: S105


class LoginRequest(Schema):
    email: str
    password: str


class VerifyEmailRequest(Schema):
    code: str


class VerifyEmailResponse(Schema):
    message: str
    is_verified: bool


class ResendVerificationResponse(Schema):
    message: str


class ForgotPasswordRequest(Schema):
    email: str


class ForgotPasswordResponse(Schema):
    message: str


class ForgotPasswordVerifyRequest(Schema):
    email: str
    code: str


class ForgotPasswordVerifyResponse(Schema):
    reset_token: str


class ForgotPasswordVerifyError(Schema):
    detail: str
    attempts_remaining: int


class ResetPasswordRequest(Schema):
    reset_token: str
    new_password: str


class ResetPasswordResponse(Schema):
    message: str


class KenniStartResponse(Schema):
    authorize_url: str


class KenniCallbackRequest(Schema):
    code: str = Field(min_length=1, max_length=2048)
    state: str = Field(min_length=1, max_length=64)
