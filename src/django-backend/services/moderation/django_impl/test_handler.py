from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.articles.models import Article, ArticleGlobalVisibility, ArticleSource
from apps.moderation.models import ModerationItem, ModerationReason, ModerationStatus
from apps.projects.models import Project, ProjectStatus
from apps.users.models import TrustLevel
from services import HANDLERS, REPO
from services.moderation.django_impl.query import subject_lookup
from services.moderation.exceptions import (
    NotModeratableError,
    UnsupportedSubjectError,
)
from tests.factories import (
    ArticleFactory,
    DiscussionFactory,
    ProjectFactory,
    PublishedArticleFactory,
    UserFactory,
    make_moderator,
)

# ----------------------------------------------------------------------
# Factories
# ----------------------------------------------------------------------


def published_by(trust_level: str, **article_kwargs) -> Article:
    """An article published through the real hook by an author at `trust_level`."""
    author = UserFactory(trust_level=trust_level)
    article = ArticleFactory(
        project=ProjectFactory(owner=author), author=author, **article_kwargs
    )
    with patch("api.tasks.notifications.create_article_notifications"):
        return HANDLERS.articles.publish(article.id)


def published_article(visibility: str) -> Article:
    return PublishedArticleFactory(global_visibility=visibility)


def open_item_for(subject, *, author=None, created_at=None) -> ModerationItem:
    item = ModerationItem.objects.create(
        author=author, reason=ModerationReason.NEW_CONTENT, **subject_lookup(subject)
    )
    if created_at is not None:
        ModerationItem.objects.filter(pk=item.pk).update(created_at=created_at)
    return item


@contextmanager
def captured_notifications(django_capture_on_commit_callbacks):
    """Runs the after-commit enqueues and yields the patched task."""
    with (
        patch("api.tasks.email.send_moderation_notification") as task,
        django_capture_on_commit_callbacks(execute=True),
    ):
        yield task


# ----------------------------------------------------------------------
# Asserts
# ----------------------------------------------------------------------


def items_for(subject) -> list[ModerationItem]:
    return list(
        ModerationItem.objects.filter(**subject_lookup(subject)).order_by("created_at")
    )


def assert_single_open_item(subject, reason: str) -> ModerationItem:
    items = items_for(subject)
    assert len(items) == 1, f"expected one item, got {items}"
    assert items[0].status == ModerationStatus.OPEN
    assert items[0].reason == reason
    return items[0]


def assert_resolved(item: ModerationItem, status: str, moderator, note: str = ""):
    item.refresh_from_db()
    assert item.status == status
    assert item.resolved_by == moderator
    assert item.resolved_at is not None
    assert item.note == note


def visibility_of(article: Article) -> str:
    article.refresh_from_db()
    return article.global_visibility


def status_of(project: Project) -> str:
    project.refresh_from_db()
    return project.status


# ----------------------------------------------------------------------
# Items opened by the publish hooks
# ----------------------------------------------------------------------


@pytest.mark.django_db
class TestArticlePublishOpensItemsByTrust:
    def test_distrusted_author_is_queued_and_hidden(self):
        article = published_by(TrustLevel.DISTRUSTED)

        assert_single_open_item(article, ModerationReason.DISTRUSTED_AUTHOR)
        assert article.is_globally_visible is False

    def test_assumed_author_is_queued_and_live(self):
        article = published_by(TrustLevel.ASSUMED)

        assert_single_open_item(article, ModerationReason.NEW_CONTENT)
        assert article.is_globally_visible is True

    def test_trusted_author_is_not_queued(self):
        article = published_by(TrustLevel.TRUSTED)

        assert items_for(article) == []
        assert article.is_globally_visible is True

    def test_external_source_is_queued_whatever_the_author(self):
        article = published_by(
            TrustLevel.TRUSTED,
            source=ArticleSource.EXTERNAL,
            external_url="https://example.com/post",
        )

        assert_single_open_item(article, ModerationReason.EXTERNAL_SOURCE)

    def test_item_names_the_author(self):
        article = published_by(TrustLevel.ASSUMED)

        item = assert_single_open_item(article, ModerationReason.NEW_CONTENT)
        assert item.author_id == article.author_id


@pytest.mark.django_db
class TestProjectPublishOpensAnItem:
    @pytest.mark.parametrize("trust_level", list(TrustLevel))
    def test_every_trust_level_is_queued_for_project_review(self, trust_level):
        project = ProjectFactory(
            owner=UserFactory(trust_level=trust_level), status=ProjectStatus.PENDING
        )

        HANDLERS.moderation.submit_project(project)

        assert_single_open_item(project, ModerationReason.PROJECT_REVIEW)

    def test_a_second_submit_reuses_the_open_item(self):
        project = ProjectFactory()

        first = HANDLERS.moderation.submit_project(project)
        second = HANDLERS.moderation.submit_project(project)

        assert first.pk == second.pk
        assert len(items_for(project)) == 1


