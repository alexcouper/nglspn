import pytest
from hamcrest import assert_that, equal_to, is_

from api.auth.security import require_moderator
from tests.factories import UserFactory, make_moderator

NOT_FOUND = (404, {"detail": "Not found"})


def assert_denied_as_not_found(result):
    assert_that(result, equal_to(NOT_FOUND))


@pytest.mark.django_db
class TestRequireModerator:
    def test_returns_the_moderator(self):
        moderator = make_moderator()

        assert_that(require_moderator(moderator), is_(moderator))

    def test_returns_a_superuser(self):
        superuser = UserFactory(is_superuser=True)

        assert_that(require_moderator(superuser), is_(superuser))

    def test_plain_user_gets_not_found(self):
        assert_denied_as_not_found(require_moderator(UserFactory()))

    def test_anonymous_gets_not_found(self):
        assert_denied_as_not_found(require_moderator(None))
