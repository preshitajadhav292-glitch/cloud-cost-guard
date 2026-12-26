"""Counts the emails we send, because Gmail blocks an account that sends too many."""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE email_hours (
            hour timestamptz PRIMARY KEY,
            sent integer     NOT NULL CHECK (sent > 0)
        );
    """)


def downgrade() -> None:
    op.execute("DROP TABLE email_hours;")