# ----------------------------------------------------------------------
# Moderator email
# ----------------------------------------------------------------------


@pytest.mark.django_db
class TestNotificationOnNewItem:
    def test_a_new_item_enqueues_one_email_after_commit(
        self, django_capture_on_commit_callbacks
    ):
        project = ProjectFactory()

        with captured_notifications(django_capture_on_commit_callbacks) as task:
            item = HANDLERS.moderation.submit_project(project)

        task.enqueue.assert_called_once_with(str(item.id))

    def test_nothing_is_enqueued_before_commit(
        self, django_capture_on_commit_callbacks
    ):
        project = ProjectFactory()

        with (
            patch("api.tasks.email.send_moderation_notification") as task,
            django_capture_on_commit_callbacks(execute=False) as callbacks,
        ):
            HANDLERS.moderation.submit_project(project)

        task.enqueue.assert_not_called()
        assert len(callbacks) == 1

    def test_author_with_an_item_opened_in_the_last_hour_sends_no_second_email(
        self, django_capture_on_commit_callbacks
    ):
        author = UserFactory()
        open_item_for(ProjectFactory(owner=author), author=author)

        with captured_notifications(django_capture_on_commit_callbacks) as task:
            item = HANDLERS.moderation.submit_project(ProjectFactory(owner=author))

        task.enqueue.assert_not_called()
        assert item.status == ModerationStatus.OPEN

    def test_author_whose_open_item_is_older_than_an_hour_is_emailed_again(
        self, django_capture_on_commit_callbacks
    ):
        author = UserFactory()
        open_item_for(
            ProjectFactory(owner=author),
            author=author,
            created_at=timezone.now() - timedelta(hours=2),
        )

        with captured_notifications(django_capture_on_commit_callbacks) as task:
            HANDLERS.moderation.submit_project(ProjectFactory(owner=author))

        task.enqueue.assert_called_once()

    def test_another_authors_recent_item_does_not_suppress_the_email(
        self, django_capture_on_commit_callbacks
    ):
        someone_else = UserFactory()
        open_item_for(ProjectFactory(owner=someone_else), author=someone_else)

        with captured_notifications(django_capture_on_commit_callbacks) as task:
            HANDLERS.moderation.submit_project(ProjectFactory())

        task.enqueue.assert_called_once()

    def test_a_trusted_authors_article_sends_nothing(
        self, django_capture_on_commit_callbacks
    ):
        with captured_notifications(django_capture_on_commit_callbacks) as task:
            published_by(TrustLevel.TRUSTED)

        task.enqueue.assert_not_called()


# ----------------------------------------------------------------------
# Accept and reject: articles
# ----------------------------------------------------------------------


@pytest.mark.django_db
class TestArticleDecisions:
    @pytest.mark.parametrize(
        "before",
        [ArticleGlobalVisibility.PENDING, ArticleGlobalVisibility.DEMOTED],
    )
    def test_accept_makes_a_hidden_article_approved(self, before):
        article = published_article(before)

        HANDLERS.moderation.accept(article, make_moderator())

        assert visibility_of(article) == ArticleGlobalVisibility.APPROVED

    def test_accept_leaves_an_auto_article_auto(self):
        article = published_article(ArticleGlobalVisibility.AUTO)

        HANDLERS.moderation.accept(article, make_moderator())

        assert visibility_of(article) == ArticleGlobalVisibility.AUTO

    @pytest.mark.parametrize(
        "before",
        [
            ArticleGlobalVisibility.AUTO,
            ArticleGlobalVisibility.PENDING,
            ArticleGlobalVisibility.APPROVED,
        ],
    )
    def test_reject_demotes(self, before):
        article = published_article(before)

        HANDLERS.moderation.reject(article, make_moderator(), "Spam")

        assert visibility_of(article) == ArticleGlobalVisibility.DEMOTED

    def test_accept_resolves_the_open_item(self):
        article = published_by(TrustLevel.DISTRUSTED)
        item = assert_single_open_item(article, ModerationReason.DISTRUSTED_AUTHOR)
        moderator = make_moderator()

        returned = HANDLERS.moderation.accept(article, moderator)

        assert returned.pk == item.pk
        assert_resolved(item, ModerationStatus.ACCEPTED, moderator)

    def test_reject_resolves_the_open_item_with_its_note(self):
        article = published_by(TrustLevel.ASSUMED)
        item = assert_single_open_item(article, ModerationReason.NEW_CONTENT)
        moderator = make_moderator()

        HANDLERS.moderation.reject(article, moderator, "Bot post")

        assert_resolved(item, ModerationStatus.REJECTED, moderator, note="Bot post")

    def test_a_decision_without_an_open_item_is_recorded_as_moderator_action(self):
        article = published_by(TrustLevel.TRUSTED)
        moderator = make_moderator()

        item = HANDLERS.moderation.reject(article, moderator, "Off topic")

        assert item.reason == ModerationReason.MODERATOR_ACTION
        assert item.author_id == article.author_id
        assert_resolved(item, ModerationStatus.REJECTED, moderator, note="Off topic")

    def test_every_decision_leaves_its_own_row(self):
        article = published_by(TrustLevel.ASSUMED)
        moderator = make_moderator()

        HANDLERS.moderation.accept(article, moderator)
        HANDLERS.moderation.reject(article, moderator, "Changed my mind")
        HANDLERS.moderation.accept(article, moderator)

        statuses = [item.status for item in REPO.moderation.history(article)]
        assert statuses == [
            ModerationStatus.ACCEPTED,
            ModerationStatus.REJECTED,
            ModerationStatus.ACCEPTED,
        ]
        assert REPO.moderation.open_item_for(article) is None

    def test_reject_can_distrust_the_author(self):
        article = published_by(TrustLevel.ASSUMED)

        HANDLERS.moderation.reject(
            article, make_moderator(), "Bot", distrust_author=True
        )

        article.author.refresh_from_db()
        assert article.author.trust_level == TrustLevel.DISTRUSTED

    def test_reject_leaves_the_author_alone_unless_asked(self):
        article = published_by(TrustLevel.ASSUMED)

        HANDLERS.moderation.reject(article, make_moderator(), "Meh")

        article.author.refresh_from_db()
        assert article.author.trust_level == TrustLevel.ASSUMED

    def test_accepting_a_held_article_fans_out_to_followers(self):
        article = published_by(TrustLevel.DISTRUSTED)

        with patch("api.tasks.notifications.create_article_notifications") as fan_out:
            HANDLERS.moderation.accept(article, make_moderator())

        fan_out.enqueue.assert_called_once_with(str(article.id))

    def test_a_draft_cannot_be_moderated(self):
        draft = ArticleFactory()

        with pytest.raises(NotModeratableError):
            HANDLERS.moderation.accept(draft, make_moderator())
        assert items_for(draft) == []


