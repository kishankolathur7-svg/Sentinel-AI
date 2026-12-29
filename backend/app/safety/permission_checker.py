
from enum import Enum

from .schemas import SafetyResult, RiskLevel


class UserRole(str, Enum):
    EMPLOYEE = "employee"
    MANAGER = "manager"
    ADMIN = "admin"


class Permission(str, Enum):
    READ_DATA = "read_data"
    GENERATE_REPORT = "generate_report"
    UPDATE_RECORD = "update_record"
    APPROVE_REQUEST = "approve_request"
    DELETE_RECORD = "delete_record"
    MANAGE_USERS = "manage_users"


ROLE_PERMISSIONS = {
    UserRole.EMPLOYEE: frozenset({
        Permission.READ_DATA,
        Permission.GENERATE_REPORT,
    }),

    UserRole.MANAGER: frozenset({
        Permission.READ_DATA,
        Permission.GENERATE_REPORT,
        Permission.UPDATE_RECORD,
        Permission.APPROVE_REQUEST,
    }),

    UserRole.ADMIN: frozenset({
        Permission.READ_DATA,
        Permission.GENERATE_REPORT,
        Permission.UPDATE_RECORD,
        Permission.APPROVE_REQUEST,
        Permission.DELETE_RECORD,
        Permission.MANAGE_USERS,
    }),
}


def check_permission(
    role: object,
    action: object
) -> SafetyResult:

    try:
        user_role = UserRole(role)

    except (ValueError, TypeError):
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.HIGH,
            reason="Invalid or unknown user role",
            violations=["invalid_role"]
        )

    try:
        permission = Permission(action)

    except (ValueError, TypeError):
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.HIGH,
            reason="Invalid or unknown action",
            violations=["invalid_action"]
        )

    allowed_permissions = ROLE_PERMISSIONS.get(
        user_role,
        frozenset()
    )

    if permission not in allowed_permissions:
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.HIGH,
            reason="User does not have permission for this action",
            violations=["permission_denied"]
        )

    return SafetyResult(
        allowed=True,
        risk_level=RiskLevel.LOW,
        reason="Permission check passed"
    )


def get_allowed_permissions(role: object) -> list[str]:

    try:
        user_role = UserRole(role)

    except (ValueError, TypeError):
        return []

    permissions = ROLE_PERMISSIONS.get(
        user_role,
        frozenset()
    )

    return sorted(
        permission.value
        for permission in permissions
    )
