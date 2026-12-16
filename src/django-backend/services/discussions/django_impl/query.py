from __future__ import annotations

from typing import TYPE_CHECKING

from django.db.models import Prefetch, QuerySet

from apps.discussions.models import Discussion, readable_by_q
from services.discussions.exceptions import DiscussionNotFoundError
from services.discussions.query_interface import DiscussionQueryInterface

if TYPE_CHECKING:
    from uuid import UUID


def _readable(viewer_id: UUID) -> QuerySet[Discussion]:
    replies = (
        Discussion.objects.filter(readable_by_q(viewer_id))
        .select_related("author")
        .order_by("created_at")
    )
    return (
        Discussion.objects.filter(readable_by_q(viewer_id))
        .select_related("author")
        .prefetch_related(Prefetch("replies", queryset=replies))
    )


class DjangoDiscussionQuery(DiscussionQueryInterface):
    def list_for_project(
        self, project_id: UUID, viewer_id: UUID
    ) -> QuerySet[Discussion]:
        return (
            _readable(viewer_id)
            .filter(project_id=project_id, parent__isnull=True)
            .order_by("-created_at")
        )

    def get_for_viewer(self, discussion_id: UUID, viewer_id: UUID) -> Discussion:
        try:
            return _readable(viewer_id).get(id=discussion_id)
        except Discussion.DoesNotExist:
            raise DiscussionNotFoundError from None
