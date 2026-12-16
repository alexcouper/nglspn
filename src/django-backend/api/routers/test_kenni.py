import base64
import hashlib
import io
import json
import logging
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from django.db import IntegrityError, transaction
from django.utils import timezone
from hamcrest import (
    assert_that,
    contains_string,
    equal_to,
    has_entries,
    has_entry,
    has_item,
    has_key,
    none,
    not_,
    not_none,
    starts_with,
)

from api.auth.jwt import create_access_token
from apps.users.models import IdentityVerifier, KenniAuthorization
from tests.factories import UserFactory

ISSUER = "https://idp.kenni.test/naglasupan.is"
CLIENT_ID = "@naglasupan.is/web"
CLIENT_SECRET = "kenni-test-secret"  # noqa: S105
REDIRECT_URI = "http://localhost:3000/verify-identity/callback"
AUTHORIZE_ENDPOINT = f"{ISSUER}/oidc/auth"
TOKEN_ENDPOINT = f"{ISSUER}/oidc/token"
JWKS_URI = f"{ISSUER}/oidc/jwks"
DISCOVERY_URL = f"{ISSUER}/.well-known/openid-configuration"

# Valid personal kennitalas (check digit correct, first digit 0-3).
KENNITALA = "0101902079"
OTHER_KENNITALA = "1507853089"
# Valid check digit, but a company: first digit 4-7.
COMPANY_KENNITALA = "5501692829"
BAD_CHECKSUM_KENNITALA = "0101902089"


# ----------------------------------------------------------------------
# A fake Kenni: answers discovery, token and JWKS requests the way the real
# one does, with real RS256 ID tokens signed by a key made for the test run.
# ----------------------------------------------------------------------


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def stranger_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeResponse(io.BytesIO):
    pass


@dataclass
class IssuedCode:
    national_id: str
    nonce: str
    code_challenge: str
    claims: dict[str, Any]
    sign_with: Any


@dataclass
class FakeKenni:
    signing_key: Any
    kid: str = "kenni-test-key"
    key_use: str = "sig"
    auth_methods: tuple[str, ...] = ("client_secret_basic", "client_secret_post")
    down: bool = False
    status_for: dict[str, int] = field(default_factory=dict)
    codes: dict[str, IssuedCode] = field(default_factory=dict)
    timeouts: list[float | None] = field(default_factory=list)
    user_agents: list[str | None] = field(default_factory=list)
    token_requests: list[dict[str, str]] = field(default_factory=list)

    def log_in(
        self,
        authorize_url: str,
        *,
        national_id: str = KENNITALA,
        sign_with: Any = None,
        **claims: Any,
    ) -> tuple[str, str]:
        """What the user's eID login does: Kenni remembers the nonce and PKCE
        challenge from the authorize URL and redirects back with a code."""
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(authorize_url).query))
        code = secrets.token_urlsafe(16)
        self.codes[code] = IssuedCode(
            national_id=national_id,
            nonce=query["nonce"],
            code_challenge=query["code_challenge"],
            claims=claims,
            sign_with=sign_with,
        )
        return code, query["state"]

    def urlopen(self, request, timeout=None, context=None):
        self.timeouts.append(timeout)
        self.user_agents.append(
            None if isinstance(request, str) else request.get_header("User-agent")
        )
        if self.down:
            reason = "connection refused"
            raise urllib.error.URLError(reason)
        url = request if isinstance(request, str) else request.full_url
        status = self.status_for.get(url)
        if status is not None:
            raise urllib.error.HTTPError(url, status, "error", {}, io.BytesIO(b"{}"))
        if url == DISCOVERY_URL:
            return self._json(self._discovery())
        if url == JWKS_URI:
            return self._json(self._jwks())
        if url == TOKEN_ENDPOINT:
            return self._token(request)
        msg = f"Unexpected request to {url}"
        raise AssertionError(msg)

    def _json(self, body: dict[str, Any]) -> FakeResponse:
        return FakeResponse(json.dumps(body).encode())

    def _discovery(self) -> dict[str, Any]:
        return {
            "issuer": ISSUER,
            "authorization_endpoint": AUTHORIZE_ENDPOINT,
            "token_endpoint": TOKEN_ENDPOINT,
            "jwks_uri": JWKS_URI,
            "token_endpoint_auth_methods_supported": list(self.auth_methods),
        }

    def _jwks(self) -> dict[str, Any]:
        public = jwt.algorithms.RSAAlgorithm.to_jwk(
            self.signing_key.public_key(), as_dict=True
        )
        return {
            "keys": [{**public, "kid": self.kid, "alg": "RS256", "use": self.key_use}]
        }

    def _token(self, request: urllib.request.Request) -> FakeResponse:
        form = dict(urllib.parse.parse_qsl(request.data.decode()))
        self.token_requests.append(form)
        issued = self.codes.pop(form["code"], None)
        if issued is None or not self._client_authenticated(request, form):
            raise urllib.error.HTTPError(
                TOKEN_ENDPOINT, 400, "invalid_grant", {}, io.BytesIO(b"{}")
            )
        if _s256(form["code_verifier"]) != issued.code_challenge:
            raise urllib.error.HTTPError(
                TOKEN_ENDPOINT, 400, "invalid_grant", {}, io.BytesIO(b"{}")
            )
        now = int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": "kenni-subject",
            "iat": now,
            "exp": now + 300,
            "nonce": issued.nonce,
            "national_id": issued.national_id,
            "audkenni_name": "Jón Jónsson",
            **issued.claims,
        }
        claims = {k: v for k, v in claims.items() if v is not None}
        id_token = jwt.encode(
            claims,
            issued.sign_with or self.signing_key,
            algorithm="RS256",
            headers={"kid": self.kid},
        )
        return self._json(
            {"access_token": "unused", "token_type": "Bearer", "id_token": id_token}
        )

    def _client_authenticated(
        self, request: urllib.request.Request, form: dict[str, str]
    ) -> bool:
        header = request.get_header("Authorization")
        if header is not None:
            # RFC 6749 2.3.1: each part form-encoded, then Basic.
            decoded = base64.b64decode(header.removeprefix("Basic ")).decode()
            client_id, _, secret = decoded.partition(":")
            credentials = (
                urllib.parse.unquote(client_id),
                urllib.parse.unquote(secret),
            )
            in_form = "client_secret" in form
            return not in_form and credentials == (CLIENT_ID, CLIENT_SECRET)
        return (form.get("client_id"), form.get("client_secret")) == (
            CLIENT_ID,
            CLIENT_SECRET,
        )


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


