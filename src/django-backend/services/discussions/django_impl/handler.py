from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from django.db import transaction
from django.utils import timezone

from apps.discussions.models import Discussion, DiscussionModerationState
from apps.users.models import TrustLevel, User
from services.discussions.exceptions import (
    DiscussionNotFoundError,
    NestedReplyNotAllowedError,
    NotDiscussionAuthorError,
)
from services.discussions.handler_interface import DiscussionHandlerInterface

if TYPE_CHECKING:
    from uuid import UUID

logger = logging.getLogger(__name__)


def enqueue_notifications_after_commit(discussion_id: UUID) -> None:
    """Queue the reply notifications for when the surrounding transaction
    commits. The task itself decides whether they are due."""
    from api.tasks.notifications import (  # noqa: PLC0415
        create_discussion_notifications,
    )

    def enqueue() -> None:
        try:
            create_discussion_notifications.enqueue(str(discussion_id))
        except Exception:
            logger.exception(
                "Failed to enqueue discussion notifications %s", discussion_id
            )

    transaction.on_commit(enqueue)


def _state_on_publish(author: User) -> str:
    if author.trust_level == TrustLevel.DISTRUSTED:
        return DiscussionModerationState.PENDING
    return DiscussionModerationState.VISIBLE


class DjangoDiscussionHandler(DiscussionHandlerInterface):
    def create_discussion(
        self,
        project_id: UUID,
        author_id: UUID,
        body: str,
        parent_id: UUID | None = None,
    ) -> Discussion:
        from services import HANDLERS  # noqa: PLC0415

        if parent_id is not None:
            try:
                parent = Discussion.objects.get(id=parent_id)
            except Discussion.DoesNotExist:
                raise DiscussionNotFoundError from None
            if parent.parent_id is not None:
                raise NestedReplyNotAllowedError
            # A thread nobody else can see takes replies from its author only;
            # to everyone else it does not exist.
            if (
                parent.moderation_state != DiscussionModerationState.VISIBLE
                and parent.author_id != author_id
            ):
                raise DiscussionNotFoundError
            project_id = parent.project_id

        author = User.objects.get(pk=author_id)
        with transaction.atomic():
            discussion = Discussion.objects.create(
                project_id=project_id,
                author=author,
                parent_id=parent_id,
                body=body,
                moderation_state=_state_on_publish(author),
            )
            HANDLERS.moderation.submit_discussion(discussion)
            # A pending discussion's notifications wait for its acceptance.
            if discussion.moderation_state == DiscussionModerationState.VISIBLE:
                enqueue_notifications_after_commit(discussion.id)

        return discussion

    def update_discussion(
        self, discussion_id: UUID, requesting_user_id: UUID, body: str
    ) -> Discussion:
        try:
            discussion = Discussion.objects.get(id=discussion_id)
        except Discussion.DoesNotExist:
            raise DiscussionNotFoundError from None

        if discussion.author_id != requesting_user_id:
            raise NotDiscussionAuthorError

        if body != discussion.body:
            discussion.body = body
            discussion.content_edited_at = timezone.now()
            discussion.save(update_fields=["body", "content_edited_at", "updated_at"])
        return discussion

    def delete_discussion(self, discussion_id: UUID, requesting_user_id: UUID) -> None:
        try:
            discussion = Discussion.objects.get(id=discussion_id)
        except Discussion.DoesNotExist:
            raise DiscussionNotFoundError from None

        if discussion.author_id != requesting_user_id:
            raise NotDiscussionAuthorError

        discussion.delete()
