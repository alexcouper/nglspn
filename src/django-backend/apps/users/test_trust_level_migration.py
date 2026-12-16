import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

BEFORE = [("users", "0020_user_avatar")]
AFTER = [("users", "0021_user_trust_level")]


def migrate_to(target):
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(target)
    return executor.loader.project_state(target).apps


def migrate_to_latest():
    executor = MigrationExecutor(connection)
    migrate_to(executor.loader.graph.leaf_nodes())


def make_user(apps, email, **fields):
    User = apps.get_model("users", "User")
    return User.objects.create(email=email, kennitala=None, **fields)


def trust_level_of(apps, email):
    return apps.get_model("users", "User").objects.get(email=email).trust_level


def article_trust_of(apps, email):
    return apps.get_model("users", "User").objects.get(email=email).article_trust


@pytest.mark.django_db(transaction=True)
class TestTrustLevelMigration:
    def setup_method(self):
        self.old_apps = migrate_to(BEFORE)

    def teardown_method(self):
        migrate_to_latest()

    def test_article_trust_maps_to_assumed_and_distrusted(self):
        make_user(self.old_apps, "trusted@example.com", article_trust=True)
        make_user(self.old_apps, "untrusted@example.com", article_trust=False)

        new_apps = migrate_to(AFTER)

        assert trust_level_of(new_apps, "trusted@example.com") == "assumed"
        assert trust_level_of(new_apps, "untrusted@example.com") == "distrusted"

    def test_superusers_become_trusted_whatever_their_article_trust(self):
        make_user(self.old_apps, "root@example.com", is_superuser=True)
        make_user(
            self.old_apps,
            "odd-root@example.com",
            is_superuser=True,
            article_trust=False,
        )

        new_apps = migrate_to(AFTER)

        assert trust_level_of(new_apps, "root@example.com") == "trusted"
        assert trust_level_of(new_apps, "odd-root@example.com") == "trusted"

    def test_reversing_keeps_distrusted_authors_out_of_global_surfaces(self):
        make_user(self.old_apps, "untrusted@example.com", article_trust=False)
        make_user(self.old_apps, "root@example.com", is_superuser=True)
        migrate_to(AFTER)

        old_apps = migrate_to(BEFORE)

        assert article_trust_of(old_apps, "untrusted@example.com") is False
        assert article_trust_of(old_apps, "root@example.com") is True
