"""Lets an AI assistant connect by sending the user to a Twiggy sign-in page (OAuth 2.1).

ChatGPT and others cannot take a pasted token. The MCP SDK checks the protocol: registration, exact
redirect addresses, PKCE and client secrets. This module decides who the user is and what they
allow.

Registrations and sign-in requests are signed and handed to the client instead of being stored, so
anyone may register without filling the database, and a restart breaks nothing.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import jwt
from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.handlers.metadata import MetadataHandler, ProtectedResourceMetadataHandler
from mcp.server.auth.handlers.register import RegistrationHandler
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.client_auth import ClientAuthenticator
from mcp.server.auth.provider import (
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.server.auth.settings import ClientRegistrationOptions
from mcp.shared.auth import (
    OAuthClientInformationFull,
    OAuthMetadata,
    OAuthToken,
    ProtectedResourceMetadata,
)
from pydantic import AnyUrl, BaseModel, SecretStr, ValidationError
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route

from app.core.config import Settings
from app.core.exceptions import AppError
from app.mcp_server.endpoint import MCP_PATH, RESOURCE_METADATA_PATH
from app.mcp_server.sign_in_page import message_page, sign_in_page
from app.schemas.accounts import LoginRequest
from app.services.container import Services

SCOPE = "order"
REGISTER_PATH = "/oauth/register"
AUTHORIZE_PATH = "/oauth/authorize"
SIGN_IN_PATH = "/oauth/sign-in"
TOKEN_PATH = "/oauth/token"  # noqa: S105 - a path

SIGN_IN_SECONDS = 10 * 60
CODE_SECONDS = 60
MAX_CLIENT_ID_LENGTH = 3000  # it travels in URLs
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
_UNSAFE_SCHEMES = frozenset({"javascript", "data", "vbscript", "file", "blob", "about", "ftp"})
_EXPIRED = "This sign-in has expired. Go back to your assistant and connect again."


class SignInRequest(BaseModel):
    """What the assistant asked for. It reaches the page signed, so the browser cannot edit it."""

    client: str
    client_name: str
    redirect_uri: str
    explicit_redirect: bool
    code_challenge: str
    state: str | None
    resource: str | None


@dataclass
class SignIn:
    """The parts of the SDK's authorization provider that this server supports."""

    settings: Settings
    _codes: dict[str, AuthorizationCode] = field(default_factory=dict)

    # ------------------------------------------------------------------ clients
    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        for uri in client_info.redirect_uris or []:
            if not _may_receive_codes(str(uri)):
                raise RegistrationError(
                    "invalid_redirect_uri",
                    "Redirect addresses must use https, or http on localhost",
                )
        client_info.scope = SCOPE
        client_info.grant_types = ["authorization_code"]
        client_info.client_id = self._sign(
            "client",
            {
                "name": (client_info.client_name or "An assistant")[:80],
                "uris": [str(uri) for uri in client_info.redirect_uris or []],
                "auth": client_info.token_endpoint_auth_method,
            },
        )
        if len(client_info.client_id) > MAX_CLIENT_ID_LENGTH:
            raise RegistrationError("invalid_client_metadata", "Too many redirect addresses")
        if client_info.client_secret is not None:
            client_info.client_secret = self._client_secret(client_info.client_id)

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        claims = self._read("client", client_id)
        if claims is None:
            return None
        public = claims["auth"] == "none"
        return OAuthClientInformationFull(
            client_id=client_id,
            client_secret=None if public else self._client_secret(client_id),
            client_name=claims["name"],
            redirect_uris=claims["uris"],
            token_endpoint_auth_method=claims["auth"],
            grant_types=["authorization_code"],
            scope=SCOPE,
        )

    def _client_secret(self, client_id: str) -> str:
        return hmac.new(
            self._key.encode(), f"client secret {client_id}".encode(), "sha256"
        ).hexdigest()

    # ------------------------------------------------------------------ the user's decision
    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        """Where the SDK sends the browser once the assistant's request is valid."""
        if params.resource and params.resource.rstrip("/") not in self._resources:
            raise AuthorizeError(
                "invalid_target", "This server only signs in for its own MCP address"
            )
        request = SignInRequest(
            client=_digest(client.client_id),
            client_name=client.client_name or "",
            redirect_uri=str(params.redirect_uri),
            explicit_redirect=params.redirect_uri_provided_explicitly,
            code_challenge=params.code_challenge,
            state=params.state,
            resource=params.resource,
        )
        expires = int(time.time()) + SIGN_IN_SECONDS
        signed = self._sign("sign-in", {**request.model_dump(), "exp": expires})
        return construct_redirect_uri(f"{self.settings.public_url}{SIGN_IN_PATH}", request=signed)

    async def page(self, http: Request) -> Response:
        signed = http.query_params.get("request", "")
        request = self._sign_in_request(signed)
        if request is None:
            return message_page(_EXPIRED)
        if http.method != "POST":
            return self._form(request, signed)

        form = await http.form()
        if form.get("decision") != "allow":
            return self._return(request, error="access_denied")
        email, password = str(form.get("email", "")), str(form.get("password", ""))
        services: Services = http.app.state.services
        try:
            login = LoginRequest(email=email, password=SecretStr(password))
            user_id = await services.accounts.check_password(login)
        except ValidationError:
            return self._form(request, signed, email, "Enter your email and password.")
        except AppError as error:
            return self._form(request, signed, email, error.message, error.status_code)
        return self._return(request, code=self._new_code(request, user_id))

    def _sign_in_request(self, signed: str) -> SignInRequest | None:
        claims = self._read("sign-in", signed)
        return SignInRequest.model_validate(claims) if claims else None

    def _form(
        self,
        request: SignInRequest,
        signed: str,
        email: str = "",
        error: str = "",
        status: int = 200,
    ) -> Response:
        where = urlsplit(request.redirect_uri)
        return sign_in_page(
            action=construct_redirect_uri(SIGN_IN_PATH, request=signed),
            assistant=request.client_name,
            returns_to=where.hostname or f"the app that opens {where.scheme}: links",
            web_app=self.settings.cors_origins[0] if self.settings.cors_origins else None,
            email=email,
            error=error,
            status=status,
        )

    def _return(self, request: SignInRequest, **answer: str) -> Response:
        """Back to the assistant. `iss` lets it check which server answered (RFC 9207)."""
        url = construct_redirect_uri(
            request.redirect_uri, **answer, state=request.state, iss=self.settings.public_url
        )
        # 303 makes the browser drop the form, so the password is never sent on.
        return RedirectResponse(url, status_code=303, headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------------ codes and tokens
    def _new_code(self, request: SignInRequest, user_id: uuid.UUID) -> str:
        """Kept in memory: it is used once, within seconds, by the server that made it."""
        now = time.time()
        self._codes = {key: code for key, code in self._codes.items() if code.expires_at > now}
        code = secrets.token_urlsafe(32)
        self._codes[code] = AuthorizationCode(
            code=code,
            scopes=[SCOPE],
            expires_at=now + CODE_SECONDS,
            client_id=request.client,
            code_challenge=request.code_challenge,
            redirect_uri=AnyUrl(request.redirect_uri),
            redirect_uri_provided_explicitly=request.explicit_redirect,
            resource=request.resource,
            subject=str(user_id),
        )
        return code

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> AuthorizationCode | None:
        code = self._codes.get(authorization_code)
        if code is None or code.client_id != _digest(client.client_id):
            return None
        return code.model_copy(update={"client_id": client.client_id})

    async def exchange(self, services: Services, code: AuthorizationCode) -> OAuthToken:
        if self._codes.pop(code.code, None) is None or code.subject is None:
            raise TokenError("invalid_grant", "authorization code does not exist")
        token, lifetime = services.accounts.assistant_token(uuid.UUID(code.subject))
        return OAuthToken(access_token=token, expires_in=int(lifetime.total_seconds()), scope=SCOPE)

    # ------------------------------------------------------------------ signing
    @property
    def _key(self) -> str:
        if self.settings.jwt_secret is None:
            raise RuntimeError("JWT_SECRET is not configured")
        return self.settings.jwt_secret.get_secret_value()

    @property
    def _resources(self) -> set[str]:
        return {self.settings.public_url, f"{self.settings.public_url}{MCP_PATH}"}

    def _sign(self, kind: str, claims: dict[str, Any]) -> str:
        """`kind` keeps these apart from each other and from access tokens, which share the key."""
        claims = {**claims, "iss": f"twiggy-genie/{kind}"}
        return jwt.encode(claims, self._key, self.settings.jwt_algorithm)

    def _read(self, kind: str, signed: str) -> dict[str, Any] | None:
        try:
            return jwt.decode(
                signed,
                self._key,
                algorithms=[self.settings.jwt_algorithm],
                issuer=f"twiggy-genie/{kind}",
                options={"require": ["iss", *(["exp"] if kind == "sign-in" else [])]},
            )
        except jwt.InvalidTokenError:
            return None


class _Provider:
    """`SignIn` as the token endpoint needs it, with the services of the running application."""

    def __init__(self, sign_in: SignIn, services: Services) -> None:
        self.get_client = sign_in.get_client
        self.load_authorization_code = sign_in.load_authorization_code
        self._sign_in = sign_in
        self._services = services

    async def exchange_authorization_code(
        self, _: OAuthClientInformationFull, code: AuthorizationCode
    ) -> OAuthToken:
        return await self._sign_in.exchange(self._services, code)


def sign_in_routes(settings: Settings) -> list[Route]:
    sign_in = SignIn(settings)
    base = settings.public_url
    # Plain strings, because AnyHttpUrl adds a slash and clients compare the issuer exactly.
    server = OAuthMetadata.model_validate(
        {
            "issuer": base,
            "authorization_endpoint": base + AUTHORIZE_PATH,
            "token_endpoint": base + TOKEN_PATH,
            "registration_endpoint": base + REGISTER_PATH,
            "scopes_supported": [SCOPE],
            "grant_types_supported": ["authorization_code"],
            "token_endpoint_auth_methods_supported": [
                "client_secret_post",
                "client_secret_basic",
                "none",
            ],
            "code_challenge_methods_supported": ["S256"],
            "authorization_response_iss_parameter_supported": True,
        }
    )
    resource = ProtectedResourceMetadata.model_validate(
        {
            "resource": base + MCP_PATH,
            "authorization_servers": [base],
            "scopes_supported": [SCOPE],
            "resource_name": "Twiggy",
        }
    )

    async def token(request: Request) -> Response:
        provider: Any = _Provider(sign_in, request.app.state.services)
        return await TokenHandler(provider, ClientAuthenticator(provider)).handle(request)

    provider: Any = sign_in
    describe_server = MetadataHandler(server).handle
    describe_resource = ProtectedResourceMetadataHandler(resource).handle
    register = RegistrationHandler(provider, ClientRegistrationOptions(enabled=True)).handle
    pages: list[tuple[str, Callable[[Request], Awaitable[Response]], list[str]]] = [
        ("/.well-known/oauth-authorization-server", describe_server, ["GET"]),
        ("/.well-known/oauth-protected-resource", describe_resource, ["GET"]),
        (RESOURCE_METADATA_PATH, describe_resource, ["GET"]),
        (REGISTER_PATH, register, ["POST"]),
        (AUTHORIZE_PATH, AuthorizationHandler(provider).handle, ["GET", "POST"]),
        (SIGN_IN_PATH, sign_in.page, ["GET", "POST"]),
        (TOKEN_PATH, token, ["POST"]),
    ]
    return [
        Route(path, handler, methods=methods, include_in_schema=False)
        for path, handler, methods in pages
    ]


def _digest(client_id: str) -> str:
    return hashlib.sha256(client_id.encode()).hexdigest()


def _may_receive_codes(uri: str) -> bool:
    """https anywhere, http on the user's own machine, or an installed app's own scheme."""
    parts = urlsplit(uri)
    if parts.fragment or parts.username or parts.password:
        return False
    if parts.scheme == "http":
        return parts.hostname in _LOCAL_HOSTS
    if parts.scheme == "https":
        return bool(parts.hostname)
    return parts.scheme not in _UNSAFE_SCHEMES
