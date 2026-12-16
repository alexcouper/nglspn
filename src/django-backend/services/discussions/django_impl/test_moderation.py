"""Discussions under moderation: the publish hook, held notifications,
accept and reject, and everywhere a hidden discussion must stay hidden."""

from contextlib import contextmanager
from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.discussions.models import Discussion, DiscussionModerationState
from apps.feed.models import FeedEvent
from apps.moderation.models import ModerationItem, ModerationReason, ModerationStatus
from apps.notifications.models import Notification, NotificationCadence
from apps.projects.models import ProjectStatus
from apps.users.models import TrustLevel
from services import HANDLERS, REPO
from services.discussions.exceptions import DiscussionNotFoundError
from tests.factories import ProjectFactory, UserFactory, make_moderator

pytestmark = pytest.mark.django_db

VISIBLE = DiscussionModerationState.VISIBLE
PENDING = DiscussionModerationState.PENDING
REJECTED = DiscussionModerationState.REJECTED


# ----------------------------------------------------------------------
# Factories
# ----------------------------------------------------------------------


@pytest.fixture
def run_on_commit(django_capture_on_commit_callbacks):
    """Run after-commit callbacks (the notification and moderator-email
    enqueues) as they would run in production."""

    @contextmanager
    def runner():
        with (
            patch("api.tasks.email.send_moderation_notification"),
            django_capture_on_commit_callbacks(execute=True),
        ):
            yield

    return runner


def approved_project(owner=None):
    return ProjectFactory(
        owner=owner or UserFactory(),
        status=ProjectStatus.APPROVED,
        approved_at=timezone.now(),
    )


def author_at(trust_level: str):
    return UserFactory(trust_level=trust_level)


def post(author, project=None, body="A thought", parent=None) -> Discussion:
    """A discussion or reply posted through the real hook."""
    project = project or (parent.project if parent else approved_project())
    return HANDLERS.discussions.create_discussion(
        project_id=project.id,
        author_id=author.id,
        body=body,
        parent_id=parent.id if parent else None,
    )


# ----------------------------------------------------------------------
# Asserts
# ----------------------------------------------------------------------


def state_of(discussion: Discussion) -> str:
    discussion.refresh_from_db()
    return discussion.moderation_state


def items_for(discussion: Discussion) -> list[ModerationItem]:
    return list(
        ModerationItem.objects.filter(discussion=discussion).order_by("created_at")
    )


def assert_single_open_item(discussion: Discussion, reason: str) -> None:
    items = items_for(discussion)
    assert [(i.status, i.reason) for i in items] == [(ModerationStatus.OPEN, reason)]


def notified(user) -> list[Discussion]:
    return [n.discussion for n in Notification.objects.filter(recipient=user)]


def thread_ids_for(viewer, project) -> list:
    return [d.id for d in REPO.discussions.list_for_project(project.id, viewer.id)]


def reply_ids_for(viewer, thread) -> list:
    root = REPO.discussions.get_for_viewer(thread.id, viewer.id)
    return [r.id for r in root.replies.all()]


def bell_thread_ids(user) -> list:
    return [
        g.root_discussion_id
        for g in HANDLERS.notifications.list_unread_groups_for_user(user.id)
    ]


# ----------------------------------------------------------------------
# The publish hook
# ----------------------------------------------------------------------


class TestPostingByTrustLevel:
    def test_distrusted_author_is_held_and_flagged(self, run_on_commit):
        with run_on_commit():
            discussion = post(author_at(TrustLevel.DISTRUSTED))

        assert state_of(discussion) == PENDING
        assert_single_open_item(discussion, ModerationReason.DISTRUSTED_AUTHOR)

    def test_assumed_author_is_visible_and_queued_as_recent(self, run_on_commit):
        with run_on_commit():
            discussion = post(author_at(TrustLevel.ASSUMED))

        assert state_of(discussion) == VISIBLE
        assert_single_open_item(discussion, ModerationReason.NEW_CONTENT)

    def test_trusted_author_is_visible_and_not_queued(self, run_on_commit):
        with run_on_commit():
            discussion = post(author_at(TrustLevel.TRUSTED))

        assert state_of(discussion) == VISIBLE
        assert items_for(discussion) == []

    def test_a_distrusted_authors_reply_is_held_too(self, run_on_commit):
        thread = post(author_at(TrustLevel.TRUSTED))

        with run_on_commit():
            reply = post(author_at(TrustLevel.DISTRUSTED), parent=thread)

        assert state_of(reply) == PENDING
        assert_single_open_item(reply, ModerationReason.DISTRUSTED_AUTHOR)

    def test_moderators_are_emailed_once_per_hour_per_author(
        self, django_capture_on_commit_callbacks
    ):
        author = author_at(TrustLevel.DISTRUSTED)
        project = approved_project()

        with (
            patch("api.tasks.email.send_moderation_notification") as email,
            django_capture_on_commit_callbacks(execute=True),
        ):
            post(author, project)
            post(author, project)

        assert email.enqueue.call_count == 1


