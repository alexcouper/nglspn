from unittest.mock import patch

import pytest
from django.contrib.admin.sites import AdminSite
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory
from django.urls import reverse

from api.tasks import email as email_tasks
from apps.emails.models import SentEmail, SentEmailType
from apps.feed.models import FeedEvent, FeedEventKind
from apps.moderation.models import ModerationItem, ModerationReason, ModerationStatus
from apps.projects.admin import ProjectAdmin
from apps.projects.models import (
    ContributorRole,
    Project,
    ProjectContributor,
    ProjectStatus,
)
from services import HANDLERS, REPO

from .factories import ProjectFactory, UserFactory, make_moderator


def run_admin_action(action, projects, *, user=None, post=None):
    admin_user = user or UserFactory(is_superuser=True, is_staff=True)
    model_admin = ProjectAdmin(Project, AdminSite())
    request = RequestFactory().post("/admin/projects/project/", post or {})
    request.user = admin_user
    request.session = "session"
    request._messages = FallbackStorage(request)  # noqa: SLF001
    queryset = Project.objects.filter(pk__in=[p.pk for p in projects])
    return getattr(model_admin, action)(request, queryset)


def assert_decided(project, status, *, by, note=""):
    item = ModerationItem.objects.get(project=project)
    assert item.status == status
    assert item.resolved_by == by
    assert item.note == note


@pytest.mark.django_db
class TestApproveProjectsAdminAction:
    @pytest.fixture(autouse=True)
    def _after_commit(self, django_capture_on_commit_callbacks):
        # The approval email is enqueued after commit.
        self._capture = django_capture_on_commit_callbacks

    def _call_action(self, projects, user=None):
        with self._capture(execute=True):
            run_admin_action("approve_projects", projects, user=user)

    def test_sends_email_for_each_approved_project(self):
        projects = ProjectFactory.create_batch(2)

        with patch.object(HANDLERS.email, "send_project_approved_email") as mock_send:
            self._call_action(projects)

        assert mock_send.call_count == 2

    def test_does_not_send_email_for_non_pending_projects(self):
        approved_project = ProjectFactory(status=ProjectStatus.APPROVED)

        with patch.object(HANDLERS.email, "send_project_approved_email") as mock_send:
            self._call_action([approved_project])

        mock_send.assert_not_called()

    def test_continues_approval_on_email_failure(self):
        projects = ProjectFactory.create_batch(2)

        with patch.object(
            HANDLERS.email,
            "send_project_approved_email",
            side_effect=Exception("SMTP error"),
        ):
            self._call_action(projects)

        for project in projects:
            project.refresh_from_db()
            assert project.status == ProjectStatus.APPROVED

    def test_records_approver_and_approval_time(self):
        admin_user = UserFactory(is_superuser=True, is_staff=True)
        project = ProjectFactory()

        with patch.object(HANDLERS.email, "send_project_approved_email"):
            self._call_action([project], user=admin_user)

        project.refresh_from_db()
        assert project.approved_by == admin_user
        assert project.approved_at is not None

    def test_appends_a_feed_event_for_each_approved_project(self):
        projects = ProjectFactory.create_batch(2)

        with patch.object(HANDLERS.email, "send_project_approved_email"):
            self._call_action(projects)

        for project in projects:
            _assert_project_published_event(project)

    def test_approves_a_previously_rejected_project(self):
        rejected = ProjectFactory(status=ProjectStatus.REJECTED)

        with patch.object(HANDLERS.email, "send_project_approved_email"):
            self._call_action([rejected])

        rejected.refresh_from_db()
        assert rejected.status == ProjectStatus.APPROVED
        _assert_project_published_event(rejected)

    def test_skips_drafts(self):
        draft = ProjectFactory(status=ProjectStatus.DRAFT)

        self._call_action([draft])

        draft.refresh_from_db()
        assert draft.status == ProjectStatus.DRAFT
        assert not FeedEvent.objects.filter(project=draft).exists()

    def test_records_the_decision_against_the_admin(self):
        admin_user = UserFactory(is_superuser=True, is_staff=True)
        project = ProjectFactory()

        with patch.object(HANDLERS.email, "send_project_approved_email"):
            self._call_action([project], user=admin_user)

        assert_decided(project, ModerationStatus.ACCEPTED, by=admin_user)


