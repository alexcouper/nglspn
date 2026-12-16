import django.utils.timezone
from django.db import migrations, models
from django.db.models.functions import Coalesce


def backfill(apps, schema_editor):
    # Not `updated_at`: approval, rejection and admin flags all save the row.
    # Publish time, or creation for a project never published, is the last
    # change we can be sure the owner made.
    Project = apps.get_model("projects", "Project")
    Project.objects.update(content_edited_at=Coalesce("published_at", "created_at"))


class Migration(migrations.Migration):
    dependencies = [
        ("projects", "0057_image_project_nullable"),
    ]

    operations = [
        migrations.AddField(
            model_name="project",
            name="content_edited_at",
            field=models.DateTimeField(null=True),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="project",
            name="content_edited_at",
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
    ]
