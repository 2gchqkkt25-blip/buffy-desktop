"""Run the desktop connector behind an HTTPS reverse proxy with bearer auth.

Features:
- `GET /health` — liveness endpoint (no auth)
- `POST /token/rotate` — rotate the bearer secret
- `GET /mcp` / `POST /mcp` — authenticated MCP streamable-HTTP transport
- Bearer token with configurable TTL
- Optional client-ID allowlist via `X-Client-Id` header

Environment / CLI:
  BUFFY_DESKTOP_TOKEN         initial bearer token (>= 32 ASCII chars)
  BUFFY_DESKTOP_TOKEN_TTL     token TTL in seconds (default: 0 = no expiry)
  BUFFY_DESKTOP_ALLOWED_CLIENTS  comma-separated list of allowed X-Client-Id values
"""
from __future__ import annotations

import getpass
import os
import secrets
import sys
import threading
import time

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
import uvicorn

if sys.platform == 'darwin':
    from macos_desktop import server, RELEASE

    class _MacCounters:
        """Minimal counters for the macOS connector, which does not track events yet."""

        def __init__(self):
            self._started = time.time()

        def snapshot(self):
            return {'uptime_seconds': round(time.time() - self._started, 1), 'total_calls': 0,
                    'last_call_ms': None, 'longest_call_ms': None, 'errors_by_tool': {}}

    _counters = _MacCounters()
else:
    from windows_desktop import server, _counters, RELEASE


# ---------------------------------------------------------------------------
# Token state with TTL
# ---------------------------------------------------------------------------

class BearerState:
    """Bearer secret with optional TTL and client-ID allowlist."""

    def __init__(self, token: str, *, ttl_seconds: int = 0,
                 allowed_clients: set[str] | None = None):
        self._lock = threading.Lock()
        self._token = token
        self._ttl = max(0, int(ttl_seconds))
        self._born_at = time.time()
        self._allowed_clients = (
            {c.strip() for c in allowed_clients if c.strip()} if allowed_clients else None
        )

    @property
    def token(self) -> str:
        with self._lock:
            return self._token

    def rotate(self) -> str:
        with self._lock:
            new = secrets.token_hex(32)
            self._token = new
            self._born_at = time.time()
            return new

    def is_valid(self, presented: bytes) -> bool:
        """Constant-time check of a presented Authorization header value."""
        with self._lock:
            if self._ttl and (time.time() - self._born_at) >= self._ttl:
                return False
            expected = f'Bearer {self._token}'.encode('ascii')
            if len(presented) != len(expected):
                return False
            result = 0
            for a, b in zip(presented, expected):
                result |= a ^ b
            return result == 0

    def client_allowed(self, client_id: str | None) -> bool:
        if self._allowed_clients is None:
            return True
        if not client_id:
            return False
        return client_id.strip() in self._allowed_clients

    @property
    def ttl_seconds(self) -> int:
        return self._ttl

    @property
    def remaining_seconds(self) -> float:
        with self._lock:
            if not self._ttl:
                return 0.0
            return max(0.0, self._ttl - (time.time() - self._born_at))


# ---------------------------------------------------------------------------
# Auth middleware
# ---------------------------------------------------------------------------

class RequireBearer:
    def __init__(self, app, state):
        self.app = app
        if isinstance(state, str):
            state = BearerState(state)
        self.state = state

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http':
            headers = [v for k, v in scope['headers'] if k == b'authorization']
            if len(headers) != 1 or not self.state.is_valid(headers[0]):
                body = b'{"error":"invalid_or_expired_token"}'
                response = Response(
                    status_code=401,
                    content=body,
                    media_type='application/json',
                    headers={'WWW-Authenticate': 'Bearer'},
                )
                await response(scope, receive, send)
                return
            # Optional client-ID allowlist.
            client_headers = [v.decode('utf-8', errors='replace')
                              for k, v in scope['headers'] if k == b'x-client-id']
            client_id = client_headers[0] if client_headers else None
            if not self.state.client_allowed(client_id):
                body = b'{"error":"client_not_allowed"}'
                response = Response(
                    status_code=403,
                    content=body,
                    media_type='application/json',
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

async def health(request: Request) -> JSONResponse:
    snap = _counters.snapshot()
    return JSONResponse({
        'status': 'ok',
        'release': RELEASE,
        'uptime_seconds': snap['uptime_seconds'],
        'total_calls': snap['total_calls'],
        'last_call_ms': snap['last_call_ms'],
        'longest_call_ms': snap['longest_call_ms'],
        'errors_by_tool': snap['errors_by_tool'],
        'pid': os.getpid(),
    })


async def rotate_token(request: Request, *, state: BearerState) -> JSONResponse:
    new_token = state.rotate()
    return JSONResponse({
        'token': new_token,
        'ttl_seconds': state.ttl_seconds,
    })


async def token_status(request: Request, *, state: BearerState) -> JSONResponse:
    return JSONResponse({
        'remaining_seconds': round(state.remaining_seconds, 1),
        'ttl_seconds': state.ttl_seconds,
        'allowed_clients': sorted(state._allowed_clients) if state._allowed_clients else None,
    })


def build_app(state: BearerState) -> Starlette:
    authenticated = RequireBearer(server.streamable_http_app(), state)
    routes = [
        Route('/health', health, methods=['GET']),
        Route('/token/rotate',
              lambda r: rotate_token(r, state=state), methods=['POST']),
        Route('/token/status',
              lambda r: token_status(r, state=state), methods=['GET']),
        Route('/mcp', authenticated, methods=['GET', 'POST']),
    ]
    return Starlette(routes=routes)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def _token_from_env() -> str:
    token = os.environ.get('BUFFY_DESKTOP_TOKEN')
    if not token and sys.stdin.isatty():
        token = getpass.getpass('Connector bearer token: ')
    if not token or len(token) < 32 or not token.isascii() or any(c.isspace() for c in token):
        sys.exit('Supply a random ASCII bearer token of at least 32 characters.')
    return token


def main() -> None:
    token = _token_from_env()
    ttl = int(os.environ.get('BUFFY_DESKTOP_TOKEN_TTL') or 0)
    clients_raw = os.environ.get('BUFFY_DESKTOP_ALLOWED_CLIENTS')
    clients = {c.strip() for c in clients_raw.split(',')} if clients_raw else None
    state = BearerState(token, ttl_seconds=ttl, allowed_clients=clients)

    if ttl:
        print(f'[serve_http] Token TTL: {ttl}s (remaining: {state.remaining_seconds:.0f}s)')
    if clients:
        print(f'[serve_http] Allowed clients: {sorted(clients)}')

    # The authenticated reverse proxy may forward its public hostname. The
    # app itself only listens on loopback and still verifies every request.
    server.settings.transport_security = None
    app = build_app(state)
    uvicorn.run(app, host='127.0.0.1', port=8765, access_log=False, ws='none')


if __name__ == '__main__':
    main()
