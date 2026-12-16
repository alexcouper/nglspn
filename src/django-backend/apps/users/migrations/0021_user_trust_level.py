from django.db import migrations, models


def article_trust_to_trust_level(apps, schema_editor):  # noqa: ARG001
    User = apps.get_model("users", "User")
    User.objects.filter(article_trust=True).update(trust_level="assumed")
    User.objects.filter(article_trust=False).update(trust_level="distrusted")
    User.objects.filter(is_superuser=True).update(trust_level="trusted")


def trust_level_to_article_trust(apps, schema_editor):  # noqa: ARG001
    User = apps.get_model("users", "User")
    User.objects.update(article_trust=True)
    User.objects.filter(trust_level="distrusted").update(article_trust=False)


class Migration(migrations.Migration):
    dependencies = [
        ("users", "0020_user_avatar"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="trust_level",
            field=models.CharField(
                choices=[
                    ("distrusted", "Distrusted"),
                    ("assumed", "Assumed"),
                    ("trusted", "Trusted"),
                ],
                default="assumed",
                max_length=20,
            ),
        ),
        migrations.RunPython(
            article_trust_to_trust_level,
            reverse_code=trust_level_to_article_trust,
        ),
        migrations.RemoveField(
            model_name="user",
            name="article_trust",
        ),
    ]
