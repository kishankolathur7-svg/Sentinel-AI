"""Task planning for the Sentinel-AI agent system.

Produces JSON-serializable execution plans without executing tools. The future
executor (implementing ``app.core.interfaces.AgentRunner``) is responsible for
converting each planned step into an ``app.core.interfaces.ToolCall`` and
checking it with ``app.core.interfaces.PolicyEngine`` before execution.
"""

import re
from typing import Any

from app.schemas.document import Document
from app.schemas.task import Task

_DOCUMENT_REQUIREMENT_PATTERN = re.compile(
    r"(?:\.(?:pdf|csv|txt)\b|\b(?:documents?|pdfs?|files?|csv|spreadsheets?|uploaded|attachments?)\b)",
    re.IGNORECASE,
)


class TaskPlanner:
    """Convert user requests into structured execution plans."""

    def plan(
        self,
        task: Task,
        document: Document | None = None,
    ) -> dict[str, Any]:
        if not isinstance(task, Task):
            raise TypeError("task must be a Task instance.")

        if document is not None and not isinstance(document, Document):
            raise TypeError("document must be a Document instance or None.")

        if not isinstance(task.request, str):
            raise ValueError("Task request must be a string.")

        if "\0" in task.request:
            raise ValueError("Task request cannot contain null characters.")

        request = task.request.strip()

        if not request:
            raise ValueError("Task request cannot be empty.")

        requires_document = task.document_id is not None or self._requires_document(request)

        if requires_document and document is None:
            raise ValueError("This task requires a document.")

        if document is not None:
            if document.owner_id != task.owner_id:
                raise ValueError("Supplied document does not belong to the task owner.")
            if task.document_id is not None and document.id != task.document_id:
                raise ValueError("Supplied document does not match task.document_id.")

        steps = self._build_steps(request, document)

        return {
            "task_id": str(task.id),
            "trace_id": task.trace_id,
            "request": request,
            "requires_document": requires_document,
            "document_id": str(document.id) if document is not None else None,
            "steps": steps,
            "total_steps": len(steps),
            "status": "planned",
        }

    @staticmethod
    def _requires_document(request: str) -> bool:
        return bool(_DOCUMENT_REQUIREMENT_PATTERN.search(request))

    @staticmethod
    def _build_steps(
        request: str,
        document: Document | None,
    ) -> list[dict[str, Any]]:
        steps: list[dict[str, Any]] = []

        def add_step(
            action: str,
            description: str,
            tool_name: str,
            arguments: dict[str, Any],
        ) -> None:
            step_id = len(steps) + 1
            depends_on = [step_id - 1] if steps else []
            steps.append(
                {
                    "step_id": step_id,
                    "action": action,
                    "description": description,
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "depends_on": depends_on,
                }
            )

        if document is not None:
            document_id = str(document.id)
            content_type = document.content_type.value
            add_step(
                action="validate_document",
                description="Validate the supplied document.",
                tool_name="document_validator",
                arguments={
                    "document_id": document_id,
                    "content_type": content_type,
                },
            )
            add_step(
                action="extract_content",
                description="Extract content from the document.",
                tool_name="document_extractor",
                arguments={
                    "document_id": document_id,
                    "content_type": content_type,
                },
            )

        process_arguments: dict[str, Any] = {"request": request}
        if document is not None:
            process_arguments["document_id"] = str(document.id)

        add_step(
            action="process_request",
            description=f"Process the user request: {request}",
            tool_name="task_processor",
            arguments=process_arguments,
        )
        add_step(
            action="validate_result",
            description="Validate the generated result.",
            tool_name="result_validator",
            arguments={},
        )

        return steps
