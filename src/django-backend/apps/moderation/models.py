import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class ModerationReason(models.TextChoices):
    DISTRUSTED_AUTHOR = "distrusted_author", "Distrusted author"
    NEW_CONTENT = "new_content", "New content"
    EXTERNAL_SOURCE = "external_source", "External source"
    PROJECT_REVIEW = "project_review", "Project review"
    # A decision on a subject that had no open item: written already resolved.
    MODERATOR_ACTION = "moderator_action", "Moderator action"


class ModerationStatus(models.TextChoices):
    OPEN = "open", "Open"
    ACCEPTED = "accepted", "Accepted"
    REJECTED = "rejected", "Rejected"


SUBJECT_FIELDS = ("article", "project", "discussion")


def _exactly_one_subject() -> Q:
    condition = Q()
    for field in SUBJECT_FIELDS:
        only_this = Q(**{f"{field}__isnull": False})
        for other in SUBJECT_FIELDS:
            if other != field:
                only_this &= Q(**{f"{other}__isnull": True})
        condition |= only_this
    return condition


class ModerationItem(models.Model):
    """One review of one subject. Open while it waits; resolved rows are the
    subject's decision history."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    article = models.ForeignKey(
        "articles.Article",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="moderation_items",
    )
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="moderation_items",
    )
    discussion = models.ForeignKey(
        "discussions.Discussion",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="moderation_items",
    )

    # Nullable: an external article may have no User behind it.
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moderation_items",
    )
    reason = models.CharField(max_length=32, choices=ModerationReason.choices)
    status = models.CharField(
        max_length=16,
        choices=ModerationStatus.choices,
        default=ModerationStatus.OPEN,
    )
    note = models.TextField(blank=True, default="")
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="moderation_decisions",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "moderation_items"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["status", "-created_at"],
                name="moderation_status_idx",
            ),
            models.Index(
                fields=["author", "status", "-created_at"],
                name="moderation_author_status_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=_exactly_one_subject(),
                name="moderation_items_one_subject",
            ),
            *(
                models.UniqueConstraint(
                    fields=(field,),
                    condition=Q(status=ModerationStatus.OPEN)
                    & Q(**{f"{field}__isnull": False}),
                    name=f"moderation_items_one_open_{field}",
                )
                for field in SUBJECT_FIELDS
            ),
        ]

    def __str__(self) -> str:
        return f"{self.get_reason_display()} ({self.status}): {self.subject}"

    @property
    def subject(self) -> models.Model | None:
        return self.article or self.project or self.discussion

    @property
    def subject_type(self) -> str:
        for field in SUBJECT_FIELDS:
            if getattr(self, f"{field}_id") is not None:
                return field
        return ""
