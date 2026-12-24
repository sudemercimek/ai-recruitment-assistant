"""Persist candidate answer drafts and exact invitation expiry times.

Revision ID: 0003_candidate_interview_drafts
Revises: 0002_auth_sessions
"""
from datetime import date, datetime, time, timezone

from alembic import op
import sqlalchemy as sa

revision = "0003_candidate_interview_drafts"
down_revision = "0002_auth_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "interviews",
        sa.Column("draft_answers", sa.JSON(), nullable=True),
    )
    op.add_column(
        "invitations",
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )

    connection = op.get_bind()
    interviews = sa.table(
        "interviews",
        sa.column("id", sa.String(length=64)),
        sa.column("draft_answers", sa.JSON()),
    )
    connection.execute(
        sa.update(interviews).values(draft_answers=[])
    )

    invitations = sa.table(
        "invitations",
        sa.column("interview_id", sa.String(length=64)),
        sa.column("deadline", sa.Date()),
        sa.column("expires_at", sa.DateTime(timezone=True)),
    )
    rows = connection.execute(
        sa.select(invitations.c.interview_id, invitations.c.deadline)
    ).all()
    for interview_id, deadline in rows:
        if isinstance(deadline, str):
            deadline = date.fromisoformat(deadline)
        expires_at = datetime.combine(deadline, time.max, tzinfo=timezone.utc)
        connection.execute(
            sa.update(invitations)
            .where(invitations.c.interview_id == interview_id)
            .values(expires_at=expires_at)
        )

    with op.batch_alter_table("interviews") as batch_op:
        batch_op.alter_column(
            "draft_answers",
            existing_type=sa.JSON(),
            nullable=False,
        )
    with op.batch_alter_table("invitations") as batch_op:
        batch_op.alter_column(
            "expires_at",
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("invitations") as batch_op:
        batch_op.drop_column("expires_at")
    with op.batch_alter_table("interviews") as batch_op:
        batch_op.drop_column("draft_answers")
