import pytest

from app.auth.models import Role
from app.safety.permission_checker import (
    Permission,
    check_permission,
    get_allowed_permissions,
)
from app.safety.schemas import RiskLevel


@pytest.mark.parametrize(
    ("role", "action"),
    [
        ("user", "read_data"),
        ("user", "generate_report"),
        ("auditor", "read_data"),
        ("auditor", "generate_report"),
        ("auditor", "view_audit"),
        ("admin", "read_data"),
        ("admin", "generate_report"),
        ("admin", "view_audit"),
    ],
)
def test_allowed_permissions(role, action):
    result = check_permission(role, action)

    assert result.allowed is True
    assert result.risk_level == RiskLevel.LOW


@pytest.mark.parametrize(
    "role",
    list(Role),
)
@pytest.mark.parametrize(
    "action",
    [
        Permission.UPDATE_RECORD,
        Permission.APPROVE_REQUEST,
        Permission.DELETE_RECORD,
        Permission.MANAGE_USERS,
    ],
)
def test_restricted_permissions(role, action):
    result = check_permission(role, action)

    assert result.allowed is False
    assert result.risk_level == RiskLevel.HIGH
    assert "permission_denied" in result.violations


def test_user_cannot_view_audit():
    result = check_permission(Role.USER, Permission.VIEW_AUDIT)

    assert result.allowed is False
    assert "permission_denied" in result.violations


@pytest.mark.parametrize(
    "role",
    ["employee", "manager", "unknown", "", None, 123, [], {}],
)
def test_invalid_roles(role):
    result = check_permission(role, Permission.READ_DATA)

    assert result.allowed is False
    assert "invalid_role" in result.violations


@pytest.mark.parametrize(
    "action",
    ["unknown", "", None, 123, [], {}],
)
def test_invalid_actions(action):
    result = check_permission(Role.USER, action)

    assert result.allowed is False
    assert "invalid_action" in result.violations


def test_shared_enum_permissions():
    result = check_permission(Role.USER, Permission.READ_DATA)

    assert result.allowed is True


def test_user_permissions():
    assert get_allowed_permissions(Role.USER) == [
        "generate_report",
        "read_data",
    ]


@pytest.mark.parametrize("role", [Role.AUDITOR, Role.ADMIN])
def test_audit_permissions(role):
    assert get_allowed_permissions(role) == [
        "generate_report",
        "read_data",
        "view_audit",
    ]


@pytest.mark.parametrize("role", ["unknown", None, "", 123])
def test_invalid_role_permissions(role):
    assert get_allowed_permissions(role) == []
