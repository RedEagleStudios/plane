# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""OAuth 2.0 authorization server for the Plane MCP server.

The Plane MCP server (plane-mcp-server) signs its users in with OAuth against
the endpoints Plane Cloud exposes under /auth/o/. This module provides them for
a single, preconfigured client (settings.MCP_OAUTH_*):

- /auth/o/authorize-app/: the signed-in user picks a workspace and approves;
  an authorization code (PKCE S256 required) goes back to the client.
- /auth/o/token/: exchanges the code for an access token. The token is an
  APIToken bound to the chosen workspace, so the external API accepts it as a
  bearer token and the user can revoke it with their other API tokens.
- /auth/o/app-installation/: the workspace an access token was issued for.
"""

# Python imports
import base64
import hashlib
import hmac
import secrets
from datetime import timedelta
from urllib.parse import unquote, urlencode

# Django imports
from django.conf import settings
from django.core.cache import cache
from django.http import Http404, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

# Third party imports
from rest_framework.exceptions import AuthenticationFailed

# Module imports
from plane.api.middleware.api_authentication import get_valid_api_token
from plane.authentication.utils.host import base_host
from plane.db.models import APIToken, WorkspaceMember
from plane.utils.path_validator import get_safe_redirect_url

AUTHORIZE_PATH = "/auth/o/authorize-app/"
AUTHORIZE_PARAMS = (
    "client_id",
    "redirect_uri",
    "response_type",
    "state",
    "scope",
    "code_challenge",
    "code_challenge_method",
)
# A pending authorization waits this long for the user to sign in and approve.
REQUEST_TTL_SECONDS = 15 * 60
CODE_TTL_SECONDS = 5 * 60
ACCESS_TOKEN_LIFETIME = timedelta(days=365)
DEFAULT_SCOPE = "read write"
TOKEN_LABEL = "Plane MCP"
EXPIRED_REQUEST = "This sign-in request expired. Start the connection again from your MCP client."


def _enabled():
    return bool(settings.MCP_OAUTH_CLIENT_ID and settings.MCP_OAUTH_CLIENT_SECRET and settings.MCP_OAUTH_REDIRECT_URI)


def _request_key(request_id):
    return f"mcp_oauth:request:{request_id}"


def _code_key(code):
    # Only a digest of the code is stored, so the cache never holds a usable code.
    return f"mcp_oauth:code:{hashlib.sha256(code.encode()).hexdigest()}"


def _with_query(url, params):
    return f"{url}{'&' if '?' in url else '?'}{urlencode(params)}"


def _client_error(redirect_uri, state, error):
    params = {"error": error}
    if state:
        params["state"] = state
    return HttpResponseRedirect(_with_query(redirect_uri, params))


def _active_memberships(user):
    return (
        WorkspaceMember.objects.filter(member=user, is_active=True, workspace__deleted_at__isnull=True)
        .select_related("workspace")
        .order_by("workspace__name")
    )


def _render_error(request, message, status=400):
    return render(
        request,
        "authentication/mcp_authorize.html",
        {"error": message},
        status=status,
    )


class MCPAuthorizeEndpoint(View):
    """Consent step of the authorization code flow (the approve form is CSRF-protected)."""

    def dispatch(self, request, *args, **kwargs):
        if not _enabled():
            raise Http404()
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        request_id = request.GET.get("request_id")
        if request_id:
            params = cache.get(_request_key(request_id))
            if params is None:
                return _render_error(request, EXPIRED_REQUEST)
        else:
            params = {name: request.GET.get(name, "") for name in AUTHORIZE_PARAMS}
            # Never redirect to a URI that was not registered for the client.
            if (
                not hmac.compare_digest(params["client_id"], settings.MCP_OAUTH_CLIENT_ID)
                or params["redirect_uri"] != settings.MCP_OAUTH_REDIRECT_URI
            ):
                return _render_error(request, "Unknown OAuth client or redirect URI.")
            if params["response_type"] != "code":
                return _client_error(params["redirect_uri"], params["state"], "unsupported_response_type")
            if not params["code_challenge"] or params["code_challenge_method"] != "S256":
                return _client_error(params["redirect_uri"], params["state"], "invalid_request")
            request_id = secrets.token_urlsafe(24)
            cache.set(_request_key(request_id), params, REQUEST_TTL_SECONDS)

        if not request.user.is_authenticated:
            # Sign in first; the web app sends the browser back to this request afterwards.
            return HttpResponseRedirect(
                get_safe_redirect_url(
                    base_url=base_host(request=request, is_app=True),
                    next_path=f"{AUTHORIZE_PATH}?request_id={request_id}",
                )
            )

        memberships = list(_active_memberships(request.user))
        if not memberships:
            return _render_error(request, "Join or create a workspace in Plane before connecting an MCP client.")
        return render(
            request,
            "authentication/mcp_authorize.html",
            {
                "request_id": request_id,
                "user": request.user,
                "workspaces": [membership.workspace for membership in memberships],
            },
        )

    def post(self, request):
        if not request.user.is_authenticated:
            return _render_error(request, "Sign in to Plane to approve this connection.", status=401)

        request_id = request.POST.get("request_id", "")
        params = cache.get(_request_key(request_id))
        if params is None:
            return _render_error(request, EXPIRED_REQUEST)

        if request.POST.get("action") != "approve":
            cache.delete(_request_key(request_id))
            return _client_error(params["redirect_uri"], params["state"], "access_denied")

        membership = next(
            (m for m in _active_memberships(request.user) if m.workspace.slug == request.POST.get("workspace_slug")),
            None,
        )
        if membership is None:
            return _render_error(request, "Choose a workspace you are a member of.")

        cache.delete(_request_key(request_id))
        code = secrets.token_urlsafe(32)
        cache.set(
            _code_key(code),
            {
                "user_id": str(request.user.id),
                "workspace_id": str(membership.workspace_id),
                "redirect_uri": params["redirect_uri"],
                "code_challenge": params["code_challenge"],
                "scope": params["scope"] or DEFAULT_SCOPE,
            },
            CODE_TTL_SECONDS,
        )
        response_params = {"code": code}
        if params["state"]:
            response_params["state"] = params["state"]
        return HttpResponseRedirect(_with_query(params["redirect_uri"], response_params))


def _token_error(error, status=400):
    response = JsonResponse({"error": error}, status=status)
    if status == 401:
        response["WWW-Authenticate"] = 'Basic realm="plane"'
    response["Cache-Control"] = "no-store"
    return response


def _client_credentials(request):
    """client_id and client_secret from HTTP Basic auth (RFC 6749 2.3.1) or the form body."""
    scheme, _, credentials = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "basic":
        try:
            decoded = base64.b64decode(credentials).decode()
        except (ValueError, UnicodeDecodeError):
            return None, None
        client_id, _, client_secret = decoded.partition(":")
        return unquote(client_id), unquote(client_secret)
    return request.POST.get("client_id"), request.POST.get("client_secret")


@method_decorator(csrf_exempt, name="dispatch")
class MCPTokenEndpoint(View):
    """Token step of the authorization code flow."""

    def post(self, request):
        if not _enabled():
            raise Http404()

        client_id, client_secret = _client_credentials(request)
        if not (
            client_id
            and client_secret
            and hmac.compare_digest(client_id, settings.MCP_OAUTH_CLIENT_ID)
            and hmac.compare_digest(client_secret, settings.MCP_OAUTH_CLIENT_SECRET)
        ):
            return _token_error("invalid_client", status=401)

        if request.POST.get("grant_type") != "authorization_code":
            return _token_error("unsupported_grant_type")

        key = _code_key(request.POST.get("code", ""))
        grant = cache.get(key)
        # Codes are single-use: only the request that deletes it may redeem it.
        if grant is None or not cache.delete(key):
            return _token_error("invalid_grant")
        if request.POST.get("redirect_uri") != grant["redirect_uri"]:
            return _token_error("invalid_grant")
        verifier = request.POST.get("code_verifier", "")
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        if not verifier or not hmac.compare_digest(challenge, grant["code_challenge"]):
            return _token_error("invalid_grant")

        membership = (
            WorkspaceMember.objects.filter(
                member_id=grant["user_id"],
                member__is_active=True,
                workspace_id=grant["workspace_id"],
                is_active=True,
            )
            .select_related("workspace")
            .first()
        )
        if membership is None:
            return _token_error("invalid_grant")

        api_token = APIToken.objects.create(
            user_id=grant["user_id"],
            workspace_id=grant["workspace_id"],
            label=TOKEN_LABEL,
            description=f"Issued over OAuth to the Plane MCP server for {membership.workspace.name}.",
            user_type=0,
            expired_at=timezone.now() + ACCESS_TOKEN_LIFETIME,
        )
        response = JsonResponse(
            {
                "access_token": api_token.token,
                "token_type": "Bearer",
                "expires_in": int(ACCESS_TOKEN_LIFETIME.total_seconds()),
                "scope": grant["scope"],
            }
        )
        response["Cache-Control"] = "no-store"
        response["Pragma"] = "no-cache"
        return response


class MCPAppInstallationEndpoint(View):
    """The workspace an access token was issued for, in Plane Cloud's app installation shape."""

    def get(self, request):
        if not _enabled():
            raise Http404()

        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            return JsonResponse({"error": "Authentication credentials were not provided."}, status=401)
        try:
            api_token = get_valid_api_token(token.strip())
        except AuthenticationFailed as e:
            return JsonResponse({"error": str(e.detail)}, status=401)

        workspace = api_token.workspace
        if workspace is None or workspace.deleted_at is not None:
            return JsonResponse([], safe=False)
        return JsonResponse(
            [
                {
                    "id": str(api_token.id),
                    "workspace": str(workspace.id),
                    "status": "installed",
                    "workspace_detail": {
                        "id": str(workspace.id),
                        "name": workspace.name,
                        "slug": workspace.slug,
                        "logo_url": workspace.logo_url,
                    },
                }
            ],
            safe=False,
        )