@pytest.mark.django_db
class TestRejectProjectsAdminAction:
    def test_asks_for_a_reason_before_rejecting(self):
        project = ProjectFactory()

        response = run_admin_action("reject_projects", [project])

        assert response.status_code == 200
        assert b"rejection_reason" in response.content
        project.refresh_from_db()
        assert project.status == ProjectStatus.PENDING

    def test_rejects_with_the_reason_given(self):
        admin_user = UserFactory(is_superuser=True, is_staff=True)
        project = ProjectFactory()

        run_admin_action(
            "reject_projects",
            [project],
            user=admin_user,
            post={"apply": "Reject", "rejection_reason": "Not a project"},
        )

        project.refresh_from_db()
        assert project.status == ProjectStatus.REJECTED
        assert project.rejection_reason == "Not a project"
        assert_decided(
            project, ModerationStatus.REJECTED, by=admin_user, note="Not a project"
        )

    def test_can_reject_an_approved_project(self):
        project = ProjectFactory(status=ProjectStatus.APPROVED)

        run_admin_action(
            "reject_projects",
            [project],
            post={"apply": "Reject", "rejection_reason": "Spam"},
        )

        project.refresh_from_db()
        assert project.status == ProjectStatus.REJECTED


def _assert_project_published_event(project: Project) -> None:
    events = FeedEvent.objects.filter(
        project=project, kind=FeedEventKind.PROJECT_PUBLISHED
    )
    assert events.count() == 1, f"expected one feed event for {project.title}"
    project.refresh_from_db()
    assert events.get().occurred_at == project.approved_at


@pytest.mark.django_db
class TestSendProjectApprovedEmailTask:
    def test_sends_one_email_per_full_edit_contributor(self):
        project = ProjectFactory()
        creator = project.creator
        extra_full_edit = UserFactory()
        ProjectContributor.objects.create(
            project=project,
            user=extra_full_edit,
            role=ContributorRole.TIPSTER,
            full_edit=True,
        )
        no_edit = UserFactory()
        ProjectContributor.objects.create(
            project=project,
            user=no_edit,
            role=ContributorRole.TIPSTER,
            full_edit=False,
        )

        with patch.object(HANDLERS.email, "send_project_approved_email") as mock_send:
            email_tasks.send_project_approved_email.call(str(project.id))

        recipients = {call.args[1].id for call in mock_send.call_args_list}
        assert mock_send.call_count == 2
        assert recipients == {creator.id, extra_full_edit.id}
        assert no_edit.id not in recipients

    def test_does_not_send_when_no_full_edit_contributors(self):
        project = ProjectFactory()
        ProjectContributor.objects.filter(project=project).update(full_edit=False)

        with patch.object(HANDLERS.email, "send_project_approved_email") as mock_send:
            email_tasks.send_project_approved_email.call(str(project.id))

        mock_send.assert_not_called()

    def test_does_not_send_to_system_user_contributor(self):
        # Community tip-off project: seed user is OWNER (full_edit=True),
        # real user is TIPSTER (full_edit=True). Approval email must skip
        # the seed account.
        tipster = UserFactory()
        seed = REPO.users.get_community_user()
        project = ProjectFactory(creator=tipster, _contributor=False)
        ProjectContributor.objects.create(
            project=project, user=seed, role=ContributorRole.OWNER, full_edit=True
        )
        ProjectContributor.objects.create(
            project=project,
            user=tipster,
            role=ContributorRole.TIPSTER,
            full_edit=True,
        )

        with patch.object(HANDLERS.email, "send_project_approved_email") as mock_send:
            email_tasks.send_project_approved_email.call(str(project.id))

        recipients = {call.args[1].id for call in mock_send.call_args_list}
        assert recipients == {tipster.id}
        assert seed.id not in recipients


