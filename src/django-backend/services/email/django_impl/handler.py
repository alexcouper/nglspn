from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils import timezone

from apps.emails.models import (
    BroadcastEmailRecipient,
    BroadcastEmailStatus,
    SentEmail,
    SentEmailType,
)
from apps.moderation.models import ModerationReason
from services.email import EMAIL_LOGO_URL
from services.email.handler_interface import EmailHandlerInterface

from . import render_email
from .article_digest import build_article_digest
from .query import DjangoEmailQuery

if TYPE_CHECKING:
    from collections.abc import Sequence

    from apps.discussions.models import Discussion
    from apps.emails.models import BroadcastEmail
    from apps.moderation.models import ModerationItem
    from apps.notifications.models import Notification
    from apps.projects.models import Project
    from apps.users.models import User

logger = logging.getLogger(__name__)


def _log_sent_email(
    *,
    recipient: User | None,
    email_type: str,
    subject: str,
    to_email: str,
    success: bool = True,
    error_message: str = "",
    html_body: str = "",
    project: Project | None = None,
) -> None:
    try:
        SentEmail.objects.create(
            recipient=recipient,
            email_type=email_type,
            subject=subject,
            to_email=to_email,
            success=success,
            error_message=error_message,
            html_body=html_body,
            project=project,
        )
    except Exception:
        logger.exception("Failed to log sent email record for %s", to_email)


_REASON_TEXT = {
    ModerationReason.DISTRUSTED_AUTHOR: (
        "The author is distrusted, so this is hidden until a moderator accepts it."
    ),
    ModerationReason.NEW_CONTENT: (
        "New content from an author who is not yet trusted. It is already live."
    ),
    ModerationReason.EXTERNAL_SOURCE: (
        "This came from an external source and is hidden until a moderator accepts it."
    ),
    ModerationReason.PROJECT_REVIEW: (
        "A new project is waiting for review before it is listed."
    ),
}


def _moderation_email_content(item: ModerationItem) -> dict[str, object]:
    """Heading, title and author for one queue item.

    A project keeps the tip-off distinction the old new-project email made:
    a tip-off's submitter is not the project's maker, and the moderator
    should know that before approving it.
    """
    author = item.author
    content: dict[str, object] = {
        "reason_text": _REASON_TEXT.get(item.reason, ""),
        "author_name": (author.full_name or author.email) if author else "Unknown",
        "author_email": author.email if author else "",
        "is_community_tipoff": False,
    }
    if item.project is not None:
        is_tipoff = item.project.is_community_tipoff
        content["is_community_tipoff"] = is_tipoff
        content["subject_title"] = item.project.title
        content["heading"] = (
            "New tip-off submitted" if is_tipoff else "New project submitted"
        )
    elif item.article is not None:
        content["subject_title"] = item.article.title
        content["heading"] = (
            "New article to review"
            if item.reason == ModerationReason.NEW_CONTENT
            else "Article held for review"
        )
    else:
        discussion = item.discussion
        content["subject_title"] = (
            f"{discussion.project.title}: {_first_words(discussion.body)}"
        )
        content["heading"] = (
            "New discussion to review"
            if item.reason == ModerationReason.NEW_CONTENT
            else "Discussion held for review"
        )
    return content


_TITLE_WORDS = 8


def _first_words(text: str) -> str:
    words = text.split()
    head = " ".join(words[:_TITLE_WORDS])
    return f"{head}…" if len(words) > _TITLE_WORDS else head


def build_digest_groups(notifications: Sequence[Notification]) -> list[dict]:
    """Group notifications by project for digest emails.

    Each group's CTA deep-links to the latest comment id in that project group,
    so the recipient lands on the most recent comment when they click through.
    """
    groups_dict: dict[str, dict] = {}
    for n in notifications:
        project = n.discussion.project
        project_key = str(project.id)
        slug_or_id = project.slug or project.id
        if project_key not in groups_dict:
            groups_dict[project_key] = {
                "project_title": project.title,
                "project_url": (
                    f"{settings.FRONTEND_URL}/projects/{slug_or_id}"
                    f"?comment={n.discussion_id}#discussions"
                ),
                "comment_count": 0,
                "_latest_created_at": n.discussion.created_at,
            }
        else:
            entry = groups_dict[project_key]
            if n.discussion.created_at > entry["_latest_created_at"]:
                entry["_latest_created_at"] = n.discussion.created_at
                entry["project_url"] = (
                    f"{settings.FRONTEND_URL}/projects/{slug_or_id}"
                    f"?comment={n.discussion_id}#discussions"
                )
        groups_dict[project_key]["comment_count"] += 1

    return [
        {k: v for k, v in g.items() if not k.startswith("_")}
        for g in groups_dict.values()
    ]