@pytest.fixture
def kenni_on(settings):
    settings.KENNI_ISSUER = ISSUER
    settings.KENNI_CLIENT_ID = CLIENT_ID
    settings.KENNI_CLIENT_SECRET = CLIENT_SECRET
    settings.KENNI_REDIRECT_URI = REDIRECT_URI


@pytest.fixture
def kenni_off(settings):
    settings.KENNI_ISSUER = ""


@pytest.fixture
def kenni(kenni_on, signing_key, monkeypatch):
    fake = FakeKenni(signing_key=signing_key)
    monkeypatch.setattr(urllib.request, "urlopen", fake.urlopen)
    return fake


# ----------------------------------------------------------------------
# Factories and request helpers
# ----------------------------------------------------------------------


def unverified_user(**kwargs):
    return UserFactory(identity_verified_at=None, identity_verified_by="", **kwargs)


def identity_verified_user(**kwargs):
    return UserFactory(
        identity_verified_at=timezone.now(),
        identity_verified_by=IdentityVerifier.KENNI,
        **kwargs,
    )


def staff_verified_user(**kwargs):
    return UserFactory(
        identity_verified_at=timezone.now(),
        identity_verified_by=IdentityVerifier.STAFF,
        **kwargs,
    )


def outstanding_authorization(user, **kwargs):
    return KenniAuthorization.objects.create(
        user=user,
        state=secrets.token_urlsafe(32),
        nonce="nonce",
        code_verifier="verifier",
        expires_at=timezone.now() + timedelta(minutes=10),
        **kwargs,
    )


def verified_by_kenni_elsewhere(user, kennitala) -> None:
    """What another tab's callback, finishing first, leaves in the database."""
    type(user).objects.filter(pk=user.pk).update(
        kennitala=kennitala,
        identity_verified_at=timezone.now(),
        identity_verified_by=IdentityVerifier.KENNI,
    )


def seconds_from_now(seconds: int) -> int:
    return int(time.time()) + seconds


def bearer(user) -> dict[str, str]:
    return {"HTTP_AUTHORIZATION": f"Bearer {create_access_token(user.id)}"}


