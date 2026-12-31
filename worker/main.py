"""Executable entry point for the Sentinel-AI background worker.

Usage:
    python -m worker.main
"""

import logging
import sys
from threading import Event

from app.agents.executor import AgentRunnerConfig, SentinelAgentRunner
from app.core.config import Settings
from app.core.memory_repositories import LocalFileStorage
from app.core.mocks import MockPolicyEngine
from app.data.postgres_repositories import PostgresAuditRepository, PostgresChunkRepository
from app.database.engine import make_engine
from app.nlp.intent_classifier import ModelUnavailableError, TrainedIntentClassifier
from app.services.ai import make_ai
from worker.config import WorkerConfig
from worker.queue import PostgresCheckpointStore, PostgresJobQueue
from worker.runner import AgentWorker

logger = logging.getLogger("sentinel.worker")


def load_intent_classifier() -> TrainedIntentClassifier | None:
    """P3's trained model. Without it, the agent chooses workflows with its own rules."""
    try:
        classifier = TrainedIntentClassifier()
    except ModelUnavailableError as exc:
        logger.warning("Running without the intent model: %s", exc)
        return None
    logger.info("Intent model %s loaded.", classifier.version)
    return classifier


def create_worker(
    config: WorkerConfig,
    *,
    settings: Settings | None = None,
) -> tuple[AgentWorker, Event]:
    """Wire together PostgreSQL queue, checkpoints, P2 ``make_ai()``, and SentinelAgentRunner.

    Returns ``(worker, ai_stopping_event)`` so callers/shutdown handlers can stop
    in-flight AI provider requests cleanly.
    """
    if not config.database_url:
        raise ValueError("DATABASE_URL must be configured to run the worker process.")

    app_settings = settings if settings is not None else Settings()
    ai = make_ai(app_settings)

    engine = make_engine(config.database_url)
    queue = PostgresJobQueue(engine)
    checkpoint_store = PostgresCheckpointStore(engine)
    runner = SentinelAgentRunner(
        # Fail-safe default: deny tool calls until P4's RuntimeGuard/PolicyEngine is attached.
        policy_engine=MockPolicyEngine(),
        intent_classifier=load_intent_classifier(),
        llm=ai.llm,
        embedder=ai.embedder,
        chunk_repository=PostgresChunkRepository(engine),
        file_storage=LocalFileStorage(app_settings.artifact_path),  # the same folder as the API
        audit_repository=PostgresAuditRepository(engine),
        checkpoint_store=checkpoint_store,
        config=AgentRunnerConfig(
            max_steps=config.max_steps,
            deadline_seconds=config.execution_deadline_seconds,
            require_runtime_guard=(app_settings.app_env == "production"),
        ),
    )
    worker = AgentWorker(queue=queue, runner=runner, config=config)
    return worker, ai.stopping


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    config = WorkerConfig.from_env()
    worker, ai_stopping = create_worker(config)
    worker.install_signal_handlers()
    logging.getLogger("sentinel.worker").info(
        "Sentinel-AI worker started (concurrency=%d, poll=%.2fs, lease=%.1fs).",
        config.concurrency,
        config.poll_interval_seconds,
        config.lease_seconds,
    )
    try:
        worker.run_forever()
    finally:
        ai_stopping.set()
    logging.getLogger("sentinel.worker").info("Sentinel-AI worker stopped cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
