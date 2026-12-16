# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Contract tests for the OAuth endpoints the Plane MCP server signs in with (/auth/o/)."""

import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import pytest
from django.test import Client

from plane.db.models import Workspace, WorkspaceMember

CLIENT_ID = "plane-mcp"
CLIENT_SECRET = "mcp-client-secret"
REDIRECT_URI = "https://plane.example.com/mcp/auth/callback"
VERIFIER = "a-code-verifier-that-is-long-enough-for-pkce-0123456789"
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")

AUTHORIZE_URL = "/auth/o/authorize-app/"
TOKEN_URL = "/auth/o/token/"
INSTALLATION_URL = "/auth/o/app-installation/"


@pytest.fixture
def mcp_oauth_settings(settings):
    settings.MCP_OAUTH_CLIENT_ID = CLIENT_ID
    settings.MCP_OAUTH_CLIENT_SECRET = CLIENT_SECRET
    settings.MCP_OAUTH_REDIRECT_URI = REDIRECT_URI
    settings.WEB_URL = "https://plane.example.com"


def authorize_params(**overrides):
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "state": "txn-123",
        "scope": "read write",
        "code_challenge": CHALLENGE,
        "code_challenge_method": "S256",
    }
    params.update(overrides)
    return params


def basic_auth(client_id=CLIENT_ID, client_secret=CLIENT_SECRET):
    return "Basic " + base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()


def query(url):
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


@pytest.fixture
def browser(create_user):
    client = Client()
    client.force_login(create_user)
    return client


def request_id_from_consent(response):
    # The consent form carries the pending request as a hidden field.
    marker = 'name="request_id" value="'
    body = response.content.decode()
    start = body.index(marker) + len(marker)
    return body[start : body.index('"', start)]


def approve(browser, workspace_slug):
    consent = browser.get(AUTHORIZE_URL, authorize_params())
    assert consent.status_code == 200
    return browser.post(
        AUTHORIZE_URL,
        {"request_id": request_id_from_consent(consent), "workspace_slug": workspace_slug, "action": "approve"},
    )


def exchange(code, verifier=VERIFIER, authorization=None):
    return Client().post(
        TOKEN_URL,
        {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI, "code_verifier": verifier},
        HTTP_AUTHORIZATION=authorization or basic_auth(),
    )


@pytest.mark.contract
@pytest.mark.usefixtures("mcp_oauth_settings")
class TestMCPOAuthFlow:
    @pytest.mark.django_db
    def test_approved_code_yields_a_bearer_token_for_the_chosen_workspace(self, browser, workspace):
        approved = approve(browser, workspace.slug)

        assert approved.status_code == 302
        assert approved.url.startswith(REDIRECT_URI + "?")
        params = query(approved.url)
        assert params["state"] == "txn-123"

        token = exchange(params["code"])
        assert token.status_code == 200
        body = token.json()
        assert body["token_type"] == "Bearer"
        assert body["expires_in"] > 0

        bearer = Client(HTTP_AUTHORIZATION=f"Bearer {body['access_token']}")
        me = bearer.get("/api/v1/users/me/")
        assert me.status_code == 200
        installations = bearer.get(INSTALLATION_URL)
        assert installations.status_code == 200
        assert [i["workspace_detail"]["slug"] for i in installations.json()] == [workspace.slug]

    @pytest.mark.django_db
    def test_code_is_single_use(self, browser, workspace):
        code = query(approve(browser, workspace.slug).url)["code"]

        assert exchange(code).status_code == 200
        replay = exchange(code)
        assert replay.status_code == 400
        assert replay.json()["error"] == "invalid_grant"

    @pytest.mark.django_db
    def test_wrong_code_verifier_is_rejected(self, browser, workspace):
        code = query(approve(browser, workspace.slug).url)["code"]

        response = exchange(code, verifier="not-the-verifier-that-made-the-challenge-0123456789")
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_grant"

    @pytest.mark.django_db
    def test_wrong_client_secret_is_rejected(self, browser, workspace):
        code = query(approve(browser, workspace.slug).url)["code"]

        response = exchange(code, authorization=basic_auth(client_secret="guess"))
        assert response.status_code == 401
        assert response.json()["error"] == "invalid_client"

    @pytest.mark.django_db
    def test_unregistered_redirect_uri_is_never_redirected_to(self, browser):
        response = browser.get(AUTHORIZE_URL, authorize_params(redirect_uri="https://attacker.example/cb"))

        assert response.status_code == 400
        assert "Location" not in response

    @pytest.mark.django_db
    def test_missing_pkce_is_rejected(self, browser):
        response = browser.get(AUTHORIZE_URL, authorize_params(code_challenge=""))

        assert response.status_code == 302
        assert query(response.url)["error"] == "invalid_request"

    @pytest.mark.django_db
    def test_deny_returns_access_denied(self, browser, workspace):
        consent = browser.get(AUTHORIZE_URL, authorize_params())
        response = browser.post(AUTHORIZE_URL, {"request_id": request_id_from_consent(consent), "action": "deny"})

        assert response.status_code == 302
        assert query(response.url) == {"error": "access_denied", "state": "txn-123"}

    @pytest.mark.django_db
    def test_workspace_the_user_is_not_in_is_refused(self, browser, workspace, create_bot_user):
        other = Workspace.objects.create(name="Other", owner=create_bot_user, slug="other-workspace")
        WorkspaceMember.objects.create(workspace=other, member=create_bot_user, role=20)

        response = approve(browser, other.slug)

        assert response.status_code == 400

    @pytest.mark.django_db
    def test_signed_out_user_signs_in_then_returns_to_consent(self, create_user, workspace):
        client = Client()
        response = client.get(AUTHORIZE_URL, authorize_params())

        assert response.status_code == 302
        next_path = query(response.url)["next_path"]
        assert next_path.startswith(AUTHORIZE_URL + "?request_id=")

        client.force_login(create_user)
        consent = client.get(next_path)
        assert consent.status_code == 200
        assert workspace.slug in consent.content.decode()


@pytest.mark.contract
class TestMCPOAuthDisabled:
    @pytest.mark.django_db
    def test_endpoints_are_absent_without_a_configured_client(self, browser, settings):
        settings.MCP_OAUTH_CLIENT_ID = ""
        assert browser.get(AUTHORIZE_URL, authorize_params()).status_code == 404
        assert Client().post(TOKEN_URL, {"grant_type": "authorization_code"}).status_code == 404