def start(client, user):
    return client.post(
        "/api/auth/kenni/start",
        data="",
        content_type="application/json",
        **bearer(user),
    )


def callback(client, user, code, state, **headers):
    return client.post(
        "/api/auth/kenni/callback",
        data=json.dumps({"code": code, "state": state}),
        content_type="application/json",
        **bearer(user),
        **headers,
    )


def authorize_url_for(client, user) -> str:
    response = start(client, user)
    assert_that(response.status_code, equal_to(200))
    return response.json()["authorize_url"]


def verify_with_kenni(client, kenni, user, **login):
    """The whole round trip: start, the eID login, the callback."""
    code, state = kenni.log_in(authorize_url_for(client, user), **login)
    return callback(client, user, code, state)


def expire_outstanding_authorizations(user) -> None:
    KenniAuthorization.objects.filter(user=user).update(
        expires_at=timezone.now() - timedelta(seconds=1)
    )


# ----------------------------------------------------------------------
# Assertions
# ----------------------------------------------------------------------


def assert_identity_verified_by_kenni(user, kennitala) -> None:
    user.refresh_from_db()
    assert_that(user.kennitala, equal_to(kennitala))
    assert_that(user.identity_verified_at, not_none())
    assert_that(user.identity_verified_by, equal_to(IdentityVerifier.KENNI))


def assert_not_identity_verified(user) -> None:
    user.refresh_from_db()
    assert_that(user.identity_verified_at, none())
    assert_that(user.identity_verified_by, equal_to(""))


def assert_holds_kennitala(user, kennitala) -> None:
    user.refresh_from_db()
    assert_that(user.kennitala, equal_to(kennitala))


def assert_outstanding_authorizations(user, count) -> None:
    assert_that(KenniAuthorization.objects.filter(user=user).count(), equal_to(count))


def assert_error(response, status, detail=None) -> None:
    assert_that(response.status_code, equal_to(status))
    if detail is not None:
        assert_that(response.json(), has_entries(detail=detail))


def assert_verification_failed(response) -> None:
    assert_error(response, 400, "Identity verification failed. Please try again.")


def assert_kenni_unavailable(response) -> None:
    assert_error(response, 503)
    assert_that(response.json()["detail"], contains_string("Kenni"))


def assert_never_logged(caplog, *values) -> None:
    logged = "\n".join(
        f"{record.getMessage()} {record.__dict__}" for record in caplog.records
    )
    for value in values:
        assert_that(logged, not_(contains_string(value)))


# ----------------------------------------------------------------------
# start
# ----------------------------------------------------------------------


@pytest.mark.django_db
class TestStart:
    def test_returns_a_kenni_authorize_url_with_pkce_and_only_our_scopes(
        self, client, kenni
    ) -> None:
        url = authorize_url_for(client, unverified_user())

        assert_that(url, starts_with(f"{AUTHORIZE_ENDPOINT}?"))
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        assert_that(
            query,
            has_entries(
                response_type="code",
                client_id=CLIENT_ID,
                redirect_uri=REDIRECT_URI,
                scope="openid national_id audkenni_name",
                code_challenge_method="S256",
            ),
        )
        assert_that(query, has_entry("state", not_none()))
        assert_that(query, has_entry("nonce", not_none()))

    def test_stores_the_attempt_against_the_user_for_ten_minutes(
        self, client, kenni
    ) -> None:
        user = unverified_user()

        authorize_url_for(client, user)

        authorization = KenniAuthorization.objects.get(user=user)
        lifetime = authorization.expires_at - authorization.created_at
        assert_that(round(lifetime.total_seconds()), equal_to(600))

    def test_a_new_start_replaces_the_earlier_attempt(self, client, kenni) -> None:
        user = unverified_user()
        old_code, old_state = kenni.log_in(authorize_url_for(client, user))

        authorize_url_for(client, user)

        assert_verification_failed(callback(client, user, old_code, old_state))

    def test_starting_twice_leaves_one_outstanding_attempt_the_latest(
        self, client, kenni
    ) -> None:
        user = unverified_user()
        authorize_url_for(client, user)

        _, latest_state = kenni.log_in(authorize_url_for(client, user))

        assert_outstanding_authorizations(user, 1)
        assert_that(
            KenniAuthorization.objects.get(user=user).state, equal_to(latest_state)
        )

    def test_the_database_refuses_a_second_outstanding_attempt_for_a_user(
        self,
    ) -> None:
        user = unverified_user()
        outstanding_authorization(user)

        with pytest.raises(IntegrityError), transaction.atomic():
            outstanding_authorization(user)

    def test_is_404_when_kenni_is_off(self, client, kenni_off) -> None:
        assert_error(start(client, unverified_user()), 404)

    def test_refuses_a_user_who_is_already_verified(self, client, kenni) -> None:
        assert_error(
            start(client, identity_verified_user()), 400, "Identity already verified"
        )

    def test_needs_a_logged_in_user(self, client, kenni) -> None:
        response = client.post(
            "/api/auth/kenni/start", data="", content_type="application/json"
        )

        assert_error(response, 401)

    def test_is_rate_limited(self, client, kenni) -> None:
        user = unverified_user()
        for _ in range(5):
            start(client, user)

        assert_error(start(client, user), 429)

    def test_a_kenni_outage_is_a_clean_503_and_leaves_nothing_stored(
        self, client, kenni
    ) -> None:
        user = unverified_user()
        kenni.down = True

        assert_kenni_unavailable(start(client, user))
        assert_that(
            KenniAuthorization.objects.filter(user=user).exists(), equal_to(False)
        )


