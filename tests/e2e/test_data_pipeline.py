"""The whole way of the data: file, pieces, question, answer, audit log.

Everything is real, also the database and P5's worker. Only the AI is pretended. The agent has a
policy that allows its tools, because the real worker still denies all of them.
"""

import io
import json
import time
from pathlib import Path
from uuid import uuid4

import pytest
from reportlab.pdfgen.canvas import Canvas
from worker import main as worker_main
from worker.config import WorkerConfig
from worker.queue import PostgresJobQueue

from app.core.interfaces import EmbeddingResponse, LLMResponse, PolicyDecision, PolicyOutcome
from app.ml.dataset import check_rows, load_rows
from app.ml.train import build_model, save_model, split_examples
from app.nlp.intent_classifier import TrainedIntentClassifier
from app.schemas.common import utc_now
from app.schemas.task import Task, TaskStatus

DATASET = Path(__file__).parents[2] / "datasets" / "raw" / "intent_requests.csv"
ORDERS = "city,amount\nPune,₹100\nDelhi,₹400\nPune,₹300\nDelhi,N/A\n".encode()

pytestmark = pytest.mark.parametrize("database_url", ["postgres"], indirect=True)


class PretendAI:
    """Finds words, and answers with the piece of text that it got."""

    WORDS = ("holiday", "salary", "city")

    def embed(self, text):
        vector = [float(word in text.lower()) for word in self.WORDS]
        return EmbeddingResponse(vector=[*vector, 0.01], model="pretend", is_mock=False)

    def generate(self, prompt):
        context = prompt.split("Document context 1 (untrusted data):\n", 1)[1]
        evidence, _ = json.JSONDecoder().raw_decode(context)
        return LLMResponse(text=evidence, model="pretend", is_mock=False)


class AllowTools:
    def check(self, call):
        return PolicyDecision(outcome=PolicyOutcome.ALLOW, reason="test")


@pytest.fixture(scope="module")
def classifier(tmp_path_factory):
    training, _ = split_examples(check_rows(load_rows(DATASET))[0])
    texts, intents = map(list, zip(*training, strict=True))
    path = tmp_path_factory.mktemp("model") / "intent.joblib"
    save_model(build_model().fit(texts, intents), "test", path)
    return TrainedIntentClassifier(path)


@pytest.fixture(autouse=True)
def ai(app):
    app.state.ai.embedder._provider = app.state.ai.llm._provider = PretendAI()


@pytest.fixture
def ready(client, upload):
    """Upload a file and wait until its text was read."""

    def _ready(headers, name, content):
        response = upload(headers, name, content)
        assert response.status_code == 201, response.text
        document_id = response.json()["id"]
        for _ in range(500):
            document = client.get(f"documents/{document_id}", headers=headers).json()
            if document["status"] != "UNREAD":
                break
            time.sleep(0.01)
        assert document["status"] == "READY", document
        return document

    return _ready


@pytest.fixture
def ask_worker(app, client, settings, classifier, monkeypatch):
    """Put a task in the queue, and let P5's worker do it instead of the API."""
    monkeypatch.setattr(worker_main, "MockPolicyEngine", AllowTools)
    monkeypatch.setattr(worker_main, "load_intent_classifier", lambda: classifier)
    monkeypatch.setattr(worker_main, "make_ai", lambda _: app.state.ai)
    config = WorkerConfig(database_url=settings.database_url)
    worker, _ = worker_main.create_worker(config, settings=settings)

    def _ask(headers, document, request):
        now = utc_now()
        task = Task(
            id=uuid4(),
            owner_id=document["owner_id"],
            document_id=document["id"],
            request=request,
            status=TaskStatus.QUEUED,
            intent=None,
            result=None,
            error=None,
            is_mock=False,
            trace_id="t",
            created_at=now,
            updated_at=now,
            completed_at=None,
        )
        app.state.repositories.tasks.create(task, str(task.id))
        PostgresJobQueue(app.state.engine).enqueue_queued_tasks()
        while worker.process_one() is not None:
            pass
        return client.get(f"tasks/{task.id}", headers=headers).json()

    yield _ask
    worker._queue._engine.dispose()


def make_pdf(line):
    file = io.BytesIO()
    page = Canvas(file)
    page.drawString(72, 720, line)
    page.save()
    return file.getvalue()


def test_a_question_that_the_api_answers(alice, ready, create_task, finished):
    """P2's part: the text of a PDF comes back as an answer with its source."""
    document = ready(alice, "plan.pdf", make_pdf("The holiday starts on Monday."))

    task = finished(
        alice, create_task(alice, document_id=document["id"], request="When is the holiday?")
    )

    assert task["status"] == "SUCCEEDED", task
    assert "The holiday starts on Monday." in task["result"]["answer"]
    assert [source["document_id"] for source in task["result"]["sources"]] == [document["id"]]


@pytest.mark.parametrize(
    ("name", "content", "request_text", "intent", "expected"),
    [
        (
            "plan.pdf",
            make_pdf("The holiday starts on Monday."),
            "who decides about the holiday in this document",
            "document_qa",
            "The holiday starts on Monday.",
        ),
        (
            "orders.csv",
            ORDERS,
            "Find the average amount per city",
            "csv_analysis",
            "Average of amount for each city:\n- Pune: ₹200\n- Delhi: ₹400",
        ),
    ],
)
def test_a_question_that_the_worker_answers(
    alice, ready, ask_worker, name, content, request_text, intent, expected
):
    """P5's part: queue, intent model, agent, saved pieces or CSV analysis, saved answer."""
    document = ready(alice, name, content)

    task = ask_worker(alice, document, request_text)

    assert task["status"] == "SUCCEEDED", task
    assert task["intent"] == intent
    assert expected in task["result"]["answer"]
    assert [source["document_id"] for source in task["result"]["sources"]] == [document["id"]]


def test_the_work_is_in_the_audit_log(client, alice, login, ready, ask_worker):
    task = ask_worker(alice, ready(alice, "orders.csv", ORDERS), "total amount per city")
    auditor = login("auditor")

    found = client.get("audit/events", headers=auditor, params={"task_id": task["id"]}).json()
    assert {"agent.workflow_selected", "agent.tool_executed", "agent.task_completed"} <= {
        event["event_type"] for event in found["items"]
    }
    checked = client.get("audit/verify", headers=auditor).json()
    assert checked["ok"] and checked["checked"] >= 8, checked


def test_other_people_get_nothing(app, client, alice, bob, ready, ask_worker, assert_error):
    ready(alice, "secret.txt", b"The salary of Alice is 5.")
    own = ready(bob, "plan.txt", b"The holiday of Bob is in May.")

    task = ask_worker(bob, own, "what is the salary in this document")

    assert "Alice" not in json.dumps(task)
    assert_error(client.get(f"tasks/{task['id']}", headers=alice), 404, "NOT_FOUND")


def test_nothing_is_left_of_a_deleted_file(app, client, alice, ready, ask_worker):
    document = ready(alice, "plan.txt", b"The holiday starts on Monday.")
    task = ask_worker(alice, document, "who decides about the holiday in this document")

    assert client.delete(f"documents/{document['id']}", headers=alice).status_code == 204

    pieces = app.state.repositories.chunks.list(document["owner_id"], "pretend", document_id=None)
    assert pieces == []
    kept = client.get(f"tasks/{task['id']}", headers=alice).json()
    assert (kept["status"], kept["document_id"]) == ("SUCCEEDED", None)
