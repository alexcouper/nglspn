import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


def everything_else_at_latest_and(node):
    """`node` plus every other app's leaf. Naming the moderation node alone
    would hand back a state where the other apps sit at whatever this app's
    first migration depends on, which is far older than the real tables."""
    executor = MigrationExecutor(connection)
    others = [leaf for leaf in executor.loader.graph.leaf_nodes() if leaf[0] != node[0]]
    return [*others, node]


BEFORE = ("moderation", "0001_initial")
AFTER = ("moderation", "0002_backfill_open_items")


def migrate_to(target):
    if isinstance(target, tuple):
        target = everything_else_at_latest_and(target)
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(target)
    return executor.loader.project_state(target).apps


def migrate_to_latest():
    executor = MigrationExecutor(connection)
    migrate_to(executor.loader.graph.leaf_nodes())


_counter = iter(range(10_000))


def make_user(apps):
    n = next(_counter)
    return apps.get_model("users", "User").objects.create(
        email=f"backfill{n}@example.com", kennitala=None
    )


def make_project(apps, status):
    return apps.get_model("projects", "Project").objects.create(
        title=f"Project {status}",
        website_url="https://example.com",
        status=status,
        creator=make_user(apps),
    )


def make_article(apps, *, state, visibility, source="internal"):
    author = make_user(apps)
    return apps.get_model("articles", "Article").objects.create(
        author=author,
        title="An article",
        body="Body",
        state=state,
        global_visibility=visibility,
        source=source,
        external_url="https://example.com/a" if source == "external" else None,
    )


def open_items(apps):
    return apps.get_model("moderation", "ModerationItem").objects.filter(status="open")


@pytest.mark.django_db(transaction=True)
class TestBackfillOpenItems:
    def setup_method(self):
        self.old_apps = migrate_to(BEFORE)

    def teardown_method(self):
        migrate_to_latest()

    def test_every_pending_project_gets_an_open_project_review_item(self):
        pending = make_project(self.old_apps, "pending")
        for status in ("draft", "approved", "rejected", "ice_box"):
            make_project(self.old_apps, status)

        new_apps = migrate_to(AFTER)

        items = open_items(new_apps).filter(project__isnull=False)
        assert [(i.project_id, i.reason) for i in items] == [
            (pending.id, "project_review")
        ]
        assert items.get().author_id == pending.creator_id

    def test_every_published_pending_article_gets_an_open_item(self):
        held = make_article(self.old_apps, state="published", visibility="pending")
        make_article(self.old_apps, state="published", visibility="auto")
        make_article(self.old_apps, state="published", visibility="demoted")
        make_article(self.old_apps, state="draft", visibility="pending")

        new_apps = migrate_to(AFTER)

        items = open_items(new_apps).filter(article__isnull=False)
        assert [(i.article_id, i.reason) for i in items] == [
            (held.id, "distrusted_author")
        ]

    def test_a_held_external_article_is_queued_as_external_source(self):
        external = make_article(
            self.old_apps, state="published", visibility="pending", source="external"
        )

        new_apps = migrate_to(AFTER)

        item = open_items(new_apps).get(article_id=external.id)
        assert item.reason == "external_source"
