"""Builds the API. Start it from the project root with:

uvicorn app.main:create_app --factory --app-dir backend --reload
"""

from fastapi import APIRouter, FastAPI

from app.api import audit, dev_login, documents, health, metrics, tasks
from app.api.dependencies import Repositories
from app.api.middleware import BodySizeLimitMiddleware, TraceIdMiddleware
from app.auth.tokens import TokenService
from app.core.config import Settings
from app.core.errors import add_error_handlers
from app.core.memory_repositories import (
    InMemoryAuditRepository,
    InMemoryDocumentRepository,
    InMemoryTaskRepository,
    LocalFileStorage,
)
from app.data.postgres_repositories import (
    PostgresAuditRepository,
    PostgresDocumentRepository,
    PostgresTaskRepository,
)
from app.database.engine import make_engine
from app.schemas.error import ErrorResponse

# The file limit plus a little room for the form data around the file.
MAX_BODY_BYTES = documents.MAX_FILE_BYTES + 64 * 1024


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Sentinel AI", version="0.1.0")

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
            audit=PostgresAuditRepository(engine),
            files=files,
        )
    else:
        app.state.repositories = Repositories(
            documents=InMemoryDocumentRepository(),
            tasks=InMemoryTaskRepository(),
            audit=InMemoryAuditRepository(),
            files=files,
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
    if settings.dev_auth_enabled:
        api.include_router(dev_login.router)
    app.include_router(api)

    app.add_middleware(TraceIdMiddleware)
    return app
