from django.db import migrations, models
from django.db.models import F


def mark_existing_notified(apps, schema_editor):
    # Every discussion so far had its notifications sent on creation.
    Discussion = apps.get_model("discussions", "Discussion")
    Discussion.objects.update(notified_at=F("created_at"))


class Migration(migrations.Migration):
    dependencies = [
        ("discussions", "0002_discussion_content_edited_at"),
    ]

    operations = [
        migrations.AddField(
            model_name="discussion",
            name="moderation_state",
            field=models.CharField(
                choices=[
                    ("visible", "Visible"),
                    ("pending", "Pending"),
                    ("rejected", "Rejected"),
                ],
                default="visible",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="discussion",
            name="notified_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.RunPython(mark_existing_notified, migrations.RunPython.noop),
    ]
