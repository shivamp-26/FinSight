"""Network safeguards for FinSight's local-only audit workspace."""
from urllib.parse import urlsplit

from starlette.responses import JSONResponse

MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_UPLOAD_BYTES + 64 * 1024
LOCAL_HOSTS = ("localhost", "127.0.0.1")


def local_origins(configured: str) -> list[str]:
    origins = []
    for origin in configured.split(","):
        origin = origin.strip()
        url = urlsplit(origin)
        if (url.scheme not in {"http", "https"} or url.hostname not in LOCAL_HOSTS
                or url.username or url.password or url.path or url.query or url.fragment):
            raise RuntimeError("ALLOWED_ORIGINS must contain explicit local origins such as http://localhost:5173.")
        origins.append(origin)
    return origins


class LimitRequestBody:
    """Apply a byte limit before multipart parsing, including unannounced lengths."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return

        limit = MAX_REQUEST_BYTES if scope["path"] == "/api/analyze" else 64 * 1024
        too_large = JSONResponse({"detail": "Request body exceeds the allowed size."}, status_code=413)
        for name, value in scope["headers"]:
            if name == b"content-length" and (not value.isdigit() or len(value) > 10 or int(value) > limit):
                await too_large(scope, receive, send)
                return

        payload = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(payload) + len(chunk) > limit:
                await too_large(scope, receive, send)
                return
            payload.extend(chunk)
            if not message.get("more_body"):
                break

        async def replay():
            nonlocal payload
            if payload is None:
                return await receive()
            body, payload = bytes(payload), None
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)
