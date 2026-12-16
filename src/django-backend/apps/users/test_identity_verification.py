from datetime import timedelta

import pytest
from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from hamcrest import assert_that, contains_inanyorder, equal_to, none, not_none

from apps.users.admin import UserAdmin
from apps.users.models import IdentityVerifier
from tests.factories import UserFactory

User = get_user_model()


def user_admin() -> UserAdmin:
    admin = UserAdmin(User, AdminSite())
    admin.message_user = lambda *args, **kwargs: None
    return admin


def mark_identity_verified(*users) -> None:
    user_admin().mark_identity_verified(
        None, User.objects.filter(pk__in=[u.pk for u in users])
    )


def unverified_user(**kwargs):
    return UserFactory(identity_verified_at=None, identity_verified_by="", **kwargs)


def assert_verified_by(user, verifier) -> None:
    user.refresh_from_db()
    assert_that(user.identity_verified_at, not_none())
    assert_that(user.identity_verified_by, equal_to(verifier))


def assert_not_identity_verified(user) -> None:
    user.refresh_from_db()
    assert_that(user.identity_verified_at, none())
    assert_that(user.identity_verified_by, equal_to(""))


@pytest.mark.django_db
class TestIdentityFields:
    def test_a_new_user_is_not_identity_verified(self) -> None:
        user = User.objects.create_user(email="new@example.com", password="pw-12345")

        assert_not_identity_verified(user)
        assert_that(user.is_identity_verified, equal_to(False))

    def test_a_user_with_a_verification_time_is_identity_verified(self) -> None:
        user = UserFactory(identity_verified_at=timezone.now())

        assert_that(user.is_identity_verified, equal_to(True))

    def test_a_user_can_be_created_without_a_kennitala(self) -> None:
        user = User.objects.create_user(email="new@example.com", password="pw-12345")

        user.refresh_from_db()
        assert_that(user.kennitala, none())


@pytest.mark.django_db
class TestSuperusers:
    def test_create_superuser_marks_the_identity_verified_by_staff(self) -> None:
        user = User.objects.create_superuser(
            email="admin@example.com", password="pw-12345"
        )

        assert_verified_by(user, IdentityVerifier.STAFF)

    def test_createsuperuser_no_longer_asks_for_a_kennitala(self, monkeypatch) -> None:
        monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "pw-12345")

        call_command(
            "createsuperuser",
            interactive=False,
            email="admin@example.com",
            verbosity=0,
        )

        admin = User.objects.get(email="admin@example.com")
        assert_that(admin.kennitala, none())
        assert_verified_by(admin, IdentityVerifier.STAFF)


@pytest.mark.django_db
class TestMarkIdentityVerifiedAction:
    def test_marks_the_selected_users_verified_by_staff(self) -> None:
        first, second = unverified_user(), unverified_user()

        mark_identity_verified(first, second)

        assert_verified_by(first, IdentityVerifier.STAFF)
        assert_verified_by(second, IdentityVerifier.STAFF)

    def test_leaves_users_who_were_not_selected_alone(self) -> None:
        selected, left_out = unverified_user(), unverified_user()

        mark_identity_verified(selected)

        assert_not_identity_verified(left_out)

    def test_does_not_touch_the_kennitala(self) -> None:
        user = unverified_user(kennitala="1203456059")

        mark_identity_verified(user)

        user.refresh_from_db()
        assert_that(user.kennitala, equal_to("1203456059"))

    def test_keeps_an_earlier_kenni_verification(self) -> None:
        verified_at = timezone.now() - timedelta(days=3)
        user = UserFactory(
            identity_verified_at=verified_at,
            identity_verified_by=IdentityVerifier.KENNI,
        )

        mark_identity_verified(user)

        user.refresh_from_db()
        assert_that(user.identity_verified_by, equal_to(IdentityVerifier.KENNI))
        assert_that(user.identity_verified_at, equal_to(verified_at))

    def test_is_offered_on_the_user_admin(self) -> None:
        assert_that(
            list(user_admin().actions), contains_inanyorder("mark_identity_verified")
        )

    def test_users_can_be_filtered_by_who_verified_them(self) -> None:
        assert_that("identity_verified_by" in user_admin().list_filter, equal_to(True))

    def test_the_kennitala_is_read_only_on_the_user_admin(self) -> None:
        assert_that("kennitala" in user_admin().readonly_fields, equal_to(True))
