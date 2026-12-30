"""Executable entry point for the Sentinel-AI background worker.

Usage:
    python -m worker.main
"""

import logging
import sys

from app.agents.executor import AgentRunnerConfig, SentinelAgentRunner
from app.core.mocks import MockPolicyEngine
from app.database.engine import make_engine
from app.nlp.intent_classifier import ModelUnavailableError, TrainedIntentClassifier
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


def create_worker(config: WorkerConfig) -> AgentWorker:
    """Wire together the PostgreSQL queue, checkpoint store, and SentinelAgentRunner."""
    if not config.database_url:
        raise ValueError("DATABASE_URL must be configured to run the worker process.")

    engine = make_engine(config.database_url)
    queue = PostgresJobQueue(engine)
    checkpoint_store = PostgresCheckpointStore(engine)
    runner = SentinelAgentRunner(
        # Fail-safe default: deny tool calls until P4 supplies a concrete PolicyEngine.
        policy_engine=MockPolicyEngine(),
        intent_classifier=load_intent_classifier(),
        checkpoint_store=checkpoint_store,
        config=AgentRunnerConfig(
            max_steps=config.max_steps,
            deadline_seconds=config.execution_deadline_seconds,
        ),
    )
    return AgentWorker(queue=queue, runner=runner, config=config)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    config = WorkerConfig.from_env()
    worker = create_worker(config)
    worker.install_signal_handlers()
    logging.getLogger("sentinel.worker").info(
        "Sentinel-AI worker started (concurrency=%d, poll=%.2fs, lease=%.1fs).",
        config.concurrency,
        config.poll_interval_seconds,
        config.lease_seconds,
    )
    worker.run_forever()
    logging.getLogger("sentinel.worker").info("Sentinel-AI worker stopped cleanly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
