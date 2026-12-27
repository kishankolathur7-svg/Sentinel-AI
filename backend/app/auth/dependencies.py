"""What routes use to find out who is calling."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.models import CurrentUser, Role
from app.auth.tokens import unauthorized
from app.core.errors import ApiError

_bearer = HTTPBearer(auto_error=False, description="Paste a login token")


def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    if credentials is None:
        raise unauthorized("AUTH_TOKEN_MISSING", "Log in to continue")
    return request.app.state.tokens.verify(credentials.credentials)


User = Annotated[CurrentUser, Depends(get_current_user)]


def require_role(*allowed: Role) -> Callable[[CurrentUser], CurrentUser]:
    """For later pages such as the audit log: `Depends(require_role(Role.AUDITOR))`."""

    def check(user: User) -> CurrentUser:
        if user.role not in allowed:
            raise ApiError(403, "FORBIDDEN", "Your role does not allow this")
        return user

    return check