class DjangoEmailHandler(EmailHandlerInterface):
    def send_verification_email(
        self,
        user: User,
        code: str,
        expires_minutes: int,
    ) -> None:
        context = {
            "code": code,
            "expiry_minutes": expires_minutes,
            "user_name": user.first_name or "there",
            "logo_url": EMAIL_LOGO_URL,
            "current_year": timezone.now().year,
        }
        html, text = render_email("verification_code", context)

        subject = "Verify your email - Naglasúpan"
        email = EmailMultiAlternatives(
            subject=subject,
            body=text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email],
        )
        email.attach_alternative(html, "text/html")
        try:
            email.send(fail_silently=False)
        except Exception:
            _log_sent_email(
                recipient=user,
                email_type=SentEmailType.VERIFICATION,
                subject=subject,
                to_email=user.email,
                success=False,
                error_message=f"Failed to send to {user.email}",
                html_body=html,
            )
            raise
        _log_sent_email(
            recipient=user,
            email_type=SentEmailType.VERIFICATION,
            subject=subject,
            to_email=user.email,
            html_body=html,
        )

    def send_password_reset_email(
        self,
        user: User,
        code: str,
        expires_minutes: int,
    ) -> None:
        context = {
            "code": code,
            "expiry_minutes": expires_minutes,
            "user_name": user.first_name or "there",
            "logo_url": EMAIL_LOGO_URL,
            "current_year": timezone.now().year,
        }
        html, text = render_email("password_reset_code", context)

        subject = "Reset your password - Naglasúpan"
        email = EmailMultiAlternatives(
            subject=subject,
            body=text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[user.email],
        )
        email.attach_alternative(html, "text/html")
        try:
            email.send(fail_silently=False)
        except Exception:
            _log_sent_email(
                recipient=user,
                email_type=SentEmailType.PASSWORD_RESET,
                subject=subject,
                to_email=user.email,
                success=False,
                error_message=f"Failed to send to {user.email}",
                html_body=html,
            )
            raise
        _log_sent_email(
            recipient=user,
            email_type=SentEmailType.PASSWORD_RESET,
            subject=subject,
            to_email=user.email,
            html_body=html,
        )

    def send_project_approved_email(self, project: Project, recipient: User) -> None:
        slug_or_id = project.slug or project.id
        context = {
            "user_name": recipient.first_name or "there",
            "project_title": project.title,
            "project_url": f"{settings.FRONTEND_URL}/projects/{slug_or_id}",
            "is_community_tipoff": project.is_community_tipoff,
            "logo_url": EMAIL_LOGO_URL,
            "current_year": timezone.now().year,
        }
        html, text = render_email("project_approved", context)

        subject = "Your project has been approved - Naglasúpan"
        email = EmailMultiAlternatives(
            subject=subject,
            body=text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient.email],
        )
        email.attach_alternative(html, "text/html")
        try:
            email.send(fail_silently=False)
        except Exception:
            _log_sent_email(
                recipient=recipient,
                email_type=SentEmailType.PROJECT_APPROVED,
                subject=subject,
                to_email=recipient.email,
                success=False,
                error_message=f"Failed to send to {recipient.email}",
                html_body=html,
                project=project,
            )
            raise
        _log_sent_email(
            recipient=recipient,
            email_type=SentEmailType.PROJECT_APPROVED,
            subject=subject,
            to_email=recipient.email,
            html_body=html,
            project=project,
        )

    def send_moderation_notification(
        self, item: ModerationItem, recipient: User
    ) -> None:
        context = {
            **_moderation_email_content(item),
            "moderation_url": f"{settings.FRONTEND_URL}/moderation",
            "logo_url": EMAIL_LOGO_URL,
            "current_year": timezone.now().year,
        }
        html, text = render_email("moderation_notification", context)

        subject = f"{context['heading']}: {context['subject_title']} - Naglasúpan"
        email = EmailMultiAlternatives(
            subject=subject,
            body=text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient.email],
        )
        email.attach_alternative(html, "text/html")
        try:
            email.send(fail_silently=False)
        except Exception:
            _log_sent_email(
                recipient=recipient,
                email_type=SentEmailType.MODERATION_NOTIFICATION,
                subject=subject,
                to_email=recipient.email,
                success=False,
                error_message=f"Failed to send to {recipient.email}",
                html_body=html,
                project=item.project,
            )
            raise
        _log_sent_email(
            recipient=recipient,
            email_type=SentEmailType.MODERATION_NOTIFICATION,
            subject=subject,
            to_email=recipient.email,
            html_body=html,
            project=item.project,
        )

    def send_broadcast(
        self,
        broadcast: BroadcastEmail,
        sent_by_user: User,
    ) -> tuple[int, int]:
        broadcast.status = BroadcastEmailStatus.SENDING
        broadcast.save(update_fields=["status"])

        success_count = 0
        failure_count = 0

        try:
            query = DjangoEmailQuery()
            html, text = query.render_broadcast_email(broadcast)
            recipients = query.resolve_broadcast_recipients(broadcast)

            for user in recipients.iterator():
                error_message = ""
                success = True
                try:
                    email = EmailMultiAlternatives(
                        subject=f"{broadcast.subject} - Naglasúpan",
                        body=text,
                        from_email=settings.ADMIN_FROM_EMAIL,
                        to=[user.email],
                    )
                    email.attach_alternative(html, "text/html")
                    email.send(fail_silently=False)
                except Exception:
                    logger.exception("Failed to send broadcast email to %s", user.email)
                    success = False
                    failure_count += 1
                    error_message = f"Failed to send to {user.email}"
                else:
                    success_count += 1

                BroadcastEmailRecipient.objects.create(
                    broadcast_email=broadcast,
                    user=user,
                    success=success,
                    error_message=error_message,
                )
        except Exception:
            broadcast.status = BroadcastEmailStatus.FAILED
            broadcast.save(update_fields=["status"])
            raise

        broadcast.status = BroadcastEmailStatus.SENT
        broadcast.sent_at = timezone.now()
        broadcast.sent_by = sent_by_user
        broadcast.save(update_fields=["status", "sent_at", "sent_by"])

        return success_count, failure_count

    def send_discussion_notification_email(
        self, notification: Notification, discussion: Discussion
    ) -> None:
        author_name = "Someone"
        if discussion.author:
            author_name = discussion.author.full_name or discussion.author.email

        recipient = notification.recipient
        slug_or_id = discussion.project.slug or discussion.project.id
        context = {
            "recipient_name": recipient.first_name or "there",
            "author_name": author_name,
            "author_initial": author_name[0].upper() if author_name else "?",
            "project_title": discussion.project.title,
            "comment_body": discussion.body[:500],
            "project_url": (f"{settings.FRONTEND_URL}/projects/{slug_or_id}"),
            "discussion_url": (
                f"{settings.FRONTEND_URL}/projects/{slug_or_id}"
                f"?comment={discussion.id}#discussions"
            ),
            "profile_url": f"{settings.FRONTEND_URL}/profile",
            "logo_url": f"{settings.S3_PUBLIC_URL_BASE}/email/logo.png",
            "current_year": timezone.now().year,
        }
        html, text = render_email("discussion_notification", context)

        subject = f"New comment on {discussion.project.title} - Naglasúpan"
        email = EmailMultiAlternatives(
            subject=subject,
            body=text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient.email],
        )
        email.attach_alternative(html, "text/html")
        try:
            email.send(fail_silently=False)
        except Exception:
            _log_sent_email(
                recipient=recipient,
                email_type=SentEmailType.DISCUSSION_NOTIFICATION,
                subject=subject,
                to_email=recipient.email,
                success=False,
                error_message=f"Failed to send to {recipient.email}",
                html_body=html,
            )
            raise
        _log_sent_email(
            recipient=recipient,
            email_type=SentEmailType.DISCUSSION_NOTIFICATION,
            subject=subject,
            to_email=recipient.email,
            html_body=html,
        )

    def send_discussion_digest_email(
        self, notifications: Sequence[Notification]
    ) -> None:
        if not notifications:
            return

        recipient = notifications[0].recipient

        context = {
            "recipient_name": recipient.first_name or "there",
            "groups": build_digest_groups(notifications),
            "site_url": settings.FRONTEND_URL,
            "profile_url": f"{settings.FRONTEND_URL}/profile",
            "logo_url": f"{settings.S3_PUBLIC_URL_BASE}/email/logo.png",
            "current_year": timezone.now().year,
        }
        html, text = render_email("discussion_digest", context)

        subject = "Discussion updates - Naglasúpan"
        email = EmailMultiAlternatives(
            subject=subject,
            body=text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient.email],
        )
        email.attach_alternative(html, "text/html")
        try:
            email.send(fail_silently=False)
        except Exception:
            _log_sent_email(
                recipient=recipient,
                email_type=SentEmailType.DISCUSSION_DIGEST,
                subject=subject,
                to_email=recipient.email,
                success=False,
                error_message=f"Failed to send to {recipient.email}",
                html_body=html,
            )
            raise
        _log_sent_email(
            recipient=recipient,
            email_type=SentEmailType.DISCUSSION_DIGEST,
            subject=subject,
            to_email=recipient.email,
            html_body=html,
        )

    def send_article_digest_email(self, notifications: Sequence[Notification]) -> None:
        if not notifications:
            return

        recipient = notifications[0].recipient

        digest = build_article_digest(notifications)
        html, text = render_email(digest.template_name, digest.context)

        subject = digest.subject
        email = EmailMultiAlternatives(
            subject=subject,
            body=text,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[recipient.email],
        )
        email.attach_alternative(html, "text/html")
        try:
            email.send(fail_silently=False)
        except Exception:
            _log_sent_email(
                recipient=recipient,
                email_type=SentEmailType.ARTICLE_DIGEST,
                subject=subject,
                to_email=recipient.email,
                success=False,
                error_message=f"Failed to send to {recipient.email}",
                html_body=html,
            )
            raise
        _log_sent_email(
            recipient=recipient,
            email_type=SentEmailType.ARTICLE_DIGEST,
            subject=subject,
            to_email=recipient.email,
            html_body=html,
        )
