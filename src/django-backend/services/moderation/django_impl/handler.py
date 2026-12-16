from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.articles.models import (
    Article,
    ArticleGlobalVisibility,
    ArticleSource,
    ArticleState,
)
from apps.discussions.models import Discussion, DiscussionModerationState
from apps.moderation.models import ModerationItem, ModerationReason, ModerationStatus
from apps.projects.models import Project, ProjectStatus
from apps.users.models import TrustLevel, User
from services.moderation.exceptions import NotModeratableError
from services.moderation.handler_interface import ModerationHandlerInterface

from .query import subject_lookup

if TYPE_CHECKING:
    from uuid import UUID

    from services.moderation.handler_interface import Subject

logger = logging.getLogger(__name__)

# One email per item, except that an author with an item already opened this
# recently does not trigger another: a bot posting a hundred times sends one.
EMAIL_QUIET_PERIOD = timedelta(hours=1)

_ARTICLE_ACCEPT_FROM = {
    ArticleGlobalVisibility.PENDING,
    ArticleGlobalVisibility.DEMOTED,
}
_PROJECT_ACCEPT_FROM = {ProjectStatus.PENDING, ProjectStatus.REJECTED}
_PROJECT_REJECT_FROM = {ProjectStatus.PENDING, ProjectStatus.APPROVED}
_DISCUSSION_ACCEPT_FROM = {
    DiscussionModerationState.PENDING,
    DiscussionModerationState.REJECTED,
}
_DISCUSSION_REJECT_FROM = {
    DiscussionModerationState.VISIBLE,
    DiscussionModerationState.PENDING,
}


def _trust_reason(author: User | None) -> str | None:
    if author is None or author.trust_level == TrustLevel.DISTRUSTED:
        return ModerationReason.DISTRUSTED_AUTHOR
    if author.trust_level == TrustLevel.ASSUMED:
        return ModerationReason.NEW_CONTENT
    return None


def _article_reason(article: Article) -> str | None:
    if article.source == ArticleSource.EXTERNAL:
        return ModerationReason.EXTERNAL_SOURCE
    return _trust_reason(article.author)


def _author_id(subject: Subject) -> UUID | None:
    if isinstance(subject, Project):
        return subject.creator_id
    return subject.author_id


def _enqueue_notification_after_commit(item_id: UUID) -> None:
    from api.tasks import email as email_tasks  # noqa: PLC0415

    def enqueue() -> None:
        try:
            email_tasks.send_moderation_notification.enqueue(str(item_id))
        except Exception:
            logger.exception("Failed to enqueue moderation notification %s", item_id)

    transaction.on_commit(enqueue)


def _locked(subject: Subject) -> Subject:
    """A fresh copy of the subject, locked for the length of the decision so
    two moderators deciding at once are serialised."""
    locked = type(subject).objects.select_for_update().get(pk=subject.pk)
    if isinstance(locked, Article) and locked.state != ArticleState.PUBLISHED:
        msg = "Only a published article can be moderated"
        raise NotModeratableError(msg)
    if isinstance(locked, Project) and locked.status == ProjectStatus.DRAFT:
        msg = "A draft project cannot be moderated"
        raise NotModeratableError(msg)
    return locked


def _set_discussion_state(discussion: Discussion, state: str) -> None:
    discussion.moderation_state = state
    # Not `updated_at`: it is what marks a discussion as edited for readers.
    Discussion.objects.filter(pk=discussion.pk).update(moderation_state=state)


def _accept_discussion(discussion: Discussion) -> None:
    """Make it visible and release whatever notifications it held: its own,
    and, for a thread, its replies' (a reply in a hidden thread waits for the
    thread). The task sends each discussion's notifications at most once, so
    accepting again after a reject sends nothing."""
    from services.discussions.django_impl.handler import (  # noqa: PLC0415
        enqueue_notifications_after_commit,
    )

    if discussion.moderation_state in _DISCUSSION_ACCEPT_FROM:
        _set_discussion_state(discussion, DiscussionModerationState.VISIBLE)
    held = [discussion.id] if discussion.notified_at is None else []
    if discussion.parent_id is None:
        held += Discussion.objects.filter(
            parent=discussion,
            moderation_state=DiscussionModerationState.VISIBLE,
            notified_at__isnull=True,
        ).values_list("id", flat=True)
    for discussion_id in held:
        enqueue_notifications_after_commit(discussion_id)


