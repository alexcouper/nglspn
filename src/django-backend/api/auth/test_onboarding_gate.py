"""The onboarding gate in `api/auth/security.py`, checked against every route
the Ninja API has, so a route added later is covered without a test of its
own."""

import re
import urllib.error
import urllib.request
from dataclasses import dataclass

import pytest
from django.utils import timezone
from hamcrest import assert_that, equal_to, has_item, has_items

from api.auth.jwt import create_access_token
from api.auth.security import JWTAuth
from api.main import api
from tests.factories import (
    AuthorArticleFactory,
    UserFactory,
    follow_user,
)

KENNI_ISSUER = "https://idp.kenni.test/naglasupan.is"
ANY_ID = "00000000-0000-0000-0000-000000000001"

# The authenticated routes a user may call before finishing onboarding. A
# change here is a change to who can do what; it should be a deliberate one.
ONBOARDING_ROUTES = {
    "GET /api/auth/me",
    "POST /api/auth/verify-email",
    "POST /api/auth/resend-verification",
    "POST /api/auth/kenni/start",
    "POST /api/auth/kenni/callback",
}

# On the design's allowlist too, but they take no access token at all, so the
# gate never sees them.
UNAUTHENTICATED_ONBOARDING_ROUTES = {
    "POST /api/auth/refresh",
    "POST /api/auth/logout",
}

IDENTITY_REFUSAL = {
    "detail": "Verify your identity to continue.",
    "onboarding_step": "verify-identity",
}
EMAIL_REFUSAL = {
    "detail": "Verify your email address to continue.",
    "onboarding_step": "verify-email",
}


# ----------------------------------------------------------------------
# The routes, read off the API
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    auth: tuple

    @property
    def name(self) -> str:
        return f"{self.method} {self.path}"

    @property
    def is_authenticated(self) -> bool:
        return bool(self.auth)

    @property
    def is_gated(self) -> bool:
        return any(
            isinstance(cb, JWTAuth) and not cb.allow_onboarding for cb in self.auth
        )

    def url(self) -> str:
        return re.sub(r"{[^}]+}", ANY_ID, self.path)


def all_routes() -> list[Route]:
    routes = []
    for prefix, router in api._routers:  # noqa: SLF001
        for path, path_view in router.path_operations.items():
            full_path = "/api/" + "/".join(p.strip("/") for p in (prefix, path) if p)
            full_path = re.sub(r"{[^}:]+:", "{", full_path).rstrip("/")
            for operation in path_view.operations:
                routes.extend(
                    Route(method, full_path, tuple(operation.auth_callbacks))
                    for method in operation.methods
                )
    return routes


def route_names(routes) -> set[str]:
    return {route.name for route in routes}


GATED_ROUTES = [route for route in all_routes() if route.is_gated]
OPTED_OUT_ROUTES = [
    route for route in all_routes() if route.is_authenticated and not route.is_gated
]


def route_ids(routes) -> list[str]:
    return [route.name for route in routes]


# ----------------------------------------------------------------------
# Users, settings and requests
# ----------------------------------------------------------------------


def identity_unverified_user(**kwargs):
    return UserFactory(identity_verified_at=None, identity_verified_by="", **kwargs)


def email_unverified_user(**kwargs):
    return UserFactory(is_verified=False, **kwargs)


def fully_verified_user(**kwargs):
    return UserFactory(is_verified=True, identity_verified_at=timezone.now(), **kwargs)


@pytest.fixture
def kenni_on(settings):
    settings.KENNI_ISSUER = KENNI_ISSUER


@pytest.fixture
def kenni_off(settings):
    settings.KENNI_ISSUER = ""


@pytest.fixture
def kenni_unreachable(monkeypatch):
    """The opted-out Kenni routes would otherwise go to the network."""

    def refuse(*args, **kwargs):
        reason = "no network in tests"
        raise urllib.error.URLError(reason)

    monkeypatch.setattr(urllib.request, "urlopen", refuse)


def call(client, route: Route, user):
    return client.generic(
        route.method,
        route.url(),
        data="{}",
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {create_access_token(user.id)}",
    )


def get_as(client, url, user):
    return client.get(url, HTTP_AUTHORIZATION=f"Bearer {create_access_token(user.id)}")


def body_of(response):
    try:
        return response.json()
    except ValueError:
        return None


# ----------------------------------------------------------------------
# Assertions
# ----------------------------------------------------------------------


def assert_refused(response, refusal) -> None:
    assert_that(response.status_code, equal_to(403))
    assert_that(response.json(), equal_to(refusal))


def assert_not_refused_by_gate(response) -> None:
    body = body_of(response)
    onboarding_step = body.get("onboarding_step") if isinstance(body, dict) else None
    assert_that(onboarding_step, equal_to(None))


# ----------------------------------------------------------------------
# Which routes opt out
# ----------------------------------------------------------------------


class TestAllowlist:
    def test_only_the_onboarding_routes_opt_out_of_the_gate(self) -> None:
        assert_that(route_names(OPTED_OUT_ROUTES), equal_to(ONBOARDING_ROUTES))

    def test_refresh_and_logout_take_no_access_token(self) -> None:
        unauthenticated = {
            route.name for route in all_routes() if not route.is_authenticated
        }

        assert_that(unauthenticated, has_items(*UNAUTHENTICATED_ONBOARDING_ROUTES))

    def test_profile_update_is_gated_although_reading_me_is_not(self) -> None:
        assert_that(route_names(GATED_ROUTES), has_item("PUT /api/auth/me"))

    def test_every_authenticated_route_uses_the_gated_auth_class(self) -> None:
        other_auth = [
            route.name
            for route in all_routes()
            if any(not isinstance(cb, JWTAuth) for cb in route.auth)
        ]

        assert_that(other_auth, equal_to([]))


