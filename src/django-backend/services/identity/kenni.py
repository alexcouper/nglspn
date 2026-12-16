"""The few OpenID Connect calls a Kenni verification needs.

Discovery, the token exchange and the JWKS are fetched on every use rather than
cached: an account verifies once, so there is nothing to amortise, and nothing
goes stale when Kenni rotates keys. Every network failure comes out as
`KenniUnavailableError`; every bad answer about the user as
`KenniRejectedError`.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

import jwt

from services.identity.exceptions import KenniRejectedError, KenniUnavailableError

SCOPE = "openid national_id audkenni_name"
HTTP_TIMEOUT_SECONDS = 10
# Kenni sits behind Cloudflare, which answers urllib's default
# "Python-urllib/x.y" agent with 403 (error 1010).
USER_AGENT = "naglasupan-backend"
# Asymmetric only: an HS* token would be checked against a key the attacker
# can read from the JWKS.
ID_TOKEN_ALGORITHMS = ["RS256", "PS256", "ES256"]
# What a token endpoint answers for a bad, used or expired code. Anything else
# (401 for a wrong client secret, 5xx) is our config or their outage.
BAD_REQUEST = 400
CLOCK_LEEWAY_SECONDS = 30


@dataclass(frozen=True)
class KenniConfig:
    issuer: str
    client_id: str
    client_secret: str
    redirect_uri: str


def code_challenge(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _open_json(request: urllib.request.Request | str) -> dict[str, Any]:
    url = request.full_url if isinstance(request, urllib.request.Request) else request
    try:
        with urllib.request.urlopen(  # noqa: S310 - https URLs from config
            request, timeout=HTTP_TIMEOUT_SECONDS
        ) as response:
            body = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code == BAD_REQUEST:
            msg = f"Kenni refused the request to {url} ({exc.code})"
            raise KenniRejectedError(msg) from exc
        msg = f"Kenni answered {exc.code} for {url}"
        raise KenniUnavailableError(msg) from exc
    except OSError as exc:  # URLError, timeouts, connection resets
        msg = f"Kenni is unreachable at {url}"
        raise KenniUnavailableError(msg) from exc
    except ValueError as exc:
        msg = f"Kenni returned something other than JSON from {url}"
        raise KenniUnavailableError(msg) from exc
    if not isinstance(body, dict):
        msg = f"Kenni returned unexpected JSON from {url}"
        raise KenniUnavailableError(msg)
    return body


class KenniClient:
    def __init__(self, config: KenniConfig) -> None:
        self.config = config

    def _discovery(self) -> dict[str, Any]:
        url = f"{self.config.issuer}/.well-known/openid-configuration"
        request = urllib.request.Request(  # noqa: S310 - https URL from config
            url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
        )
        try:
            return _open_json(request)
        except KenniRejectedError as exc:
            # A 4xx on discovery is a broken issuer, not a bad user.
            raise KenniUnavailableError(str(exc)) from exc

    def _endpoint(self, discovery: dict[str, Any], name: str) -> str:
        value = discovery.get(name)
        if not isinstance(value, str) or not value:
            msg = f"Kenni discovery has no {name}"
            raise KenniUnavailableError(msg)
        return value

    def authorize_url(self, *, state: str, nonce: str, code_verifier: str) -> str:
        endpoint = self._endpoint(self._discovery(), "authorization_endpoint")
        query = urllib.parse.urlencode(
            {
                "response_type": "code",
                "client_id": self.config.client_id,
                "redirect_uri": self.config.redirect_uri,
                "scope": SCOPE,
                "state": state,
                "nonce": nonce,
                "code_challenge": code_challenge(code_verifier),
                "code_challenge_method": "S256",
            }
        )
        return f"{endpoint}?{query}"

    def verified_claims(
        self, *, code: str, code_verifier: str, nonce: str
    ) -> dict[str, Any]:
        """Exchange `code` and return the validated ID token's claims.

        The access token is never used and nothing from the response is kept.
        """
        discovery = self._discovery()
        id_token = self._exchange(discovery, code, code_verifier)
        return self._validate(discovery, id_token, nonce)

    def _exchange(
        self, discovery: dict[str, Any], code: str, code_verifier: str
    ) -> str:
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.config.redirect_uri,
            "code_verifier": code_verifier,
        }
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        # The secret in the form when Kenni takes it there: it sidesteps the
        # question of whether the server URL-decodes Basic credentials, which
        # matters because the client id holds "@" and "/". Basic, encoded as
        # RFC 6749 2.3.1 says, is the OIDC default otherwise.
        methods = discovery.get(
            "token_endpoint_auth_methods_supported", ["client_secret_basic"]
        )
        if "client_secret_post" in methods:
            form["client_id"] = self.config.client_id
            form["client_secret"] = self.config.client_secret
        else:
            credentials = ":".join(
                urllib.parse.quote(part, safe="")
                for part in (self.config.client_id, self.config.client_secret)
            )
            encoded = base64.b64encode(credentials.encode()).decode("ascii")
            headers["Authorization"] = f"Basic {encoded}"

        request = urllib.request.Request(  # noqa: S310 - https URL from discovery
            self._endpoint(discovery, "token_endpoint"),
            data=urllib.parse.urlencode(form).encode(),
            headers=headers,
            method="POST",
        )
        body = _open_json(request)
        id_token = body.get("id_token")
        if not isinstance(id_token, str):
            msg = "Kenni token response has no id_token"
            raise KenniRejectedError(msg)
        return id_token

    def _signing_keys(self, discovery: dict[str, Any]) -> list[jwt.PyJWK]:
        """Every failure here is Kenni's: unreachable, not JSON, or a key set
        with nothing in it we can verify a signature with."""
        # Fetched here rather than through PyJWKClient, so the request carries
        # our User-Agent and timeout whatever PyJWT does internally.
        request = urllib.request.Request(  # noqa: S310 - https URL from discovery
            self._endpoint(discovery, "jwks_uri"),
            headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        )
        try:
            key_set = jwt.PyJWKSet.from_dict(_open_json(request))
        except KenniRejectedError as exc:
            msg = "Kenni JWKS could not be fetched"
            raise KenniUnavailableError(msg) from exc
        except (jwt.PyJWTError, ValueError) as exc:
            msg = "Kenni JWKS has no usable signing key"
            raise KenniUnavailableError(msg) from exc
        signing_keys = [
            key
            for key in key_set.keys
            if key.public_key_use in ("sig", None) and key.key_id
        ]
        if not signing_keys:
            msg = "Kenni JWKS has no usable signing key"
            raise KenniUnavailableError(msg)
        return signing_keys

    def _validate(
        self, discovery: dict[str, Any], id_token: str, nonce: str
    ) -> dict[str, Any]:
        signing_keys = self._signing_keys(discovery)
        try:
            kid = jwt.get_unverified_header(id_token).get("kid")
        except jwt.InvalidTokenError as exc:
            msg = "ID token is malformed"
            raise KenniRejectedError(msg) from exc
        signing_key = next((key for key in signing_keys if key.key_id == kid), None)
        if signing_key is None:
            # Kenni has signing keys, just not this one: not a token it signed.
            msg = "ID token signing key is not in Kenni's JWKS"
            raise KenniRejectedError(msg)

        try:
            claims = jwt.decode(
                id_token,
                signing_key.key,
                algorithms=ID_TOKEN_ALGORITHMS,
                audience=self.config.client_id,
                issuer=self.config.issuer,
                # For a Kenni clock a little ahead of or behind ours.
                leeway=CLOCK_LEEWAY_SECONDS,
                options={"require": ["exp", "iat", "iss", "aud", "nonce"]},
            )
        except jwt.InvalidTokenError as exc:
            msg = f"ID token is invalid: {type(exc).__name__}"
            raise KenniRejectedError(msg) from exc

        if not hmac.compare_digest(str(claims["nonce"]), nonce):
            msg = "ID token nonce does not match"
            raise KenniRejectedError(msg)
        return claims
