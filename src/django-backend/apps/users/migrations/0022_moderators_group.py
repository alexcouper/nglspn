from django.db import migrations

from apps.users.models import MODERATORS_GROUP


def create_moderators_group(apps, schema_editor):  # noqa: ARG001
    Group = apps.get_model("auth", "Group")
    User = apps.get_model("users", "User")
    moderators, _ = Group.objects.get_or_create(name=MODERATORS_GROUP)
    moderators.user_set.add(*User.objects.filter(is_superuser=True))


def delete_moderators_group(apps, schema_editor):  # noqa: ARG001
    Group = apps.get_model("auth", "Group")
    Group.objects.filter(name=MODERATORS_GROUP).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("auth", "0012_alter_user_first_name_max_length"),
        ("users", "0021_user_trust_level"),
    ]

    operations = [
        migrations.RunPython(
            create_moderators_group,
            reverse_code=delete_moderators_group,
        ),
    ]
