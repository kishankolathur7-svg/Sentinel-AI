"""Turns every failure into the one shared error format."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from app.schemas.error import ErrorDetail, ErrorResponse

logger = logging.getLogger("sentinel")


class ApiError(HTTPException):
    """Raise this anywhere in the API to return a clear error to the user."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=message, headers=headers)
        self.code = code
        self.message = message
        self.retryable = retryable


def not_found(thing: str) -> ApiError:
    """Used both when an item is missing and when it belongs to someone else.

    The answers are identical, so nobody can find out which ids exist.
    """
    return ApiError(404, "NOT_FOUND", f"{thing} not found")


def _respond(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    *,
    retryable: bool = False,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    trace_id = request.state.trace_id
    body = ErrorResponse(
        error=ErrorDetail(code=code, message=message, trace_id=trace_id, retryable=retryable)
    )
    return JSONResponse(
        body.model_dump(),
        status_code=status_code,
        headers={**(headers or {}), "X-Trace-Id": trace_id},
    )


async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
    return _respond(
        request,
        exc.status_code,
        exc.code,
        exc.message,
        retryable=exc.retryable,
        headers=exc.headers,
    )


async def _http_error(request: Request, exc: HTTPException) -> JSONResponse:
    """Errors made by FastAPI itself, such as an unknown URL."""
    codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
    code = codes.get(exc.status_code, "HTTP_ERROR")
    return _respond(request, exc.status_code, code, str(exc.detail), headers=exc.headers)


async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Say which field is wrong, but do not repeat the value the user sent.
    problems = [
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" for error in exc.errors()
    ]
    return _respond(request, 422, "VALIDATION_ERROR", "; ".join(problems))


async def _database_unavailable(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Database unavailable, trace_id=%s", request.state.trace_id, exc_info=exc)
    return _respond(
        request,
        503,
        "DATABASE_UNAVAILABLE",
        "The database cannot be reached. Try again in a moment.",
        retryable=True,
    )


async def _unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unexpected error, trace_id=%s", request.state.trace_id, exc_info=exc)
    return _respond(request, 500, "INTERNAL_ERROR", "Something went wrong on the server")


def add_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(OperationalError, _database_unavailable)
    app.add_exception_handler(PoolTimeoutError, _database_unavailable)
    app.add_exception_handler(Exception, _unexpected_error)
