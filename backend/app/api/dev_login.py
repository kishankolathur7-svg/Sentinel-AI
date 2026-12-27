"""Development login. These routes only exist when DEV_AUTH_ENABLED is true."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Request

from app.auth.models import CurrentUser, Role
from app.schemas.common import Contract

router = APIRouter(prefix="/dev", tags=["development only"])

DevUserName = Literal["alice", "bob", "auditor", "admin"]

# Made-up people. Alice and Bob let you check that users cannot see each other's data.
DEV_USERS: dict[DevUserName, CurrentUser] = {
    "alice": CurrentUser(UUID("00000000-0000-4000-8000-000000000001"), Role.USER),
    "bob": CurrentUser(UUID("00000000-0000-4000-8000-000000000002"), Role.USER),
    "auditor": CurrentUser(UUID("00000000-0000-4000-8000-000000000003"), Role.AUDITOR),
    "admin": CurrentUser(UUID("00000000-0000-4000-8000-000000000004"), Role.ADMIN),
}


class DevLoginRequest(Contract):
    username: DevUserName


class DevLoginResponse(Contract):
    access_token: str
    username: DevUserName
    user_id: UUID
    role: Role


@router.post("/login")
def dev_login(body: DevLoginRequest, request: Request) -> DevLoginResponse:
    """Get a test token without a password. Never available in production."""
    user = DEV_USERS[body.username]
    return DevLoginResponse(
        access_token=request.app.state.tokens.create_dev_token(user),
        username=body.username,
        user_id=user.id,
        role=user.role,
    )
