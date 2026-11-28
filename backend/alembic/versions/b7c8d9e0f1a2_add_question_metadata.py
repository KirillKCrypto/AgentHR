"""add question metadata

Revision ID: b7c8d9e0f1a2
Revises: a6b7c8d9e0f1
Create Date: 2026-11-28 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7c8d9e0f1a2"
down_revision: str | Sequence[str] | None = "a6b7c8d9e0f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Добавляет тип вопроса, компетенцию и ключ принципа."""
    op.add_column(
        "questions",
        sa.Column(
            "question_type",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'theory'"),
        ),
    )
    op.add_column(
        "questions",
        sa.Column(
            "competency",
            sa.String(200),
            nullable=False,
            server_default=sa.text("''"),
        ),
    )
    op.add_column("questions", sa.Column("principle_key", sa.String(64), nullable=True))

    connection = op.get_bind()
    connection.execute(
        sa.text(
            """
            UPDATE questions AS question
            SET competency = topic.key
            FROM topics AS topic
            WHERE topic.id = question.topic_id AND question.competency = ''
            """
        )
    )
    connection.execute(
        sa.text(
            "UPDATE questions SET principle_key = fingerprint "
            "WHERE principle_key IS NULL"
        )
    )

    op.create_index("ix_questions_principle_key", "questions", ["principle_key"])
    op.create_index(
        "ix_questions_topic_type",
        "questions",
        ["topic_id", "question_type"],
    )


def downgrade() -> None:
    """Удаляет метаданные вопроса."""
    op.drop_index("ix_questions_topic_type", table_name="questions")
    op.drop_index("ix_questions_principle_key", table_name="questions")
    op.drop_column("questions", "principle_key")
    op.drop_column("questions", "competency")
    op.drop_column("questions", "question_type")
