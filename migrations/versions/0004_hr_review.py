"""Store the HR score and notes separately from the AI evaluation.

Revision ID: 0004_hr_review
Revises: 0003_candidate_interview_drafts
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_hr_review"
down_revision = "0003_candidate_interview_drafts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("interviews", sa.Column("hr_score", sa.Integer(), nullable=True))
    op.add_column(
        "interviews", sa.Column("hr_notes", sa.Text(), nullable=False, server_default="")
    )


def downgrade() -> None:
    with op.batch_alter_table("interviews") as batch_op:
        batch_op.drop_column("hr_notes")
        batch_op.drop_column("hr_score")
