"""`0024_mark_active_users_staff_verified` is the Kenni rollout: every active
account that exists when it runs is marked staff-verified and never meets the
verify-identity step. Driven through the real migration."""

from datetime import UTC, datetime

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from hamcrest import assert_that, equal_to, is_not, none

from apps.users.models import IdentityVerifier
from tests.test_competition_entry_migration import _migrate

BEFORE_ROLLOUT = ("users", "0023_identity_verification")
AFTER_ROLLOUT = ("users", "0024_mark_active_users_staff_verified")

KENNI_VERIFIED_AT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def at_migration():
    yield _migrate

    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())


def _make_user(apps, email, *, is_active=True, kennitala=None, **fields):
    User = apps.get_model("users", "User")
    return User.objects.create(
        email=email, is_active=is_active, kennitala=kennitala, **fields
    )


def _make_kenni_verified_user(apps, email):
    return _make_user(
        apps,
        email,
        kennitala="0101302989",
        identity_verified_at=KENNI_VERIFIED_AT,
        identity_verified_by=IdentityVerifier.KENNI.value,
    )


def _reload(apps, email):
    return apps.get_model("users", "User").objects.get(email=email)


def assert_staff_verified(user):
    assert_that(user.identity_verified_by, equal_to(IdentityVerifier.STAFF.value))
    assert_that(user.identity_verified_at, is_not(none()))


def assert_unverified(user):
    assert_that(user.identity_verified_by, equal_to(""))
    assert_that(user.identity_verified_at, none())


def assert_kenni_verified_at(user, verified_at):
    assert_that(user.identity_verified_by, equal_to(IdentityVerifier.KENNI.value))
    assert_that(user.identity_verified_at, equal_to(verified_at))


@pytest.mark.django_db(transaction=True)
def test_an_active_user_is_marked_staff_verified_with_a_timestamp(at_migration):
    old_apps = at_migration(BEFORE_ROLLOUT)
    _make_user(old_apps, "active@example.com")

    new_apps = at_migration(AFTER_ROLLOUT)

    assert_staff_verified(_reload(new_apps, "active@example.com"))


@pytest.mark.django_db(transaction=True)
def test_an_inactive_user_is_left_unverified(at_migration):
    old_apps = at_migration(BEFORE_ROLLOUT)
    _make_user(old_apps, "inactive@example.com", is_active=False)

    new_apps = at_migration(AFTER_ROLLOUT)

    assert_unverified(_reload(new_apps, "inactive@example.com"))


@pytest.mark.django_db(transaction=True)
def test_a_typed_kennitala_is_kept_as_it_was(at_migration):
    old_apps = at_migration(BEFORE_ROLLOUT)
    _make_user(old_apps, "typed@example.com", kennitala="1203894569")

    new_apps = at_migration(AFTER_ROLLOUT)

    assert_that(
        _reload(new_apps, "typed@example.com").kennitala, equal_to("1203894569")
    )


@pytest.mark.django_db(transaction=True)
def test_an_already_verified_user_is_not_remarked(at_migration):
    old_apps = at_migration(BEFORE_ROLLOUT)
    _make_kenni_verified_user(old_apps, "kenni@example.com")

    new_apps = at_migration(AFTER_ROLLOUT)

    assert_kenni_verified_at(_reload(new_apps, "kenni@example.com"), KENNI_VERIFIED_AT)


@pytest.mark.django_db(transaction=True)
def test_rerunning_after_a_reverse_leaves_verified_users_as_they_were(at_migration):
    old_apps = at_migration(BEFORE_ROLLOUT)
    _make_user(old_apps, "staff@example.com")
    _make_kenni_verified_user(old_apps, "kenni@example.com")
    first_run = at_migration(AFTER_ROLLOUT)
    staff_marked_at = _reload(first_run, "staff@example.com").identity_verified_at

    at_migration(BEFORE_ROLLOUT)
    rerun = at_migration(AFTER_ROLLOUT)

    assert_staff_verified(_reload(rerun, "staff@example.com"))
    assert_that(
        _reload(rerun, "staff@example.com").identity_verified_at,
        equal_to(staff_marked_at),
    )
    assert_kenni_verified_at(_reload(rerun, "kenni@example.com"), KENNI_VERIFIED_AT)
