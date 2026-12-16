class IdentityVerificationError(Exception):
    """A verification attempt that failed and should not be retried as is."""


class KenniDisabledError(Exception):
    def __init__(self) -> None:
        super().__init__("Identity verification is not enabled")


class AlreadyIdentityVerifiedError(Exception):
    def __init__(self) -> None:
        super().__init__("Identity already verified")


class KenniUnavailableError(Exception):
    """Kenni could not be reached, or answered with something unusable."""


class InvalidStateError(IdentityVerificationError):
    """Unknown, used, expired, or another user's state."""


class KenniRejectedError(IdentityVerificationError):
    """Kenni refused the code, or its ID token did not validate."""


class InvalidKennitalaError(IdentityVerificationError):
    """Fails the checksum or belongs to a company."""


class KennitalaTakenError(IdentityVerificationError):
    """Another identity-verified account holds the same kennitala."""
