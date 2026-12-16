import json
import uuid

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from hamcrest import (
    assert_that,
    contains_exactly,
    empty,
    equal_to,
    has_entries,
    has_length,
    none,
)

from api.auth.jwt import create_access_token
from apps.articles.models import Article, ArticleGlobalVisibility
from apps.projects.models import Project, ProjectStatus
from apps.users.models import TrustLevel, User
from services import HANDLERS
from tests.factories import (
    ArticleFactory,
    AuthorArticleFactory,
    ProjectFactory,
    UserFactory,
    make_moderator,
)

pytestmark = pytest.mark.django_db

ANY_ID = "00000000-0000-0000-0000-000000000001"


# ----------------------------------------------------------------------
# Factories: content in the state each queue tab lists
# ----------------------------------------------------------------------


def published_article(trust_level: str, author=None, **kwargs) -> Article:
    author = author or UserFactory(trust_level=trust_level)
    article = ArticleFactory(
        project=ProjectFactory(
            owner=author,
            status=ProjectStatus.APPROVED,
            slug=f"project-{uuid.uuid4().hex[:8]}",
        ),
        author=author,
        **kwargs,
    )
    return HANDLERS.articles.publish(article.id)


def flagged_article(**kwargs) -> Article:
    """Hidden until accepted: a distrusted author's article."""
    return published_article(TrustLevel.DISTRUSTED, **kwargs)


def recent_article(**kwargs) -> Article:
    """Live, waiting for a look: an assumed author's article."""
    return published_article(TrustLevel.ASSUMED, **kwargs)


def submitted_project(**kwargs) -> Project:
    """Pending approval, queued as the publish hook queues it."""
    project = ProjectFactory(
        status=ProjectStatus.PENDING, slug=f"project-{uuid.uuid4().hex[:8]}", **kwargs
    )
    HANDLERS.moderation.submit_project(project)
    return project


def posted_discussion(trust_level: str, body: str = "A thought", parent=None):
    """A discussion posted through the publish hook by an author at
    `trust_level`."""
    author = UserFactory(trust_level=trust_level)
    project = (
        parent.project if parent else ProjectFactory(status=ProjectStatus.APPROVED)
    )
    return HANDLERS.discussions.create_discussion(
        project_id=project.id,
        author_id=author.id,
        body=body,
        parent_id=parent.id if parent else None,
    )


def flagged_discussion(body: str = "Held talk"):
    return posted_discussion(TrustLevel.DISTRUSTED, body)


def recent_discussion(body: str = "Live talk"):
    return posted_discussion(TrustLevel.ASSUMED, body)


# ----------------------------------------------------------------------
# Requests
# ----------------------------------------------------------------------


def headers_for(user) -> dict:
    return {"HTTP_AUTHORIZATION": f"Bearer {create_access_token(user.id)}"}


def get_queue(client, user, queue: str, **params):
    return client.get(
        "/api/moderation/items", {"queue": queue, **params}, **headers_for(user)
    )


def queue_titles(client, user, queue: str) -> list[str]:
    response = get_queue(client, user, queue)
    assert_that(response.status_code, equal_to(200))
    return [row["title"] for row in response.json()["rows"]]


def accept(client, user, subject_type: str, subject_id):
    return client.post(
        f"/api/moderation/{subject_type}/{subject_id}/accept", **headers_for(user)
    )


def reject(client, user, subject_type: str, subject_id, **body):
    return client.post(
        f"/api/moderation/{subject_type}/{subject_id}/reject",
        data=json.dumps(body),
        content_type="application/json",
        **headers_for(user),
    )


def put_trust(client, user, target_id, trust_level: str):
    return client.put(
        f"/api/moderation/users/{target_id}/trust",
        data=json.dumps({"trust_level": trust_level}),
        content_type="application/json",
        **headers_for(user),
    )


def search_users(client, user, q: str = ""):
    return client.get("/api/moderation/users", {"q": q}, **headers_for(user))


def assert_status(response, status: int):
    assert_that(response.status_code, equal_to(status), response.content)


def trust_level_of(user) -> str:
    return User.objects.get(pk=user.pk).trust_level


# ----------------------------------------------------------------------
# The gate
# ----------------------------------------------------------------------

