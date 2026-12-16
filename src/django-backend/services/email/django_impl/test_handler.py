from unittest.mock import patch

import pytest

from apps.discussions.models import Discussion
from apps.emails.models import BroadcastEmailRecipient, SentEmail, SentEmailType
from apps.moderation.models import ModerationItem, ModerationReason
from apps.projects.models import ContributorRole, Project, ProjectContributor
from services import REPO
from services.email.django_impl import DjangoEmailHandler
from tests.factories import (
    ArticleFactory,
    BroadcastEmailFactory,
    DiscussionFactory,
    NotificationFactory,
    ProjectFactory,
    PublishedArticleFactory,
    UserFactory,
    make_broadcast_follower,
    make_moderator,
)

handler = DjangoEmailHandler()


@pytest.mark.django_db
class TestSendVerificationEmail:
    def test_sends_email_with_code(self, mailoutbox):
        user = UserFactory(first_name="Alice")

        handler.send_verification_email(user, "987654", expires_minutes=15)

        assert len(mailoutbox) == 1
        email = mailoutbox[0]
        assert email.to == [user.email]
        assert "Verify your email" in email.subject
        assert "987654" in email.body

    def test_sends_email_with_html_and_text_parts(self, mailoutbox):
        user = UserFactory(first_name="Bob")

        handler.send_verification_email(user, "654321", expires_minutes=15)

        assert len(mailoutbox) == 1
        email = mailoutbox[0]
        assert email.to == [user.email]
        assert email.subject == "Verify your email - Naglasúpan"
        assert "654321" in email.body  # plain text body
        assert len(email.alternatives) == 1
        html_content, mime_type = email.alternatives[0]
        assert mime_type == "text/html"
        assert "654321" in html_content
        assert "#ffffff" in html_content  # white background


@pytest.mark.django_db
class TestSendProjectApprovedEmail:
    def test_sends_email_with_html_and_text_parts(self, mailoutbox):
        recipient = UserFactory(first_name="Awesome")
        project = ProjectFactory(title="Awesome App", owner=recipient)

        handler.send_project_approved_email(project, recipient)

        assert len(mailoutbox) == 1
        email = mailoutbox[0]
        assert email.to == [recipient.email]
        assert email.subject == "Your project has been approved - Naglasúpan"
        assert "Awesome App" in email.body
        assert len(email.alternatives) == 1
        html_content, mime_type = email.alternatives[0]
        assert mime_type == "text/html"
        assert "Awesome App" in html_content

    def test_link_uses_slug_when_available(self, mailoutbox):
        recipient = UserFactory()
        project = ProjectFactory(slug="my-cool-project", owner=recipient)

        handler.send_project_approved_email(project, recipient)

        email = mailoutbox[0]
        assert "/projects/my-cool-project" in email.body
        assert f"/projects/{project.id}" not in email.body

    def test_link_falls_back_to_id_when_slug_missing(self, mailoutbox):
        recipient = UserFactory()
        project = ProjectFactory(slug="", owner=recipient)

        handler.send_project_approved_email(project, recipient)

        email = mailoutbox[0]
        assert f"/projects/{project.id}" in email.body

    def test_regular_project_copy_does_not_mention_tip_off(self, mailoutbox):
        recipient = UserFactory()
        project = ProjectFactory(
            title="Regular Thing",
            owner=recipient,
            is_community_tipoff=False,
        )

        handler.send_project_approved_email(project, recipient)

        email = mailoutbox[0]
        assert "your project" in email.body.lower()
        assert "tip-off" not in email.body.lower()
        html_content, _ = email.alternatives[0]
        assert "tip-off" not in html_content.lower()
        assert "Your project has been approved!" in html_content

    def test_community_tipoff_copy_uses_tip_off_phrasing(self, mailoutbox):
        tipster = UserFactory()
        seed = REPO.users.get_community_user()
        project = ProjectFactory(
            title="Spotted Gem",
            creator=tipster,
            _contributor=False,
        )
        ProjectContributor.objects.create(
            project=project, user=seed, role=ContributorRole.OWNER, full_edit=True
        )
        ProjectContributor.objects.create(
            project=project,
            user=tipster,
            role=ContributorRole.TIPSTER,
            full_edit=True,
        )
        project.refresh_from_db()
        assert project.is_community_tipoff is True

        handler.send_project_approved_email(project, tipster)

        email = mailoutbox[0]
        assert "your tip-off project" in email.body.lower()
        html_content, _ = email.alternatives[0]
        assert "your tip-off project" in html_content.lower()
        assert "Your tip-off has been approved!" in html_content
        assert "Your project has been approved!" not in html_content