# ----------------------------------------------------------------------
# The callback and the rules table
# ----------------------------------------------------------------------


@pytest.mark.django_db
class TestCallbackRules:
    def test_an_unclaimed_kennitala_is_saved_and_the_user_verified(
        self, client, kenni
    ) -> None:
        user = unverified_user(kennitala=None)

        response = verify_with_kenni(client, kenni, user, national_id=KENNITALA)

        assert_that(response.status_code, equal_to(200))
        assert_identity_verified_by_kenni(user, KENNITALA)

    def test_kennitala_on_an_account_verified_by_kenni_is_refused(
        self, client, kenni, caplog
    ) -> None:
        holder = identity_verified_user(kennitala=KENNITALA)
        user = unverified_user(kennitala=None)

        with caplog.at_level(logging.INFO):
            response = verify_with_kenni(client, kenni, user, national_id=KENNITALA)

        assert_error(response, 409, "This kennitala already has an account.")
        assert_not_identity_verified(user)
        holder.refresh_from_db()
        assert_that(holder.kennitala, equal_to(KENNITALA))
        assert_that(caplog.text, contains_string(str(user.id)))
        assert_that(caplog.text, contains_string(str(holder.id)))
        assert_never_logged(caplog, KENNITALA)

    def test_kennitala_typed_on_another_unverified_account_moves_to_this_one(
        self, client, kenni, caplog
    ) -> None:
        squatter = unverified_user(kennitala=KENNITALA)
        user = unverified_user(kennitala=None)

        with caplog.at_level(logging.INFO):
            response = verify_with_kenni(client, kenni, user, national_id=KENNITALA)

        assert_that(response.status_code, equal_to(200))
        assert_identity_verified_by_kenni(user, KENNITALA)
        squatter.refresh_from_db()
        assert_that(squatter.kennitala, none())
        assert_that(caplog.text, contains_string(str(squatter.id)))
        assert_never_logged(caplog, KENNITALA)

    def test_kennitala_typed_on_a_staff_verified_account_moves_to_this_one(
        self, client, kenni, caplog
    ) -> None:
        staff_marked = staff_verified_user(kennitala=KENNITALA)
        user = unverified_user(kennitala=None)

        with caplog.at_level(logging.INFO):
            response = verify_with_kenni(client, kenni, user, national_id=KENNITALA)

        assert_that(response.status_code, equal_to(200))
        assert_identity_verified_by_kenni(user, KENNITALA)
        staff_marked.refresh_from_db()
        assert_that(staff_marked.kennitala, none())
        assert_that(staff_marked.identity_verified_at, not_none())
        assert_that(staff_marked.identity_verified_by, equal_to(IdentityVerifier.STAFF))
        assert_that(caplog.text, contains_string(str(user.id)))
        assert_that(caplog.text, contains_string(str(staff_marked.id)))
        assert_never_logged(caplog, KENNITALA)

    def test_a_user_verified_since_starting_is_refused_and_nothing_changes(
        self, client, kenni
    ) -> None:
        squatter = unverified_user(kennitala=OTHER_KENNITALA)
        user = unverified_user(kennitala=None)
        code, state = kenni.log_in(
            authorize_url_for(client, user), national_id=OTHER_KENNITALA
        )
        verified_by_kenni_elsewhere(user, KENNITALA)

        response = callback(client, user, code, state)

        assert_error(response, 400, "Identity already verified")
        assert_identity_verified_by_kenni(user, KENNITALA)
        assert_holds_kennitala(squatter, OTHER_KENNITALA)

    def test_a_company_kennitala_is_refused(self, client, kenni) -> None:
        user = unverified_user()

        response = verify_with_kenni(client, kenni, user, national_id=COMPANY_KENNITALA)

        assert_verification_failed(response)
        assert_not_identity_verified(user)

    def test_a_kennitala_failing_the_checksum_is_refused(self, client, kenni) -> None:
        user = unverified_user()

        response = verify_with_kenni(
            client, kenni, user, national_id=BAD_CHECKSUM_KENNITALA
        )

        assert_verification_failed(response)
        assert_not_identity_verified(user)

    def test_kenni_overwrites_a_different_self_typed_kennitala(
        self, client, kenni
    ) -> None:
        user = unverified_user(kennitala=OTHER_KENNITALA)

        verify_with_kenni(client, kenni, user, national_id=KENNITALA)

        assert_identity_verified_by_kenni(user, KENNITALA)

    def test_blank_names_are_filled_from_audkenni_name(self, client, kenni) -> None:
        user = unverified_user(first_name="", last_name="")

        verify_with_kenni(client, kenni, user, audkenni_name="Anna María Jónsdóttir")

        user.refresh_from_db()
        assert_that(user.first_name, equal_to("Anna María"))
        assert_that(user.last_name, equal_to("Jónsdóttir"))

    def test_names_the_user_gave_are_kept(self, client, kenni) -> None:
        user = unverified_user(first_name="Anna", last_name="")

        verify_with_kenni(client, kenni, user, audkenni_name="Anna María Jónsdóttir")

        user.refresh_from_db()
        assert_that(user.first_name, equal_to("Anna"))
        assert_that(user.last_name, equal_to(""))

    def test_responds_with_the_user_marked_verified_and_without_the_kennitala(
        self, client, kenni
    ) -> None:
        response = verify_with_kenni(client, kenni, unverified_user())

        body = response.json()
        assert_that(body["identity_verified_at"], not_none())
        assert_that(body, not_(has_entry("kennitala", KENNITALA)))
        assert_that(json.dumps(body), not_(contains_string(KENNITALA)))

    def test_the_kennitala_is_never_logged(self, client, kenni, caplog) -> None:
        with caplog.at_level(logging.DEBUG):
            verify_with_kenni(client, kenni, unverified_user())

        assert_never_logged(caplog, KENNITALA)


