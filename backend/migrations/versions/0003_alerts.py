"""Daily alert emails."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE alerts (
            id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            alert_date  date NOT NULL,
            status      text NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending', 'sent', 'failed')),
            attempts    int NOT NULL DEFAULT 0,
            next_try_at timestamptz NOT NULL DEFAULT now(),
            sent_at     timestamptz,
            UNIQUE (user_id, alert_date)  -- at most one email a day
        );
        CREATE INDEX alerts_waiting_idx ON alerts (next_try_at) WHERE status = 'pending';

        CREATE TABLE alert_findings (
            alert_id   uuid NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
            finding_id uuid NOT NULL UNIQUE REFERENCES findings(id) ON DELETE CASCADE,
            PRIMARY KEY (alert_id, finding_id)
        );
    """)


def downgrade() -> None:
    op.execute("DROP TABLE alert_findings, alerts;")