class TestRepliesToHiddenThreads:
    def test_another_user_cannot_reply_to_a_pending_thread(self, run_on_commit):
        with run_on_commit():
            thread = post(author_at(TrustLevel.DISTRUSTED))

        with pytest.raises(DiscussionNotFoundError):
            post(author_at(TrustLevel.TRUSTED), parent=thread)

    def test_another_user_cannot_reply_to_a_rejected_thread(self, run_on_commit):
        thread = post(author_at(TrustLevel.TRUSTED))
        HANDLERS.moderation.reject(thread, make_moderator(), "spam")

        with pytest.raises(DiscussionNotFoundError):
            post(author_at(TrustLevel.TRUSTED), parent=thread)

    def test_the_author_can_reply_in_their_own_pending_thread(self, run_on_commit):
        author = author_at(TrustLevel.DISTRUSTED)
        with run_on_commit():
            thread = post(author)
            reply = post(author, parent=thread)

        assert reply.parent_id == thread.id


class TestEditing:
    @pytest.mark.parametrize("state", [PENDING, REJECTED])
    def test_an_authors_edit_leaves_a_hidden_discussion_hidden(
        self, run_on_commit, state
    ):
        author = author_at(TrustLevel.DISTRUSTED)
        with run_on_commit():
            discussion = post(author)
        if state == REJECTED:
            HANDLERS.moderation.reject(discussion, make_moderator(), "")

        HANDLERS.discussions.update_discussion(discussion.id, author.id, "Edited")

        assert state_of(discussion) == state


# ----------------------------------------------------------------------
# Who sees what
# ----------------------------------------------------------------------


class TestThreadVisibility:
    def test_a_pending_thread_shows_to_its_author_only(self, run_on_commit):
        author = author_at(TrustLevel.DISTRUSTED)
        project = approved_project()
        with run_on_commit():
            thread = post(author, project)

        assert thread_ids_for(author, project) == [thread.id]
        assert thread_ids_for(UserFactory(), project) == []
        assert thread_ids_for(make_moderator(), project) == []

    def test_a_rejected_thread_hides_its_replies_from_others(self, run_on_commit):
        project = approved_project()
        thread = post(author_at(TrustLevel.TRUSTED), project)
        replier = author_at(TrustLevel.TRUSTED)
        with run_on_commit():
            post(replier, parent=thread)

        HANDLERS.moderation.reject(thread, make_moderator(), "")

        assert thread_ids_for(replier, project) == []
        assert thread_ids_for(thread.author, project) == [thread.id]

    def test_a_pending_reply_shows_to_its_author_only(self, run_on_commit):
        thread = post(author_at(TrustLevel.TRUSTED))
        replier = author_at(TrustLevel.DISTRUSTED)
        with run_on_commit():
            reply = post(replier, parent=thread)

        assert reply_ids_for(replier, thread) == [reply.id]
        assert reply_ids_for(thread.author, thread) == []

    def test_accepting_shows_a_thread_to_everyone(self, run_on_commit):
        project = approved_project()
        with run_on_commit():
            thread = post(author_at(TrustLevel.DISTRUSTED), project)
            HANDLERS.moderation.accept(thread, make_moderator())

        assert thread_ids_for(UserFactory(), project) == [thread.id]


class TestProjectDiscussionCounts:
    def test_most_discussed_counts_visible_threads_only(self, run_on_commit):
        project = approved_project()
        post(author_at(TrustLevel.TRUSTED), project)
        with run_on_commit():
            post(author_at(TrustLevel.DISTRUSTED), project)

        counts = {
            p.project.id: p.discussion_count for p in REPO.project.list_most_discussed()
        }

        assert counts[project.id] == 1

    def test_a_project_with_only_hidden_threads_is_not_most_discussed(
        self, run_on_commit
    ):
        project = approved_project()
        with run_on_commit():
            post(author_at(TrustLevel.DISTRUSTED), project)

        listed = [p.project.id for p in REPO.project.list_most_discussed()]

        assert project.id not in listed


