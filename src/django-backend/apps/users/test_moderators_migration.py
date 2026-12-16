import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

BEFORE = [("users", "0021_user_trust_level")]
AFTER = [("users", "0022_moderators_group")]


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


def moderator_emails(apps):
    Group = apps.get_model("auth", "Group")
    group = Group.objects.get(name="moderators")
    return set(group.user_set.values_list("email", flat=True))


def moderators_group_exists(apps):
    return apps.get_model("auth", "Group").objects.filter(name="moderators").exists()


@pytest.mark.django_db(transaction=True)
class TestModeratorsGroupMigration:
    def setup_method(self):
        self.old_apps = migrate_to(BEFORE)

    def teardown_method(self):
        migrate_to_latest()

    def test_creates_moderators_group_holding_every_superuser(self):
        make_user(self.old_apps, "root@example.com", is_superuser=True)
        make_user(self.old_apps, "other-root@example.com", is_superuser=True)
        make_user(self.old_apps, "member@example.com")

        new_apps = migrate_to(AFTER)

        assert moderator_emails(new_apps) == {
            "root@example.com",
            "other-root@example.com",
        }

    def test_reversing_removes_the_group_and_keeps_the_users(self):
        make_user(self.old_apps, "root@example.com", is_superuser=True)
        migrate_to(AFTER)

        old_apps = migrate_to(BEFORE)

        assert not moderators_group_exists(old_apps)
        assert old_apps.get_model("users", "User").objects.count() == 1
