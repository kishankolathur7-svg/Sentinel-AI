"""Adapters connecting P5's ToolRegistry and SentinelAgentRunner with P4's RuntimeGuard."""

from collections.abc import Callable
from uuid import UUID

from app.core.interfaces import ToolCall
from app.core.repositories import DocumentRepository
from app.schemas.document import Document
from app.schemas.task import Task
from app.tools.registry import ToolRegistry


def build_permission_map(registry: ToolRegistry) -> dict[str, str]:
    """Export the trusted tool -> permission mapping from ToolRegistry (single source of truth).

    P4's ``SentinelPolicyEngine.TOOL_PERMISSIONS`` can align directly against this output.
    """
    return {
        spec["name"]: spec["required_permission"]
        for spec in registry.list_tools()
        if spec["required_permission"] is not None
    }


def build_resource_authorizer(
    task: Task,
    document: Document | None,
    document_repository: DocumentRepository | None = None,
) -> Callable[[ToolCall], bool]:
    """Build a strictly non-mutating resource authorizer for ``RuntimeGuard.execute_tool()``.

    Verifies task context, document identity, owner isolation, and optional live
    repository ownership without modifying the supplied ``ToolCall``.
    """

    def _authorize(call: ToolCall) -> bool:
        if call.task_id != task.id:
            return False

        raw_doc_id = call.arguments.get("document_id")
        if raw_doc_id is None:
            return True

        try:
            doc_id = raw_doc_id if isinstance(raw_doc_id, UUID) else UUID(str(raw_doc_id))
        except (ValueError, TypeError):
            return False

        if task.document_id is not None and doc_id != task.document_id:
            return False

        if document is None or document.id != doc_id:
            return False

        if document.owner_id != task.owner_id:
            return False

        if document_repository is not None:
            stored = document_repository.get(doc_id, owner_id=task.owner_id)
            if stored is None or stored.owner_id != task.owner_id:
                return False

        return True

    return _authorize
