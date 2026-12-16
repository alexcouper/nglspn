"""Open an item for everything already waiting, so the queue starts complete.

Articles published and held at `pending`, and projects at `pending`, were
waiting for an admin before the queue existed. No email is sent for them.
"""

from django.db import migrations


def open_items_for_waiting_content(apps, schema_editor):  # noqa: ARG001
    Article = apps.get_model("articles", "Article")
    Project = apps.get_model("projects", "Project")
    ModerationItem = apps.get_model("moderation", "ModerationItem")

    already_open_articles = ModerationItem.objects.filter(
        status="open", article__isnull=False
    ).values("article_id")
    waiting_articles = Article.objects.filter(
        state="published", global_visibility="pending"
    ).exclude(id__in=already_open_articles)
    ModerationItem.objects.bulk_create(
        ModerationItem(
            article_id=article.id,
            author_id=article.author_id,
            reason=(
                "external_source"
                if article.source == "external"
                else "distrusted_author"
            ),
            status="open",
        )
        for article in waiting_articles
    )

    already_open_projects = ModerationItem.objects.filter(
        status="open", project__isnull=False
    ).values("project_id")
    waiting_projects = Project.objects.filter(status="pending").exclude(
        id__in=already_open_projects
    )
    ModerationItem.objects.bulk_create(
        ModerationItem(
            project_id=project.id,
            author_id=project.creator_id,
            reason="project_review",
            status="open",
        )
        for project in waiting_projects
    )


class Migration(migrations.Migration):
    dependencies = [
        ("moderation", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(
            open_items_for_waiting_content,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
