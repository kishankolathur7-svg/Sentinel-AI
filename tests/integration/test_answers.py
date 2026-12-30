"""From an uploaded file to an answer. The AI is pretended, everything else is real."""

import io
import json
from datetime import timedelta
from threading import Event
from uuid import UUID, uuid4

import pytest
from pypdf import PdfWriter
from reportlab.pdfgen.canvas import Canvas

from app.core.interfaces import EmbeddingResponse, LLMResponse
from app.main import stop_background_work
from app.reliability.exceptions import ServiceUnavailableError
from app.schemas.common import utc_now
from app.schemas.task import Task, TaskStatus


class FakeProvider:
    """Test provider that retrieves and returns document evidence."""

    WORDS = ("sales", "holiday", "secret")

    def __init__(self):
        self.broken = False
        self.embedded = []
        self.model = "fake-1"
        self.answer = None

    def embed(self, text):
        if self.broken:
            raise ServiceUnavailableError()
        self.embedded.append(text)
        vector = [float(word in text.lower()) for word in self.WORDS]
        return EmbeddingResponse(vector=[*vector, 0.01], model=self.model, is_mock=False)

    def generate(self, prompt):
        if self.broken:
            raise ServiceUnavailableError()
        if self.answer is not None:
            return LLMResponse(text=self.answer, model="fake-llm", is_mock=False)
        marker = "Document context 1 (untrusted data):\n"
        context = prompt.split(marker, 1)[1]
        evidence, _ = json.JSONDecoder().raw_decode(context)
        return LLMResponse(text=evidence, model="fake-llm", is_mock=False)


@pytest.fixture
def ai(app):
    provider = FakeProvider()
    app.state.ai.embedder._provider = provider
    app.state.ai.llm._provider = provider
    return provider


def make_pdf(text):
    file = io.BytesIO()
    page = Canvas(file)
    page.drawString(72, 720, text)
    page.save()
    return file.getvalue()


def locked_pdf():
    writer, file = PdfWriter(), io.BytesIO()
    writer.add_blank_page(100, 100)
    writer.encrypt("password", algorithm="RC4-128")
    writer.write(file)
    return file.getvalue()


def blank_pdf():
    writer, file = PdfWriter(), io.BytesIO()
    writer.add_blank_page(100, 100)
    writer.write(file)
    return file.getvalue()


def events(app, task):
    stop_background_work(app)  # so that the last event is saved
    found = app.state.repositories.audit.list_for_task(UUID(task["id"]))
    # The first two are saved together, so they can have the same time and any order.
    found[:2] = sorted(found[:2], key=lambda event: event.event_type)
    return [(event.event_type, event.actor_id is None) for event in found]


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("report.txt", b"The sales were 40 in May"),
        ("report.csv", b"what,month,total\nsales,May,40\n"),
        ("report.pdf", make_pdf("The sales were 40 in May")),
    ],
)
def test_a_task_is_answered_from_its_file(
    app, ai, alice, upload, create_task, finished, name, content
):
    document = upload(alice, name, content).json()
    task = finished(alice, create_task(alice, document_id=document["id"], request="Sales?"))
    assert task["status"] == "SUCCEEDED", task["error"]
    assert "May" in task["result"]["answer"]
    assert task["result"]["model"] == "fake-llm"
    [source] = task["result"]["sources"]
    assert (source["document_id"], source["filename"]) == (document["id"], name)
    assert events(app, task) == [
        ("safety.input_passed", False),
        ("task.created", False),
        ("task.started", True),
        ("safety.rag_passed", False),
        ("task.succeeded", True),
    ]


def test_the_pretend_ai_says_that_it_is_one(alice, upload, create_task, finished):
    task = finished(alice, create_task(alice, document_id=upload(alice).json()["id"]))
    assert task["is_mock"] is True
    assert task["status"] == "SUCCEEDED", task["error"]
    assert task["result"]["model"] == "mock"
    assert task["result"]["answer"].strip()


