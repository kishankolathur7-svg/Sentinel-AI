from app.schemas.common import Contract


class ErrorDetail(Contract):
    code: str
    message: str
    trace_id: str
    retryable: bool


class ErrorResponse(Contract):
    """The one error format used by every endpoint."""

    error: ErrorDetail
