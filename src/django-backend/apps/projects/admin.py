from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.contrib import admin, messages
from django.db.models import Count, Q, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from api.tasks import email as email_tasks
from apps.emails.models import SentEmail, SentEmailType
from services import HANDLERS, REPO
from services.email import EMAIL_LOGO_URL
from services.email.django_impl import render_email
from services.moderation.exceptions import NotModeratableError

from .models import (
    Competition,
    CompetitionEntry,
    CompetitionReviewer,
    EntrySource,
    Image,
    ImageVariant,
    Project,
    ProjectCategory,
    ProjectContributor,
    ProjectRanking,
    ProjectStatus,
    ProjectView,
    ReviewerGroup,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.utils.safestring import SafeString

    from services.review.query_interface import CompetitionTally

logger = logging.getLogger(__name__)


@admin.register(ProjectCategory)
class ProjectCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "display_order", "project_count")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    ordering = ("display_order", "name")

    @admin.display(description="Projects")
    def project_count(self, obj: ProjectCategory) -> int:
        return obj.project_count

    def get_queryset(self, request: HttpRequest) -> QuerySet[ProjectCategory]:
        return (
            super()
            .get_queryset(request)
            .annotate(
                project_count=Count(
                    "projects",
                    filter=Q(projects__status="approved"),
                )
            )
        )


class ImageInline(admin.TabularInline):
    model = Image
    extra = 0
    readonly_fields = (
        "thumbnail",
        "original_filename",
        "is_main",
        "is_icon",
        "is_hero",
        "is_usage",
        "upload_status",
        "file_size_display",
        "created_at",
    )
    fields = (
        "thumbnail",
        "original_filename",
        "is_main",
        "is_icon",
        "is_hero",
        "is_usage",
        "upload_status",
        "file_size_display",
        "created_at",
    )
    can_delete = True
    ordering = ("display_order",)

    @admin.display(description="Preview")
    def thumbnail(self, obj: Image) -> SafeString:
        return format_html(
            '<img src="{}" style="max-height: 50px; max-width: 100px;" />',
            obj.url,
        )

    @admin.display(description="Size")
    def file_size_display(self, obj: Image) -> str:
        kb = 1024
        mb = kb * kb
        if obj.file_size < kb:
            return f"{obj.file_size} B"
        if obj.file_size < mb:
            return f"{obj.file_size / kb:.1f} KB"
        return f"{obj.file_size / mb:.1f} MB"

    def has_add_permission(
        self,
        request: HttpRequest,
        obj: Project | None = None,
    ) -> bool:
        return False


class ProjectViewInline(admin.TabularInline):
    model = ProjectView
    extra = 0
    readonly_fields = ("viewer_ip", "user_agent", "created_at")
    can_delete = False

    def has_add_permission(
        self,
        request: HttpRequest,
        obj: Project | None = None,
    ) -> bool:
        return False


