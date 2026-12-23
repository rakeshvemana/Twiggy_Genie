"""Assistants that connect through the sign-in page (OAuth) instead of a pasted token."""

from __future__ import annotations

import base64
import hashlib
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.core.config import ConfigurationError, load_settings
from app.mcp_server import sign_in
from tests.shop import Shop

pytestmark = pytest.mark.integration

BASE = "http://localhost:8000"  # the default PUBLIC_URL
BACK = "https://assistant.example/callback"
VERIFIER = "v" * 64
CHALLENGE = (
    base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
)
EMAIL, PASSWORD = "meera@example.com", "correct horse battery"
PROFILE = {"diet": "veg", "allergens": ["peanut"], "city": "Pune"}


async def _register(shop: Shop, **changes: Any) -> httpx.Response:
    body = {
        "client_name": "ChatGPT", "redirect_uris": [BACK], "token_endpoint_auth_method": "none",
        **changes,
    }  # fmt: skip
    return await shop.client.post("/oauth/register", json=body)


async def _client(shop: Shop, **changes: Any) -> dict[str, Any]:
    response = await _register(shop, **changes)
    assert response.status_code == 201, response.text
    return dict(response.json())


async def _authorize(shop: Shop, client_id: str, **changes: Any) -> httpx.Response:
    params = {
        "response_type": "code", "client_id": client_id, "redirect_uri": BACK, "state": "s1",
        "code_challenge": CHALLENGE, "code_challenge_method": "S256", "scope": "order",
        "resource": f"{BASE}/mcp", **changes,
    }  # fmt: skip
    return await shop.client.get(
        "/oauth/authorize", params={k: v for k, v in params.items() if v is not None}
    )


async def _page_url(shop: Shop, client_id: str) -> str:
    response = await _authorize(shop, client_id)
    assert response.status_code == 302, response.text
    return response.headers["location"].removeprefix(BASE)


async def _submit(shop: Shop, page: str, **form: str) -> httpx.Response:
    data = {"email": EMAIL, "password": PASSWORD, "decision": "allow", **form}
    return await shop.client.post(page, data=data)


def _answer(response: httpx.Response) -> dict[str, str]:
    assert response.status_code == 303, response.text
    assert response.headers["location"].startswith(f"{BACK}?")
    return {k: v[0] for k, v in parse_qs(urlsplit(response.headers["location"]).query).items()}


async def _exchange(shop: Shop, client: dict[str, Any], code: str, **changes: Any) -> Any:
    form = {
        "grant_type": "authorization_code", "code": code, "redirect_uri": BACK,
        "code_verifier": VERIFIER, "client_id": client["client_id"], **changes,
    }  # fmt: skip
    return await shop.client.post("/oauth/token", data=form)


@pytest.fixture
async def member(shop: Shop) -> str:
    body = {"email": EMAIL, "password": PASSWORD, "profile": PROFILE}
    response = await shop.client.post("/api/v1/auth/signup", json=body)
    assert response.status_code == 201, response.text
    return str(response.json()["token"])


async def _code(shop: Shop, client: dict[str, Any]) -> str:
    page = await _page_url(shop, client["client_id"])
    return _answer(await _submit(shop, page))["code"]


async def _mcp(shop: Shop, token: str | None) -> httpx.Response:
    return await shop.client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={
            "Accept": "application/json, text/event-stream",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
    )


async def test_an_assistant_can_find_the_sign_in_page(shop: Shop) -> None:
    refused = await _mcp(shop, None)
    assert refused.status_code == 401
    where = refused.headers["www-authenticate"].split('"')[1]
    resource = (await shop.client.get(where.removeprefix(BASE))).json()
    assert resource["resource"] == f"{BASE}/mcp"
    assert resource["authorization_servers"] == [BASE]
    server = (await shop.client.get("/.well-known/oauth-authorization-server")).json()
    assert server["issuer"] == BASE
    assert server["code_challenge_methods_supported"] == ["S256"]
    assert server["authorization_response_iss_parameter_supported"] is True


@pytest.mark.parametrize("method", ["none", "client_secret_post"])
async def test_signing_in_gives_a_token_for_mcp_only(shop: Shop, member: str, method: str) -> None:
    client = await _client(shop, token_endpoint_auth_method=method)
    page = await _page_url(shop, client["client_id"])
    shown = await shop.client.get(page)
    assert "ChatGPT" in shown.text
    assert "assistant.example" in shown.text
    assert "script" not in shown.text
    answer = _answer(await _submit(shop, page))
    assert (answer["state"], answer["iss"]) == ("s1", BASE)

    secret = {"client_secret": client["client_secret"]} if method != "none" else {}
    response = await _exchange(shop, client, answer["code"], **secret)
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    tools = {tool["name"] for tool in (await _mcp(shop, token)).json()["result"]["tools"]}
    assert "place_order" in tools
    assert "set_order_budget" not in tools  # that is only for Genie

    # The assistant cannot approve orders or change the profile through the user's own API.
    headers = {"Authorization": f"Bearer {token}"}
    assert (await shop.client.get("/api/v1/me", headers=headers)).status_code == 403
    own = {"Authorization": f"Bearer {member}"}
    assert (await shop.client.get("/api/v1/me", headers=own)).status_code == 200


