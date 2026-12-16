# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

# Django imports
from django.utils import timezone
from django.db.models import Q

# Third party imports
from rest_framework import authentication
from rest_framework.exceptions import AuthenticationFailed

# Module imports
from plane.db.models import APIToken


def get_request_api_token(request):
    """The API token a request carries: the X-Api-Key header, else an
    `Authorization: Bearer` token (what OAuth clients such as the Plane MCP
    server send)."""
    api_key = request.headers.get("X-Api-Key")
    if api_key:
        return api_key
    scheme, _, credentials = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "bearer" and credentials.strip():
        return credentials.strip()
    return None


def get_valid_api_token(token):
    """The active, unexpired API token of an active user; raises AuthenticationFailed otherwise."""
    try:
        return APIToken.objects.select_related("user", "workspace").get(
            Q(Q(expired_at__gt=timezone.now()) | Q(expired_at__isnull=True)),
            token=token,
            is_active=True,
            user__is_active=True,
        )
    except APIToken.DoesNotExist:
        raise AuthenticationFailed("Given API token is not valid")


class APIKeyAuthentication(authentication.BaseAuthentication):
    """
    Authentication with an API Key (X-Api-Key) or an OAuth bearer token
    """

    www_authenticate_realm = "api"
    media_type = "application/json"

    def get_api_token(self, request):
        return get_request_api_token(request)

    def validate_api_token(self, token):
        api_token = get_valid_api_token(token)

        # save api token last used
        api_token.last_used = timezone.now()
        api_token.save(update_fields=["last_used"])
        return (api_token.user, api_token.token)

    def authenticate(self, request):
        token = self.get_api_token(request=request)
        if not token:
            return None

        # Validate the API token
        user, token = self.validate_api_token(token)
        return user, token