class ProjectCompetitionEntryInline(admin.TabularInline):
    """Which rounds this project is in, read only. Editing them here would be a
    second write path into the same rows; `CompetitionEntryAdmin` does it
    properly and is one click away."""

    model = CompetitionEntry
    extra = 0
    readonly_fields = ("competition", "entered_at", "entered_via", "entered_by")
    can_delete = False
    verbose_name_plural = "Competitions entered"

    def has_add_permission(
        self,
        request: HttpRequest,
        obj: Project | None = None,
    ) -> bool:
        return False


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    change_form_template = "admin/projects/project/change_form.html"

    list_display = (
        "title",
        "creator_link",
        "creator_promo_opt_in",
        "is_community_tipoff",
        "is_house_project",
        "status",
        "is_featured",
        "category",
        "view_count",
        "submission_month",
        "created_at",
    )
    list_filter = (
        "status",
        "is_community_tipoff",
        "is_house_project",
        "is_featured",
        "category",
        "creator__opt_in_to_external_promotions",
        "submission_month",
        "created_at",
        "tags",
    )
    search_fields = (
        "title",
        "description",
        "creator__email",
        "creator__first_name",
        "creator__last_name",
    )
    ordering = ("-created_at",)
    readonly_fields = (
        "id",
        "view_count",
        "created_at",
        "updated_at",
        "approved_at",
        "is_community_tipoff",
    )
    filter_horizontal = ("tags",)
    inlines = [ImageInline, ProjectCompetitionEntryInline, ProjectViewInline]

    fieldsets = (
        (
            "Project Information",
            {
                "fields": (
                    "title",
                    "description",
                    "long_description",
                    "tech_stack",
                    "tags",
                    "category",
                    "is_featured",
                ),
            },
        ),
        (
            "URLs",
            {"fields": ("website_url", "github_url", "demo_url")},
        ),
        (
            "Status & Approval",
            {
                "fields": (
                    "status",
                    "rejection_reason",
                    "approved_by",
                    "approved_at",
                ),
            },
        ),
        ("Metrics", {"fields": ("view_count", "submission_month")}),
        ("Ownership", {"fields": ("creator", "is_community_tipoff")}),
        (
            "System",
            {"fields": ("id", "created_at", "updated_at"), "classes": ("collapse",)},
        ),
    )

    @admin.display(description="Creator", ordering="creator__email")
    def creator_link(self, obj: Project) -> SafeString | str:
        if obj.creator:
            url = reverse("admin:users_user_change", args=[obj.creator.pk])
            return format_html('<a href="{}">{}</a>', url, obj.creator.email)
        return "-"

    @admin.display(
        description="Promo opt-in",
        boolean=True,
        ordering="creator__opt_in_to_external_promotions",
    )
    def creator_promo_opt_in(self, obj: Project) -> bool | None:
        if obj.creator:
            return obj.creator.opt_in_to_external_promotions
        return None

    @admin.display(description="Total Views")
    def view_count(self, obj: Project) -> int:
        return obj.views.count()

    def get_queryset(self, request: HttpRequest) -> QuerySet[Project]:
        return (
            super()
            .get_queryset(request)
            .select_related("creator", "approved_by")
            .prefetch_related("tags", "views")
        )

    def save_model(
        self,
        request: HttpRequest,
        obj: Project,
        form: Any,
        change: bool,  # noqa: FBT001
    ) -> None:
        # Picking Approved or Rejected in the form is a moderation decision.
        # The other fields save as typed; the status goes through the handler
        # so the decision is recorded and the approval email goes out.
        decision = None
        if change and "status" in form.changed_data:
            if obj.status == ProjectStatus.APPROVED:
                decision = "accept"
            elif obj.status == ProjectStatus.REJECTED:
                decision = "reject"
        if decision is not None:
            obj.status = form.initial["status"]
        super().save_model(request, obj, form, change)
        try:
            if decision == "accept":
                HANDLERS.moderation.accept(obj, request.user)
            elif decision == "reject":
                note = form.cleaned_data.get("rejection_reason") or ""
                HANDLERS.moderation.reject(obj, request.user, note)
        except NotModeratableError as exc:
            self.message_user(request, str(exc), level=messages.ERROR)

    list_editable = ("is_featured",)

    actions = [
        "approve_projects",
        "reject_projects",
        "feature_projects",
        "unfeature_projects",
        "make_house_project",
    ]

    @admin.action(description="Make house project (seed channels + backfill followers)")
    def make_house_project(
        self, request: HttpRequest, queryset: QuerySet[Project]
    ) -> None:
        if queryset.count() != 1:
            self.message_user(
                request,
                "Select exactly one project to make the house project.",
                level=messages.ERROR,
            )
            return

        from apps.follows.services import anoint_house_project  # noqa: PLC0415

        project = queryset.first()
        result = anoint_house_project(project)
        self.message_user(
            request,
            (
                f"'{project.title}' is now the house project. "
                f"Channels ensured: {result['channels']}; "
                f"new follows backfilled: {result['follows_created']} "
                f"(of {result['eligible_users']} eligible users)."
            ),
            level=messages.SUCCESS,
        )

    @admin.action(description="Approve selected projects")
    def approve_projects(
        self,
        request: HttpRequest,
        queryset: QuerySet[Project],
    ) -> None:
        decided = self._decide(
            request,
            queryset,
            lambda project: HANDLERS.moderation.accept(project, request.user),
        )
        self.message_user(request, f"{decided} projects were approved.")

    @admin.action(description="Reject selected projects")
    def reject_projects(
        self,
        request: HttpRequest,
        queryset: QuerySet[Project],
    ) -> HttpResponse | None:
        if "apply" not in request.POST:
            # A rejection without a reason leaves the owners guessing, so the
            # action asks for one before doing anything.
            return render(
                request,
                "admin/projects/project/reject_projects.html",
                {
                    **self.admin_site.each_context(request),
                    "projects": list(queryset),
                    "action_checkbox_name": admin.helpers.ACTION_CHECKBOX_NAME,
                    "opts": self.model._meta,  # noqa: SLF001
                    "title": "Reject projects",
                },
            )
        note = request.POST.get("rejection_reason", "").strip()
        decided = self._decide(
            request,
            queryset,
            lambda project: HANDLERS.moderation.reject(project, request.user, note),
        )
        self.message_user(request, f"{decided} projects were rejected.")
        return None

    def _decide(
        self,
        request: HttpRequest,
        queryset: QuerySet[Project],
        decision: Callable[[Project], object],
    ) -> int:
        # Through the moderation handler, one project at a time: it moves the
        # status, emails on first approval, appends to the feed (a post_save
        # signal a bulk update() never fires) and records who decided.
        decided = 0
        for project in queryset:
            try:
                decision(project)
            except NotModeratableError:
                continue
            decided += 1
        skipped = queryset.count() - decided
        if skipped:
            self.message_user(
                request,
                f"{skipped} draft projects were skipped.",
                level=messages.WARNING,
            )
        return decided

    @admin.action(description="Feature selected projects")
    def feature_projects(
        self,
        request: HttpRequest,
        queryset: QuerySet[Project],
    ) -> None:
        updated = queryset.filter(is_featured=False).update(is_featured=True)
        self.message_user(request, f"{updated} projects were featured.")

    @admin.action(description="Unfeature selected projects")
    def unfeature_projects(
        self,
        request: HttpRequest,
        queryset: QuerySet[Project],
    ) -> None:
        updated = queryset.filter(is_featured=True).update(is_featured=False)
        self.message_user(request, f"{updated} projects were unfeatured.")

    def get_urls(self) -> list:
        custom_urls = [
            path(
                "<uuid:pk>/preview-approval-email/",
                self.admin_site.admin_view(self.preview_approval_email),
                name="projects_project_preview_approval_email",
            ),
            path(
                "<uuid:pk>/send-approval-email/",
                self.admin_site.admin_view(self.send_approval_email),
                name="projects_project_send_approval_email",
            ),
        ]
        return custom_urls + super().get_urls()

    def preview_approval_email(
        self,
        request: HttpRequest,
        pk: str,
    ) -> HttpResponse:
        project = get_object_or_404(Project, pk=pk)
        recipient = project.creator
        slug_or_id = project.slug or project.id
        context = {
            "user_name": (recipient.first_name or "there") if recipient else "there",
            "project_title": project.title,
            "project_url": f"{settings.FRONTEND_URL}/projects/{slug_or_id}",
            "is_community_tipoff": project.is_community_tipoff,
            "logo_url": EMAIL_LOGO_URL,
            "current_year": timezone.now().year,
        }
        html, _ = render_email("project_approved", context)
        return HttpResponse(html)

    def send_approval_email(
        self,
        request: HttpRequest,
        pk: str,
    ) -> HttpResponse:
        project = get_object_or_404(Project, pk=pk)
        change_url = reverse("admin:projects_project_change", args=[project.pk])

        if project.status != ProjectStatus.APPROVED:
            messages.error(
                request,
                "Approval email can only be sent for approved projects.",
            )
            return redirect(change_url)

        if project.creator is None:
            messages.error(request, "Project has no creator to email.")
            return redirect(change_url)

        prior_send = (
            SentEmail.objects.filter(
                recipient=project.creator,
                project=project,
                email_type=SentEmailType.PROJECT_APPROVED,
                success=True,
            )
            .order_by("-created_at")
            .first()
        )

        if request.method == "POST":
            email_tasks.send_project_approved_email.enqueue(str(project.id))
            messages.success(
                request,
                f"Approval email queued for {project.creator.email}.",
            )
            return redirect(change_url)

        context = {
            **self.admin_site.each_context(request),
            "project": project,
            "recipient": project.creator,
            "preview_url": reverse(
                "admin:projects_project_preview_approval_email",
                args=[project.pk],
            ),
            "prior_send": prior_send,
            "opts": self.model._meta,  # noqa: SLF001
            "title": "Send approval email",
        }
        return render(
            request,
            "admin/projects/project/send_approval_email.html",
            context,
        )

    def change_view(
        self,
        request: HttpRequest,
        object_id: str,
        form_url: str = "",
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        extra_context = extra_context or {}
        obj = self.get_object(request, object_id)
        if obj and obj.status == ProjectStatus.APPROVED:
            extra_context["show_approval_email_panel"] = True
            extra_context["preview_approval_email_url"] = reverse(
                "admin:projects_project_preview_approval_email",
                args=[obj.pk],
            )
            extra_context["send_approval_email_url"] = reverse(
                "admin:projects_project_send_approval_email",
                args=[obj.pk],
            )
        return super().change_view(
            request,
            object_id,
            form_url,
            extra_context=extra_context,
        )


@admin.register(ProjectContributor)
class ProjectContributorAdmin(admin.ModelAdmin):
    list_display = ("project", "user", "role", "full_edit", "created_at")
    list_filter = ("role", "full_edit", "created_at")
    search_fields = ("project__title", "user__email")
    autocomplete_fields = ("project", "user")
    readonly_fields = ("id", "created_at")
    ordering = ("project", "role", "created_at")


@admin.register(ProjectView)
class ProjectViewAdmin(admin.ModelAdmin):
    list_display = ("project_link", "viewer_ip", "created_at")
    list_filter = ("created_at",)
    search_fields = ("project__title", "viewer_ip")
    readonly_fields = ("id", "project", "viewer_ip", "user_agent", "created_at")
    ordering = ("-created_at",)

    @admin.display(description="Project", ordering="project__title")
    def project_link(self, obj: ProjectView) -> SafeString | str:
        if obj.project:
            url = reverse("admin:projects_project_change", args=[obj.project.pk])
            return format_html('<a href="{}">{}</a>', url, obj.project.title)
        return "-"

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self,
        request: HttpRequest,
        obj: ProjectView | None = None,
    ) -> bool:
        return False


