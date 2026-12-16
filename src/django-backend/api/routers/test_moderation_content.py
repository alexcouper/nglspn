from datetime import timedelta

import pytest
from django.utils import timezone
from hamcrest import assert_that, equal_to, has_entries, none, not_none

from api.routers.test_moderation import (
    assert_status,
    call,
    headers_for,
    submitted_project,
)
from apps.articles.models import Article
from apps.discussions.models import Discussion
from apps.projects.models import ProjectStatus
from apps.users.models import TrustLevel
from services import HANDLERS
from tests.factories import (
    ArticleFactory,
    AuthorArticleFactory,
    DiscussionFactory,
    ProjectFactory,
    UserFactory,
    make_moderator,
)

pytestmark = pytest.mark.django_db

ANY_ID = "00000000-0000-0000-0000-000000000001"
START = timezone.now().replace(microsecond=0) - timedelta(days=30)


# ----------------------------------------------------------------------
# Factories
# ----------------------------------------------------------------------


def edited_on(subject, day: int):
    """Pin when the author last changed `subject`: `day` days after START."""
    when = START + timedelta(days=day)
    type(subject).objects.filter(pk=subject.pk).update(content_edited_at=when)
    subject.content_edited_at = when
    return subject


# Author-owned, so no project of their own turns up in the listing.
def published_article(trust_level: str, author=None, **kwargs) -> Article:
    author = author or UserFactory(trust_level=trust_level)
    article = AuthorArticleFactory(author=author, **kwargs)
    return HANDLERS.articles.publish(article.id)


def recent_article(**kwargs) -> Article:
    return published_article(TrustLevel.ASSUMED, **kwargs)


def flagged_article(**kwargs) -> Article:
    return published_article(TrustLevel.DISTRUSTED, **kwargs)


def discussion(**kwargs) -> Discussion:
    # On a draft project, which the view does not list, so only the discussion
    # itself turns up.
    return DiscussionFactory(
        project=ProjectFactory(status=ProjectStatus.DRAFT), **kwargs
    )


def accepted_on(subject, day: int, moderator):
    """Accepted by `moderator`, with the decision stamped `day` days after START."""
    item = HANDLERS.moderation.accept(subject, moderator)
    type(item).objects.filter(pk=item.pk).update(
        resolved_at=START + timedelta(days=day)
    )
    return subject


# ----------------------------------------------------------------------
# Requests
# ----------------------------------------------------------------------


def get_content(client, user, **params):
    return client.get("/api/moderation/content", params, **headers_for(user))


def content_rows(client, user, **params) -> list[dict]:
    response = get_content(client, user, **params)
    assert_status(response, 200)
    return response.json()["rows"]


def content_titles(client, user, **params) -> list[str]:
    return [row["title"] for row in content_rows(client, user, **params)]


def assert_titles(client, user, expected: list[str], **params):
    assert_that(content_titles(client, user, **params), equal_to(expected))


# ----------------------------------------------------------------------
# The gate
# ----------------------------------------------------------------------

ROUTES = [
    "/api/moderation/content",
    f"/api/moderation/article/{ANY_ID}",
]


class TestOnlyModeratorsGetIn:
    @pytest.mark.parametrize("path", ROUTES)
    def test_a_signed_in_non_moderator_gets_not_found(self, client, path):
        response = call(client, "get", path, None, headers_for(UserFactory()))

        assert_status(response, 404)

    @pytest.mark.parametrize("path", ROUTES)
    def test_an_anonymous_caller_is_asked_to_sign_in(self, client, path):
        assert_status(call(client, "get", path, None), 401)


# ----------------------------------------------------------------------
# What is listed, and in what order
# ----------------------------------------------------------------------


