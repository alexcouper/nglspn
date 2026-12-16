import pytest
from django.contrib.auth.models import Group

from tests.factories import UserFactory, make_moderator


def assert_is_moderator(user):
    assert user.is_moderator is True


def assert_is_not_moderator(user):
    assert user.is_moderator is False


@pytest.mark.django_db
class TestIsModerator:
    def test_member_of_moderators_group_is_moderator(self):
        assert_is_moderator(make_moderator())

    def test_superuser_outside_the_group_is_moderator(self):
        assert_is_moderator(UserFactory(is_superuser=True))

    def test_plain_user_is_not_moderator(self):
        assert_is_not_moderator(UserFactory())

    def test_member_of_another_group_is_not_moderator(self):
        user = UserFactory()
        user.groups.add(Group.objects.create(name="reviewers"))

        assert_is_not_moderator(user)

    def test_inactive_member_of_moderators_group_is_not_moderator(self):
        assert_is_not_moderator(make_moderator(is_active=False))

    def test_inactive_superuser_is_not_moderator(self):
        assert_is_not_moderator(UserFactory(is_superuser=True, is_active=False))
