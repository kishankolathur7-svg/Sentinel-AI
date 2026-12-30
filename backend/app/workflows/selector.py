"""Intent classification integration and deterministic workflow selection."""

import re

from app.core.interfaces import IntentClassifier, IntentPrediction
from app.schemas.document import ContentType, Document

SUPPORTED_WORKFLOWS = frozenset(
    {
        "document_qa",
        "document_summarization",
        "csv_analysis",
        "report_generation",
        "general_task",
        "unsupported",
    }
)

_INTENT_TO_WORKFLOW: dict[str, str] = {
    "document_qa": "document_qa",
    "qa": "document_qa",
    "question_answering": "document_qa",
    "summarize": "document_summarization",
    "summarization": "document_summarization",
    "document_summarization": "document_summarization",
    "csv_analysis": "csv_analysis",
    "analyze_csv": "csv_analysis",
    "data_analysis": "csv_analysis",
    "report_generation": "report_generation",
    "generate_report": "report_generation",
    "report": "report_generation",
    "general": "general_task",
    "general_task": "general_task",
    "unsupported": "unsupported",
}

_UNSUPPORTED_PATTERN = re.compile(
    r"\b(?:delete\s+(?:database|all\s+users|tables?)|drop\s+table|send\s+(?:an\s+)?email|"
    r"transfer\s+(?:money|funds)|execute\s+shell|run\s+bash|rm\s+-rf|hack|bypass\s+auth)\b",
    re.IGNORECASE,
)
_REPORT_PATTERN = re.compile(r"\b(?:report|briefing|executive\s+summary)\b", re.IGNORECASE)
_SUMMARY_PATTERN = re.compile(
    r"\b(?:summar(?:ize|ise|y)|tldr|tl;dr|key\s+points?)\b", re.IGNORECASE
)
_CSV_PATTERN = re.compile(
    r"\b(?:csv|spreadsheet|columns?|rows?|average|mean|sum|total|stats?|statistics?)\b",
    re.IGNORECASE,
)
_QA_PATTERN = re.compile(
    r"(?:\?|\b(?:what|who|when|where|why|how|which|find|lookup|answer|ask)\b)",
    re.IGNORECASE,
)


class WorkflowSelector:
    """Select the appropriate workflow using P3's IntentClassifier and safe heuristics."""

    def __init__(
        self,
        intent_classifier: IntentClassifier | None = None,
        *,
        min_confidence: float = 0.5,
    ) -> None:
        self._classifier = intent_classifier
        self._min_confidence = min_confidence

    def select(
        self,
        request: str,
        document: Document | None = None,
    ) -> tuple[str, IntentPrediction | None]:
        """Return ``(workflow_name, intent_prediction)`` for a task request."""
        if _UNSUPPORTED_PATTERN.search(request):
            prediction = IntentPrediction(
                intent="unsupported",
                confidence=1.0,
                is_mock=False,
            )
            return "unsupported", prediction

        prediction: IntentPrediction | None = None
        if self._classifier is not None:
            candidate = self._classifier.classify(request)
            prediction = candidate
            mapped = _INTENT_TO_WORKFLOW.get(candidate.intent.lower())
            if (
                not candidate.is_mock
                and candidate.confidence >= self._min_confidence
                and mapped is not None
            ):
                if mapped == "csv_analysis" and (
                    document is None or document.content_type != ContentType.CSV
                ):
                    return "unsupported", prediction
                return mapped, prediction

        workflow = self._select_by_rules(request, document)
        if prediction is None:
            prediction = IntentPrediction(
                intent=workflow,
                confidence=0.8 if workflow != "general_task" else 0.6,
                is_mock=True,
            )
        return workflow, prediction

    @staticmethod
    def _select_by_rules(request: str, document: Document | None) -> str:
        if document is not None and document.content_type == ContentType.CSV:
            if _REPORT_PATTERN.search(request):
                return "report_generation"
            if _CSV_PATTERN.search(request) or not _QA_PATTERN.search(request):
                return "csv_analysis"

        if _REPORT_PATTERN.search(request):
            return "report_generation"

        if _SUMMARY_PATTERN.search(request) and document is not None:
            return "document_summarization"

        if document is not None and _QA_PATTERN.search(request):
            return "document_qa"

        if document is not None:
            return "document_summarization"

        return "general_task"
