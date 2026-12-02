"""Bound citizen request bodies and report metadata without logging citizen content."""
import logging
from time import perf_counter

from starlette.responses import JSONResponse


logger = logging.getLogger("uvicorn.error.loksetu")
BODY_LIMIT = 256 * 1024
DOCUMENT_BODY_LIMIT = 2_850_000
VOICE_BODY_LIMIT = 640_044
PRIVATE_ROUTES = ("/auth", "/query", "/cases", "/goals", "/assist", "/documents", "/sandbox", "/voice", "/admin")


class OperationsMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = perf_counter()
        status = 500
        received = 0
        path = scope["path"]
        limit = {"/documents": DOCUMENT_BODY_LIMIT, "/voice/transcribe": VOICE_BODY_LIMIT}.get(path.rstrip("/"), BODY_LIMIT)

        async def observe(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"server-timing", f"app;dur={(perf_counter() - start) * 1000:.1f}".encode()))
                if any(path == prefix or path.startswith(prefix + "/") for prefix in PRIVATE_ROUTES):
                    headers = [(name, value) for name, value in headers if name.lower() != b"cache-control"]
                    headers.append((b"cache-control", b"private, no-store"))
                message["headers"] = headers
            await send(message)

        try:
            if scope["method"] in {"POST", "PUT", "PATCH"}:
                # Buffer only bounded input so JSON parsers cannot consume an unbounded stream.
                body = bytearray()
                while True:
                    chunk = await receive()
                    if chunk["type"] == "http.disconnect":
                        return
                    data = chunk.get("body", b"")
                    received += len(data)
                    if received > limit:
                        await JSONResponse({"detail": "Request exceeds the size limit."}, status_code=413)(scope, receive, observe)
                        return
                    body.extend(data)
                    if not chunk.get("more_body"):
                        break

                async def replay():
                    nonlocal body
                    if body is None:
                        return await receive()
                    payload, body = bytes(body), None
                    return {"type": "http.request", "body": payload, "more_body": False}

                await self.app(scope, replay, observe)
            else:
                await self.app(scope, receive, observe)
        finally:
            route = getattr(scope.get("route"), "path", "unmatched")
            logger.log(logging.WARNING if status >= 500 else logging.INFO,
                       "http method=%s route=%s status=%d duration_ms=%.1f request_bytes=%d",
                       scope["method"], route, status, (perf_counter() - start) * 1000, received)
