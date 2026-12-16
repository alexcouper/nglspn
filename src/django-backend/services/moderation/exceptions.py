"""Domain exceptions for the moderation service."""


class ModerationError(Exception):
    """Base class for moderation-service-specific errors."""


class UnsupportedSubjectError(ModerationError):
    """The subject is of a kind the queue cannot decide on yet."""


class NotModeratableError(ModerationError):
    """The subject has not been published or submitted, so there is nothing
    to accept or reject."""
