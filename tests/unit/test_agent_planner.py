import json
from uuid import uuid4

import pytest

from app.agents.planner import TaskPlanner
from app.core.interfaces import ToolCall
from app.schemas.common import utc_now
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.task import Task, TaskStatus


def make_task(**changes) -> Task:
    now = utc_now()
    fields = {
        "id": uuid4(),
        "owner_id": uuid4(),
        "document_id": None,
        "request": "Explain how retrieval-augmented generation works",
        "status": TaskStatus.QUEUED,
        "intent": None,
        "result": None,
        "error": None,
        "is_mock": True,
        "trace_id": "trace-planner-001",
        "created_at": now,
        "updated_at": now,
        "completed_at": None,
    }
    return Task(**(fields | changes))


def make_document(owner_id, **changes) -> Document:
    fields = {
        "id": uuid4(),
        "owner_id": owner_id,
        "filename": "report.pdf",
        "content_type": ContentType.PDF,
        "size_bytes": 1024,
        "sha256": "a" * 64,
        "status": DocumentStatus.READY,
        "error": None,
        "created_at": utc_now(),
    }
    return Document(**(fields | changes))


def test_simple_task_planning():
    planner = TaskPlanner()
    task = make_task(request="Explain how AI agents plan tasks")

    plan = planner.plan(task)

    assert plan["task_id"] == str(task.id)
    assert plan["trace_id"] == task.trace_id
    assert plan["request"] == "Explain how AI agents plan tasks"
    assert plan["requires_document"] is False
    assert plan["document_id"] is None
    assert plan["status"] == "planned"
    assert plan["total_steps"] == 2
    assert [step["action"] for step in plan["steps"]] == [
        "process_request",
        "validate_result",
    ]
    assert plan["steps"][0]["arguments"] == {"request": "Explain how AI agents plan tasks"}
    assert plan["steps"][1]["arguments"] == {}


def test_document_based_task_planning():
    planner = TaskPlanner()
    owner_id = uuid4()
    document = make_document(owner_id, filename="sales.csv", content_type=ContentType.CSV)
    task = make_task(
        owner_id=owner_id,
        document_id=document.id,
        request="Summarize the uploaded CSV file",
    )

    plan = planner.plan(task, document)

    assert plan["task_id"] == str(task.id)
    assert plan["trace_id"] == task.trace_id
    assert plan["requires_document"] is True
    assert plan["document_id"] == str(document.id)
    assert plan["total_steps"] == 4
    assert plan["status"] == "planned"
    assert [step["action"] for step in plan["steps"]] == [
        "validate_document",
        "extract_content",
        "process_request",
        "validate_result",
    ]
    assert plan["steps"][0]["arguments"] == {
        "document_id": str(document.id),
        "content_type": ContentType.CSV.value,
    }
    assert plan["steps"][1]["arguments"] == {
        "document_id": str(document.id),
        "content_type": ContentType.CSV.value,
    }
    assert plan["steps"][2]["arguments"] == {
        "request": "Summarize the uploaded CSV file",
        "document_id": str(document.id),
    }


def test_document_planning_when_task_references_document_id_without_keyword():
    planner = TaskPlanner()
    owner_id = uuid4()
    document = make_document(owner_id)
    task = make_task(
        owner_id=owner_id,
        document_id=document.id,
        request="Summarize Q1 performance trends",
    )

    plan = planner.plan(task, document)

    assert plan["requires_document"] is True
    assert plan["document_id"] == str(document.id)
    assert plan["total_steps"] == 4


def test_document_planning_with_supplied_document_and_no_keyword():
    planner = TaskPlanner()
    owner_id = uuid4()
    document = make_document(owner_id)
    task = make_task(owner_id=owner_id, document_id=None, request="Summarize this")

    plan = planner.plan(task, document)

    assert plan["requires_document"] is False
    assert plan["document_id"] == str(document.id)
    assert plan["total_steps"] == 4


@pytest.mark.parametrize(
    "request_text",
    [
        "Summarize this document",
        "Extract text from the PDF",
        "Analyze the uploaded file",
        "Read report_2026.pdf",
        "Parse sales_data.csv",
        "Review notes.txt",
        "Inspect the spreadsheet",
        "Check my attachment",
    ],
)
def test_missing_document_raises_for_document_request(request_text):
    planner = TaskPlanner()
    task = make_task(request=request_text)

    with pytest.raises(ValueError, match="This task requires a document."):
        planner.plan(task)


def test_missing_document_raises_when_task_has_document_id():
    planner = TaskPlanner()
    task = make_task(document_id=uuid4(), request="Summarize Q1 performance trends")

    with pytest.raises(ValueError, match="This task requires a document."):
        planner.plan(task)


@pytest.mark.parametrize(
    "request_text",
    [
        "Update my profile",
        "Recommend a documentary",
        "Summarize the latest company policies",
    ],
)
def test_keyword_detection_avoids_substring_false_positives(request_text):
    planner = TaskPlanner()
    task = make_task(request=request_text)

    plan = planner.plan(task)

    assert plan["requires_document"] is False
    assert plan["total_steps"] == 2


@pytest.mark.parametrize("request_text", ["", "   ", "\n\t"])
def test_empty_request_validation(request_text):
    planner = TaskPlanner()
    now = utc_now()
    task = Task.model_construct(
        id=uuid4(),
        owner_id=uuid4(),
        document_id=None,
        request=request_text,
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="trace-empty",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )

    with pytest.raises(ValueError, match="Task request cannot be empty."):
        planner.plan(task)