def test_nobody_gets_an_answer_from_the_files_of_someone_else(
    ai, alice, bob, upload, create_task, finished
):
    upload(bob, "bob.txt", b"The secret of Bob is 1234")
    # Bob's own question works, so his file has certainly been read by now.
    assert "1234" in read_all(finished, create_task, bob, "secret")

    alone = finished(alice, create_task(alice, key="1", request="What is the secret?"))
    assert alone["error"]["code"] == "NO_FILES"

    mine = upload(alice, "alice.txt", b"Holiday starts in July and has no secret").json()
    finished(alice, create_task(alice, key="2", document_id=mine["id"], request="holiday"))
    answer = finished(alice, create_task(alice, key="3", request="What is the secret?"))
    assert "1234" not in str(answer)
    assert [source["filename"] for source in answer["result"]["sources"]] == ["alice.txt"]


def read_all(finished, create_task, headers, request):
    for attempt in range(50):
        task = finished(headers, create_task(headers, key=f"try-{attempt}", request=request))
        if task["result"]:
            return task["result"]["answer"]
    raise AssertionError(task)


def test_a_task_uses_only_the_file_it_was_given(ai, alice, upload, create_task, finished):
    first = upload(alice, "first.txt", b"Sales were 1").json()
    second = upload(alice, "second.txt", b"Sales were 2").json()
    finished(alice, create_task(alice, key="1", document_id=first["id"], request="sales"))
    task = finished(alice, create_task(alice, key="2", document_id=second["id"], request="sales"))
    assert [source["filename"] for source in task["result"]["sources"]] == ["second.txt"]


@pytest.mark.parametrize(
    ("name", "content", "code"),
    [
        ("scan.pdf", blank_pdf(), "NO_TEXT_IN_FILE"),
        ("spaces.txt", b"   \n ", "NO_TEXT_IN_FILE"),
        ("broken.pdf", b"%PDF-1.7 broken", "FILE_UNREADABLE"),
        ("locked.pdf", locked_pdf(), "FILE_UNREADABLE"),
        ("old.txt", "caf\u00e9".encode("latin-1"), "FILE_UNREADABLE"),
    ],
)
def test_a_file_that_cannot_be_read_says_why(
    app, ai, alice, upload, create_task, finished, name, content, code
):
    response = upload(alice, name, content)
    assert response.status_code == 201  # the upload itself worked
    task = finished(alice, create_task(alice, document_id=response.json()["id"]))
    assert task["status"] == "FAILED"
    assert task["error"]["code"] == code
    assert task["error"]["trace_id"] == task["trace_id"]
    assert task["result"] is None
    assert events(app, task)[-1] == ("task.failed", True)


def test_a_csv_from_an_old_program_can_be_read(ai, alice, upload, create_task, finished):
    document = upload(alice, "old.csv", "shop,sales\ncaf\u00e9,1\n".encode("latin-1")).json()
    task = finished(alice, create_task(alice, document_id=document["id"], request="sales"))
    assert "caf\u00e9" in task["result"]["answer"]


def test_the_ai_never_sees_emails_and_phone_numbers_of_a_file(
    ai, alice, upload, create_task, finished
):
    text = b"Sales: ask priya@example.com or 98765 43210"
    document = upload(alice, "sales.txt", text).json()
    task = finished(alice, create_task(alice, document_id=document["id"], request="Sales?"))
    assert task["status"] == "SUCCEEDED", task["error"]
    assert "[REDACTED_EMAIL] or [REDACTED_PHONE_NUMBER]" in task["result"]["answer"]
    assert "priya" not in str(ai.embedded)
    assert "43210" not in str(ai.embedded)