async def test_the_token_ends(shop: Shop, member: str) -> None:
    client = await _client(shop)
    token = (await _exchange(shop, client, await _code(shop, client))).json()["access_token"]
    assert (await _mcp(shop, token)).status_code == 200
    shop.clock.advance(days=8)
    assert (await _mcp(shop, token)).status_code == 401


async def test_wrong_password_and_cancel_give_no_code(shop: Shop, member: str) -> None:
    page = await _page_url(shop, (await _client(shop))["client_id"])
    wrong = await _submit(shop, page, password="not the password")
    assert wrong.status_code == 401
    assert "Wrong email or password" in wrong.text
    assert "not the password" not in wrong.text
    assert (await _submit(shop, page, email="", password="")).status_code == 200
    assert _answer(await _submit(shop, page, decision="deny"))["error"] == "access_denied"
    assert _answer(await _submit(shop, page, decision=""))["error"] == "access_denied"


async def test_guessing_passwords_here_is_limited_too(shop: Shop, member: str) -> None:
    page = await _page_url(shop, (await _client(shop))["client_id"])
    for _ in range(10):
        await _submit(shop, page, password="a wrong guess")
    assert (await _submit(shop, page)).status_code == 429


async def test_a_code_works_once_for_its_client_and_verifier(shop: Shop, member: str) -> None:
    client, other = await _client(shop), await _client(shop, client_name="Other")
    code = await _code(shop, client)
    for changes in (
        {"client_id": other["client_id"]},
        {"code_verifier": "w" * 64},
        {"redirect_uri": "https://assistant.example/else"},
    ):
        assert (await _exchange(shop, client, code, **changes)).status_code == 400
    assert (await _exchange(shop, client, code)).status_code == 200
    assert (await _exchange(shop, client, code)).json()["error"] == "invalid_grant"


async def test_a_code_and_a_page_expire(
    shop: Shop, member: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await _client(shop)
    monkeypatch.setattr(sign_in, "CODE_SECONDS", -1)
    code = await _code(shop, client)
    assert (await _exchange(shop, client, code)).json()["error"] == "invalid_grant"
    monkeypatch.setattr(sign_in, "SIGN_IN_SECONDS", -1)
    late = await _submit(shop, await _page_url(shop, client["client_id"]))
    assert late.status_code == 400
    assert "expired" in late.text


async def test_a_secret_is_required_when_one_was_issued(shop: Shop, member: str) -> None:
    client = await _client(shop, token_endpoint_auth_method="client_secret_post")
    code = await _code(shop, client)
    assert (await _exchange(shop, client, code)).status_code == 401
    assert (await _exchange(shop, client, code, client_secret="guess")).status_code == 401


@pytest.mark.parametrize(
    "uri",
    ["http://assistant.example/callback", "javascript:alert(1)", "data:text/html,x",
     "https://user@assistant.example/", "https://assistant.example/#part"],
)  # fmt: skip
async def test_unsafe_redirect_addresses_are_refused(shop: Shop, uri: str) -> None:
    assert (await _register(shop, redirect_uris=[uri])).status_code == 400


@pytest.mark.parametrize("uri", ["http://127.0.0.1:33418/callback", "cursor://mcp/callback"])
async def test_installed_apps_can_register(shop: Shop, uri: str) -> None:
    assert (await _register(shop, redirect_uris=[uri])).status_code == 201


async def test_bad_requests_never_redirect_to_an_unknown_address(shop: Shop) -> None:
    client_id = (await _client(shop))["client_id"]
    for changes in ({"redirect_uri": "https://evil.example/"}, {"client_id": f"{client_id}x"}):
        response = await _authorize(shop, **{"client_id": client_id, **changes})
        assert response.status_code == 400
        assert "location" not in response.headers


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"code_challenge": None}, "invalid_request"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"resource": "https://other.example/mcp"}, "invalid_target"),
        ({"scope": "admin"}, "invalid_scope"),
    ],
)
async def test_the_assistant_is_told_what_is_wrong(
    shop: Shop, changes: dict[str, Any], error: str
) -> None:
    response = await _authorize(shop, (await _client(shop))["client_id"], **changes)
    assert f"error={error}" in response.headers["location"]


async def test_signed_values_are_not_interchangeable(shop: Shop, member: str) -> None:
    client_id = (await _client(shop))["client_id"]
    page = await _page_url(shop, client_id)
    signed = parse_qs(urlsplit(page).query)["request"][0]
    for value in (client_id, signed):
        assert (await _mcp(shop, value)).status_code == 401
    for value in (client_id, member, f"{signed}x", ""):
        page = f"/oauth/sign-in?request={value}"
        assert (await _submit(shop, page)).status_code == 400
    assert (await _authorize(shop, signed)).status_code == 400


async def test_an_assistant_cannot_inject_html(shop: Shop) -> None:
    client = await _client(shop, client_name='<img src=x onerror="alert(1)">')
    shown = await shop.client.get(await _page_url(shop, client["client_id"]))
    assert "<img" not in shown.text
    assert "default-src 'none'" in shown.headers["content-security-policy"]


@pytest.mark.parametrize("url", ["http://twiggy.example", "https://twiggy.example/api", "twiggy"])
def test_public_url_must_be_a_plain_https_address(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PUBLIC_URL", url)
    with pytest.raises(ConfigurationError, match="PUBLIC_URL"):
        load_settings(_env_file=None)


def test_render_provides_the_public_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://twiggy.onrender.com")
    assert load_settings(_env_file=None).public_url == "https://twiggy.onrender.com"
