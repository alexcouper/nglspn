import pytest
from hamcrest import assert_that, contains_exactly, equal_to, has_entries, has_length

from apps.discussions.models import DiscussionModerationState
from apps.projects.models import ProjectStatus
from apps.users.models import TrustLevel
from tests.factories import (
    DiscussionFactory,
    ProjectFactory,
    UserFactory,
    make_moderator,
)


@pytest.mark.django_db
class TestListDiscussions:
    def test_unauthenticated_returns_401(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        response = client.get(f"/api/projects/{project.id}/discussions")
        assert_that(response.status_code, equal_to(401))

    def test_returns_root_discussions_with_replies(
        self, client, user, auth_headers
    ) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        root = DiscussionFactory(project=project, author=user)
        DiscussionFactory(project=project, author=user, parent=root)

        response = client.get(f"/api/projects/{project.id}/discussions", **auth_headers)

        assert_that(response.status_code, equal_to(200))
        data = response.json()
        assert_that(data, has_length(1))
        assert_that(data[0]["replies"], has_length(1))

    def test_returns_empty_list_for_no_discussions(self, client, auth_headers) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        response = client.get(f"/api/projects/{project.id}/discussions", **auth_headers)
        assert_that(response.status_code, equal_to(200))
        assert_that(response.json(), has_length(0))


@pytest.mark.django_db
class TestCreateDiscussion:
    def test_unauthenticated_returns_401(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        response = client.post(
            f"/api/projects/{project.id}/discussions",
            data={"body": "hello"},
            content_type="application/json",
        )
        assert_that(response.status_code, equal_to(401))

    def test_creates_root_discussion(self, client, user, auth_headers) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        response = client.post(
            f"/api/projects/{project.id}/discussions",
            data={"body": "Great project!"},
            content_type="application/json",
            **auth_headers,
        )
        assert_that(response.status_code, equal_to(201))
        assert_that(
            response.json(),
            has_entries(
                body="Great project!",
                author=has_entries(id=str(user.id)),
            ),
        )

    def test_discussion_response_includes_author_info(
        self, client, user, auth_headers
    ) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        response = client.post(
            f"/api/projects/{project.id}/discussions",
            data={"body": "test"},
            content_type="application/json",
            **auth_headers,
        )
        author = response.json()["author"]
        assert_that(
            author,
            has_entries(
                id=str(user.id),
                first_name=user.first_name,
                last_name=user.last_name,
            ),
        )


@pytest.mark.django_db
class TestReplyToDiscussion:
    def test_creates_reply(self, client, user, auth_headers) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        root = DiscussionFactory(project=project)

        response = client.post(
            f"/api/projects/{project.id}/discussions/{root.id}/replies",
            data={"body": "Nice point!"},
            content_type="application/json",
            **auth_headers,
        )
        assert_that(response.status_code, equal_to(201))
        assert_that(response.json(), has_entries(body="Nice point!"))

    def test_reply_to_nonexistent_discussion_returns_404(
        self, client, auth_headers
    ) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        fake_id = "00000000-0000-0000-0000-000000000000"
        response = client.post(
            f"/api/projects/{project.id}/discussions/{fake_id}/replies",
            data={"body": "hello"},
            content_type="application/json",
            **auth_headers,
        )
        assert_that(response.status_code, equal_to(404))

    def test_reply_to_a_reply_returns_422(self, client, auth_headers) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        root = DiscussionFactory(project=project)
        reply = DiscussionFactory(project=project, parent=root)

        response = client.post(
            f"/api/projects/{project.id}/discussions/{reply.id}/replies",
            data={"body": "nested"},
            content_type="application/json",
            **auth_headers,
        )

        assert_that(response.status_code, equal_to(422))


@pytest.mark.django_db
class TestDeleteDiscussion:
    def test_author_can_delete_own_discussion(self, client, user, auth_headers) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        discussion = DiscussionFactory(project=project, author=user)

        response = client.delete(
            f"/api/projects/{project.id}/discussions/{discussion.id}",
            **auth_headers,
        )
        assert_that(response.status_code, equal_to(204))

    def test_other_user_cannot_delete_discussion(self, client, auth_headers) -> None:
        other = UserFactory()
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        discussion = DiscussionFactory(project=project, author=other)

        response = client.delete(
            f"/api/projects/{project.id}/discussions/{discussion.id}",
            **auth_headers,
        )
        assert_that(response.status_code, equal_to(403))

    def test_delete_nonexistent_returns_404(self, client, auth_headers) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        fake_id = "00000000-0000-0000-0000-000000000000"
        response = client.delete(
            f"/api/projects/{project.id}/discussions/{fake_id}",
            **auth_headers,
        )
        assert_that(response.status_code, equal_to(404))

    def test_unauthenticated_returns_401(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        discussion = DiscussionFactory(project=project)
        response = client.delete(
            f"/api/projects/{project.id}/discussions/{discussion.id}",
        )
        assert_that(response.status_code, equal_to(401))


# ----------------------------------------------------------------------
# Moderation: what each viewer is sent
# ----------------------------------------------------------------------


def headers_for(user) -> dict:
    from api.auth.jwt import create_access_token  # noqa: PLC0415

    return {"HTTP_AUTHORIZATION": f"Bearer {create_access_token(user.id)}"}


def held_thread(project, author=None, body="Held"):
    return DiscussionFactory(
        project=project,
        author=author or UserFactory(trust_level=TrustLevel.DISTRUSTED),
        body=body,
        moderation_state=DiscussionModerationState.PENDING,
    )


def listed(client, viewer, project) -> list[dict]:
    response = client.get(
        f"/api/projects/{project.id}/discussions", **headers_for(viewer)
    )
    assert_that(response.status_code, equal_to(200))
    return response.json()


def listed_bodies(client, viewer, project) -> list[str]:
    return [d["body"] for d in listed(client, viewer, project)]


@pytest.mark.django_db
class TestModeratedDiscussionsInTheList:
    def test_the_author_sees_their_held_thread_with_its_state(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        thread = held_thread(project)

        assert_that(
            listed(client, thread.author, project),
            contains_exactly(has_entries(body="Held", moderation_state="pending")),
        )

    def test_another_user_is_not_sent_it(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        held_thread(project)
        DiscussionFactory(project=project, body="Visible")

        assert_that(
            listed_bodies(client, UserFactory(), project), equal_to(["Visible"])
        )

    def test_a_moderator_reads_it_in_the_queue_not_the_thread(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        held_thread(project)

        assert_that(listed_bodies(client, make_moderator(), project), equal_to([]))

    def test_others_see_visible_rows_as_visible(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        DiscussionFactory(project=project)

        assert_that(
            listed(client, UserFactory(), project),
            contains_exactly(has_entries(moderation_state="visible")),
        )

    def test_a_held_reply_reaches_its_author_only(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        thread = DiscussionFactory(project=project)
        replier = UserFactory(trust_level=TrustLevel.DISTRUSTED)
        DiscussionFactory(
            project=project,
            parent=thread,
            author=replier,
            body="Held reply",
            moderation_state=DiscussionModerationState.PENDING,
        )

        (as_author,) = listed(client, replier, project)
        (as_thread_author,) = listed(client, thread.author, project)

        assert_that(
            as_author["replies"],
            contains_exactly(
                has_entries(body="Held reply", moderation_state="pending")
            ),
        )
        assert_that(as_thread_author["replies"], equal_to([]))

    def test_editing_a_thread_does_not_return_others_held_replies(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        thread = DiscussionFactory(project=project)
        DiscussionFactory(
            project=project,
            parent=thread,
            moderation_state=DiscussionModerationState.PENDING,
        )

        response = client.patch(
            f"/api/projects/{project.id}/discussions/{thread.id}",
            data={"body": "Edited"},
            content_type="application/json",
            **headers_for(thread.author),
        )

        assert_that(response.status_code, equal_to(200))
        assert_that(response.json()["replies"], equal_to([]))

    def test_a_distrusted_authors_post_comes_back_pending(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        author = UserFactory(trust_level=TrustLevel.DISTRUSTED)

        response = client.post(
            f"/api/projects/{project.id}/discussions",
            data={"body": "Hello"},
            content_type="application/json",
            **headers_for(author),
        )

        assert_that(response.status_code, equal_to(201))
        assert_that(response.json(), has_entries(moderation_state="pending"))

    def test_replying_to_someone_elses_held_thread_is_not_found(self, client) -> None:
        project = ProjectFactory(status=ProjectStatus.APPROVED)
        thread = held_thread(project)

        response = client.post(
            f"/api/projects/{project.id}/discussions/{thread.id}/replies",
            data={"body": "Hi"},
            content_type="application/json",
            **headers_for(UserFactory()),
        )

        assert_that(response.status_code, equal_to(404))
