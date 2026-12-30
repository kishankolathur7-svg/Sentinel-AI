"""What the menu says about someone's own work."""

from app.schemas.common import Contract
from app.schemas.document import DocumentStatus
from app.schemas.task import TaskStatus


class MyCounts(Contract):
    # A status that nothing has is left out.
    tasks: dict[TaskStatus, int]
    documents: dict[DocumentStatus, int]
