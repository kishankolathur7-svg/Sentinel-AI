"""Hands each route the storage and services it needs, chosen once in `create_app()`."""

from typing import Annotated

from fastapi import Depends, Request

from app.core.repositories import Repositories
from app.services.ai import AI
from app.services.document_reader import DocumentReader
from app.services.task_runner import TaskRunner


def get_repositories(request: Request) -> Repositories:
    return request.app.state.repositories


def get_trace_id(request: Request) -> str:
    return request.state.trace_id


def get_ai(request: Request) -> AI:
    return request.app.state.ai


def get_document_reader(request: Request) -> DocumentReader:
    return request.app.state.document_reader


def get_task_runner(request: Request) -> TaskRunner:
    return request.app.state.task_runner


Repos = Annotated[Repositories, Depends(get_repositories)]
TraceId = Annotated[str, Depends(get_trace_id)]
CurrentAI = Annotated[AI, Depends(get_ai)]
Reader = Annotated[DocumentReader, Depends(get_document_reader)]
Runner = Annotated[TaskRunner, Depends(get_task_runner)]