@pytest.mark.django_db
class TestSendModerationNotificationTask:
    def test_emails_every_active_moderator(self):
        moderators = {make_moderator(), UserFactory(is_superuser=True)}
        make_moderator(is_active=False)
        UserFactory()
        item = _open_item_for(ProjectFactory())

        with patch.object(HANDLERS.email, "send_moderation_notification") as send:
            email_tasks.send_moderation_notification.call(str(item.id))

        recipients = {call.args[1] for call in send.call_args_list}
        assert recipients == moderators
        assert all(call.args[0].id == item.id for call in send.call_args_list)

    def test_sends_nothing_for_an_item_already_decided(self):
        make_moderator()
        item = _open_item_for(ProjectFactory())
        ModerationItem.objects.filter(pk=item.pk).update(
            status=ModerationStatus.ACCEPTED
        )

        with patch.object(HANDLERS.email, "send_moderation_notification") as send:
            email_tasks.send_moderation_notification.call(str(item.id))

        send.assert_not_called()


def _open_item_for(project: Project) -> ModerationItem:
    return ModerationItem.objects.create(
        project=project,
        author=project.creator,
        reason=ModerationReason.PROJECT_REVIEW,
    )


def _approved_project(**kwargs) -> Project:
    return ProjectFactory(status=ProjectStatus.APPROVED, **kwargs)


def _record_prior_approval_email(
    project: Project, *, success: bool = True
) -> SentEmail:
    return SentEmail.objects.create(
        recipient=project.creator,
        project=project,
        email_type=SentEmailType.PROJECT_APPROVED,
        subject="Your project has been approved - Naglasúpan",
        to_email=project.creator.email,
        success=success,
    )


@pytest.mark.django_db
class TestProjectApprovalEmailAdminViews:
    def _preview_url(self, project: Project) -> str:
        return reverse(
            "admin:projects_project_preview_approval_email",
            args=[project.pk],
        )

    def _send_url(self, project: Project) -> str:
        return reverse(
            "admin:projects_project_send_approval_email",
            args=[project.pk],
        )

    def test_preview_renders_project_approved_template(self, admin_client):
        project = _approved_project(title="Naglarokk")
        project.creator.first_name = "Stefán"
        project.creator.save(update_fields=["first_name"])

        response = admin_client.get(self._preview_url(project))

        assert response.status_code == 200
        body = response.content.decode()
        assert "Naglarokk" in body
        assert "Stefán" in body

    def test_send_get_shows_confirm_for_approved_project(self, admin_client):
        project = _approved_project()

        response = admin_client.get(self._send_url(project))

        assert response.status_code == 200
        assert b"Send approval email" in response.content
        assert project.creator.email.encode() in response.content

    def test_send_get_warns_when_already_successfully_sent(self, admin_client):
        project = _approved_project(title="Echoey")
        _record_prior_approval_email(project, success=True)

        response = admin_client.get(self._send_url(project))

        assert response.status_code == 200
        assert b"already received" in response.content
        # Warning links the prior project title — verifies <a>Echoey</a>
        # is rendered (not just the bare title in headings/cancel buttons).
        assert b">Echoey</a>" in response.content

    def test_send_get_no_warning_when_no_prior_send(self, admin_client):
        project = _approved_project()

        response = admin_client.get(self._send_url(project))

        assert response.status_code == 200
        assert b"already received" not in response.content

    def test_send_get_no_warning_when_only_failed_prior_sends(self, admin_client):
        project = _approved_project()
        _record_prior_approval_email(project, success=False)

        response = admin_client.get(self._send_url(project))

        assert response.status_code == 200
        assert b"already received" not in response.content

    def test_send_get_no_warning_when_prior_send_was_for_different_project(
        self, admin_client
    ):
        creator = UserFactory()
        other_project = _approved_project(creator=creator)
        _record_prior_approval_email(other_project, success=True)
        target_project = _approved_project(creator=creator)

        response = admin_client.get(self._send_url(target_project))

        assert response.status_code == 200
        assert b"already received" not in response.content

    def test_send_post_enqueues_task_for_approved_project(self, admin_client):
        project = _approved_project()

        with patch.object(HANDLERS.email, "send_project_approved_email") as mock_send:
            response = admin_client.post(self._send_url(project))

        assert response.status_code == 302
        mock_send.assert_called_once()
        call_args = mock_send.call_args
        assert call_args.args[0].id == project.id
        assert call_args.args[1].id == project.creator.id

    def test_send_post_redirects_to_change_view(self, admin_client):
        project = _approved_project()

        with patch.object(HANDLERS.email, "send_project_approved_email"):
            response = admin_client.post(self._send_url(project))

        expected = reverse("admin:projects_project_change", args=[project.pk])
        assert response.url == expected

    def test_send_rejects_pending_project(self, admin_client):
        project = ProjectFactory(status=ProjectStatus.PENDING)

        with patch.object(HANDLERS.email, "send_project_approved_email") as mock_send:
            get_response = admin_client.get(self._send_url(project))
            post_response = admin_client.post(self._send_url(project))

        assert get_response.status_code == 302
        assert post_response.status_code == 302
        mock_send.assert_not_called()

    def test_send_rejects_rejected_project(self, admin_client):
        project = ProjectFactory(status=ProjectStatus.REJECTED)

        with patch.object(HANDLERS.email, "send_project_approved_email") as mock_send:
            response = admin_client.post(self._send_url(project))

        assert response.status_code == 302
        mock_send.assert_not_called()

    def test_change_view_exposes_button_urls_when_approved(self, admin_client):
        project = _approved_project()

        url = reverse("admin:projects_project_change", args=[project.pk])
        response = admin_client.get(url)

        assert response.status_code == 200
        assert self._preview_url(project).encode() in response.content
        assert self._send_url(project).encode() in response.content

    def test_change_view_hides_button_urls_when_pending(self, admin_client):
        project = ProjectFactory(status=ProjectStatus.PENDING)

        url = reverse("admin:projects_project_change", args=[project.pk])
        response = admin_client.get(url)

        assert response.status_code == 200
        assert self._send_url(project).encode() not in response.content