class TestListsEverythingPublishedOrSubmitted:
    def test_lists_all_three_kinds_newest_edit_first(self, client):
        edited_on(recent_article(title="Article"), 1)
        edited_on(submitted_project(title="Project"), 3)
        edited_on(discussion(body="Discussion"), 2)

        assert_titles(client, make_moderator(), ["Project", "Discussion", "Article"])

    def test_lists_content_that_never_had_an_item(self, client):
        trusted = UserFactory(trust_level=TrustLevel.TRUSTED)
        recent_article(title="Trusted author's", author=trusted)

        assert_titles(client, make_moderator(), ["Trusted author's"])

    def test_never_lists_drafts(self, client):
        AuthorArticleFactory(title="Draft article")
        ProjectFactory(title="Draft project", status=ProjectStatus.DRAFT)

        assert_titles(client, make_moderator(), [])

    def test_lists_rejected_and_iced_projects(self, client):
        edited_on(ProjectFactory(title="Rejected", status=ProjectStatus.REJECTED), 1)
        edited_on(ProjectFactory(title="Iced", status=ProjectStatus.ICE_BOX), 2)

        assert_titles(client, make_moderator(), ["Iced", "Rejected"])

    def test_a_row_carries_its_edit_time_and_open_item(self, client):
        article = edited_on(recent_article(title="Queued"), 5)

        (row,) = content_rows(client, make_moderator(), type="article")

        assert_that(
            row,
            has_entries(
                id=str(article.id),
                content_edited_at=article.content_edited_at.isoformat().replace(
                    "+00:00", "Z"
                ),
                item=has_entries(status="open"),
                last_decision=none(),
            ),
        )

    def test_a_discussion_row_carries_its_whole_body(self, client):
        long_body = "word " * 200
        discussion(body=long_body)

        (row,) = content_rows(client, make_moderator(), type="discussion")

        assert_that(row, has_entries(body=long_body))

    def test_an_article_row_carries_no_body(self, client):
        recent_article()

        (row,) = content_rows(client, make_moderator(), type="article")

        assert_that(row, has_entries(body=none()))


# ----------------------------------------------------------------------
# Filters
# ----------------------------------------------------------------------


class TestTypeFilter:
    @pytest.mark.parametrize(
        ("subject_type", "expected"),
        [("article", "Article"), ("project", "Project"), ("discussion", "Talk")],
    )
    def test_lists_only_that_kind(self, client, subject_type, expected):
        recent_article(title="Article")
        submitted_project(title="Project")
        discussion(body="Talk")

        titles = content_titles(client, make_moderator(), type=subject_type)

        assert_that(titles, equal_to([expected]))

    def test_an_unknown_type_is_refused(self, client):
        assert_status(get_content(client, make_moderator(), type="avatar"), 422)


class TestStateFilter:
    def test_live_lists_what_the_public_sees(self, client):
        edited_on(recent_article(title="Live article"), 1)
        flagged_article(title="Hidden article")
        submitted_project(title="Pending project")
        edited_on(ProjectFactory(title="Live project", status="approved"), 2)
        edited_on(discussion(body="Talk"), 3)

        assert_titles(
            client,
            make_moderator(),
            ["Talk", "Live project", "Live article"],
            state="live",
        )

    def test_hidden_lists_pending_and_rejected(self, client):
        moderator = make_moderator()
        edited_on(flagged_article(title="Awaiting"), 1)
        rejected = edited_on(recent_article(title="Rejected"), 2)
        HANDLERS.moderation.reject(rejected, moderator, "spam")
        edited_on(submitted_project(title="Pending project"), 3)
        edited_on(ProjectFactory(title="Live project", status="approved"), 4)

        assert_titles(
            client,
            moderator,
            ["Pending project", "Rejected", "Awaiting"],
            state="hidden",
        )

    def test_hidden_lists_pending_and_rejected_discussions(self, client):
        moderator = make_moderator()
        edited_on(discussion(body="Held", moderation_state="pending"), 1)
        rejected = edited_on(discussion(body="Rejected talk"), 2)
        HANDLERS.moderation.reject(rejected, moderator, "spam")
        edited_on(discussion(body="Live talk"), 3)

        assert_titles(client, moderator, ["Rejected talk", "Held"], state="hidden")
        assert_titles(client, moderator, ["Live talk"], state="live")

    def test_a_visible_reply_in_a_rejected_thread_is_hidden(self, client):
        moderator = make_moderator()
        thread = edited_on(discussion(body="Thread"), 1)
        edited_on(
            DiscussionFactory(project=thread.project, parent=thread, body="Reply"), 2
        )
        HANDLERS.moderation.reject(thread, moderator, "")

        assert_titles(client, moderator, ["Reply", "Thread"], state="hidden")
        assert_titles(client, moderator, [], state="live")

    def test_a_discussion_row_reports_its_moderation_state(self, client):
        discussion(body="Held", moderation_state="pending")

        (row,) = content_rows(client, make_moderator(), type="discussion")

        assert_that(row, has_entries(state="pending", is_live=False))

    def test_an_unknown_state_is_refused(self, client):
        assert_status(get_content(client, make_moderator(), state="gone"), 422)


