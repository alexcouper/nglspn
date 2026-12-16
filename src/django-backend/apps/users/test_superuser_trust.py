import pytest

from apps.users.models import TrustLevel, User


def create_superuser(**kwargs):
    return User.objects.create_superuser(
        email="root@example.com", password="pw", kennitala="0101302989", **kwargs
    )


@pytest.mark.django_db
class TestSuperuserTrust:
    def test_new_superuser_starts_trusted(self):
        assert create_superuser().trust_level == TrustLevel.TRUSTED

    def test_explicit_trust_level_is_kept(self):
        superuser = create_superuser(trust_level=TrustLevel.ASSUMED)

        assert superuser.trust_level == TrustLevel.ASSUMED

    def test_ordinary_user_starts_assumed(self):
        user = User.objects.create_user(email="someone@example.com", password="pw")

        assert user.trust_level == TrustLevel.ASSUMED
