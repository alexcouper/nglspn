import django.utils.timezone
from django.db import migrations, models
from django.db.models import F


def backfill(apps, schema_editor):
    # Here `updated_at` is honest: a discussion has no moderation state yet and
    # nothing but its author's edit saves it again, so it is the last edit.
    Discussion = apps.get_model("discussions", "Discussion")
    Discussion.objects.update(content_edited_at=F("updated_at"))


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="discussion",
            name="content_edited_at",
            field=models.DateTimeField(null=True),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="discussion",
            name="content_edited_at",
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
    ]