EVERY_ROUTE = [
    ("get", "/api/moderation/items?queue=flagged", None),
    ("post", f"/api/moderation/article/{ANY_ID}/accept", None),
    ("post", f"/api/moderation/article/{ANY_ID}/reject", {"note": ""}),
    ("get", f"/api/moderation/article/{ANY_ID}/history", None),
    ("get", "/api/moderation/users?q=", None),
    ("put", f"/api/moderation/users/{ANY_ID}/trust", {"trust_level": "trusted"}),
]


def call(client, method: str, path: str, body, headers=None):
    kwargs = headers or {}
    if body is not None:
        kwargs = {
            **kwargs,
            "data": json.dumps(body),
            "content_type": "application/json",
        }
    return getattr(client, method)(path, **kwargs)


class TestOnlyModeratorsGetIn:
    @pytest.mark.parametrize(("method", "path", "body"), EVERY_ROUTE)
    def test_a_signed_in_non_moderator_gets_not_found(self, client, method, path, body):
        response = call(client, method, path, body, headers_for(UserFactory()))

        assert_status(response, 404)

    @pytest.mark.parametrize(("method", "path", "body"), EVERY_ROUTE)
    def test_an_anonymous_caller_is_asked_to_sign_in(self, client, method, path, body):
        assert_status(call(client, method, path, body), 401)

    def test_a_superuser_gets_in(self, client):
        assert_status(get_queue(client, UserFactory(is_superuser=True), "flagged"), 200)


# ----------------------------------------------------------------------
# The queue
# ----------------------------------------------------------------------


class TestQueueTabs:
    def test_flagged_lists_hidden_subjects_only(self, client):
        flagged_article(title="Hidden")
        recent_article(title="Live")
        submitted_project(title="Awaiting approval")

        titles = queue_titles(client, make_moderator(), "flagged")

        assert_that(sorted(titles), equal_to(["Awaiting approval", "Hidden"]))

    def test_recent_lists_live_subjects_only(self, client):
        flagged_article(title="Hidden")
        recent_article(title="Live")

        assert_that(
            queue_titles(client, make_moderator(), "recent"), equal_to(["Live"])
        )

    def test_resolved_lists_decided_items_newest_first(self, client):
        moderator = make_moderator()
        first = recent_article(title="First")
        second = flagged_article(title="Second")
        HANDLERS.moderation.accept(first, moderator)
        HANDLERS.moderation.reject(second, moderator, "spam")

        assert_that(
            queue_titles(client, moderator, "resolved"),
            contains_exactly("Second", "First"),
        )

    def test_a_trusted_authors_article_is_in_no_tab(self, client):
        published_article(TrustLevel.TRUSTED)
        moderator = make_moderator()

        for queue in ("flagged", "recent", "resolved"):
            assert_that(queue_titles(client, moderator, queue), empty())

    def test_an_unknown_queue_is_refused(self, client):
        assert_status(get_queue(client, make_moderator(), "everything"), 422)

    def test_pages_through_the_queue(self, client):
        for n in range(3):
            flagged_article(title=f"Hidden {n}")

        response = get_queue(client, make_moderator(), "flagged", page=2, per_page=2)

        assert_that(
            response.json(),
            has_entries(total=3, page=2, per_page=2, pages=2, rows=has_length(1)),
        )


