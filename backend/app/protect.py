"""What every request passes through before any page code runs."""

import logging
import time

import jwt
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import settings

log = logging.getLogger("request")

MAX_BODY = 64 * 1024  # bytes. Our biggest form is far smaller.
HEALTH_CHECKS = ("/healthz", "/readyz")

HEADERS = {
    "Cache-Control": "no-store",  # replies are personal, so no browser or server keeps a copy
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
}


def _came_through_netlify(signature: str) -> bool:
    """Netlify signs each request that it passes on, with a secret that only we two know."""
    key = settings.netlify_proxy_secret.get_secret_value()
    try:
        jwt.decode(
            signature,
            key,
            algorithms=["HS256"],
            issuer="netlify",
            leeway=30,
            options={"require": ["exp", "iss"]},
        )
    except jwt.InvalidTokenError:
        return False
    return True


async def log_request(request: Request, call_next):
    """One line for each request. It names the kind of page, never the visitor or an ID."""
    if request.url.path in HEALTH_CHECKS:  # asked every few seconds
        return await call_next(request)
    start = time.perf_counter()
    status = 500  # stays if the code below breaks
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "none")
        ms = round((time.perf_counter() - start) * 1000)
        level = logging.ERROR if status >= 500 else logging.INFO
        log.log(level, "method=%s route=%s status=%d ms=%d", request.method, route, status, ms)


async def check_request(request: Request, call_next):
    visitor = request.client.host if request.client else "unknown"
    if settings.netlify_proxy_secret.get_secret_value() and request.url.path not in HEALTH_CHECKS:
        if not _came_through_netlify(request.headers.get("x-nf-sign", "")):
            return JSONResponse({"detail": "Please use our website."}, status_code=403)
        # Only believed after the check above, because anyone can write any address here.
        visitor = request.headers.get("x-nf-client-connection-ip", visitor)
    request.state.visitor = visitor

    # Another website must not be able to change anything using a visitor's login.
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin not in (
        None,
        settings.frontend_origin,
    ):
        return JSONResponse({"detail": "This website may not use the API."}, status_code=403)

    response = await call_next(request)
    response.headers.update(HEADERS)
    return response


class LimitBody:
    """Refuses a big request while it arrives, instead of first reading all of it into memory."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        body, more = b"", True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > MAX_BODY:
                reply = JSONResponse({"detail": "This request is too big."}, status_code=413)
                return await reply(scope, receive, send)

        waiting = [{"type": "http.request", "body": body, "more_body": False}]

        async def receive_again() -> Message:
            return waiting.pop() if waiting else await receive()

        await self.app(scope, receive_again, send)
