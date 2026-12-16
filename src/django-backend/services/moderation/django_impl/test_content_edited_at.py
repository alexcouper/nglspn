"""`content_edited_at` moves when an author changes what readers see, and for
nothing else: moderation's "edited since review" relies on it."""

from dataclasses import replace
from datetime import timedelta

import pytest
from django.utils import timezone
from hamcrest import assert_that, equal_to, greater_than

from apps.articles.models import Article, ArticleGlobalVisibility
from apps.discussions.models import Discussion
from apps.projects.models import Project, ProjectStatus
from apps.users.models import TrustLevel
from services import HANDLERS
from services.project.handler_interface import UpdateProjectInput
from tests.factories import (
    AuthorArticleFactory,
    DiscussionFactory,
    ImageFactory,
    ProjectFactory,
    UserFactory,
    make_moderator,
)

pytestmark = pytest.mark.django_db

LONG_AGO = timezone.now() - timedelta(days=30)


# ----------------------------------------------------------------------
# Factories and asserts
# ----------------------------------------------------------------------


def last_edited_long_ago(subject):
    type(subject).objects.filter(pk=subject.pk).update(content_edited_at=LONG_AGO)
    subject.refresh_from_db()
    return subject


def published_article(**kwargs) -> Article:
    author = UserFactory(trust_level=TrustLevel.ASSUMED)
    article = AuthorArticleFactory(author=author, **kwargs)
    return last_edited_long_ago(HANDLERS.articles.publish(article.id))


def approved_project() -> Project:
    return last_edited_long_ago(ProjectFactory(status=ProjectStatus.APPROVED))


def discussion() -> Discussion:
    return last_edited_long_ago(DiscussionFactory())


def project_as_it_is(project: Project) -> UpdateProjectInput:
    """An update that repeats the project's current content."""
    return UpdateProjectInput(
        website_url=project.website_url,
        title=project.title,
        tagline=project.tagline,
        description=project.description,
        long_description=project.long_description,
        github_url=project.github_url,
        demo_url=project.demo_url,
        tech_stack=project.tech_stack,
        tag_ids=[],
    )


def edited_at(subject):
    return type(subject).objects.get(pk=subject.pk).content_edited_at


def assert_moved(subject):
    assert_that(edited_at(subject), greater_than(LONG_AGO))


def assert_not_moved(subject):
    assert_that(edited_at(subject), equal_to(LONG_AGO))


# ----------------------------------------------------------------------
# Articles
# ----------------------------------------------------------------------


class TestArticle:
    @pytest.mark.parametrize(
        "change",
        [{"title": "New title"}, {"body": "New body"}, {"summary": "New standfirst"}],
    )
    def test_an_authors_edit_moves_it(self, change):
        article = published_article()

        HANDLERS.articles.update_article(article.id, **change)

        assert_moved(article)

    def test_saving_the_same_content_does_not(self):
        article = published_article()

        HANDLERS.articles.update_article(
            article.id, title=article.title, body=article.body
        )

        assert_not_moved(article)

    def test_changing_only_the_date_does_not(self):
        article = published_article()

        HANDLERS.articles.update_article(
            article.id, published_at=timezone.now() - timedelta(days=3)
        )

        assert_not_moved(article)

    def test_publishing_sets_it_to_now_even_when_backdated(self):
        draft = last_edited_long_ago(AuthorArticleFactory())

        HANDLERS.articles.publish(
            draft.id, published_at=timezone.now() - timedelta(days=365)
        )

        assert_moved(draft)

    def test_accepting_does_not_move_it(self):
        article = published_article()

        HANDLERS.moderation.accept(article, make_moderator())

        assert_not_moved(article)

    def test_rejecting_does_not_move_it(self):
        article = published_article()

        HANDLERS.moderation.reject(
            article, make_moderator(), "spam", distrust_author=True
        )

        assert_not_moved(article)

    def test_a_visibility_change_does_not_move_it(self):
        article = published_article()

        HANDLERS.articles.set_global_visibility(
            article.id, ArticleGlobalVisibility.DEMOTED
        )

        assert_not_moved(article)


# ----------------------------------------------------------------------
# Projects
# ----------------------------------------------------------------------


class TestProject:
    def test_an_owners_edit_moves_it(self):
        project = approved_project()

        HANDLERS.project.update(
            project.id,
            project.creator_id,
            replace(project_as_it_is(project), tagline="Something else"),
        )

        assert_moved(project)

    def test_saving_the_same_content_does_not(self):
        project = approved_project()

        HANDLERS.project.update(
            project.id, project.creator_id, project_as_it_is(project)
        )

        assert_not_moved(project)

    def test_publishing_sets_it(self):
        project = last_edited_long_ago(ProjectFactory(status=ProjectStatus.DRAFT))
        ImageFactory(project=project, is_main=True)

        HANDLERS.project.publish(project.id, project.creator_id)

        assert_moved(project)

    def test_accepting_does_not_move_it(self):
        project = last_edited_long_ago(ProjectFactory(status=ProjectStatus.PENDING))

        HANDLERS.moderation.accept(project, make_moderator())

        assert_not_moved(project)

    def test_rejecting_does_not_move_it(self):
        project = approved_project()

        HANDLERS.moderation.reject(project, make_moderator(), "not a project")

        assert_not_moved(project)


# ----------------------------------------------------------------------
# Discussions
# ----------------------------------------------------------------------


class TestDiscussion:
    def test_an_authors_edit_moves_it(self):
        talk = discussion()

        HANDLERS.discussions.update_discussion(talk.id, talk.author_id, "Edited")

        assert_moved(talk)

    def test_saving_the_same_body_does_not(self):
        talk = discussion()

        HANDLERS.discussions.update_discussion(talk.id, talk.author_id, talk.body)

        assert_not_moved(talk)