class TestEditedSinceReview:
    def test_lists_live_content_edited_after_its_last_decision(self, client):
        moderator = make_moderator()
        article = accepted_on(recent_article(title="Changed"), 5, moderator)
        edited_on(article, 6)

        assert_titles(client, moderator, ["Changed"], state="edited")

    def test_leaves_out_content_decided_after_its_last_edit(self, client):
        moderator = make_moderator()
        article = edited_on(recent_article(title="Seen"), 5)
        accepted_on(article, 6, moderator)

        assert_titles(client, moderator, [], state="edited")

    def test_leaves_out_content_never_reviewed(self, client):
        edited_on(recent_article(title="Never looked at"), 6)

        assert_titles(client, make_moderator(), [], state="edited")

    def test_judges_by_the_latest_decision(self, client):
        moderator = make_moderator()
        article = accepted_on(recent_article(title="Re-reviewed"), 2, moderator)
        edited_on(article, 4)
        accepted_on(article, 6, moderator)

        assert_titles(client, moderator, [], state="edited")

    def test_leaves_out_hidden_content(self, client):
        moderator = make_moderator()
        article = recent_article(title="Rejected then edited")
        HANDLERS.moderation.reject(article, moderator, "spam")
        edited_on(article, 30)

        assert_titles(client, moderator, [], state="edited")

    def test_covers_projects(self, client):
        moderator = make_moderator()
        project = accepted_on(submitted_project(title="Edited project"), 2, moderator)
        edited_on(project, 4)

        assert_titles(client, moderator, ["Edited project"], state="edited")


class TestTextFilters:
    def test_q_matches_article_title_and_body(self, client):
        recent_article(title="About otters")
        recent_article(title="Plain", body="Mentions otters once")
        recent_article(title="Unrelated")

        titles = content_titles(client, make_moderator(), q="otters")

        assert_that(sorted(titles), equal_to(["About otters", "Plain"]))

    def test_q_matches_project_text_and_discussion_body(self, client):
        submitted_project(title="Otter tracker")
        submitted_project(title="Plain", tagline="tracks otters")
        discussion(body="Have you seen the otters?")
        submitted_project(title="Unrelated", tagline="", description="")

        titles = content_titles(client, make_moderator(), q="otter")

        assert_that(
            sorted(titles),
            equal_to(["Have you seen the otters?", "Otter tracker", "Plain"]),
        )

    def test_q_needs_every_word(self, client):
        recent_article(title="Otters and beavers")
        recent_article(title="Otters alone")

        assert_titles(
            client, make_moderator(), ["Otters and beavers"], q="beavers otters"
        )

    def test_author_matches_name_or_email(self, client):
        bot = UserFactory(first_name="Spam", last_name="Bot", email="bot@spam.test")
        recent_article(title="By the bot", author=bot)
        discussion(body="Also the bot", author=bot)
        recent_article(title="By someone else")

        by_name = content_titles(client, make_moderator(), author="spam bot")
        by_email = content_titles(client, make_moderator(), author="bot@spam")

        assert_that(sorted(by_name), equal_to(["Also the bot", "By the bot"]))
        assert_that(sorted(by_email), equal_to(sorted(by_name)))

    def test_filters_combine(self, client):
        moderator = make_moderator()
        bot = UserFactory(first_name="Spam", trust_level=TrustLevel.ASSUMED)
        recent_article(title="Bot otters", author=bot)
        HANDLERS.moderation.reject(
            recent_article(title="Bot otters hidden", author=bot), moderator, "spam"
        )
        recent_article(title="Other otters")

        assert_titles(
            client, moderator, ["Bot otters"], q="otters", author="spam", state="live"
        )