# ----------------------------------------------------------------------
# The callback and its state
# ----------------------------------------------------------------------


@pytest.mark.django_db
class TestCallbackState:
    def test_an_unknown_state_is_refused(self, client, kenni) -> None:
        user = unverified_user()
        code, _ = kenni.log_in(authorize_url_for(client, user))

        assert_verification_failed(callback(client, user, code, "made-up-state"))
        assert_not_identity_verified(user)

    def test_a_state_works_once(self, client, kenni) -> None:
        user = unverified_user()
        url = authorize_url_for(client, user)
        code, state = kenni.log_in(url)
        callback(client, user, code, state)
        user.identity_verified_at = None
        user.save()
        second_code, _ = kenni.log_in(url)

        assert_verification_failed(callback(client, user, second_code, state))

    def test_a_failed_attempt_still_uses_up_the_state(self, client, kenni) -> None:
        user = unverified_user()
        url = authorize_url_for(client, user)
        _, state = kenni.log_in(url)
        callback(client, user, "wrong-code", state)
        code, _ = kenni.log_in(url)

        assert_verification_failed(callback(client, user, code, state))

    def test_another_users_state_is_refused_and_left_for_its_owner(
        self, client, kenni
    ) -> None:
        owner = unverified_user(kennitala=None)
        intruder = unverified_user(kennitala=None)
        code, state = kenni.log_in(authorize_url_for(client, owner))

        assert_verification_failed(callback(client, intruder, code, state))
        assert_not_identity_verified(intruder)

        assert_that(callback(client, owner, code, state).status_code, equal_to(200))
        assert_identity_verified_by_kenni(owner, KENNITALA)

    def test_an_expired_state_is_refused(self, client, kenni) -> None:
        user = unverified_user()
        code, state = kenni.log_in(authorize_url_for(client, user))
        expire_outstanding_authorizations(user)

        assert_verification_failed(callback(client, user, code, state))
        assert_not_identity_verified(user)


