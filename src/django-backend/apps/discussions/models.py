import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


class DiscussionModerationState(models.TextChoices):
    VISIBLE = "visible", "Visible"
    # Posted by a distrusted author; shown to nobody else until accepted.
    PENDING = "pending", "Pending"
    REJECTED = "rejected", "Rejected"


def live_q(prefix: str = "") -> Q:
    """Shown to everyone: visible, and so is the thread it belongs to.

    A reply stands or falls with its parent: hiding a thread hides its
    replies too. ``prefix`` walks the rule across a relation, as
    ``globally_visible_q`` does for articles.
    """
    visible = DiscussionModerationState.VISIBLE
    return Q(**{f"{prefix}moderation_state": visible}) & (
        Q(**{f"{prefix}parent__isnull": True})
        | Q(**{f"{prefix}parent__moderation_state": visible})
    )


def readable_by_q(viewer_id: object) -> Q:
    """What one viewer may read: everything live, plus their own posts
    whatever their state. Applied per level; a thread's root decides whether
    its replies are reached at all."""
    return Q(moderation_state=DiscussionModerationState.VISIBLE) | Q(
        author_id=viewer_id
    )


class Discussion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        "projects.Project",
        on_delete=models.CASCADE,
        related_name="discussions",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="discussions",
    )
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="replies",
    )
    body = models.TextField()
    moderation_state = models.CharField(
        max_length=16,
        choices=DiscussionModerationState.choices,
        default=DiscussionModerationState.VISIBLE,
    )
    # When the reply notifications went out. Null while they are held: a
    # pending discussion's go out on its first acceptance, and only once.
    notified_at = models.DateTimeField(null=True, blank=True)
    # See Article.content_edited_at.
    content_edited_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "discussions"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        prefix = "Reply" if self.parent else "Discussion"
        author = self.author.email if self.author else "deleted user"
        return f"{prefix} by {author} on {self.project}"

    @property
    def is_live(self) -> bool:
        visible = DiscussionModerationState.VISIBLE
        if self.moderation_state != visible:
            return False
        return self.parent_id is None or self.parent.moderation_state == visible