def test_null_character_in_request_rejected():
    planner = TaskPlanner()
    now = utc_now()
    task = Task.model_construct(
        id=uuid4(),
        owner_id=uuid4(),
        document_id=None,
        request="Read\x00data",
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="trace-null",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )

    with pytest.raises(ValueError, match="null characters"):
        planner.plan(task)


def test_step_ordering_and_dependencies():
    planner = TaskPlanner()
    owner_id = uuid4()
    document = make_document(owner_id)
    doc_task = make_task(
        owner_id=owner_id,
        document_id=document.id,
        request="Analyze this PDF document",
    )
    simple_task = make_task(request="List three risks of prompt injection")

    doc_plan = planner.plan(doc_task, document)
    simple_plan = planner.plan(simple_task)

    assert [step["action"] for step in doc_plan["steps"]] == [
        "validate_document",
        "extract_content",
        "process_request",
        "validate_result",
    ]
    assert [step["depends_on"] for step in doc_plan["steps"]] == [[], [1], [2], [3]]

    assert [step["action"] for step in simple_plan["steps"]] == [
        "process_request",
        "validate_result",
    ]
    assert [step["depends_on"] for step in simple_plan["steps"]] == [[], [1]]


def test_sequential_step_ids():
    planner = TaskPlanner()
    owner_id = uuid4()
    document = make_document(owner_id)
    doc_task = make_task(
        owner_id=owner_id,
        document_id=document.id,
        request="Summarize the attached document",
    )
    simple_task = make_task(request="Draft a status update")

    for plan in (planner.plan(simple_task), planner.plan(doc_task, document)):
        step_ids = [step["step_id"] for step in plan["steps"]]
        assert step_ids == list(range(1, plan["total_steps"] + 1))


def test_plan_is_json_serializable():
    planner = TaskPlanner()
    owner_id = uuid4()
    document = make_document(owner_id)
    doc_task = make_task(
        owner_id=owner_id,
        document_id=document.id,
        request="Summarize this PDF document",
    )
    simple_task = make_task(request="Explain zero-trust architecture")

    for plan in (planner.plan(simple_task), planner.plan(doc_task, document)):
        serialized = json.dumps(plan)
        assert json.loads(serialized) == plan


def test_steps_map_to_tool_call_contract():
    planner = TaskPlanner()
    owner_id = uuid4()
    document = make_document(owner_id)
    task = make_task(
        owner_id=owner_id,
        document_id=document.id,
        request="Analyze this PDF document",
    )

    plan = planner.plan(task, document)

    calls = [
        ToolCall(
            task_id=task.id,
            tool_name=step["tool_name"],
            arguments=step["arguments"],
        )
        for step in plan["steps"]
    ]
    assert len(calls) == plan["total_steps"]
    assert all(call.task_id == task.id for call in calls)


@pytest.mark.parametrize("invalid_task", [None, "not a task", {"request": "hi"}])
def test_invalid_task_input_raises_type_error(invalid_task):
    planner = TaskPlanner()

    with pytest.raises(TypeError, match="Task instance"):
        planner.plan(invalid_task)


@pytest.mark.parametrize("invalid_document", ["doc.pdf", 123, {"id": "1"}])
def test_invalid_document_input_raises_type_error(invalid_document):
    planner = TaskPlanner()
    task = make_task(request="Explain Python dataclasses")

    with pytest.raises(TypeError, match="Document instance"):
        planner.plan(task, invalid_document)


def test_non_string_task_request_raises_value_error():
    planner = TaskPlanner()
    now = utc_now()
    task = Task.model_construct(
        id=uuid4(),
        owner_id=uuid4(),
        document_id=None,
        request=123,
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="trace-non-string",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )

    with pytest.raises(ValueError, match="must be a string"):
        planner.plan(task)


def test_mismatched_document_id_raises_value_error():
    planner = TaskPlanner()
    owner_id = uuid4()
    document = make_document(owner_id)
    task = make_task(
        owner_id=owner_id,
        document_id=uuid4(),
        request="Summarize the document",
    )

    with pytest.raises(ValueError, match="does not match task.document_id"):
        planner.plan(task, document)


def test_mismatched_document_owner_raises_value_error():
    planner = TaskPlanner()
    task = make_task(owner_id=uuid4(), request="Summarize the document")
    other_owner_document = make_document(owner_id=uuid4())

    with pytest.raises(ValueError, match="does not belong to the task owner"):
        planner.plan(task, other_owner_document)


def test_request_whitespace_is_trimmed_in_plan():
    planner = TaskPlanner()
    now = utc_now()
    task = Task.model_construct(
        id=uuid4(),
        owner_id=uuid4(),
        document_id=None,
        request="  Explain RAG  ",
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="trace-trim",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )

    plan = planner.plan(task)

    assert plan["request"] == "Explain RAG"
    assert plan["steps"][0]["arguments"] == {"request": "Explain RAG"}


def test_plan_accepts_positional_and_keyword_arguments():
    planner = TaskPlanner()
    owner_id = uuid4()
    document = make_document(owner_id)
    task = make_task(
        owner_id=owner_id,
        document_id=document.id,
        request="Analyze this PDF document",
    )

    assert planner.plan(task, document) == planner.plan(task=task, document=document)
