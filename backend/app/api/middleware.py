"""Code that runs around every request."""

from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import ApiError


class TraceIdMiddleware:
    """Gives every request its own id, so an error can be matched to the server logs."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        trace_id = uuid4().hex
        scope.setdefault("state", {})["trace_id"] = trace_id

        async def send_with_trace_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Trace-Id"] = trace_id
            await send(message)

        await self.app(scope, receive, send_with_trace_id)


class BodySizeLimitMiddleware:
    """Stops reading a request that is too big, before it can fill the disk.

    It counts the bytes that really arrive, because the Content-Length header can be missing.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise file_too_large()
            return message

        await self.app(scope, limited_receive, send)


def file_too_large() -> ApiError:
    return ApiError(413, "FILE_TOO_LARGE", "The file is larger than 10 MB")
