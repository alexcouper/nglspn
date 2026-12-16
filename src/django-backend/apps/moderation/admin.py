from django.contrib import admin
from django.http import HttpRequest

from .models import ModerationItem


@admin.register(ModerationItem)
class ModerationItemAdmin(admin.ModelAdmin):
    """Read-only: decisions go through `HANDLERS.moderation`, which moves the
    subject's state along with the item. Editing a row here would not."""

    list_display = (
        "subject_label",
        "subject_type",
        "author",
        "reason",
        "status",
        "resolved_by",
        "created_at",
        "resolved_at",
    )
    list_filter = ("status", "reason", "created_at")
    search_fields = (
        "article__title",
        "project__title",
        "author__email",
        "note",
    )
    ordering = ("-created_at",)
    list_select_related = ("article", "project", "discussion", "author", "resolved_by")
    readonly_fields = (
        "id",
        "article",
        "project",
        "discussion",
        "author",
        "reason",
        "status",
        "note",
        "resolved_by",
        "resolved_at",
        "created_at",
    )

    @admin.display(description="Subject")
    def subject_label(self, obj: ModerationItem) -> str:
        return str(obj.subject) if obj.subject is not None else "—"

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(
        self, request: HttpRequest, obj: ModerationItem | None = None
    ) -> bool:
        return False
