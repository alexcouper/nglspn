import django.utils.timezone
from django.db import migrations, models
from django.db.models.functions import Coalesce


def backfill(apps, schema_editor):
    # Not `updated_at`: every save moves it, a moderation decision's included,
    # so a decided article would read as edited after its own decision. The
    # moment it went out is the last change we can be sure of; edits made
    # before this migration are not recoverable.
    Article = apps.get_model("articles", "Article")
    Article.objects.update(content_edited_at=Coalesce("published_at", "created_at"))


class Migration(migrations.Migration):
    dependencies = [
        ("articles", "0013_spotlight_house_reviews"),
    ]

    operations = [
        migrations.AddField(
            model_name="article",
            name="content_edited_at",
            field=models.DateTimeField(null=True),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="article",
            name="content_edited_at",
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
    ]
