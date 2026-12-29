from typing import Literal

from fastapi import APIRouter, Request

from app.schemas.common import Contract

router = APIRouter(tags=["health"])


class AuthService(Contract):
    """Where the website sends people to log in with Google or GitHub."""

    url: str
    public_key: str


class Health(Contract):
    status: Literal["ok"]
    # "memory" means mock storage: data is lost when the API restarts.
    storage: Literal["memory", "postgres"]
    dev_login_enabled: bool
    auth: AuthService | None


@router.get("/health")
def health(request: Request) -> Health:
    """Is the API running? No login needed."""
    settings = request.app.state.settings
    return Health(
        status="ok",
        storage="postgres" if request.app.state.engine else "memory",
        dev_login_enabled=settings.dev_auth_enabled,
        auth=AuthService(url=settings.auth_issuer, public_key=settings.auth_public_key)
        if settings.auth_public_key
        else None,
    )