class TestQueueRow:
    def test_carries_enough_to_judge_an_article(self, client):
        article = flagged_article(title="Buy cheap things", body="Visit my shop now")
        author = article.author

        row = get_queue(client, make_moderator(), "flagged").json()["rows"][0]

        assert_that(
            row,
            has_entries(
                type="article",
                id=str(article.id),
                title="Buy cheap things",
                excerpt="Visit my shop now",
                link=f"/projects/{article.project.slug}/articles/{article.slug}",
                state="pending",
                is_live=False,
                author=has_entries(
                    id=str(author.id),
                    name=author.full_name,
                    trust_level="distrusted",
                ),
                last_decision=none(),
                item=has_entries(reason="distrusted_author", status="open"),
            ),
        )

    def test_an_author_owned_article_links_under_its_author(self, client):
        author = UserFactory(trust_level=TrustLevel.DISTRUSTED)
        article = HANDLERS.articles.publish(AuthorArticleFactory(author=author).id)

        row = get_queue(client, make_moderator(), "flagged").json()["rows"][0]

        assert_that(
            row["link"], equal_to(f"/users/{author.id}/articles/{article.slug}")
        )

    def test_a_project_row_links_to_the_project(self, client):
        project = submitted_project(title="My thing")

        row = get_queue(client, make_moderator(), "flagged").json()["rows"][0]

        assert_that(
            row,
            has_entries(
                type="project",
                link=f"/projects/{project.slug}",
                state="pending",
                item=has_entries(reason="project_review"),
            ),
        )

    def test_an_untitled_subject_is_titled_by_its_text(self, client):
        flagged_article(body="Just some words")
        # A title is required to publish; clear it afterwards as an edit would.
        Article.objects.update(title="")

        row = get_queue(client, make_moderator(), "flagged").json()["rows"][0]

        assert_that(row["title"], equal_to("Just some words"))

    def test_shows_the_last_decision_on_the_subject(self, client):
        moderator = make_moderator(first_name="Mod", last_name="Erator")
        article = recent_article()
        HANDLERS.moderation.reject(article, moderator, "first look")
        HANDLERS.moderation.accept(article, moderator)

        row = get_queue(client, moderator, "resolved").json()["rows"][0]

        assert_that(
            row["last_decision"],
            has_entries(status="accepted", resolved_by_name="Mod Erator"),
        )

    @pytest.mark.parametrize("queue", ["flagged", "recent", "resolved"])
    def test_listing_costs_the_same_queries_for_one_row_or_many(self, client, queue):
        moderator = make_moderator()
        add_one_of_each(moderator)
        one = _count_queries(lambda: get_queue(client, moderator, queue))

        for _ in range(4):
            add_one_of_each(moderator)
        many = _count_queries(lambda: get_queue(client, moderator, queue))

        assert_that(many, equal_to(one))


def add_one_of_each(moderator) -> None:
    """A row for every tab and subject kind, some with past decisions."""
    flagged_article()
    submitted_project()
    recent_article()
    HANDLERS.moderation.reject(submitted_project(), moderator, "no")
    article = recent_article()
    HANDLERS.moderation.reject(article, moderator, "no")
    HANDLERS.moderation.accept(article, moderator)
    author_owned = AuthorArticleFactory(
        author=UserFactory(trust_level=TrustLevel.ASSUMED)
    )
    HANDLERS.articles.publish(author_owned.id)
    flagged_discussion()
    thread = recent_discussion()
    posted_discussion(TrustLevel.ASSUMED, "A reply", parent=thread)
    HANDLERS.moderation.reject(thread, moderator, "no")


def _count_queries(work) -> int:
    with CaptureQueriesContext(connection) as ctx:
        response = work()
    assert_status(response, 200)
    return len(ctx.captured_queries)


# ----------------------------------------------------------------------
# Decisions
# ----------------------------------------------------------------------


class TestAccept:
    def test_makes_a_flagged_article_live_and_returns_its_row(self, client):
        article = flagged_article()

        response = accept(client, make_moderator(), "article", article.id)

        assert_status(response, 200)
        assert_that(
            response.json(),
            has_entries(
                state="approved",
                is_live=True,
                item=has_entries(status="accepted"),
                last_decision=has_entries(status="accepted"),
            ),
        )

    def test_leaves_the_open_tab(self, client):
        article = flagged_article()
        moderator = make_moderator()

        accept(client, moderator, "article", article.id)

        assert_that(queue_titles(client, moderator, "flagged"), empty())

    def test_approves_a_submitted_project(self, client):
        project = submitted_project()

        accept(client, make_moderator(), "project", project.id)

        assert_that(
            Project.objects.get(pk=project.id).status, equal_to(ProjectStatus.APPROVED)
        )

    def test_a_draft_cannot_be_decided(self, client):
        draft = ArticleFactory()

        assert_status(accept(client, make_moderator(), "article", draft.id), 422)

    def test_an_unknown_subject_is_not_found(self, client):
        assert_status(accept(client, make_moderator(), "article", uuid.uuid4()), 404)

    def test_an_unknown_subject_type_is_refused(self, client):
        assert_status(accept(client, make_moderator(), "avatar", uuid.uuid4()), 422)


