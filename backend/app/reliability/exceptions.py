
class SentinelError(Exception):

    error_code = "SENTINEL_ERROR"
    retryable = False
    default_message = "An application error occurred."

    def __init__(
        self,
        message: str | None = None
    ):

        self.message = (
            self.default_message
            if message is None
            else message
        )

        super().__init__(self.message)

    def to_dict(self) -> dict:

        return {
            "error_code": self.error_code,
            "message": self.default_message,
            "retryable": self.retryable,
        }


class ServiceUnavailableError(SentinelError):

    error_code = "SERVICE_UNAVAILABLE"
    retryable = True
    default_message = (
        "The requested service is temporarily unavailable."
    )


class OperationTimeoutError(SentinelError):

    error_code = "OPERATION_TIMEOUT"
    retryable = True
    default_message = (
        "The operation exceeded its time limit."
    )


class InvalidResponseError(SentinelError):

    error_code = "INVALID_RESPONSE"
    retryable = False
    default_message = (
        "The service returned an invalid response."
    )


class ToolExecutionError(SentinelError):

    error_code = "TOOL_EXECUTION_FAILED"
    retryable = False
    default_message = (
        "The requested tool could not complete its operation."
    )


class RetryExhaustedError(SentinelError):

    error_code = "RETRY_EXHAUSTED"
    retryable = False
    default_message = (
        "The maximum number of retry attempts was reached."
    )
