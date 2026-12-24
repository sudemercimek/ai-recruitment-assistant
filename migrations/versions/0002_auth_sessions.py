"""Add usernames and revocable user sessions.

Revision ID: 0002_auth_sessions
Revises: 0001_initial
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_auth_sessions"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    duplicate_email = connection.execute(
        sa.text(
            "SELECT 1 FROM users "
            "GROUP BY lower(email) HAVING COUNT(*) > 1 LIMIT 1"
        )
    ).first()
    if duplicate_email is not None:
        raise RuntimeError(
            "Cannot migrate users: email addresses differ only by letter case."
        )

    op.add_column("users", sa.Column("username", sa.String(length=320), nullable=True))
    op.execute("UPDATE users SET username = lower(email) WHERE username IS NULL")
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column("username", nullable=False)
        batch_op.alter_column(
            "email", existing_type=sa.String(length=320), nullable=True
        )
        batch_op.create_unique_constraint("uq_users_username", ["username"])

    op.create_table(
        "user_sessions",
        sa.Column("token_hash", sa.String(length=64), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=64),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])

    op.execute(
        "INSERT INTO roles (name) VALUES ('admin'), ('hr') "
        "ON CONFLICT (name) DO NOTHING"
    )


def downgrade() -> None:
    op.drop_index("ix_user_sessions_user_id", table_name="user_sessions")
    op.drop_table("user_sessions")
    op.execute("UPDATE users SET email = username WHERE email IS NULL")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("uq_users_username", type_="unique")
        batch_op.alter_column(
            "email", existing_type=sa.String(length=320), nullable=False
        )
        batch_op.drop_column("username")
