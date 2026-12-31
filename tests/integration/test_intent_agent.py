"""The real dataset, a real trained model and P5's agent together."""

import hashlib
from pathlib import Path
from uuid import uuid4

import pytest
from worker import main as worker_main

from app.agents import SentinelAgentRunner
from app.core.interfaces import PolicyDecision, PolicyOutcome
from app.ml.dataset import INTENTS, check_rows, load_rows
from app.ml.train import build_model, save_model, split_examples
from app.nlp.intent_classifier import (
    UNKNOWN_INTENT,
    ModelUnavailableError,
    TrainedIntentClassifier,
)
from app.schemas.common import utc_now
from app.schemas.document import ContentType, Document, DocumentStatus
from app.schemas.task import Task, TaskStatus
from app.workflows.selector import SUPPORTED_WORKFLOWS, WorkflowSelector

DATASET = Path(__file__).parents[2] / "datasets" / "raw" / "intent_requests.csv"
SALES = b"month,total\nJan,10\nFeb,30\n"


class AllowAllPolicy:
    def check(self, call):
        return PolicyDecision(outcome=PolicyOutcome.ALLOW, reason="allowed in test")


@pytest.fixture(scope="module")
def classifier(tmp_path_factory):
    training, _ = split_examples(check_rows(load_rows(DATASET))[0])
    texts, intents = map(list, zip(*training, strict=True))
    path = tmp_path_factory.mktemp("model") / "intent.joblib"
    save_model(build_model().fit(texts, intents), "test", path)
    return TrainedIntentClassifier(path)


@pytest.fixture
def csv_file():
    return Document(
        id=uuid4(),
        owner_id=uuid4(),
        filename="sales.csv",
        content_type=ContentType.CSV,
        size_bytes=len(SALES),
        sha256=hashlib.sha256(SALES).hexdigest(),
        status=DocumentStatus.READY,
        error=None,
        created_at=utc_now(),
    )


def make_task(request, document):
    now = utc_now()
    return Task(
        id=uuid4(),
        owner_id=document.owner_id,
        document_id=document.id,
        request=request,
        status=TaskStatus.QUEUED,
        intent=None,
        result=None,
        error=None,
        is_mock=True,
        trace_id="t",
        created_at=now,
        updated_at=now,
        completed_at=None,
    )


def test_every_intent_is_a_workflow_of_the_agent():
    assert set(INTENTS) <= SUPPORTED_WORKFLOWS


@pytest.mark.parametrize(
    ("request_text", "workflow"),
    [
        ("Give me the main points in short", "document_summarization"),
        ("who signed this contract", "document_qa"),
        ("find the average sales per month", "csv_analysis"),
        ("prepare a detailed report for my manager", "report_generation"),
    ],
)
def test_the_model_chooses_the_workflow(classifier, csv_file, request_text, workflow):
    chosen, prediction = WorkflowSelector(classifier).select(request_text, csv_file)

    assert chosen == workflow
    assert prediction.intent == workflow
    assert prediction.is_mock is False


def test_the_agent_uses_its_own_rules_when_the_model_is_not_sure(classifier, csv_file):
    chosen, prediction = WorkflowSelector(classifier).select("అమ్మకాలు చూపించు", csv_file)

    assert prediction.intent == UNKNOWN_INTENT
    assert chosen in SUPPORTED_WORKFLOWS - {"unsupported"}


def test_the_agent_finishes_a_task_with_the_model(classifier, csv_file):
    runner = SentinelAgentRunner(policy_engine=AllowAllPolicy(), intent_classifier=classifier)
    task = make_task("find the average sales per month", csv_file)

    outcome = runner.execute(task, csv_file, document_bytes=SALES)

    assert outcome["status"] == TaskStatus.SUCCEEDED.value
    assert outcome["intent"] == "csv_analysis"


def test_the_worker_loads_the_model(classifier, monkeypatch):
    monkeypatch.setattr(worker_main, "TrainedIntentClassifier", lambda: classifier)

    assert worker_main.load_intent_classifier() is classifier


def test_the_worker_still_starts_without_a_model(monkeypatch):
    def missing():
        raise ModelUnavailableError("no file")

    monkeypatch.setattr(worker_main, "TrainedIntentClassifier", missing)

    assert worker_main.load_intent_classifier() is None