# ----------------------------------------------------------------------
# Accept and reject: projects
# ----------------------------------------------------------------------


@pytest.mark.django_db
class TestProjectDecisions:
    @pytest.mark.parametrize("before", [ProjectStatus.PENDING, ProjectStatus.REJECTED])
    def test_accept_approves_and_stamps_the_moderator(self, before):
        project = ProjectFactory(status=before)
        moderator = make_moderator()

        HANDLERS.moderation.accept(project, moderator)

        assert status_of(project) == ProjectStatus.APPROVED
        assert project.approved_by == moderator

    @pytest.mark.parametrize("before", [ProjectStatus.PENDING, ProjectStatus.APPROVED])
    def test_reject_records_the_note_as_the_rejection_reason(self, before):
        project = ProjectFactory(status=before)

        HANDLERS.moderation.reject(project, make_moderator(), "Not a project")

        assert status_of(project) == ProjectStatus.REJECTED
        assert project.rejection_reason == "Not a project"

    def test_accept_resolves_the_open_project_review_item(self):
        project = ProjectFactory()
        item = HANDLERS.moderation.submit_project(project)
        moderator = make_moderator()

        HANDLERS.moderation.accept(project, moderator)

        assert_resolved(item, ModerationStatus.ACCEPTED, moderator)

    def test_the_approval_email_goes_out_on_the_first_acceptance_only(
        self, django_capture_on_commit_callbacks
    ):
        project = ProjectFactory()
        moderator = make_moderator()

        with (
            patch("api.tasks.email.send_project_approved_email") as approval_email,
            django_capture_on_commit_callbacks(execute=True),
        ):
            HANDLERS.moderation.accept(project, moderator)
            HANDLERS.moderation.reject(project, moderator, "Oops")
            HANDLERS.moderation.accept(project, moderator)

        approval_email.enqueue.assert_called_once_with(str(project.id))

    def test_a_draft_project_cannot_be_moderated(self):
        draft = ProjectFactory(status=ProjectStatus.DRAFT)

        with pytest.raises(NotModeratableError):
            HANDLERS.moderation.reject(draft, make_moderator(), "")
        assert status_of(draft) == ProjectStatus.DRAFT


@pytest.mark.django_db
class TestDiscussionsAreNotSupportedYet:
    def test_accepting_a_discussion_raises(self):
        with pytest.raises(UnsupportedSubjectError):
            HANDLERS.moderation.accept(DiscussionFactory(), make_moderator())


# ----------------------------------------------------------------------
# Queries
# ----------------------------------------------------------------------


@pytest.mark.django_db
class TestModeratorsQuery:
    def test_lists_group_members_and_superusers_who_are_active(self):
        member = make_moderator()
        superuser = UserFactory(is_superuser=True)
        make_moderator(is_active=False)
        UserFactory()

        assert set(REPO.moderation.moderators()) == {member, superuser}