def test_a_task_with_a_blocked_file_says_why(ai, alice, upload, create_task, finished):
    document = upload(alice, "cards.txt", b"sales card 4111 1111 1111 1111").json()
    task = finished(alice, create_task(alice, document_id=document["id"], request="Sales?"))
    assert (task["status"], task["error"]["code"]) == ("FAILED", "FILE_BLOCKED")
    assert "4111" not in str(ai.embedded)


def test_an_answer_with_private_data_is_not_shown(
    app, client, ai, login, alice, upload, create_task, finished
):
    ai.answer = "Ask priya@example.com"  # the AI only gets checked files, but it can invent one
    document = upload(alice, "sales.txt", b"Ask Priya about sales").json()
    task = finished(alice, create_task(alice, document_id=document["id"], request="Sales?"))
    assert (task["status"], task["result"]) == ("FAILED", None)
    assert (task["error"]["code"], task["error"]["retryable"]) == ("RAG_SAFETY_BLOCKED", False)
    assert "email" not in str(task)
    assert "output_sensitive" not in str(task)
    assert "priya" not in str(task)

    stop_background_work(app)  # so that the last event is saved
    answer = client.get("audit/events", headers=login("auditor"), params={"task_id": task["id"]})
    events = {event["event_type"]: event for event in answer.json()["items"]}
    assert set(events) == {
        "task.created",
        "safety.input_passed",
        "task.started",
        "safety.rag_blocked",
        "task.failed",
    }
    blocked = events["safety.rag_blocked"]
    assert blocked["details"] == {"stage": "output"}
    assert blocked["actor_id"] is not None
    assert "priya" not in answer.text


def test_ids_scores_and_file_names_are_not_taken_for_private_data(
    ai, alice, upload, create_task, finished
):
    document = upload(alice, "9876543210.txt", b"The sales start after the holiday").json()
    task = finished(alice, create_task(alice, document_id=document["id"], request="sales"))
    assert task["status"] == "SUCCEEDED", task["error"]
    [source] = task["result"]["sources"]
    assert source["filename"] == "9876543210.txt"
    assert len(str(source["score"])) > 15  # as long as a credit card number


def test_nothing_is_shown_when_the_safety_check_itself_fails(
    app, ai, alice, upload, create_task, finished
):
    app.state.task_runner._evaluator.evaluate = lambda task, output: 1 / 0
    task = finished(alice, create_task(alice, document_id=upload(alice).json()["id"]))
    assert (task["error"]["code"], task["result"]) == ("INTERNAL_ERROR", None)


def test_a_broken_ai_can_be_tried_again(ai, alice, upload, create_task, finished):
    ai.broken = True
    document_id = upload(alice, "report.txt", b"Sales were 40").json()["id"]
    task = finished(alice, create_task(alice, key="1", document_id=document_id, request="sales"))
    assert (task["error"]["code"], task["error"]["retryable"]) == ("AI_UNAVAILABLE", True)
    assert "HTTP 500" not in str(task)

    ai.broken = False
    again = finished(alice, create_task(alice, key="2", document_id=document_id, request="sales"))
    assert again["status"] == "SUCCEEDED"


def test_a_file_is_read_once_for_each_ai_model(ai, alice, upload, create_task, finished):
    document_id = upload(alice, "report.txt", b"Sales were 40").json()["id"]
    for key in ("1", "2"):
        finished(alice, create_task(alice, key=key, document_id=document_id, request="sales?"))
    assert ai.embedded.count("Sales were 40") == 1

    ai.model = "fake-2"
    task = finished(alice, create_task(alice, key="3", document_id=document_id, request="sales?"))
    assert task["status"] == "SUCCEEDED"
    assert ai.embedded.count("Sales were 40") == 2


def test_an_unknown_problem_does_not_leak_details(app, alice, upload, create_task, finished):
    app.state.repositories.files.read = lambda _: 1 / 0
    task = finished(alice, create_task(alice, document_id=upload(alice).json()["id"]))
    assert task["error"]["code"] == "INTERNAL_ERROR"
    assert "zero" not in str(task)


