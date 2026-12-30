"""Builds the API. Start it from the project root with:

uvicorn app.main:create_app --factory --app-dir backend --reload
"""

from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from app.api import admin, audit, dev_login, documents, health, me, metrics, tasks
from app.api.middleware import BodySizeLimitMiddleware, TraceIdMiddleware
from app.auth.tokens import TokenService
from app.core.config import Settings
from app.core.errors import add_error_handlers
from app.core.memory_repositories import (
    InMemoryAuditRepository,
    InMemoryChunkRepository,
    InMemoryDocumentRepository,
    InMemoryPeopleRepository,
    InMemoryTaskRepository,
    LocalFileStorage,
)
from app.core.repositories import Repositories
from app.data.postgres_repositories import (
    PostgresAuditRepository,
    PostgresChunkRepository,
    PostgresDocumentRepository,
    PostgresPeopleRepository,
    PostgresTaskRepository,
)
from app.database.engine import make_engine
from app.evaluation.output_evaluator import SentinelOutputEvaluator
from app.schemas.error import ErrorResponse
from app.services.ai import make_ai
from app.services.document_reader import DocumentReader
from app.services.file_answers import FileAnswers
from app.services.task_runner import TaskRunner

# The file limit plus a little room for the form data around the file.
MAX_BODY_BYTES = documents.MAX_FILE_BYTES + 64 * 1024


@asynccontextmanager
async def _lifespan(app: FastAPI):
    app.state.task_runner.clean_up()
    yield
    await run_in_threadpool(stop_background_work, app)


def stop_background_work(app: FastAPI) -> None:
    """Running tasks end at their next question to the AI, and say that they were interrupted."""
    app.state.ai.stopping.set()
    app.state.task_runner.stop()  # first, because tasks can wait for a file to be read
    app.state.document_reader.stop()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Sentinel AI", version="0.1.0", lifespan=_lifespan)

    app.state.settings = settings
    app.state.tokens = TokenService(settings)
    files = LocalFileStorage(settings.artifact_path)
    app.state.engine = engine = (
        make_engine(settings.database_url) if settings.database_url else None
    )
    if engine:
        app.state.repositories = Repositories(
            documents=PostgresDocumentRepository(engine),
            tasks=PostgresTaskRepository(engine),
            chunks=PostgresChunkRepository(engine),
            audit=PostgresAuditRepository(engine),
            people=PostgresPeopleRepository(engine),
            files=files,
        )
    else:
        audit_events = InMemoryAuditRepository()
        memory_tasks = InMemoryTaskRepository(audit_events)
        memory_chunks = InMemoryChunkRepository()
        app.state.repositories = Repositories(
            documents=InMemoryDocumentRepository(memory_tasks, memory_chunks, audit_events),
            tasks=memory_tasks,
            chunks=memory_chunks,
            audit=audit_events,
            people=InMemoryPeopleRepository(audit_events),
            files=files,
        )

    repositories = app.state.repositories
    app.state.ai = ai = make_ai(settings)
    app.state.document_reader = reader = DocumentReader(repositories, ai)
    app.state.task_runner = TaskRunner(
        repositories, FileAnswers(repositories, ai, reader), SentinelOutputEvaluator()
    )

    # The last one added runs first.
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=MAX_BODY_BYTES)
    add_error_handlers(app)

    api = APIRouter(
        prefix="/api/v1",
        responses={"4XX": {"model": ErrorResponse}, "5XX": {"model": ErrorResponse}},
    )
    api.include_router(health.router)
    api.include_router(documents.router)
    api.include_router(tasks.router)
    api.include_router(audit.router)
    api.include_router(metrics.router)
    api.include_router(admin.router)
    api.include_router(me.router)
    if settings.dev_auth_enabled:
        api.include_router(dev_login.router)
    app.include_router(api)

    app.add_middleware(TraceIdMiddleware)
    if settings.website_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.website_origin_list,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
            expose_headers=["X-Trace-Id"],
        )
    return app