# ----------------------------------------------------------------------
# The walk
# ----------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.usefixtures("kenni_on")
@pytest.mark.parametrize("route", GATED_ROUTES, ids=route_ids(GATED_ROUTES))
def test_gated_route_refuses_an_identity_unverified_user(client, route) -> None:
    assert_refused(call(client, route, identity_unverified_user()), IDENTITY_REFUSAL)


@pytest.mark.django_db
@pytest.mark.usefixtures("kenni_off")
@pytest.mark.parametrize("route", GATED_ROUTES, ids=route_ids(GATED_ROUTES))
def test_gated_route_refuses_an_email_unverified_user_even_with_kenni_off(
    client, route
) -> None:
    assert_refused(call(client, route, email_unverified_user()), EMAIL_REFUSAL)


@pytest.mark.django_db
@pytest.mark.usefixtures("kenni_on", "kenni_unreachable")
@pytest.mark.parametrize("route", OPTED_OUT_ROUTES, ids=route_ids(OPTED_OUT_ROUTES))
def test_onboarding_route_lets_an_identity_unverified_user_through(
    client, route
) -> None:
    assert_not_refused_by_gate(call(client, route, identity_unverified_user()))


@pytest.mark.django_db
@pytest.mark.usefixtures("kenni_on", "kenni_unreachable")
@pytest.mark.parametrize("route", OPTED_OUT_ROUTES, ids=route_ids(OPTED_OUT_ROUTES))
def test_onboarding_route_lets_an_email_unverified_user_through(client, route) -> None:
    assert_not_refused_by_gate(call(client, route, email_unverified_user()))


# ----------------------------------------------------------------------
# Who passes
# ----------------------------------------------------------------------

NOTIFICATION_SUMMARY = "/api/notifications/summary"


@pytest.mark.django_db
class TestWhoPasses:
    def test_a_verified_user_passes(self, client, kenni_on) -> None:
        response = get_as(client, NOTIFICATION_SUMMARY, fully_verified_user())

        assert_that(response.status_code, equal_to(200))

    def test_an_identity_unverified_user_passes_when_kenni_is_off(
        self, client, kenni_off
    ) -> None:
        response = get_as(client, NOTIFICATION_SUMMARY, identity_unverified_user())

        assert_that(response.status_code, equal_to(200))

    def test_a_user_missing_both_is_sent_to_verify_email_first(
        self, client, kenni_on
    ) -> None:
        user = identity_unverified_user(is_verified=False)

        assert_refused(get_as(client, NOTIFICATION_SUMMARY, user), EMAIL_REFUSAL)

    def test_a_superuser_is_not_exempt(self, client, kenni_on) -> None:
        admin = identity_unverified_user(is_staff=True, is_superuser=True)

        assert_refused(get_as(client, NOTIFICATION_SUMMARY, admin), IDENTITY_REFUSAL)

    def test_no_token_is_still_401(self, client, kenni_on) -> None:
        response = client.get(NOTIFICATION_SUMMARY)

        assert_that(response.status_code, equal_to(401))


# ----------------------------------------------------------------------
# Public routes with an optional viewer
# ----------------------------------------------------------------------


def profile_as(client, profile_user, viewer):
    response = get_as(client, f"/api/users/{profile_user.id}", viewer)
    assert_that(response.status_code, equal_to(200))
    return response.json()


def own_draft_as(client, article):
    return get_as(
        client,
        f"/api/users/{article.author_id}/articles/by-slug/{article.slug}",
        article.author,
    )


@pytest.mark.django_db
@pytest.mark.usefixtures("kenni_on")
class TestOptionalViewer:
    def test_a_verified_viewer_sees_that_they_follow_someone(self, client) -> None:
        viewer, followed = fully_verified_user(), UserFactory()
        follow_user(viewer, followed)

        assert_that(profile_as(client, followed, viewer)["is_followed"], equal_to(True))

    def test_an_identity_unverified_viewer_is_shown_the_anonymous_profile(
        self, client
    ) -> None:
        viewer, followed = identity_unverified_user(), UserFactory()
        follow_user(viewer, followed)

        assert_that(
            profile_as(client, followed, viewer)["is_followed"], equal_to(False)
        )

    def test_an_email_unverified_viewer_is_shown_the_anonymous_profile(
        self, client
    ) -> None:
        viewer, followed = email_unverified_user(), UserFactory()
        follow_user(viewer, followed)

        assert_that(
            profile_as(client, followed, viewer)["is_followed"], equal_to(False)
        )

    def test_a_verified_author_can_read_their_own_draft(self, client) -> None:
        draft = AuthorArticleFactory(author=fully_verified_user(), slug="draft")

        assert_that(own_draft_as(client, draft).status_code, equal_to(200))

    def test_an_unverified_author_cannot_read_their_own_draft(self, client) -> None:
        draft = AuthorArticleFactory(author=identity_unverified_user(), slug="draft")

        assert_that(own_draft_as(client, draft).status_code, equal_to(404))