class ImageVariantInline(admin.TabularInline):
    model = ImageVariant
    extra = 0
    fields = ("size", "width", "height", "file_size", "storage_key", "created_at")
    readonly_fields = fields

    def has_add_permission(
        self,
        request: HttpRequest,
        obj: Image | None = None,
    ) -> bool:
        return False

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: Image | None = None,
    ) -> bool:
        return False


@admin.register(Image)
class ImageAdmin(admin.ModelAdmin):
    list_display = (
        "thumbnail",
        "original_filename",
        "project_link",
        "article_link",
        "is_main",
        "upload_status",
        "file_size_display",
        "dimensions",
        "variant_count",
        "created_at",
    )
    list_filter = ("is_main", "upload_status", "content_type", "created_at")
    search_fields = (
        "original_filename",
        "project__title",
        "project__creator__email",
        "article__title",
        "article__author__email",
    )
    ordering = ("-created_at",)
    inlines = (ImageVariantInline,)
    readonly_fields = (
        "id",
        "thumbnail_large",
        "storage_key",
        "content_type",
        "file_size",
        "width",
        "height",
        "created_at",
        "uploaded_at",
    )

    fieldsets = (
        (
            "Image",
            {"fields": ("thumbnail_large", "original_filename", "storage_key")},
        ),
        (
            "Project",
            {
                "fields": (
                    "project",
                    "article",
                    "is_main",
                    "is_icon",
                    "is_hero",
                    "is_usage",
                    "display_order",
                ),
            },
        ),
        (
            "File Info",
            {"fields": ("content_type", "file_size", "width", "height")},
        ),
        (
            "Status",
            {"fields": ("upload_status", "created_at", "uploaded_at")},
        ),
        (
            "System",
            {"fields": ("id",), "classes": ("collapse",)},
        ),
    )

    @admin.display(description="Preview")
    def thumbnail(self, obj: Image) -> SafeString:
        return format_html(
            '<img src="{}" style="max-height: 50px; max-width: 80px;" />',
            obj.url,
        )

    @admin.display(description="Image Preview")
    def thumbnail_large(self, obj: Image) -> SafeString:
        return format_html(
            '<img src="{}" style="max-height: 300px; max-width: 500px;" />',
            obj.url,
        )

    @admin.display(description="Project", ordering="project__title")
    def project_link(self, obj: Image) -> SafeString | str:
        if obj.project:
            url = reverse("admin:projects_project_change", args=[obj.project.pk])
            title = obj.project.title or "Untitled"
            return format_html('<a href="{}">{}</a>', url, title)
        return "-"

    @admin.display(description="Article", ordering="article__title")
    def article_link(self, obj: Image) -> SafeString | str:
        if obj.article_id:
            url = reverse("admin:articles_article_change", args=[obj.article_id])
            title = obj.article.title or "(untitled draft)"
            return format_html('<a href="{}">{}</a>', url, title)
        return "-"

    @admin.display(description="Size")
    def file_size_display(self, obj: Image) -> str:
        kb = 1024
        mb = kb * kb
        if obj.file_size < kb:
            return f"{obj.file_size} B"
        if obj.file_size < mb:
            return f"{obj.file_size / kb:.1f} KB"
        return f"{obj.file_size / mb:.1f} MB"

    @admin.display(description="Dimensions")
    def dimensions(self, obj: Image) -> str:
        if obj.width and obj.height:
            return f"{obj.width} x {obj.height}"
        return "-"

    @admin.display(description="Variants", ordering="variant_count")
    def variant_count(self, obj: Image) -> int:
        return obj.variant_count

    def get_queryset(self, request: HttpRequest) -> QuerySet[Image]:
        return (
            super()
            .get_queryset(request)
            .select_related("project", "project__creator", "article")
            .annotate(variant_count=Count("variants"))
        )


