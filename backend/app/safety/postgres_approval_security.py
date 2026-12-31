"""PostgreSQL implementation of atomic approval consumption."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.safety.approval_security import ApprovalBinding


class PostgresApprovalConsumer:
    def __init__(self, engine: Engine):
        self._engine = engine

    def consume(
        self,
        approval_id: UUID,
        binding: ApprovalBinding,
        *,
        now: datetime,
    ) -> bool:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Timezone-aware timestamp required")

        statement = text("""
            UPDATE app.p4_execution_approvals
            SET consumed_at = CURRENT_TIMESTAMP
            WHERE id = :approval_id
              AND actor_id = :actor_id
              AND task_id = :task_id
              AND tool_name = :tool_name
              AND argument_hash = :argument_hash
              AND status = 'APPROVED'
              AND decided_by IS NOT NULL
              AND decided_by <> actor_id
              AND decided_at IS NOT NULL
              AND decided_at <= CURRENT_TIMESTAMP
              AND expires_at > CURRENT_TIMESTAMP
              AND consumed_at IS NULL
            RETURNING id
        """)

        with self._engine.begin() as connection:
            result = connection.execute(
                statement,
                {
                    "approval_id": approval_id,
                    "actor_id": binding.actor_id,
                    "task_id": binding.task_id,
                    "tool_name": binding.tool_name,
                    "argument_hash": binding.argument_hash,
                },
            )

            return result.scalar_one_or_none() is not None
