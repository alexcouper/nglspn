from django.db import migrations
from django.utils import timezone

# `IdentityVerifier.STAFF` in apps/users/models.py. The historical model has no
# access to the enum, so the stored value is spelled out.
STAFF = "staff"


def mark_active_users_staff_verified(apps, schema_editor):
    """Accounts that predate Kenni are vouched for by staff, so they never meet
    the verify-identity step. Their typed kennitala stays as it is, unproven."""
    User = apps.get_model("users", "User")
    User.objects.filter(is_active=True, identity_verified_at__isnull=True).update(
        identity_verified_at=timezone.now(),
        identity_verified_by=STAFF,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0023_identity_verification"),
    ]

    operations = [
        migrations.RunPython(
            mark_active_users_staff_verified, migrations.RunPython.noop
        ),
    ]