class CompetitionReviewerInline(admin.TabularInline):
    model = CompetitionReviewer
    extra = 1
    autocomplete_fields = ("user",)


class CompetitionEntryInline(admin.TabularInline):
    """Replaces the dual-list project picker, which `admin.E013` forbids on a
    M2M with a through model. Worse to use for bulk additions; buys the audit
    trail on every row."""

    model = CompetitionEntry
    extra = 0
    autocomplete_fields = ("project",)
    readonly_fields = ("entered_at", "entered_via", "entered_by")


@admin.register(Competition)
class CompetitionAdmin(admin.ModelAdmin):
    change_form_template = "admin/competition_change_form.html"
    list_display = (
        "thumbnail",
        "name",
        "entry_series",
        "start_date",
        "submission_deadline",
        "winner_name",
        "project_count",
        "reviewer_count",
    )
    # entry_series is free text, so a typo is a new series that excludes
    # nothing. Listing and filtering on it is how that becomes visible.
    list_filter = ("entry_series", "start_date", "submission_deadline")
    search_fields = ("name",)
    autocomplete_fields = ("winner",)
    inlines = [CompetitionEntryInline, CompetitionReviewerInline]
    ordering = ("-start_date",)
    readonly_fields = (
        "image_preview",
        "image_wide_preview",
        "image_wide_winner_preview",
    )

    fieldsets = (
        (
            None,
            {"fields": ("name", "slug", "image", "image_preview", "quote")},
        ),
        (
            "Wide Images",
            {
                "fields": (
                    "image_wide",
                    "image_wide_preview",
                    "image_wide_winner",
                    "image_wide_winner_preview",
                ),
            },
        ),
        (
            "Dates & Prize",
            {
                "fields": (
                    "start_date",
                    "submission_deadline",
                    "voting_end_date",
                    "prize_amount",
                ),
            },
        ),
        (
            "Status",
            {
                "fields": ("status", "winner"),
                "description": (
                    "Reviewing is open while the status is Voting and shuts "
                    "when it changes. Assigning a winner closes it. Move to "
                    "Closed first to freeze ballots before deciding."
                ),
            },
        ),
        (
            "Review",
            {
                "fields": ("reviewer_group",),
                "description": (
                    "Who may review. Everyone means every active account; a "
                    "panel is only its members."
                ),
            },
        ),
        (
            "Entry",
            {
                "fields": ("entry_series",),
                "description": (
                    "A project may hold one entry per series. Leave as "
                    "'monthly' for a regular round; give a one-off its own "
                    "slug so past entrants can take part."
                ),
            },
        ),
    )

    def save_formset(
        self,
        request: HttpRequest,
        form: Any,
        formset: Any,
        change: bool,  # noqa: FBT001 — Django's signature, not ours
    ) -> None:
        """Stamp provenance on entries added through the inline.

        `entered_via` and `entered_by` are readonly on the form, so new rows
        arrive blank and would otherwise violate the model's choices.
        """
        if formset.model is not CompetitionEntry:
            super().save_formset(request, form, formset, change)
            return

        instances = formset.save(commit=False)
        for instance in instances:
            if instance._state.adding:  # noqa: SLF001
                instance.entered_via = EntrySource.ADMIN
                instance.entered_by = request.user
            instance.save()
        for deleted in formset.deleted_objects:
            deleted.delete()
        formset.save_m2m()

    @admin.display(description="Image")
    def thumbnail(self, obj: Competition) -> SafeString:
        if obj.image:
            return format_html(
                '<img src="{}" style="max-height: 50px; max-width: 80px;" />',
                obj.image.url,
            )
        return mark_safe('<span style="color: #999;">No image</span>')

    @admin.display(description="Image Preview")
    def image_preview(self, obj: Competition) -> SafeString:
        if obj.image:
            return format_html(
                '<img src="{}" style="max-height: 300px; max-width: 500px;" />',
                obj.image.url,
            )
        return mark_safe('<span style="color: #999;">No image uploaded</span>')

    @admin.display(description="Wide Image Preview")
    def image_wide_preview(self, obj: Competition) -> SafeString:
        if obj.image_wide:
            return format_html(
                '<img src="{}" style="max-height: 200px; max-width: 600px;" />',
                obj.image_wide.url,
            )
        return mark_safe('<span style="color: #999;">No wide image uploaded</span>')

    @admin.display(description="Wide Winner Image Preview")
    def image_wide_winner_preview(self, obj: Competition) -> SafeString:
        if obj.image_wide_winner:
            return format_html(
                '<img src="{}" style="max-height: 200px; max-width: 600px;" />',
                obj.image_wide_winner.url,
            )
        return mark_safe(
            '<span style="color: #999;">No wide winner image uploaded</span>'
        )

    @admin.display(description="Winner", ordering="winner__title")
    def winner_name(self, obj: Competition) -> str:
        return obj.winner.title if obj.winner else "-"

    @admin.display(description="Projects")
    def project_count(self, obj: Competition) -> int:
        return obj.projects.count()

    @admin.display(description="Reviews started")
    def reviewer_count(self, obj: Competition) -> int:
        return obj.reviewers.count()

    def get_queryset(self, request: HttpRequest) -> QuerySet[Competition]:
        return super().get_queryset(request).select_related("winner")

    def get_urls(self) -> list:
        custom_urls = [
            path(
                "<uuid:pk>/voting-results/",
                self.admin_site.admin_view(self.voting_results_view),
                name="projects_competition_voting_results",
            ),
        ]
        return custom_urls + super().get_urls()

    def change_view(
        self,
        request: HttpRequest,
        object_id: str,
        form_url: str = "",
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        extra_context = extra_context or {}
        extra_context["voting_results_url"] = reverse(
            "admin:projects_competition_voting_results",
            args=[object_id],
        )
        return super().change_view(request, object_id, form_url, extra_context)

    def voting_results_view(self, request: HttpRequest, pk: str) -> HttpResponse:
        competition = get_object_or_404(Competition, pk=pk)
        tally = REPO.reviews.get_competition_tally(competition.pk)

        context = {
            **self.admin_site.each_context(request),
            "competition": competition,
            "counted_ballots": tally.counted_ballots,
            "total_projects": len(tally.projects),
            "results": _tally_rows(tally),
            "grid_headers": _grid_headers(tally),
            "opts": self.model._meta,  # noqa: SLF001
            "title": f"Voting Results: {competition.name}",
        }
        return render(
            request,
            "admin/projects/competition/voting_results.html",
            context,
        )


def _ranks_by_project(tally: CompetitionTally) -> dict[Any, int]:
    """Flatten tiers to a rank per project; a shared tier shares a rank."""
    ranks: dict[Any, int] = {}
    rank = 1
    for tier in tally.tiers:
        for project_id in tier:
            ranks[project_id] = rank
        rank += len(tier)
    return ranks


def _tally_rows(tally: CompetitionTally) -> list[dict[str, Any]]:
    ranks = _ranks_by_project(tally)
    ordered_ids = [project_id for tier in tally.tiers for project_id in tier]

    return [
        {
            "project": tally.projects[project_id],
            "rank": ranks[project_id],
            "tie_break": tally.tie_breaks.get(project_id),
            "tie_break_with": ", ".join(
                tally.projects[other].title
                for other in tally.tie_breaks[project_id].tied_with
            )
            if project_id in tally.tie_breaks
            else "",
            "first_place_count": tally.support[project_id].first_place_count,
            "ranked_by_count": tally.support[project_id].ranked_by_count,
            "mean_position": tally.support[project_id].mean_position,
            "margins": [
                None if other_id == project_id else tally.margins[project_id][other_id]
                for other_id in ordered_ids
            ],
        }
        for project_id in ordered_ids
    ]


def _grid_headers(tally: CompetitionTally) -> list[dict[str, Any]]:
    """Column labels for the pairwise grid: rank number, project title on hover."""
    ranks = _ranks_by_project(tally)
    return [
        {"rank": ranks[project_id], "title": tally.projects[project_id].title}
        for tier in tally.tiers
        for project_id in tier
    ]


@admin.register(ReviewerGroup)
class ReviewerGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "includes_all_users", "member_count")
    search_fields = ("name",)
    filter_horizontal = ("members",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[ReviewerGroup]:
        return super().get_queryset(request).annotate(member_total=Count("members"))

    @admin.display(description="Members", ordering="member_total")
    def member_count(self, obj: ReviewerGroup) -> int | str:
        return "All users" if obj.includes_all_users else obj.member_total

    def has_delete_permission(
        self, request: HttpRequest, obj: ReviewerGroup | None = None
    ) -> bool:
        # Everyone is every competition's default; deleting it would leave
        # new competitions with nothing to fall back on.
        if obj is not None and obj.includes_all_users:
            return False
        return super().has_delete_permission(request, obj)


@admin.register(CompetitionReviewer)
class CompetitionReviewerAdmin(admin.ModelAdmin):
    list_display = ("user", "competition", "assigned_at")
    list_filter = ("competition", "assigned_at")
    search_fields = (
        "user__email",
        "user__first_name",
        "user__last_name",
        "competition__name",
    )
    autocomplete_fields = ("user", "competition")
    ordering = ("-assigned_at",)


@admin.register(CompetitionEntry)
class CompetitionEntryAdmin(admin.ModelAdmin):
    """The view of entries the inline on `CompetitionAdmin` cannot be: a round
    with twenty entrants is twenty autocomplete widgets on that form, and
    nothing there answers "which rounds is this project in"."""

    list_display = (
        "competition",
        "project",
        "entered_at",
        "entered_via",
        "entered_by",
    )
    list_filter = ("competition", "competition__entry_series", "entered_via")
    search_fields = ("project__title", "competition__name")
    autocomplete_fields = ("competition", "project")
    # Provenance that can be typed cannot be trusted, so it is stamped in
    # `save_model` rather than offered on the form — the same rule
    # `CompetitionAdmin.save_formset` applies to the inline.
    readonly_fields = ("entered_at", "entered_via", "entered_by")
    ordering = ("-entered_at",)

    def get_queryset(self, request: HttpRequest) -> QuerySet[CompetitionEntry]:
        return (
            super()
            .get_queryset(request)
            .select_related("competition", "project", "entered_by")
        )

    def save_model(
        self,
        request: HttpRequest,
        obj: CompetitionEntry,
        form: Any,
        change: bool,  # noqa: FBT001 — Django's signature, not ours
    ) -> None:
        if not change:
            obj.entered_via = EntrySource.ADMIN
            obj.entered_by = request.user
        super().save_model(request, obj, form, change)


@admin.register(ProjectRanking)
class ProjectRankingAdmin(admin.ModelAdmin):
    list_display = ("reviewer", "competition", "project", "position", "updated_at")
    list_filter = ("competition", "reviewer")
    search_fields = (
        "reviewer__email",
        "project__title",
        "competition__name",
    )
    autocomplete_fields = ("reviewer", "competition", "project")
    ordering = ("competition", "reviewer", "position")