def queued(subject, reason, author=None) -> ModerationItem:
    if isinstance(subject, Project):
        key = "project"
    elif isinstance(subject, Discussion):
        key = "discussion"
    else:
        key = "article"
    return ModerationItem.objects.create(author=author, reason=reason, **{key: subject})


def tipoff_project(**kwargs) -> Project:
    project = ProjectFactory(**kwargs)
    # The contributor post-generation recomputes the column; set it after.
    project.is_community_tipoff = True
    project.save(update_fields=["is_community_tipoff"])
    return project


@pytest.mark.django_db
class TestSendModerationNotification:
    def test_sends_to_the_moderator(self, mailoutbox):
        moderator = make_moderator()
        project = ProjectFactory(title="Brand New Idea")

        handler.send_moderation_notification(
            queued(project, ModerationReason.PROJECT_REVIEW), moderator
        )

        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == [moderator.email]

    def test_names_the_title_author_and_reason(self, mailoutbox):
        author = UserFactory(first_name="Anna", last_name="Jónsdóttir")
        article = PublishedArticleFactory(title="Kaupið núna")

        handler.send_moderation_notification(
            queued(article, ModerationReason.DISTRUSTED_AUTHOR, author),
            make_moderator(),
        )

        email = mailoutbox[0]
        assert email.subject == "Article held for review: Kaupið núna - Naglasúpan"
        assert "Anna Jónsdóttir" in email.body
        assert author.email in email.body
        assert "distrusted" in email.body

    def test_a_live_article_from_an_assumed_author_reads_as_new(self, mailoutbox):
        article = PublishedArticleFactory(title="Hello")

        handler.send_moderation_notification(
            queued(article, ModerationReason.NEW_CONTENT), make_moderator()
        )

        assert mailoutbox[0].subject == "New article to review: Hello - Naglasúpan"
        assert "already live" in mailoutbox[0].body

    def test_a_held_discussion_is_titled_by_project_and_first_words(
        self, mailoutbox, settings
    ):
        settings.FRONTEND_URL = "https://naglasupan.test"
        discussion = DiscussionFactory(
            project=ProjectFactory(title="Veðurvaktin"),
            body="Buy cheap watches today at the best prices in town ever",
        )

        handler.send_moderation_notification(
            queued(discussion, ModerationReason.DISTRUSTED_AUTHOR), make_moderator()
        )

        email = mailoutbox[0]
        assert email.subject == (
            "Discussion held for review: Veðurvaktin: Buy cheap watches today at"
            " the best prices… - Naglasúpan"
        )
        assert "https://naglasupan.test/moderation" in email.body

    def test_a_live_discussion_reads_as_new(self, mailoutbox):
        discussion = DiscussionFactory(project=ProjectFactory(title="P"), body="Hi")

        handler.send_moderation_notification(
            queued(discussion, ModerationReason.NEW_CONTENT), make_moderator()
        )

        assert mailoutbox[0].subject == "New discussion to review: P: Hi - Naglasúpan"

    def test_links_to_the_moderation_queue(self, mailoutbox, settings):
        settings.FRONTEND_URL = "https://naglasupan.test"

        handler.send_moderation_notification(
            queued(ProjectFactory(), ModerationReason.PROJECT_REVIEW),
            make_moderator(),
        )

        email = mailoutbox[0]
        assert "https://naglasupan.test/moderation" in email.body
        html, mime = email.alternatives[0]
        assert mime == "text/html"
        assert "https://naglasupan.test/moderation" in html

    def test_self_owned_project_has_no_tipoff_line(self, mailoutbox):
        project = ProjectFactory(title="My Own Thing")

        handler.send_moderation_notification(
            queued(project, ModerationReason.PROJECT_REVIEW), make_moderator()
        )

        email = mailoutbox[0]
        assert email.subject == "New project submitted: My Own Thing - Naglasúpan"
        html, _ = email.alternatives[0]
        assert "community tip-off" not in html

    def test_tipoff_project_says_so_in_subject_and_body(self, mailoutbox):
        project = tipoff_project(title="Spotted Thing")

        handler.send_moderation_notification(
            queued(project, ModerationReason.PROJECT_REVIEW), make_moderator()
        )

        email = mailoutbox[0]
        assert email.subject == "New tip-off submitted: Spotted Thing - Naglasúpan"
        tipoff_line = (
            "This is a community tip-off — the submitter is not the project's maker."
        )
        assert tipoff_line in email.body
        html, _ = email.alternatives[0]
        assert "community tip-off" in html

    def test_logs_the_sent_email(self):
        moderator = make_moderator()
        project = ProjectFactory()

        handler.send_moderation_notification(
            queued(project, ModerationReason.PROJECT_REVIEW), moderator
        )

        logged = SentEmail.objects.get(to_email=moderator.email)
        assert logged.email_type == SentEmailType.MODERATION_NOTIFICATION
        assert logged.recipient == moderator
        assert logged.project == project
        assert logged.success is True


