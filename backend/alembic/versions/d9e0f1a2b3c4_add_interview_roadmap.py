"""add interview roadmap snapshot

Revision ID: d9e0f1a2b3c4
Revises: c8d9e0f1a2b3
Create Date: 2026-12-01 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d9e0f1a2b3c4"
down_revision: str | Sequence[str] | None = "c8d9e0f1a2b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Сохраняет снимок roadmap на момент завершения интервью."""
    op.add_column(
        "interview_sessions",
        sa.Column("roadmap_snapshot", postgresql.JSONB(), nullable=True),
    )
    op.add_column(
        "interview_sessions",
        sa.Column("roadmap_generated_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Удаляет снимок roadmap."""
    op.drop_column("interview_sessions", "roadmap_generated_at")
    op.drop_column("interview_sessions", "roadmap_snapshot")
