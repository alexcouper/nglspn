from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib.auth import get_user_model
from django.db.models import Q

from apps.articles.models import Article
from apps.discussions.models import Discussion
from apps.moderation.models import ModerationItem, ModerationStatus
from apps.projects.models import Project
from apps.users.models import MODERATORS_GROUP
from services.moderation.query_interface import ModerationQueryInterface

if TYPE_CHECKING:
    from django.db.models import QuerySet

    from apps.users.models import User
    from services.moderation.handler_interface import Subject


def subject_lookup(subject: Subject) -> dict[str, Any]:
    """The ModerationItem filter (and create kwargs) naming `subject`."""
    if isinstance(subject, Article):
        return {"article": subject}
    if isinstance(subject, Project):
        return {"project": subject}
    if isinstance(subject, Discussion):
        return {"discussion": subject}
    msg = f"not a moderation subject: {type(subject).__name__}"
    raise TypeError(msg)


class DjangoModerationQuery(ModerationQueryInterface):
    def open_item_for(self, subject: Subject) -> ModerationItem | None:
        return ModerationItem.objects.filter(
            status=ModerationStatus.OPEN, **subject_lookup(subject)
        ).first()

    def history(self, subject: Subject) -> QuerySet[ModerationItem]:
        return (
            ModerationItem.objects.filter(**subject_lookup(subject))
            .exclude(status=ModerationStatus.OPEN)
            .select_related("resolved_by")
            .order_by("-resolved_at", "-created_at")
        )

    def moderators(self) -> QuerySet[User]:
        # The same rule as `User.is_moderator`, as a query.
        return (
            get_user_model()
            .objects.filter(is_active=True)
            .filter(Q(is_superuser=True) | Q(groups__name=MODERATORS_GROUP))
            .distinct()
        )
