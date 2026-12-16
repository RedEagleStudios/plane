# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Serves plane-mcp-server at {PLANE_OAUTH_PROVIDER_BASE_URL}/mcp, on demand.

MCP clients connect to /mcp and sign in with Plane over OAuth: this server is
the authorization server they see (issuer {origin}/mcp, with /mcp/authorize,
/mcp/token, /mcp/register and /mcp/auth/callback), and it signs users in through
Plane's /auth/o/ endpoints with the client credentials start.sh sets.
plane-mcp-server's own entry point serves the endpoint at /http/mcp under a
prefix; this one serves it at /mcp itself.

The loaded server takes ~130 MB, so until a request arrives the process only
holds the listening socket (~10 MB). After IDLE_SECONDS without requests it
exits and supervisor starts it again in that state.
"""

import hashlib
import os
import select
import socket
import time
from urllib.parse import urlsplit, urlunsplit

MCP_PATH = "/mcp"
HOST = "127.0.0.1"
PORT = 8211
IDLE_SECONDS = 15 * 60
# The API empties REDIS_URL's database on every start (manage.py clear_cache) and the
# Celery broker may use database 1: keep MCP sessions in their own database so clients
# stay signed in across redeploys.
SESSION_REDIS_DB = 2
# plane-mcp-server checks the Plane token against /api/v1/users/me/ on every request, which
# spends the token's API rate limit (API_KEY_RATE_LIMIT) twice per tool call and reports a
# throttled check as an invalid token. A revoked token keeps working for at most this long.
VERIFICATION_CACHE_SECONDS = 5 * 60


def cache_verifications(verifier):
    """Reuse a successful verification of the same Plane token for VERIFICATION_CACHE_SECONDS."""
    verify = verifier.verify_token
    verified = {}

    async def verify_token(token):
        key = hashlib.sha256(token.encode()).digest()
        now = time.monotonic()
        hit = verified.get(key)
        if hit and hit[0] > now:
            return hit[1]
        access_token = await verify(token)
        for stale in [k for k, (expires, _) in verified.items() if expires <= now]:
            del verified[stale]
        if access_token is not None:
            verified[key] = (now + VERIFICATION_CACHE_SECONDS, access_token)
        return access_token

    verifier.verify_token = verify_token


def create_app():
    from starlette.routing import Route

    from plane_mcp.server import get_oauth_mcp

    origin = os.environ["PLANE_OAUTH_PROVIDER_BASE_URL"].rstrip("/")
    mcp = get_oauth_mcp(MCP_PATH)
    # The protected resource is {origin}/mcp, not {issuer}/mcp (= /mcp/mcp).
    mcp.auth.resource_base_url = origin
    cache_verifications(mcp.auth._token_validator)
    app = mcp.http_app(path=MCP_PATH, stateless_http=True)

    # FastMCP serves the provider's OAuth routes (/authorize, /token, ...) at the app
    # root and advertises them under the issuer, {origin}/mcp: move them there.
    routes = []
    for route in app.router.routes:
        if isinstance(route, Route) and route.path != MCP_PATH and not route.path.startswith("/.well-known/"):
            route = Route(MCP_PATH + route.path, endpoint=route.endpoint, methods=route.methods, name=route.name)
        routes.append(route)
    # RFC 8414 discovery for an issuer with a path: /.well-known/oauth-authorization-server/mcp.
    paths = {route.path for route in routes if isinstance(route, Route)}
    routes += [route for route in mcp.auth.get_well_known_routes(mcp_path=MCP_PATH) if route.path not in paths]
    app.router.routes = routes
    return app


class ActivityTracker:
    """ASGI wrapper recording when the last HTTP request ended and how many are open."""

    def __init__(self, app):
        self.app = app
        self.open_requests = 0
        self.last_activity = time.monotonic()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        self.open_requests += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self.open_requests -= 1
            self.last_activity = time.monotonic()

    def idle_for(self):
        return 0 if self.open_requests else time.monotonic() - self.last_activity


def serve(sock):
    import asyncio

    import uvicorn

    if os.environ.get("REDIS_URL"):
        url = urlsplit(os.environ["REDIS_URL"])
        os.environ["REDIS_URL"] = urlunsplit(url._replace(path=f"/{SESSION_REDIS_DB}"))

    tracker = ActivityTracker(create_app())
    server = uvicorn.Server(uvicorn.Config(tracker, log_level="info", access_log=False))

    async def run():
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        while not serving.done():
            await asyncio.sleep(min(30, IDLE_SECONDS))
            if tracker.idle_for() > IDLE_SECONDS:
                server.should_exit = True
        await serving

    asyncio.run(run())


def main():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((HOST, PORT))
    sock.listen(128)
    # The first connection waits in the backlog while the server loads, then is served.
    select.select([sock], [], [])
    serve(sock)


if __name__ == "__main__":
    main()
