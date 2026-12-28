from typing import Literal

from fastapi import APIRouter, Request

from app.schemas.common import Contract

router = APIRouter(tags=["health"])


class Health(Contract):
    status: Literal["ok"]
    # "memory" means mock storage: data is lost when the API restarts.
    storage: Literal["memory", "postgres"]
    dev_login_enabled: bool


@router.get("/health")
def health(request: Request) -> Health:
    """Is the API running? No login needed."""
    return Health(
        status="ok",
        storage="postgres" if request.app.state.engine else "memory",
        dev_login_enabled=request.app.state.settings.dev_auth_enabled,
    )