# ----------------------------------------------------------------------
# Notifications
# ----------------------------------------------------------------------


class TestHeldNotifications:
    def test_a_pending_discussion_notifies_nobody(self, run_on_commit):
        owner = UserFactory()
        with run_on_commit():
            post(author_at(TrustLevel.DISTRUSTED), approved_project(owner))

        assert notified(owner) == []

    def test_first_acceptance_releases_them(self, run_on_commit):
        owner = UserFactory()
        with run_on_commit():
            discussion = post(author_at(TrustLevel.DISTRUSTED), approved_project(owner))
            HANDLERS.moderation.accept(discussion, make_moderator())

        assert notified(owner) == [discussion]

    def test_they_fire_once_across_reject_and_accept_again(self, run_on_commit):
        owner = UserFactory(discussion_email_frequency=NotificationCadence.IMMEDIATE)
        moderator = make_moderator()
        with (
            patch(
                "services.email.django_impl.handler.DjangoEmailHandler"
                ".send_discussion_notification_email"
            ) as email,
            run_on_commit(),
        ):
            discussion = post(author_at(TrustLevel.DISTRUSTED), approved_project(owner))
            HANDLERS.moderation.accept(discussion, moderator)
            HANDLERS.moderation.reject(discussion, moderator, "")
            HANDLERS.moderation.accept(discussion, moderator)

        assert email.call_count == 1
        assert notified(owner) == [discussion]

    def test_a_pending_discussion_rejected_never_notifies(self, run_on_commit):
        owner = UserFactory()
        with run_on_commit():
            discussion = post(author_at(TrustLevel.DISTRUSTED), approved_project(owner))
            HANDLERS.moderation.reject(discussion, make_moderator(), "")

        assert notified(owner) == []

    def test_a_visible_discussion_notifies_at_once(self, run_on_commit):
        owner = UserFactory()
        with run_on_commit():
            discussion = post(author_at(TrustLevel.ASSUMED), approved_project(owner))

        assert notified(owner) == [discussion]

    def test_a_reply_in_a_pending_thread_waits_for_the_thread(self, run_on_commit):
        owner = UserFactory()
        author = author_at(TrustLevel.DISTRUSTED)
        with run_on_commit():
            thread = post(author, approved_project(owner))
            # Trusted since: the reply itself is visible, its thread is not.
            author.trust_level = TrustLevel.TRUSTED
            author.save(update_fields=["trust_level"])
            reply = post(author, parent=thread)

        assert notified(owner) == []

        with run_on_commit():
            HANDLERS.moderation.accept(thread, make_moderator())

        assert set(notified(owner)) == {thread, reply}


class TestNotificationsOfALaterRejectedDiscussion:
    def make_notified_then_rejected(self, run_on_commit, owner):
        with run_on_commit():
            discussion = post(author_at(TrustLevel.ASSUMED), approved_project(owner))
        HANDLERS.moderation.reject(discussion, make_moderator(), "spam")
        return discussion

    def test_drop_out_of_the_bell(self, run_on_commit):
        owner = UserFactory()
        self.make_notified_then_rejected(run_on_commit, owner)

        assert bell_thread_ids(owner) == []
        assert (
            HANDLERS.notifications.get_unread_summary_for_user(owner.id).has_unread
            is False
        )

    def test_are_left_out_of_the_digest(self, run_on_commit):
        owner = UserFactory(discussion_email_frequency=NotificationCadence.HOURLY)
        self.make_notified_then_rejected(run_on_commit, owner)

        with patch(
            "services.email.django_impl.handler.DjangoEmailHandler"
            ".send_discussion_digest_email"
        ) as digest:
            HANDLERS.notifications.send_discussion_digest(NotificationCadence.HOURLY)

        digest.assert_not_called()
        assert Notification.objects.get(recipient=owner).email_sent is False

    def test_return_to_the_bell_when_accepted_again(self, run_on_commit):
        owner = UserFactory()
        discussion = self.make_notified_then_rejected(run_on_commit, owner)

        HANDLERS.moderation.accept(discussion, make_moderator())

        assert bell_thread_ids(owner) == [discussion.id]

    def test_replies_in_a_rejected_thread_drop_out_too(self, run_on_commit):
        thread_author = author_at(TrustLevel.TRUSTED)
        thread = post(thread_author)
        with run_on_commit():
            post(author_at(TrustLevel.TRUSTED), parent=thread)

        HANDLERS.moderation.reject(thread, make_moderator(), "")

        assert bell_thread_ids(thread_author) == []


