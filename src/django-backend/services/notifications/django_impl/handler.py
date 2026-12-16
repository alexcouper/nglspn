from __future__ import annotations

import logging
from collections import defaultdict
from datetime import timedelta
from typing import TYPE_CHECKING

from django.utils import timezone

from apps.articles.models import Article, ArticleState
from apps.discussions.models import Discussion, live_q
from apps.follows.models import FollowedChannel
from apps.notifications.models import Notification, NotificationCadence
from services.articles.summary import derive_summary
from services.email.django_impl.article_digest import with_article_digest_relations
from services.images.django_impl.query import gallery_prefetch
from services.notifications import (
    NotificationAuthor,
    NotificationGroup,
    NotificationGroupKind,
    NotificationHeadlineKind,
    NotificationProject,
    NotificationSummary,
)
from services.notifications.handler_interface import NotificationHandlerInterface

if TYPE_CHECKING:
    from collections.abc import Iterable
    from uuid import UUID

    from apps.users.models import User

logger = logging.getLogger(__name__)

_BODY_EXCERPT_MAX = 240
_RETENTION_DAYS = 30


def _root_id(notification: Notification) -> UUID:
    return notification.discussion.parent_id or notification.discussion_id


def _actor_name(user: User | None) -> str:
    if user is None:
        return "Someone"
    if user.full_name:
        return user.full_name
    return user.first_name or user.email or "Someone"


def _plain_text_excerpt(text: str) -> str:
    """Truncate a body that is already plain text.

    Discussion bodies only. They are typed into a bare textarea and rendered
    with `whitespace-pre-wrap`, so there is no markup to flatten — and running
    `derive_summary` over one would mangle literal `[a](b)`, `<T>` and `> `
    that a commenter meant literally. Articles are markdown: use
    `derive_summary`.
    """
    text = text.strip()
    if len(text) <= _BODY_EXCERPT_MAX:
        return text
    return text[:_BODY_EXCERPT_MAX].rstrip() + "…"


def _build_group(rows: Iterable[Notification], root_id: UUID) -> NotificationGroup:
    from services import REPO  # noqa: PLC0415

    rows = sorted(rows, key=lambda n: n.discussion.created_at, reverse=True)
    latest = rows[0]
    project = latest.discussion.project

    headline_kind = NotificationHeadlineKind.STARTED
    for r in rows:
        if r.discussion.parent_id is not None:
            headline_kind = NotificationHeadlineKind.REPLIED
            break

    actor_names: list[str] = []
    seen: set[str] = set()
    for r in rows:
        name = _actor_name(r.discussion.author)
        if name not in seen:
            seen.add(name)
            actor_names.append(name)

    return NotificationGroup(
        kind=NotificationGroupKind.DISCUSSION,
        root_discussion_id=root_id,
        project=NotificationProject(
            id=project.id,
            slug=project.slug,
            title=project.title,
            image_url=REPO.project.get_project_icon_url(project),
        ),
        headline_kind=headline_kind,
        actor_names=actor_names,
        latest_body_excerpt=_plain_text_excerpt(latest.discussion.body),
        latest_event_at=latest.discussion.created_at,
        unread_count=len(rows),
        latest_comment_id=latest.discussion_id,
    )


def _article_listing_image_url(article: Article) -> str | None:
    hero = article.listing_image
    if hero is None:
        return None
    variants = list(hero.variants.all())
    thumb = next((v for v in variants if v.size == "thumb"), None)
    return thumb.url if thumb else hero.url


def _build_article_group(rows: list[Notification]) -> NotificationGroup:
    from services import REPO  # noqa: PLC0415

    rows = sorted(
        rows,
        key=lambda n: n.article.published_at or n.created_at,
        reverse=True,
    )
    latest = rows[0]
    article = latest.article
    project = article.project
    author = article.author
    return NotificationGroup(
        kind=NotificationGroupKind.ARTICLE,
        project=NotificationProject(
            id=project.id,
            slug=project.slug,
            title=project.title,
            image_url=REPO.project.get_project_icon_url(project),
        )
        if project is not None
        else None,
        author=NotificationAuthor(
            id=author.id, name=_actor_name(author), avatar_url=author.avatar_url
        )
        if author is not None
        else None,
        latest_event_at=article.published_at or latest.created_at,
        unread_count=len(rows),
        # Same rule as every other article surface (`ArticleOut.summary_display`,
        # `ArticleListItem.summary`, the digest email): the authored summary
        # wins, and the fallback is the one derivation in
        # `services/articles/summary.py`.
        latest_body_excerpt=article.summary
        or derive_summary(article.body, limit=_BODY_EXCERPT_MAX),
        article_id=article.id,
        article_slug=article.slug,
        article_title=article.title,
        channel_name=article.channel.name,
        article_image_url=_article_listing_image_url(article),
    )