class TestDiscussionDecisions:
    def test_flagged_lists_a_held_discussion_with_its_whole_text(self, client):
        body = "word " * 100
        flagged_discussion(body)
        recent_discussion("Live talk")

        rows = get_queue(client, make_moderator(), "flagged").json()["rows"]

        assert_that(
            rows,
            contains_exactly(
                has_entries(
                    type="discussion", body=body, state="pending", is_live=False
                )
            ),
        )

    def test_recent_lists_a_live_discussion(self, client):
        flagged_discussion("Held talk")
        recent_discussion("Live talk")

        assert_that(
            queue_titles(client, make_moderator(), "recent"), equal_to(["Live talk"])
        )

    def test_accept_makes_a_held_discussion_live(self, client):
        discussion = flagged_discussion()

        response = accept(client, make_moderator(), "discussion", discussion.id)

        assert_status(response, 200)
        assert_that(response.json(), has_entries(state="visible", is_live=True))

    def test_reject_hides_a_live_discussion(self, client):
        discussion = recent_discussion()

        response = reject(
            client, make_moderator(), "discussion", discussion.id, note="spam"
        )

        assert_status(response, 200)
        assert_that(response.json(), has_entries(state="rejected", is_live=False))

    def test_a_reply_in_a_rejected_thread_moves_to_flagged(self, client):
        moderator = make_moderator()
        thread = recent_discussion("Thread")
        posted_discussion(TrustLevel.ASSUMED, "Reply", parent=thread)

        reject(client, moderator, "discussion", thread.id, note="")

        assert_that(queue_titles(client, moderator, "flagged"), equal_to(["Reply"]))


class TestReject:
    def test_hides_a_live_article_with_the_note(self, client):
        article = recent_article()

        response = reject(client, make_moderator(), "article", article.id, note="Spam")

        assert_status(response, 200)
        assert_that(
            response.json(),
            has_entries(
                state="demoted",
                is_live=False,
                last_decision=has_entries(status="rejected", note="Spam"),
            ),
        )

    def test_can_distrust_the_author_at_the_same_time(self, client):
        article = recent_article()

        response = reject(
            client,
            make_moderator(),
            "article",
            article.id,
            note="Bot",
            distrust_author=True,
        )

        assert_that(trust_level_of(article.author), equal_to(TrustLevel.DISTRUSTED))
        assert_that(response.json()["author"], has_entries(trust_level="distrusted"))

    def test_leaves_the_author_alone_by_default(self, client):
        article = recent_article()

        reject(client, make_moderator(), "article", article.id)

        assert_that(trust_level_of(article.author), equal_to(TrustLevel.ASSUMED))

    def test_rejects_a_project_with_the_note_as_its_reason(self, client):
        project = submitted_project()

        reject(client, make_moderator(), "project", project.id, note="Not a project")

        project.refresh_from_db()
        assert_that(project.status, equal_to(ProjectStatus.REJECTED))
        assert_that(project.rejection_reason, equal_to("Not a project"))

    def test_the_rejected_item_moves_to_resolved(self, client):
        moderator = make_moderator()
        article = recent_article(title="Gone")

        reject(client, moderator, "article", article.id)

        assert_that(queue_titles(client, moderator, "recent"), empty())
        assert_that(queue_titles(client, moderator, "resolved"), equal_to(["Gone"]))


class TestHistory:
    def test_lists_decisions_newest_first(self, client):
        moderator = make_moderator(first_name="Anna", last_name="")
        article = recent_article()
        HANDLERS.moderation.reject(article, moderator, "spam")
        HANDLERS.moderation.accept(article, moderator)

        response = client.get(
            f"/api/moderation/article/{article.id}/history", **headers_for(moderator)
        )

        assert_status(response, 200)
        assert_that(
            response.json(),
            contains_exactly(
                has_entries(status="accepted", resolved_by_name="Anna"),
                has_entries(status="rejected", note="spam"),
            ),
        )

    def test_leaves_out_the_open_item(self, client):
        article = recent_article()

        response = client.get(
            f"/api/moderation/article/{article.id}/history",
            **headers_for(make_moderator()),
        )

        assert_that(response.json(), empty())

    def test_an_unknown_subject_is_not_found(self, client):
        response = client.get(
            f"/api/moderation/project/{uuid.uuid4()}/history",
            **headers_for(make_moderator()),
        )

        assert_status(response, 404)


# ----------------------------------------------------------------------
# Users and trust
# ----------------------------------------------------------------------