# ----------------------------------------------------------------------
# Accept and reject
# ----------------------------------------------------------------------


class TestTransitions:
    @pytest.mark.parametrize("start", [VISIBLE, PENDING])
    def test_reject_hides(self, run_on_commit, start):
        trust = TrustLevel.DISTRUSTED if start == PENDING else TrustLevel.ASSUMED
        with run_on_commit():
            discussion = post(author_at(trust))

        HANDLERS.moderation.reject(discussion, make_moderator(), "no")

        assert state_of(discussion) == REJECTED

    @pytest.mark.parametrize("start", [PENDING, REJECTED])
    def test_accept_shows(self, run_on_commit, start):
        moderator = make_moderator()
        with run_on_commit():
            discussion = post(author_at(TrustLevel.DISTRUSTED))
            if start == REJECTED:
                HANDLERS.moderation.reject(discussion, moderator, "")

            HANDLERS.moderation.accept(discussion, moderator)

        assert state_of(discussion) == VISIBLE

    def test_reject_then_accept_resolves_and_records_both(self, run_on_commit):
        moderator = make_moderator()
        with run_on_commit():
            discussion = post(author_at(TrustLevel.DISTRUSTED))
            HANDLERS.moderation.reject(discussion, moderator, "first look")
            HANDLERS.moderation.accept(discussion, moderator)

        assert [(i.status, i.reason) for i in items_for(discussion)] == [
            (ModerationStatus.REJECTED, ModerationReason.DISTRUSTED_AUTHOR),
            (ModerationStatus.ACCEPTED, ModerationReason.MODERATOR_ACTION),
        ]

    def test_a_decision_does_not_mark_the_discussion_edited(self, run_on_commit):
        with run_on_commit():
            discussion = post(author_at(TrustLevel.ASSUMED))
        before = Discussion.objects.values("updated_at", "content_edited_at").get(
            pk=discussion.pk
        )

        HANDLERS.moderation.reject(discussion, make_moderator(), "")

        after = Discussion.objects.values("updated_at", "content_edited_at").get(
            pk=discussion.pk
        )
        assert after == before

    def test_reject_can_distrust_the_author(self, run_on_commit):
        with run_on_commit():
            discussion = post(author_at(TrustLevel.ASSUMED))

        HANDLERS.moderation.reject(
            discussion, make_moderator(), "bot", distrust_author=True
        )

        discussion.author.refresh_from_db()
        assert discussion.author.trust_level == TrustLevel.DISTRUSTED


# ----------------------------------------------------------------------
# The feed
# ----------------------------------------------------------------------


class TestPromotedThreads:
    def in_feed(self, discussion) -> bool:
        return FeedEvent.objects.renderable().filter(discussion=discussion).exists()

    def test_rejecting_a_promoted_thread_drops_it_and_accepting_restores_it(self):
        thread = post(author_at(TrustLevel.TRUSTED))
        HANDLERS.feed.promote_discussion(thread)
        moderator = make_moderator()

        HANDLERS.moderation.reject(thread, moderator, "")
        assert not self.in_feed(thread)

        HANDLERS.moderation.accept(thread, moderator)
        assert self.in_feed(thread)

    def test_a_pending_thread_cannot_be_promoted(self, run_on_commit):
        with run_on_commit():
            thread = post(author_at(TrustLevel.DISTRUSTED))

        assert HANDLERS.feed.promote_discussion(thread) is None
        assert not FeedEvent.objects.filter(discussion=thread).exists()

    def test_a_rejected_thread_cannot_be_promoted(self):
        thread = post(author_at(TrustLevel.TRUSTED))
        HANDLERS.moderation.reject(thread, make_moderator(), "")
        thread.refresh_from_db()

        assert HANDLERS.feed.promote_discussion(thread) is None
