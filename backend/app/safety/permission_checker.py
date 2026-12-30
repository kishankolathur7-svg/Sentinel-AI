from enum import StrEnum

from app.auth.models import Role

from .schemas import RiskLevel, SafetyResult


class Permission(StrEnum):
    READ_DATA = "read_data"
    GENERATE_REPORT = "generate_report"
    VIEW_AUDIT = "view_audit"
    UPDATE_RECORD = "update_record"
    APPROVE_REQUEST = "approve_request"
    DELETE_RECORD = "delete_record"
    MANAGE_USERS = "manage_users"


ROLE_PERMISSIONS = {
    Role.USER: frozenset(
        {
            Permission.READ_DATA,
            Permission.GENERATE_REPORT,
        }
    ),
    Role.AUDITOR: frozenset(
        {
            Permission.READ_DATA,
            Permission.GENERATE_REPORT,
            Permission.VIEW_AUDIT,
        }
    ),
    Role.ADMIN: frozenset(
        {
            Permission.READ_DATA,
            Permission.GENERATE_REPORT,
            Permission.VIEW_AUDIT,
        }
    ),
}


def check_permission(role: object, action: object) -> SafetyResult:
    try:
        user_role = Role(role)
    except (ValueError, TypeError):
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.HIGH,
            reason="Invalid or unknown user role",
            violations=["invalid_role"],
        )

    try:
        permission = Permission(action)
    except (ValueError, TypeError):
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.HIGH,
            reason="Invalid or unknown action",
            violations=["invalid_action"],
        )

    allowed_permissions = ROLE_PERMISSIONS.get(
        user_role,
        frozenset(),
    )

    if permission not in allowed_permissions:
        return SafetyResult(
            allowed=False,
            risk_level=RiskLevel.HIGH,
            reason="User does not have permission for this action",
            violations=["permission_denied"],
        )

    return SafetyResult(
        allowed=True,
        risk_level=RiskLevel.LOW,
        reason="Permission check passed",
    )


def get_allowed_permissions(role: object) -> list[str]:
    try:
        user_role = Role(role)
    except (ValueError, TypeError):
        return []

    permissions = ROLE_PERMISSIONS.get(
        user_role,
        frozenset(),
    )

    return sorted(permission.value for permission in permissions)