# ----------------------------------------------------------------------
# The callback, the ID token and the token exchange
# ----------------------------------------------------------------------


@pytest.mark.django_db
class TestCallbackIdToken:
    def test_a_nonce_that_does_not_match_is_refused(self, client, kenni) -> None:
        user = unverified_user()

        response = verify_with_kenni(client, kenni, user, nonce="someone-elses")

        assert_verification_failed(response)
        assert_not_identity_verified(user)

    def test_a_token_whose_signature_does_not_match_kennis_key_is_refused(
        self, client, kenni, stranger_key
    ) -> None:
        user = unverified_user()

        response = verify_with_kenni(client, kenni, user, sign_with=stranger_key)

        assert_verification_failed(response)
        assert_not_identity_verified(user)

    def test_a_token_for_another_client_is_refused(self, client, kenni) -> None:
        user = unverified_user()

        response = verify_with_kenni(client, kenni, user, aud="@someone-else/web")

        assert_verification_failed(response)
        assert_not_identity_verified(user)

    def test_a_token_from_another_issuer_is_refused(self, client, kenni) -> None:
        user = unverified_user()

        response = verify_with_kenni(
            client, kenni, user, iss="https://idp.kenni.test/someone-else"
        )

        assert_verification_failed(response)
        assert_not_identity_verified(user)

    def test_an_expired_token_is_refused(self, client, kenni) -> None:
        user = unverified_user()
        an_hour_ago = int(time.time()) - 3600

        response = verify_with_kenni(
            client, kenni, user, iat=an_hour_ago - 300, exp=an_hour_ago
        )

        assert_verification_failed(response)

    def test_a_token_issued_by_a_clock_slightly_ahead_is_accepted(
        self, client, kenni
    ) -> None:
        user = unverified_user()

        response = verify_with_kenni(client, kenni, user, iat=seconds_from_now(10))

        assert_that(response.status_code, equal_to(200))
        assert_identity_verified_by_kenni(user, KENNITALA)

    def test_a_token_issued_beyond_the_clock_leeway_is_refused(
        self, client, kenni
    ) -> None:
        user = unverified_user()

        response = verify_with_kenni(client, kenni, user, iat=seconds_from_now(120))

        assert_verification_failed(response)
        assert_not_identity_verified(user)

    def test_a_token_expired_within_the_clock_leeway_is_accepted(
        self, client, kenni
    ) -> None:
        user = unverified_user()

        response = verify_with_kenni(
            client, kenni, user, iat=seconds_from_now(-300), exp=seconds_from_now(-10)
        )

        assert_that(response.status_code, equal_to(200))

    def test_a_token_expired_beyond_the_clock_leeway_is_refused(
        self, client, kenni
    ) -> None:
        user = unverified_user()

        response = verify_with_kenni(
            client, kenni, user, iat=seconds_from_now(-360), exp=seconds_from_now(-60)
        )

        assert_verification_failed(response)
        assert_not_identity_verified(user)

    def test_a_token_without_national_id_is_refused(self, client, kenni) -> None:
        user = unverified_user()
        code, state = kenni.log_in(authorize_url_for(client, user))
        kenni.codes[code].national_id = None

        assert_verification_failed(callback(client, user, code, state))
        assert_not_identity_verified(user)

    def test_a_code_kenni_does_not_recognise_is_refused(self, client, kenni) -> None:
        user = unverified_user()
        _, state = kenni.log_in(authorize_url_for(client, user))

        assert_verification_failed(callback(client, user, "not-a-code", state))

    def test_the_token_request_proves_the_pkce_verifier_and_the_client(
        self, client, kenni
    ) -> None:
        response = verify_with_kenni(client, kenni, unverified_user())

        # FakeKenni answers 400 unless the verifier hashes to the challenge
        # and the client secret is right.
        assert_that(response.status_code, equal_to(200))
        assert_that(
            kenni.token_requests[0],
            has_entries(grant_type="authorization_code", redirect_uri=REDIRECT_URI),
        )
        assert_that(
            kenni.token_requests[0],
            has_entries(client_id=CLIENT_ID, client_secret=CLIENT_SECRET),
        )

    def test_the_client_authenticates_with_basic_when_kenni_takes_only_that(
        self, client, kenni
    ) -> None:
        kenni.auth_methods = ("client_secret_basic",)

        response = verify_with_kenni(client, kenni, unverified_user())

        assert_that(response.status_code, equal_to(200))
        assert_that(kenni.token_requests[0], not_(has_key("client_secret")))

    def test_every_call_to_kenni_has_a_timeout(self, client, kenni) -> None:
        verify_with_kenni(client, kenni, unverified_user())

        assert_that(None in kenni.timeouts, equal_to(False))


