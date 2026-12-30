"""Apply origin, IP and streaming size checks before FastAPI parses requests."""
from fastapi import HTTPException
from limits import RateLimitItemPerMinute
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter
from starlette.datastructures import Headers
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from app.core.config import settings

ip_limiter = FixedWindowRateLimiter(MemoryStorage())
ip_limit = RateLimitItemPerMinute(300)
auth_limit = RateLimitItemPerMinute(20)  # slows password guessing


class RequestGuard:
    def __init__(self, app, archive_limit):
        self.app = app
        self.upload_limit = archive_limit + 64 * 1024  # multipart envelope
        self.dashboard = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
        origins = [o.strip() for o in settings.INGEST_ORIGINS.split(",") if o.strip()]
        self.ingest = CORSMiddleware(self.checked, allow_origins=self.dashboard + origins,
                                     allow_methods=["POST"], allow_headers=["X-API-Key", "Content-Type"])
        self.private = CORSMiddleware(self.checked, allow_origins=self.dashboard,
                                      allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        handler = self.ingest if scope["path"].rstrip("/") == "/ingest/error" else self.private
        await handler(scope, receive, send)

    async def checked(self, scope, receive, send):
        path = scope["path"].rstrip("/")
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if path.startswith("/auth/") and origin and origin not in self.dashboard:
            return await JSONResponse({"detail": "Origin denied"}, 403)(scope, receive, send)
        ip = (scope.get("client") or ("unknown",))[0]
        if path in {"/auth/login", "/auth/register"} and scope["method"] == "POST":
            if not ip_limiter.hit(auth_limit, "auth", ip):
                return await JSONResponse({"detail": "Too many attempts. Try again in a minute."}, 429)(scope, receive, send)
        if path not in {"/ingest/error", "/snapshots", "/sdk/validate"}:
            return await self.app(scope, receive, send)

        if not ip_limiter.hit(ip_limit, ip):
            return await JSONResponse({"detail": "Too many requests"}, 429)(scope, receive, send)
        limit = self.upload_limit if path == "/snapshots" else 65536
        length = headers.get("content-length", "0")
        if not length.isascii() or not length.isdecimal() or len(length) > 20:
            return await JSONResponse({"detail": "Invalid Content-Length header"}, 400)(scope, receive, send)
        if int(length) > limit:
            return await JSONResponse({"detail": "Payload too large"}, 413)(scope, receive, send)

        remaining = limit

        async def bounded_receive():
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                raise HTTPException(413, "Payload too large")
            return message

        await self.app(scope, bounded_receive, send)