class FakeChangeForm:
    """What `ProjectAdmin.save_model` reads from the change form."""

    def __init__(self, *, initial_status, rejection_reason=""):
        self.changed_data = ["status"]
        self.initial = {"status": initial_status}
        self.cleaned_data = {"rejection_reason": rejection_reason}


def save_with_status(project, status, *, user, rejection_reason=""):
    form = FakeChangeForm(
        initial_status=project.status, rejection_reason=rejection_reason
    )
    project.status = status
    project.rejection_reason = rejection_reason
    request = RequestFactory().post("/admin/projects/project/")
    request.user = user
    request.session = "session"
    request._messages = FallbackStorage(request)  # noqa: SLF001
    ProjectAdmin(Project, AdminSite()).save_model(request, project, form, True)


@pytest.mark.django_db
class TestChangingStatusInTheForm:
    def test_picking_approved_goes_through_moderation(
        self, django_capture_on_commit_callbacks
    ):
        admin_user = UserFactory(is_superuser=True, is_staff=True)
        project = ProjectFactory()

        with (
            patch.object(HANDLERS.email, "send_project_approved_email") as send,
            django_capture_on_commit_callbacks(execute=True),
        ):
            save_with_status(project, ProjectStatus.APPROVED, user=admin_user)

        project.refresh_from_db()
        assert project.status == ProjectStatus.APPROVED
        assert project.approved_by == admin_user
        assert send.called
        assert_decided(project, ModerationStatus.ACCEPTED, by=admin_user)

    def test_picking_rejected_records_the_typed_reason(self):
        admin_user = UserFactory(is_superuser=True, is_staff=True)
        project = ProjectFactory()

        save_with_status(
            project, ProjectStatus.REJECTED, user=admin_user, rejection_reason="Dupe"
        )

        project.refresh_from_db()
        assert project.status == ProjectStatus.REJECTED
        assert project.rejection_reason == "Dupe"
        assert_decided(project, ModerationStatus.REJECTED, by=admin_user, note="Dupe")

    def test_a_draft_cannot_be_approved_from_the_form(self):
        project = ProjectFactory(status=ProjectStatus.DRAFT)

        save_with_status(
            project,
            ProjectStatus.APPROVED,
            user=UserFactory(is_superuser=True, is_staff=True),
        )

        project.refresh_from_db()
        assert project.status == ProjectStatus.DRAFT