@pytest.mark.django_db
class TestCallbackWhenKenniFails:
    def test_kenni_unreachable_is_a_clean_503(self, client, kenni) -> None:
        user = unverified_user()
        code, state = kenni.log_in(authorize_url_for(client, user))
        kenni.down = True

        assert_kenni_unavailable(callback(client, user, code, state))
        assert_not_identity_verified(user)

    def test_token_endpoint_server_error_is_a_clean_503(self, client, kenni) -> None:
        user = unverified_user()
        code, state = kenni.log_in(authorize_url_for(client, user))
        kenni.status_for[TOKEN_ENDPOINT] = 502

        assert_kenni_unavailable(callback(client, user, code, state))

    def test_jwks_unreachable_is_a_clean_503(self, client, kenni) -> None:
        user = unverified_user()
        code, state = kenni.log_in(authorize_url_for(client, user))
        kenni.status_for[JWKS_URI] = 503

        assert_kenni_unavailable(callback(client, user, code, state))

    def test_a_jwks_with_no_signing_key_is_a_clean_503(self, client, kenni) -> None:
        user = unverified_user()
        code, state = kenni.log_in(authorize_url_for(client, user))
        kenni.key_use = "enc"

        assert_kenni_unavailable(callback(client, user, code, state))
        assert_not_identity_verified(user)


@pytest.mark.django_db
class TestCallbackGuards:
    def test_a_cross_site_callback_is_refused(self, client, kenni) -> None:
        user = unverified_user()
        code, state = kenni.log_in(authorize_url_for(client, user))

        response = callback(client, user, code, state, HTTP_SEC_FETCH_SITE="cross-site")

        assert_error(response, 403)
        assert_not_identity_verified(user)

    def test_is_404_when_kenni_is_off(self, client, kenni_off) -> None:
        assert_error(callback(client, unverified_user(), "code", "state"), 404)

    def test_needs_a_logged_in_user(self, client, kenni) -> None:
        response = client.post(
            "/api/auth/kenni/callback",
            data=json.dumps({"code": "code", "state": "state"}),
            content_type="application/json",
        )

        assert_error(response, 401)


# ----------------------------------------------------------------------
# What /me and other user responses say about identity
# ----------------------------------------------------------------------


def me(client, user):
    return client.get("/api/auth/me", **bearer(user)).json()


@pytest.mark.django_db
class TestUserResponses:
    def test_me_has_no_identity_verification_time_before_verifying(
        self, client, kenni_on
    ) -> None:
        body = me(client, unverified_user())

        assert_that(body, has_entries(identity_verified_at=None))
        assert_that(body["pending_onboarding_steps"], has_item("verify-identity"))

    def test_me_has_the_identity_verification_time_after_verifying(
        self, client, kenni
    ) -> None:
        user = unverified_user()
        verify_with_kenni(client, kenni, user)

        body = me(client, user)

        assert_that(body["identity_verified_at"], not_none())
        assert_that(body["pending_onboarding_steps"], not_(has_item("verify-identity")))

    def test_me_does_not_carry_the_kennitala(self, client, kenni_on) -> None:
        user = identity_verified_user(kennitala=KENNITALA)

        assert_that(json.dumps(me(client, user)), not_(contains_string(KENNITALA)))

    def test_a_public_profile_does_not_carry_the_kennitala(
        self, client, kenni_on
    ) -> None:
        user = identity_verified_user(kennitala=KENNITALA)

        response = client.get(f"/api/users/{user.id}")

        assert_that(response.status_code, equal_to(200))
        assert_that(response.content.decode(), not_(contains_string(KENNITALA)))

    def test_every_call_to_kenni_names_our_own_user_agent(self, client, kenni) -> None:
        verify_with_kenni(client, kenni, unverified_user())

        assert_that(set(kenni.user_agents), equal_to({"naglasupan-backend"}))