@pytest.mark.django_db
class TestSendBroadcast:
    def _make_broadcast_with_recipients(self, count=2, **kwargs):
        admin = UserFactory(is_staff=True, is_superuser=True)
        users = [make_broadcast_follower("competition_results") for _ in range(count)]
        broadcast = BroadcastEmailFactory(
            email_type="competition_results",
            created_by=admin,
            **kwargs,
        )
        return broadcast, admin, users

    def test_sends_to_all_resolved_recipients(self, mailoutbox):
        broadcast, admin, users = self._make_broadcast_with_recipients(2)
        handler.send_broadcast(broadcast, admin)

        assert len(mailoutbox) == 2
        sent_to = {m.to[0] for m in mailoutbox}
        assert sent_to == {u.email for u in users}

    def test_sets_sent_at_and_sent_by(self):
        broadcast, admin, _ = self._make_broadcast_with_recipients(1)
        handler.send_broadcast(broadcast, admin)

        broadcast.refresh_from_db()
        assert broadcast.sent_at is not None
        assert broadcast.sent_by == admin

    def test_creates_delivery_records(self):
        broadcast, admin, users = self._make_broadcast_with_recipients(1)
        handler.send_broadcast(broadcast, admin)

        records = BroadcastEmailRecipient.objects.filter(broadcast_email=broadcast)
        assert records.count() == 1
        record = records.first()
        assert record.user == users[0]
        assert record.success is True
        assert record.error_message == ""

    def test_continues_on_individual_failure(self):
        broadcast, admin, _ = self._make_broadcast_with_recipients(2)
        call_count = 0

        with patch(
            "services.email.django_impl.handler.EmailMultiAlternatives.send",
        ) as mock_send:

            def fail_first(*args, **kwargs):
                nonlocal call_count
                call_count += 1
                if call_count == 1:
                    msg = "SMTP error"
                    raise Exception(msg)  # noqa: TRY002

            mock_send.side_effect = fail_first
            success_count, failure_count = handler.send_broadcast(broadcast, admin)

        assert success_count == 1
        assert failure_count == 1

    def test_records_error_messages(self):
        broadcast, admin, _ = self._make_broadcast_with_recipients(1)

        with patch(
            "services.email.django_impl.handler.EmailMultiAlternatives.send",
            side_effect=Exception("SMTP error"),
        ):
            handler.send_broadcast(broadcast, admin)

        record = BroadcastEmailRecipient.objects.get(broadcast_email=broadcast)
        assert record.success is False
        assert record.error_message != ""

    def test_returns_correct_counts(self, mailoutbox):
        broadcast, admin, _ = self._make_broadcast_with_recipients(2)
        success_count, failure_count = handler.send_broadcast(broadcast, admin)

        assert success_count == 2
        assert failure_count == 0

    def test_email_has_html_and_text_parts(self, mailoutbox):
        broadcast, admin, _ = self._make_broadcast_with_recipients(
            1,
            body_markdown="Hello **world**!",
        )
        handler.send_broadcast(broadcast, admin)

        email = mailoutbox[0]
        assert "Hello **world**!" in email.body
        assert len(email.alternatives) == 1
        html, mime = email.alternatives[0]
        assert mime == "text/html"
        assert "<strong>world</strong>" in html

    def test_email_subject_includes_naglasupan(self, mailoutbox):
        broadcast, admin, _ = self._make_broadcast_with_recipients(
            1,
            subject="Big News",
        )
        handler.send_broadcast(broadcast, admin)

        assert mailoutbox[0].subject == "Big News - Naglasúpan"