class DjangoModerationHandler(ModerationHandlerInterface):
    def submit_article(self, article: Article) -> ModerationItem | None:
        reason = _article_reason(article)
        if reason is None:
            return None
        return self._open(article, reason)

    def submit_project(self, project: Project) -> ModerationItem:
        return self._open(project, ModerationReason.PROJECT_REVIEW)

    def submit_discussion(self, discussion: Discussion) -> ModerationItem | None:
        reason = _trust_reason(discussion.author)
        if reason is None:
            return None
        return self._open(discussion, reason)

    def accept(self, subject: Subject, moderator: User) -> ModerationItem:
        # Local import: the registry in `services` builds this handler.
        from services import HANDLERS  # noqa: PLC0415

        with transaction.atomic():
            locked = _locked(subject)
            if isinstance(locked, Article):
                if locked.global_visibility in _ARTICLE_ACCEPT_FROM:
                    # Stamps `approved_at` and enqueues the follower fan-out,
                    # which is idempotent per recipient, so a re-accept after a
                    # reject delivers nothing twice.
                    HANDLERS.articles.set_global_visibility(
                        locked.id, ArticleGlobalVisibility.APPROVED
                    )
            elif isinstance(locked, Discussion):
                _accept_discussion(locked)
            elif locked.status in _PROJECT_ACCEPT_FROM:
                HANDLERS.project.approve(locked.id, moderator.id)
            return self._resolve(locked, ModerationStatus.ACCEPTED, moderator, note="")

    def reject(
        self,
        subject: Subject,
        moderator: User,
        note: str = "",
        *,
        distrust_author: bool = False,
    ) -> ModerationItem:
        from services import HANDLERS  # noqa: PLC0415

        with transaction.atomic():
            locked = _locked(subject)
            if isinstance(locked, Article):
                if locked.global_visibility != ArticleGlobalVisibility.DEMOTED:
                    HANDLERS.articles.set_global_visibility(
                        locked.id, ArticleGlobalVisibility.DEMOTED
                    )
            elif isinstance(locked, Discussion):
                if locked.moderation_state in _DISCUSSION_REJECT_FROM:
                    _set_discussion_state(locked, DiscussionModerationState.REJECTED)
            elif locked.status in _PROJECT_REJECT_FROM:
                HANDLERS.project.reject(locked.id, note)

            author_id = _author_id(locked)
            if distrust_author and author_id is not None:
                User.objects.filter(pk=author_id).update(
                    trust_level=TrustLevel.DISTRUSTED
                )
            return self._resolve(
                locked, ModerationStatus.REJECTED, moderator, note=note
            )

    def set_trust_level(self, user_id: UUID, trust_level: str) -> None:
        if trust_level not in TrustLevel.values:
            msg = f"invalid trust level: {trust_level!r}"
            raise ValueError(msg)
        User.objects.filter(pk=user_id).update(trust_level=trust_level)

    # ------------------------------------------------------------------

    def _open(self, subject: Subject, reason: str) -> ModerationItem:
        lookup = subject_lookup(subject)
        existing = ModerationItem.objects.filter(
            status=ModerationStatus.OPEN, **lookup
        ).first()
        if existing is not None:
            return existing

        author_id = _author_id(subject)
        try:
            # Inner atomic: a lost race on the one-open-item constraint must
            # not poison the caller's transaction.
            with transaction.atomic():
                item = ModerationItem.objects.create(
                    author_id=author_id, reason=reason, **lookup
                )
        except IntegrityError:
            return ModerationItem.objects.get(status=ModerationStatus.OPEN, **lookup)

        if not self._author_recently_queued(author_id, exclude=item):
            _enqueue_notification_after_commit(item.id)
        return item

    @staticmethod
    def _author_recently_queued(
        author_id: UUID | None, *, exclude: ModerationItem
    ) -> bool:
        if author_id is None:
            return False
        return (
            ModerationItem.objects.filter(
                author_id=author_id,
                status=ModerationStatus.OPEN,
                created_at__gte=timezone.now() - EMAIL_QUIET_PERIOD,
            )
            .exclude(pk=exclude.pk)
            .exists()
        )

    @staticmethod
    def _resolve(
        subject: Subject,
        status: str,
        moderator: User,
        *,
        note: str,
    ) -> ModerationItem:
        lookup = subject_lookup(subject)
        now = timezone.now()
        item = (
            ModerationItem.objects.select_for_update()
            .filter(status=ModerationStatus.OPEN, **lookup)
            .first()
        )
        if item is None:
            return ModerationItem.objects.create(
                author_id=_author_id(subject),
                reason=ModerationReason.MODERATOR_ACTION,
                status=status,
                note=note,
                resolved_by=moderator,
                resolved_at=now,
                **lookup,
            )
        item.status = status
        item.note = note
        item.resolved_by = moderator
        item.resolved_at = now
        item.save(update_fields=["status", "note", "resolved_by", "resolved_at"])
        return item
