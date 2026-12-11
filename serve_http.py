"""Run the desktop connector behind an HTTPS reverse proxy with bearer auth."""

import getpass
from hmac import compare_digest
import os
import sys

from starlette.responses import Response
import uvicorn

from windows_desktop import server


class RequireBearer:
    def __init__(self, app, token: str):
        self.app = app
        self.auth_header = f'Bearer {token}'.encode('ascii')

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http':
            headers = [value for key, value in scope['headers'] if key == b'authorization']
            if len(headers) != 1 or not compare_digest(headers[0], self.auth_header):
                response = Response(status_code=401, headers={'WWW-Authenticate': 'Bearer'})
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


if __name__ == '__main__':
    token = os.environ.get('BUFFY_DESKTOP_TOKEN')
    if not token and sys.stdin.isatty():
        token = getpass.getpass('Connector bearer token: ')
    if not token or len(token) < 32 or not token.isascii() or any(c.isspace() for c in token):
        sys.exit('Supply a random ASCII bearer token of at least 32 characters.')
    # The authenticated reverse proxy may forward its public hostname. The
    # app itself only listens on loopback and still verifies every request.
    server.settings.transport_security = None
    app = RequireBearer(server.streamable_http_app(), token)
    uvicorn.run(app, host='127.0.0.1', port=8765, access_log=False, ws='none')