class TestUserSearch:
    def test_finds_users_by_name(self, client):
        UserFactory(first_name="Gunnar", last_name="Bot")
        UserFactory(first_name="Sigrún", last_name="Jóns")

        response = search_users(client, make_moderator(), "gunnar bot")

        assert_that(
            response.json()["rows"],
            contains_exactly(has_entries(name="Gunnar Bot", trust_level="assumed")),
        )

    def test_counts_only_open_items(self, client):
        moderator = make_moderator()
        author = UserFactory(first_name="Prolific")
        recent_article(author=author)
        recent_article(author=author)
        HANDLERS.moderation.accept(recent_article(author=author), moderator)

        rows = search_users(client, moderator, "Prolific").json()["rows"]

        assert_that(rows, contains_exactly(has_entries(open_item_count=2)))

    def test_without_a_query_lists_newest_accounts(self, client):
        moderator = make_moderator()
        newest = UserFactory(first_name="Newest")

        rows = search_users(client, moderator).json()["rows"]

        assert_that(rows[0], has_entries(id=str(newest.id), name=newest.full_name))


class TestSetTrustLevel:
    def test_changes_the_users_trust_level(self, client):
        target = UserFactory()

        response = put_trust(client, make_moderator(), target.id, "distrusted")

        assert_status(response, 200)
        assert_that(response.json(), has_entries(trust_level="distrusted"))
        assert_that(trust_level_of(target), equal_to(TrustLevel.DISTRUSTED))

    def test_applies_to_a_superuser_too(self, client):
        superuser = UserFactory(is_superuser=True)

        put_trust(client, make_moderator(), superuser.id, "assumed")

        assert_that(trust_level_of(superuser), equal_to(TrustLevel.ASSUMED))

    def test_a_moderator_can_change_their_own(self, client):
        moderator = make_moderator()

        assert_status(put_trust(client, moderator, moderator.id, "trusted"), 200)
        assert_that(trust_level_of(moderator), equal_to(TrustLevel.TRUSTED))

    def test_an_unknown_level_is_refused(self, client):
        target = UserFactory()

        assert_status(put_trust(client, make_moderator(), target.id, "godlike"), 422)

    def test_an_unknown_user_is_not_found(self, client):
        assert_status(put_trust(client, make_moderator(), uuid.uuid4(), "trusted"), 404)


# ----------------------------------------------------------------------
# Hidden subjects stay readable to a moderator
# ----------------------------------------------------------------------


def demoted_article(**kwargs) -> Article:
    article = recent_article(**kwargs)
    HANDLERS.articles.set_global_visibility(article.id, ArticleGlobalVisibility.DEMOTED)
    return Article.objects.get(pk=article.id)


def read_project_article(client, article, viewer=None):
    headers = headers_for(viewer) if viewer else {}
    return client.get(
        f"/api/projects/{article.project.slug}/articles/by-slug/{article.slug}",
        **headers,
    )


class TestModeratorsCanReadHiddenSubjects:
    def test_a_demoted_article(self, client):
        article = demoted_article()

        assert_status(read_project_article(client, article, make_moderator()), 200)

    def test_a_demoted_article_stays_hidden_from_others(self, client):
        article = demoted_article()

        assert_status(read_project_article(client, article, UserFactory()), 404)

    def test_an_author_owned_article_awaiting_review(self, client):
        author = UserFactory(trust_level=TrustLevel.DISTRUSTED)
        article = HANDLERS.articles.publish(AuthorArticleFactory(author=author).id)

        response = client.get(
            f"/api/users/{author.id}/articles/by-slug/{article.slug}",
            **headers_for(make_moderator()),
        )

        assert_status(response, 200)

    def test_not_a_draft_article(self, client):
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        draft = ArticleFactory(project=project)
        Article.objects.filter(pk=draft.pk).update(slug="draft")
        draft.refresh_from_db()

        assert_status(read_project_article(client, draft, make_moderator()), 404)

    def test_a_project_awaiting_approval(self, client):
        project = submitted_project()

        response = client.get(
            f"/api/projects/{project.slug}", **headers_for(make_moderator())
        )

        assert_status(response, 200)

    def test_an_article_on_a_project_awaiting_approval(self, client):
        project = submitted_project()
        article = HANDLERS.articles.publish(
            ArticleFactory(project=project, author=project.creator).id
        )

        assert_status(read_project_article(client, article, make_moderator()), 200)

    def test_not_a_draft_project(self, client):
        project = ProjectFactory(status=ProjectStatus.DRAFT, slug="draft-project")

        response = client.get(
            f"/api/projects/{project.slug}", **headers_for(make_moderator())
        )

        assert_status(response, 404)
