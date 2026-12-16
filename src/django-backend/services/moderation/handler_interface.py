from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from uuid import UUID

    from apps.articles.models import Article
    from apps.discussions.models import Discussion
    from apps.moderation.models import ModerationItem
    from apps.projects.models import Project
    from apps.users.models import User

    Subject = Article | Project | Discussion


class ModerationHandlerInterface(ABC):
    @abstractmethod
    def submit_article(self, article: Article) -> ModerationItem | None:
        """Queue a just-published article by its author's trust level.

        `trusted` authors get no item. Called inside the publish transaction;
        moderators are emailed after it commits.
        """

    @abstractmethod
    def submit_project(self, project: Project) -> ModerationItem:
        """Queue a project that has just entered `pending`, whoever its author."""

    @abstractmethod
    def submit_discussion(self, discussion: Discussion) -> ModerationItem | None:
        """Queue a just-posted discussion or reply by its author's trust
        level, as `submit_article` does."""

    @abstractmethod
    def accept(self, subject: Subject, moderator: User) -> ModerationItem:
        """Make the subject visible and resolve its open item, or record the
        decision as a new resolved item when nothing was open."""

    @abstractmethod
    def reject(
        self,
        subject: Subject,
        moderator: User,
        note: str = "",
        *,
        distrust_author: bool = False,
    ) -> ModerationItem:
        """Hide the subject and resolve its open item, or record the decision
        as a new resolved item when nothing was open."""

    @abstractmethod
    def set_trust_level(self, user_id: UUID, trust_level: str) -> None:
        """Change what the user's next posts do. Existing content is left
        alone; the queue handles that."""
