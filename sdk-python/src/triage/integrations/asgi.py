from .. import capture_exception


class TriageMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        try:
            return await self.app(scope, receive, send)
        except Exception as exc:
            capture_exception(exc, route=scope.get("path"), method=scope.get("method"))
            raise