def test_an_upload_does_not_wait_for_the_ai(ai, alice, upload, create_task, finished):
    go_on = Event()
    embed = ai.embed
    ai.embed = lambda text: go_on.wait(10) and embed(text)
    document_id = upload(alice, "report.txt", b"Sales were 40").json()["id"]
    response = create_task(alice, document_id=document_id, request="sales")
    assert response.json()["completed_at"] is None
    go_on.set()
    assert finished(alice, response)["status"] == "SUCCEEDED"


def test_stopping_the_server_ends_a_task_with_a_reason(app, client, ai, alice, upload, create_task):
    started, go_on = Event(), Event()
    embed = ai.embed

    def slow_embed(text):
        started.set()
        go_on.wait(10)
        return embed(text)

    document_id = upload(alice, "report.txt", b"Sales were 40").json()["id"]
    ai.embed = slow_embed
    task_id = create_task(alice, document_id=document_id, request="sales").json()["id"]
    assert started.wait(10)
    app.state.ai.stopping.set()
    go_on.set()
    stop_background_work(app)
    task = client.get(f"tasks/{task_id}", headers=alice).json()
    assert (task["status"], task["error"]["code"]) == ("FAILED", "INTERRUPTED")


@pytest.mark.parametrize("status", [TaskStatus.QUEUED, TaskStatus.RUNNING])
def test_tasks_of_a_server_that_crashed_are_ended(app, status):
    tasks, owner_id = app.state.repositories.tasks, uuid4()

    def saved(age, status):
        then = utc_now() - age
        task = Task(
            id=uuid4(),
            owner_id=owner_id,
            document_id=None,
            request="hello",
            status=status,
            intent=None,
            result=None,
            error=None,
            is_mock=True,
            trace_id="t",
            created_at=then,
            updated_at=then,
            completed_at=None,
        )
        tasks.create(task, str(task.id))
        return task.id

    old = saved(timedelta(hours=2), status)
    recent = saved(timedelta(minutes=5), status)
    done = saved(timedelta(hours=2), TaskStatus.SUCCEEDED)
    app.state.task_runner.clean_up()
    stop_background_work(app)
    assert tasks.get(old, owner_id).error.code == "INTERRUPTED"
    assert tasks.get(recent, owner_id).status == status
    assert tasks.get(done, owner_id).status == TaskStatus.SUCCEEDED


@pytest.fixture
def upload_unread(app, monkeypatch, upload):
    """Upload a file that nobody has read yet when the next task starts."""

    def run(*args):
        with monkeypatch.context() as patch:
            patch.setattr(app.state.document_reader, "read", lambda *_: None)
            return upload(*args)

    return run


def test_a_task_waits_for_files_that_are_not_read_yet(
    ai, alice, upload_unread, create_task, finished
):
    upload_unread(alice, "lease.txt", b"The lease ends in May.")
    assert finished(alice, create_task(alice))["status"] == "SUCCEEDED"


def test_a_blocked_file_does_not_stop_a_question_about_the_others(
    ai, alice, upload_unread, create_task, finished
):
    upload_unread(alice, "lease.txt", b"The lease ends in May.")
    upload_unread(alice, "secret.txt", b"My card is 4111 1111 1111 1111")
    task = finished(alice, create_task(alice))
    assert (task["status"], task["error"]) == ("SUCCEEDED", None)
    assert [source["filename"] for source in task["result"]["sources"]] == ["lease.txt"]


def test_a_question_without_a_file_can_be_tried_again_when_the_ai_is_down(
    ai, alice, upload_unread, create_task, finished, monkeypatch
):
    upload_unread(alice, "lease.txt", b"The lease ends in May.")
    monkeypatch.setattr(ai, "embed", lambda text: 1 / 0)
    assert finished(alice, create_task(alice))["error"]["code"] == "AI_UNAVAILABLE"
