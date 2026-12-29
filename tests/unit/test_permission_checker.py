import pytest
from backend.app.safety.permission_checker import (
    Permission,
    UserRole,
    check_permission,
    get_allowed_permissions,
)
from backend.app.safety.schemas import RiskLevel


@pytest.mark.parametrize(
    "role, action",
    [
        ("employee", "read_data"),
        ("employee", "generate_report"),
        ("manager", "read_data"),
        ("manager", "generate_report"),
        ("manager", "update_record"),
        ("manager", "approve_request"),
        ("admin", "read_data"),
        ("admin", "generate_report"),
        ("admin", "update_record"),
        ("admin", "approve_request"),
        ("admin", "delete_record"),
        ("admin", "manage_users"),
    ],
)
def test_allowed_permissions(role, action):
    result = check_permission(role, action)

    assert result.allowed is True
    assert result.risk_level == RiskLevel.LOW


@pytest.mark.parametrize(
    "role, action",
    [
        ("employee", "update_record"),
        ("employee", "approve_request"),
        ("employee", "delete_record"),
        ("employee", "manage_users"),
        ("manager", "delete_record"),
        ("manager", "manage_users"),
    ],
)
def test_denied_permissions(role, action):
    result = check_permission(role, action)

    assert result.allowed is False
    assert result.risk_level == RiskLevel.HIGH
    assert "permission_denied" in result.violations


@pytest.mark.parametrize(
    "role",
    [
        "unknown",
        "",
        None,
        123,
    ],
)
def test_invalid_role(role):
    result = check_permission(role, "read_data")

    assert result.allowed is False
    assert "invalid_role" in result.violations


@pytest.mark.parametrize(
    "action",
    [
        "unknown_action",
        "",
        None,
        123,
    ],
)
def test_invalid_action(action):
    result = check_permission("admin", action)

    assert result.allowed is False
    assert "invalid_action" in result.violations


def test_enum_input():
    result = check_permission(UserRole.ADMIN, Permission.DELETE_RECORD)

    assert result.allowed is True


def test_employee_permission_list():
    permissions = get_allowed_permissions("employee")

    assert permissions == [
        "generate_report",
        "read_data",
    ]


def test_manager_permission_list():
    permissions = get_allowed_permissions("manager")

    assert len(permissions) == 4
    assert "delete_record" not in permissions


def test_admin_permission_list():
    permissions = get_allowed_permissions("admin")

    assert len(permissions) == 6


def test_invalid_role_permission_list():
    permissions = get_allowed_permissions("unknown")

    assert permissions == []
