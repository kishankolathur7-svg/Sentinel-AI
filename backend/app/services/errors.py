SERVER_PROBLEM = "Something went wrong on the server"


class WorkError(Exception):
    """Background work that failed for a reason the person should read."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def file_deleted() -> WorkError:
    return WorkError("FILE_DELETED", "This file was deleted before the AI was done with it.")
