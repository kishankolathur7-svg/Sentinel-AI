"""Server-owned permission resolution for agent tools."""

from types import MappingProxyType

from app.safety.permission_checker import Permission

TOOL_PERMISSION_MAP = MappingProxyType(
    {
        "read_data": Permission.READ_DATA,
        "generate_report": Permission.GENERATE_REPORT,
        "document_validator": Permission.READ_DATA,
        "document_extractor": Permission.READ_DATA,
        "csv_analyzer": Permission.READ_DATA,
        "result_validator": Permission.READ_DATA,
        "report_generator": Permission.GENERATE_REPORT,
    }
)

WORKFLOW_PERMISSION_MAP = MappingProxyType(
    {
        "document_qa": Permission.READ_DATA,
        "document_summarization": Permission.READ_DATA,
        "csv_analysis": Permission.READ_DATA,
        "report_generation": Permission.GENERATE_REPORT,
    }
)


def resolve_tool_permission(
    tool_name: str,
    *,
    workflow: str | None = None,
) -> Permission | None:
    if tool_name == "task_processor":
        return WORKFLOW_PERMISSION_MAP.get(workflow)

    return TOOL_PERMISSION_MAP.get(tool_name)
