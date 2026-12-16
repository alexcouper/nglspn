from collections.abc import Callable

from django.conf import settings
from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.html import format_html

from services import HANDLERS
from services.moderation.exceptions import NotModeratableError

from .models import Article


@admin.register(Article)
class ArticleAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "project",
        "channel",
        "author",
        "source",
        "state",
        "global_visibility",
        "published_at",
        "is_spotlight",
    )
    list_editable = ("is_spotlight",)
    list_filter = (
        "state",
        "source",
        "global_visibility",
        "is_spotlight",
        "created_at",
    )
    search_fields = (
        "title",
        "body",
        "project__title",
        "author__email",
        "author__first_name",
        "author__last_name",
    )
    readonly_fields = (
        "id",
        "slug",
        "created_at",
        "updated_at",
        "render_link",
        # Both are set by the service layer and neither is safe to type in.
        # Approving is what notifies an article's followers, and the form saves
        # the model directly — editing the field here would flip the article
        # visible and tell nobody. The actions below are the way in.
        "global_visibility",
        "approved_at",
    )
    ordering = ("-published_at", "-created_at")
    actions = ("approve_articles", "demote_articles")
    autocomplete_fields = (
        "project",
        "channel",
        "author",
        "listing_image",
    )

    fieldsets = (
        (None, {"fields": ("id", "project", "channel", "author")}),
        ("Content", {"fields": ("title", "slug", "body", "listing_image")}),
        (
            "Source",
            {"fields": ("source", "external_url")},
        ),
        (
            "Lifecycle",
            {
                "fields": (
                    "state",
                    "published_at",
                    "global_visibility",
                    "approved_at",
                ),
                "description": (
                    "Visibility is changed with the Approve and Demote actions "
                    "on the article list, not here — approving is what "
                    "notifies the article's followers. Approved is when the "
                    "article became visible to everyone, and approving always "
                    "stamps it now: an approval is news now, whatever date the "
                    "article carries. An import that should notify nobody has "
                    "to arrive already visible, published with its own old "
                    "date — going through this queue will notify its "
                    "followers."
                ),
            },
        ),
        ("Front page", {"fields": ("is_spotlight", "recent_until")}),
        ("Render", {"fields": ("render_link",)}),
        ("Audit", {"fields": ("created_at", "updated_at")}),
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet[Article]:
        return (
            super()
            .get_queryset(request)
            .select_related("project", "channel", "author", "listing_image")
        )

    @admin.action(description="Approve (show to everyone, notify followers)")
    def approve_articles(
        self, request: HttpRequest, queryset: QuerySet[Article]
    ) -> None:
        decided = self._decide(
            queryset, lambda article: HANDLERS.moderation.accept(article, request.user)
        )
        self.message_user(request, f"Approved {decided} articles.")

    @admin.action(description="Demote (hide from everyone)")
    def demote_articles(
        self, request: HttpRequest, queryset: QuerySet[Article]
    ) -> None:
        decided = self._decide(
            queryset, lambda article: HANDLERS.moderation.reject(article, request.user)
        )
        self.message_user(request, f"Demoted {decided} articles.")

    @staticmethod
    def _decide(
        queryset: QuerySet[Article], decision: Callable[[Article], object]
    ) -> int:
        # Through the moderation handler, not queryset.update(): approving
        # stamps approved_at and enqueues the fan-out, and every decision
        # leaves a ModerationItem saying who made it. Drafts are skipped:
        # there is nothing to decide until they publish.
        decided = 0
        for article in queryset:
            try:
                decision(article)
            except NotModeratableError:
                continue
            decided += 1
        return decided

    @admin.display(description="Render page")
    def render_link(self, obj: Article) -> str:
        if not obj.slug or obj.state != "published":
            return "—"
        if obj.project_id:
            container = f"/projects/{obj.project.slug}"
        else:
            container = f"/users/{obj.author_id}"
        url = f"{settings.FRONTEND_URL}{container}/articles/{obj.slug}"
        return format_html('<a href="{}" target="_blank">{}</a>', url, url)
