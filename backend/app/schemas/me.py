"""What the menu and the dashboard say about someone's own work."""

from app.schemas.common import Contract
from app.schemas.document import DocumentStatus
from app.schemas.task import TaskStatus


class MyCounts(Contract):
    # A status that nothing has is left out.
    tasks: dict[TaskStatus, int]
    documents: dict[DocumentStatus, int]


class MyWeek(Contract):
    # Your own new tasks on each of the 7 days that start at `from`.
    tasks_per_day: list[int]