@pytest.mark.django_db
class TestSendDiscussionNotificationEmail:
    def test_sends_to_recipient(self, mailoutbox):
        project = ProjectFactory(title="Cool Project")
        discussion = DiscussionFactory(project=project, body="Great work!")
        notification = NotificationFactory(discussion=discussion)

        handler.send_discussion_notification_email(notification, discussion)

        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == [notification.recipient.email]

    def test_subject_includes_project_title(self, mailoutbox):
        project = ProjectFactory(title="Cool Project")
        discussion = DiscussionFactory(project=project)
        notification = NotificationFactory(discussion=discussion)

        handler.send_discussion_notification_email(notification, discussion)

        assert mailoutbox[0].subject == "New comment on Cool Project - Naglasúpan"

    def test_body_contains_comment_text(self, mailoutbox):
        discussion = DiscussionFactory(body="This is my comment")
        notification = NotificationFactory(discussion=discussion)

        handler.send_discussion_notification_email(notification, discussion)

        assert "This is my comment" in mailoutbox[0].body

    def test_has_html_and_text_parts(self, mailoutbox):
        discussion = DiscussionFactory(body="Hello there")
        notification = NotificationFactory(discussion=discussion)

        handler.send_discussion_notification_email(notification, discussion)

        email = mailoutbox[0]
        assert len(email.alternatives) == 1
        html, mime = email.alternatives[0]
        assert mime == "text/html"
        assert "Hello there" in html

    def test_uses_author_full_name(self, mailoutbox):
        author = UserFactory(first_name="María", last_name="García")
        discussion = DiscussionFactory(author=author)
        notification = NotificationFactory(discussion=discussion)

        handler.send_discussion_notification_email(notification, discussion)

        assert "María García" in mailoutbox[0].body

    def test_fallback_when_author_is_none(self, mailoutbox):
        discussion = DiscussionFactory(author=None)
        notification = NotificationFactory(discussion=discussion)

        handler.send_discussion_notification_email(notification, discussion)

        assert "Someone" in mailoutbox[0].body

    def test_truncates_long_body(self, mailoutbox):
        long_body = "x" * 1000
        discussion = DiscussionFactory(body=long_body)
        notification = NotificationFactory(discussion=discussion)

        handler.send_discussion_notification_email(notification, discussion)

        # The context passes body[:500], so the full 1000-char body should not appear
        assert long_body not in mailoutbox[0].body
        assert "x" * 500 in mailoutbox[0].body

    def test_cta_uses_comment_deep_link(self, mailoutbox):
        project = ProjectFactory(slug="my-app", title="My App")
        discussion = DiscussionFactory(project=project)
        notification = NotificationFactory(discussion=discussion)

        handler.send_discussion_notification_email(notification, discussion)

        expected = f"/projects/my-app?comment={discussion.id}#discussions"
        assert expected in mailoutbox[0].body
        html, _ = mailoutbox[0].alternatives[0]
        assert expected in html