# ----------------------------------------------------------------------
# Paging
# ----------------------------------------------------------------------


def one_of_each_on(day: int) -> None:
    edited_on(recent_article(title=f"Article {day}"), day)
    edited_on(submitted_project(title=f"Project {day}"), day + 1)
    edited_on(discussion(body=f"Discussion {day}"), day + 2)


class TestPaging:
    def test_pages_through_all_kinds_in_one_order(self, client):
        moderator = make_moderator()
        one_of_each_on(0)
        one_of_each_on(10)

        everything = content_titles(client, moderator, per_page=100)
        pages = [
            get_content(client, moderator, page=n, per_page=4).json() for n in (1, 2)
        ]

        assert_that(
            [title for page in pages for title in (r["title"] for r in page["rows"])],
            equal_to(everything),
        )
        assert_that(
            everything,
            equal_to(
                [
                    "Discussion 10",
                    "Project 10",
                    "Article 10",
                    "Discussion 0",
                    "Project 0",
                    "Article 0",
                ]
            ),
        )
        assert_that(pages[0], has_entries(total=6, pages=2))

    def test_listing_costs_the_same_queries_for_one_row_or_many(self, client):
        moderator = make_moderator()
        one_of_each_on(0)
        HANDLERS.moderation.accept(recent_article(), moderator)
        one = _count_queries(lambda: get_content(client, moderator))

        for day in range(1, 5):
            one_of_each_on(day * 3)
            HANDLERS.moderation.reject(recent_article(), moderator, "no")
            thread = discussion(body=f"Thread {day}")
            DiscussionFactory(project=thread.project, parent=thread)
            HANDLERS.moderation.reject(thread, moderator, "no")
        many = _count_queries(lambda: get_content(client, moderator))

        assert_that(many, equal_to(one))


def _count_queries(work) -> int:
    from django.db import connection  # noqa: PLC0415
    from django.test.utils import CaptureQueriesContext  # noqa: PLC0415

    with CaptureQueriesContext(connection) as ctx:
        response = work()
    assert_status(response, 200)
    return len(ctx.captured_queries)


# ----------------------------------------------------------------------
# Reading a hidden article in full
# ----------------------------------------------------------------------


def get_article(client, user, article_id):
    return client.get(f"/api/moderation/article/{article_id}", **headers_for(user))


class TestArticlePreview:
    def test_returns_a_hidden_article_in_full(self, client):
        article = flagged_article(title="Held", body="The whole body, every word")

        response = get_article(client, make_moderator(), article.id)

        assert_status(response, 200)
        assert_that(
            response.json(),
            has_entries(title="Held", body="The whole body, every word"),
        )

    def test_carries_its_container(self, client):
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        article = HANDLERS.articles.publish(ArticleFactory(project=project).id)

        body = get_article(client, make_moderator(), article.id).json()

        assert_that(body["project"], has_entries(id=str(project.id)))
        assert_that(body["author"], not_none())

    def test_a_draft_is_not_found(self, client):
        draft = ArticleFactory()

        assert_status(get_article(client, make_moderator(), draft.id), 404)

    def test_an_unknown_article_is_not_found(self, client):
        assert_status(get_article(client, make_moderator(), ANY_ID), 404)