class DjangoNotificationHandler(NotificationHandlerInterface):
    def create_notifications_for_discussion(self, discussion_id: UUID) -> None:
        try:
            discussion = Discussion.objects.select_related(
                "project", "author", "parent"
            ).get(id=discussion_id)
        except Discussion.DoesNotExist:
            logger.warning("Discussion %s not found for notification", discussion_id)
            return

        # Held while the discussion or its thread is hidden; sent once, by
        # whichever run first finds it live.
        claimed = Discussion.objects.filter(
            live_q(), pk=discussion.pk, notified_at=None
        ).update(notified_at=timezone.now())
        if not claimed:
            return

        recipients: set[User] = set()

        from services import REPO  # noqa: PLC0415

        for contributor in REPO.project.list_notifiable_contributors(
            discussion.project.id
        ):
            if contributor.user and contributor.user.is_active:
                recipients.add(contributor.user)

        root = discussion.parent if discussion.parent else discussion
        if discussion.parent and root.author and root.author.is_active:
            recipients.add(root.author)

        participant_ids = (
            Discussion.objects.filter(parent=root)
            .exclude(author__isnull=True)
            .values_list("author_id", flat=True)
            .distinct()
        )
        from apps.users.models import User as UserModel  # noqa: PLC0415

        participants = UserModel.objects.filter(id__in=participant_ids, is_active=True)
        recipients.update(participants)

        # Exclude the comment author
        if discussion.author:
            recipients.discard(discussion.author)

        for recipient in recipients:
            notification, created = Notification.objects.get_or_create(
                recipient=recipient,
                discussion=discussion,
                defaults={"email_cadence": recipient.discussion_email_frequency},
            )

            if created and notification.email_cadence == NotificationCadence.IMMEDIATE:
                self._send_immediate(notification, discussion)

    def create_notifications_for_article(self, article_id: UUID) -> None:
        """Fan out notifications for a published article.

        Following a channel means "I want this in my bell"; the per-user
        article_email_frequency snapshot on the row controls when (or whether)
        the email digest delivers it. No immediate-email path exists for
        articles. Backdated-publish suppression stays the caller's job —
        HANDLERS.articles.publish decides whether to invoke this.
        """
        try:
            article = Article.objects.select_related(
                "project", "channel", "channel__project", "author"
            ).get(pk=article_id)
        except Article.DoesNotExist:
            logger.warning("Article %s not found for notification", article_id)
            return

        if article.state != ArticleState.PUBLISHED or article.channel_id is None:
            return

        # By channel alone. A `FollowedChannel` only ever points at a channel
        # of its follow's target — the handlers are the only writers — so a
        # filter on the follow's project was redundant for a project article
        # and would exclude every person-follow for an author-owned one.
        followed = (
            FollowedChannel.objects.select_related("follow", "follow__user")
            .filter(channel_id=article.channel_id)
            .filter(follow__user__is_active=True)
        )

        author_id = article.author_id
        channel_project = article.channel.project
        # A person's channel has no project and is never the house channel.
        is_house_channel = (
            channel_project is not None and channel_project.is_house_project
        )
        article_published_at_iso = (
            article.published_at.isoformat() if article.published_at else None
        )

        for fc in followed:
            user = fc.follow.user
            if author_id is not None and user.pk == author_id:
                continue

            _notification, created = Notification.objects.get_or_create(
                recipient=user,
                article=article,
                defaults={
                    "email_cadence": user.article_email_frequency,
                    "in_app_read_at": None,
                },
            )
            if not created:
                continue

            if is_house_channel:
                # Single retro-analyzable line per recipient. Includes `never`
                # cadence — the silent-miss cohort is the most important number
                # for a ranking-day retro.
                logger.info(
                    "event=house_channel_article_enqueued "
                    "article_id=%s user_id=%s channel_id=%s "
                    "recipient_frequency=%s article_published_at=%s",
                    article.id,
                    user.id,
                    article.channel_id,
                    user.article_email_frequency,
                    article_published_at_iso,
                )

    def _send_immediate(
        self, notification: Notification, discussion: Discussion
    ) -> None:
        from services import HANDLERS  # noqa: PLC0415

        try:
            HANDLERS.email.send_discussion_notification_email(
                notification=notification,
                discussion=discussion,
            )
            notification.email_sent = True
            notification.email_sent_at = timezone.now()
            notification.save(update_fields=["email_sent", "email_sent_at"])
        except Exception:
            logger.exception(
                "Failed to send immediate notification %s", notification.id
            )

    def send_discussion_digest(self, cadence: str) -> None:
        if cadence == NotificationCadence.NEVER:
            return
        unsent = (
            Notification.objects.filter(
                email_cadence=cadence,
                email_sent=False,
                in_app_read_at__isnull=True,
                recipient__is_active=True,
                discussion__isnull=False,
            )
            # Hidden since the notification was made: not sent while hidden.
            .filter(live_q("discussion__"))
            .select_related(
                "recipient",
                "discussion",
                "discussion__project",
                "discussion__author",
            )
            .order_by("recipient_id", "created_at")
        )

        by_recipient: defaultdict[UUID, list[Notification]] = defaultdict(list)
        for notification in unsent:
            by_recipient[notification.recipient_id].append(notification)

        from services import HANDLERS  # noqa: PLC0415

        for _recipient_id, notifications in by_recipient.items():
            try:
                HANDLERS.email.send_discussion_digest_email(
                    notifications=notifications,
                )
                now = timezone.now()
                for notification in notifications:
                    notification.email_sent = True
                    notification.email_sent_at = now
                Notification.objects.bulk_update(
                    notifications, ["email_sent", "email_sent_at"]
                )
            except Exception:
                logger.exception(
                    "Failed to send discussion digest to user %s", _recipient_id
                )

    def send_article_digest(self, cadence: str) -> None:
        if cadence == NotificationCadence.NEVER:
            return
        unsent = with_article_digest_relations(
            Notification.objects.filter(
                email_cadence=cadence,
                email_sent=False,
                in_app_read_at__isnull=True,
                recipient__is_active=True,
                article__isnull=False,
            )
        ).order_by("recipient_id", "created_at")

        by_recipient: defaultdict[UUID, list[Notification]] = defaultdict(list)
        for notification in unsent:
            by_recipient[notification.recipient_id].append(notification)

        from services import HANDLERS  # noqa: PLC0415

        for _recipient_id, notifications in by_recipient.items():
            try:
                HANDLERS.email.send_article_digest_email(
                    notifications=notifications,
                )
                now = timezone.now()
                for notification in notifications:
                    notification.email_sent = True
                    notification.email_sent_at = now
                Notification.objects.bulk_update(
                    notifications, ["email_sent", "email_sent_at"]
                )
            except Exception:
                logger.exception(
                    "Failed to send article digest to user %s", _recipient_id
                )

    def list_unread_groups_for_user(
        self, user_id: UUID, limit: int = 50
    ) -> list[NotificationGroup]:
        from services import REPO  # noqa: PLC0415

        discussion_rows = list(
            REPO.notifications.list_unread_for_user(user_id).prefetch_related(
                gallery_prefetch("discussion__project__images")
            )
        )

        by_root: defaultdict[UUID, list[Notification]] = defaultdict(list)
        for r in discussion_rows:
            by_root[_root_id(r)].append(r)

        groups = [_build_group(rs, root_id) for root_id, rs in by_root.items()]

        article_rows = list(
            REPO.notifications.list_unread_articles_for_user(user_id)
            .select_related("article__listing_image")
            .prefetch_related(
                gallery_prefetch("article__project__images"),
                "article__listing_image__variants",
            )
        )
        by_article: defaultdict[UUID, list[Notification]] = defaultdict(list)
        for r in article_rows:
            by_article[r.article_id].append(r)
        groups.extend(_build_article_group(rs) for rs in by_article.values())

        groups.sort(key=lambda g: g.latest_event_at, reverse=True)
        return groups[:limit]

    def get_unread_summary_for_user(self, user_id: UUID) -> NotificationSummary:
        from services import REPO  # noqa: PLC0415

        count = REPO.notifications.count_unread_groups_for_user(user_id)
        return NotificationSummary(has_unread=count > 0, unread_group_count=count)

    def mark_thread_read_for_user(self, user_id: UUID, root_discussion_id: UUID) -> int:
        from services import REPO  # noqa: PLC0415

        return REPO.notifications.unread_rows_for_thread(
            user_id, root_discussion_id
        ).update(in_app_read_at=timezone.now())

    def mark_thread_read_for_comment(self, user_id: UUID, comment_id: UUID) -> int:
        try:
            d = Discussion.objects.values("id", "parent_id").get(id=comment_id)
        except Discussion.DoesNotExist:
            return 0
        root_id = d["parent_id"] or d["id"]
        return self.mark_thread_read_for_user(user_id, root_id)

    def mark_article_read_for_user(self, user_id: UUID, article_id: UUID) -> int:
        return Notification.objects.filter(
            recipient_id=user_id,
            article_id=article_id,
            in_app_read_at__isnull=True,
        ).update(in_app_read_at=timezone.now())

    def mark_all_read_for_user(self, user_id: UUID) -> int:
        return Notification.objects.filter(
            recipient_id=user_id, in_app_read_at__isnull=True
        ).update(in_app_read_at=timezone.now())

    def delete_old_read_notifications(self) -> int:
        cutoff = timezone.now() - timedelta(days=_RETENTION_DAYS)
        deleted, _ = Notification.objects.filter(
            in_app_read_at__isnull=False, in_app_read_at__lt=cutoff
        ).delete()
        return deleted