@pytest.mark.django_db
class TestSendDiscussionDigestEmail:
    def test_cta_per_project_group_uses_latest_comment_deep_link(
        self, mailoutbox, settings
    ):
        from datetime import timedelta  # noqa: PLC0415

        from django.utils import timezone  # noqa: PLC0415

        from apps.notifications.models import Notification  # noqa: PLC0415

        recipient = UserFactory()
        project = ProjectFactory(slug="my-app", title="My App")
        older = DiscussionFactory(project=project)
        latest = DiscussionFactory(project=project)
        # Force ordering deterministically
        Notification.objects.all().delete()
        Notification.objects.filter(id__in=[]).update()
        n_old = NotificationFactory(recipient=recipient, discussion=older)
        n_new = NotificationFactory(recipient=recipient, discussion=latest)
        # Ensure created_at order is older < latest
        older.created_at = timezone.now() - timedelta(hours=2)
        older.save(update_fields=["created_at"])
        latest.created_at = timezone.now()
        latest.save(update_fields=["created_at"])
        n_old.discussion.refresh_from_db()
        n_new.discussion.refresh_from_db()

        handler.send_discussion_digest_email([n_old, n_new])

        html, _ = mailoutbox[0].alternatives[0]
        expected = f"/projects/my-app?comment={latest.id}#discussions"
        assert expected in html


def _article_notification(body="", summary="", **article_kwargs):
    return NotificationFactory(
        recipient=UserFactory(),
        discussion=None,
        article=ArticleFactory(body=body, summary=summary, **article_kwargs),
    )


@pytest.mark.django_db
class TestSendArticleDigestEmail:
    def test_single_article_renders_the_body_as_html(self, mailoutbox):
        notification = _article_notification(
            body="Winner: [Broadside](https://example.com/broadside)\n\n"
            "### Congratulations\n\n*Fast, tactical naval battles.*"
        )

        handler.send_article_digest_email([notification])

        html, _ = mailoutbox[0].alternatives[0]
        assert '<a href="https://example.com/broadside"' in html
        assert "<h3>Congratulations</h3>" in html
        assert "<em>Fast, tactical naval battles.</em>" in html
        assert "[Broadside]" not in html
        assert "### Congratulations" not in html

    def test_single_article_subject_is_project_and_title(self, mailoutbox):
        notification = _article_notification(
            title="Næsta stig", project=ProjectFactory(title="Broadside")
        )

        handler.send_article_digest_email([notification])

        assert mailoutbox[0].subject == "Broadside: Næsta stig"

    def test_house_project_subject_is_the_title_alone(self, mailoutbox):
        notification = _article_notification(
            title="Project Review: Næsta Stig",
            project=ProjectFactory(is_house_project=True),
        )

        handler.send_article_digest_email([notification])

        assert mailoutbox[0].subject == "Project Review: Næsta Stig"

    def test_text_part_carries_the_markdown_and_link(self, mailoutbox):
        notification = _article_notification(body="Plain **bold** text.")

        handler.send_article_digest_email([notification])

        text = mailoutbox[0].body
        assert "Plain **bold** text." in text
        assert f"/articles/{notification.article.id}" in text

    def test_logs_the_digest_with_its_subject(self):
        notification = _article_notification(
            title="Hello", project=ProjectFactory(title="P")
        )

        handler.send_article_digest_email([notification])

        logged = SentEmail.objects.get(email_type=SentEmailType.ARTICLE_DIGEST)
        assert logged.subject == "P: Hello"
