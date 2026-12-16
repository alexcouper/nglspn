from abc import ABC, abstractmethod
from uuid import UUID

from django.db.models import QuerySet

from apps.discussions.models import Discussion


class DiscussionQueryInterface(ABC):
    @abstractmethod
    def list_for_project(
        self, project_id: UUID, viewer_id: UUID
    ) -> QuerySet[Discussion]:
        """Threads on the project as `viewer_id` may read them: visible ones
        and the viewer's own, with replies filtered the same way. A thread
        hidden from the viewer hides its replies too."""

    @abstractmethod
    def get_for_viewer(self, discussion_id: UUID, viewer_id: UUID) -> Discussion:
        """One discussion, with replies, under the same rule as
        `list_for_project`."""
