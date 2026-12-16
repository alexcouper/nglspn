from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _

from services import HANDLERS

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = (
        "email",
        "full_name",
        "is_verified",
        "identity_verified_by",
        "is_active",
        "is_staff",
        "created_at",
        "kennitala",
        "discussion_email_frequency",
        "article_email_frequency",
    )
    list_filter = (
        "is_verified",
        "identity_verified_by",
        "is_active",
        "is_staff",
        "is_superuser",
        "trust_level",
        "discussion_email_frequency",
        "article_email_frequency",
        "created_at",
    )
    search_fields = ("email", "first_name", "last_name", "kennitala")
    ordering = ("-created_at",)
    filter_horizontal = ("groups", "user_permissions")
    # Identity fields change only through Kenni or the action below. The
    # kennitala is written only by the Kenni callback; an editable field would
    # also make the form require one from every user registered without it.
    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
        "last_login",
        "kennitala",
        "identity_verified_at",
        "identity_verified_by",
    )
    actions = ("mark_identity_verified",)

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (_("Personal info"), {"fields": ("first_name", "last_name", "kennitala")}),
        (
            _("Identity"),
            {"fields": ("identity_verified_at", "identity_verified_by")},
        ),
        (
            _("Email preferences"),
            {
                "fields": (
                    "discussion_email_frequency",
                    "article_email_frequency",
                ),
            },
        ),
        (_("Privacy"), {"fields": ("opt_in_to_external_promotions",)}),
        (
            _("Trust"),
            {
                "fields": ("trust_level",),
                "description": _(
                    "Distrusted: published articles render locally on their "
                    "project page but stay out of global surfaces until an "
                    "admin approves each one. Assumed and trusted: published "
                    "articles go out at once. A change applies only to what "
                    "the user publishes afterwards."
                ),
            },
        ),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_active",
                    "is_verified",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ),
            },
        ),
        (_("Important dates"), {"fields": ("last_login", "created_at", "updated_at")}),
        (_("System"), {"fields": ("id",)}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "password1", "password2"),
            },
        ),
    )

    @admin.display(description="Full Name")
    def full_name(self, obj: User) -> str:
        return obj.full_name

    @admin.action(description="Mark identity verified")
    def mark_identity_verified(
        self, request: HttpRequest, queryset: QuerySet[User]
    ) -> None:
        changed = HANDLERS.identity.mark_verified_by_staff(queryset)
        self.message_user(request, f"Marked {changed} users identity verified.")
