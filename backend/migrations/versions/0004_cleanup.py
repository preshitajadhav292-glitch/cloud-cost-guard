"""Cleanup with approval, the savings counter and the history that nobody can edit."""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE aws_connections
            ADD COLUMN cleanup_external_id text NOT NULL UNIQUE
                DEFAULT 'ccg-' || replace(gen_random_uuid()::text, '-', ''),
            ADD COLUMN cleanup_role_arn text,
            ADD COLUMN cleanup_status text NOT NULL DEFAULT 'off'
                CHECK (cleanup_status IN ('off', 'pending', 'active', 'failed')),
            ADD COLUMN cleanup_error text,
            ADD CHECK (cleanup_status = 'off' OR cleanup_role_arn IS NOT NULL);

        CREATE TYPE cleanup_action AS ENUM
            ('stop_instance', 'delete_volume', 'release_address', 'delete_snapshot');
        CREATE TYPE cleanup_status AS ENUM ('awaiting_approval', 'approved', 'running',
            'succeeded', 'failed', 'cancelled', 'expired');

        CREATE TABLE cleanups (
            id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            finding_id      uuid NOT NULL REFERENCES findings(id) ON DELETE CASCADE,
            requested_by    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            action          cleanup_action NOT NULL,
            status          cleanup_status NOT NULL DEFAULT 'awaiting_approval',
            created_at      timestamptz NOT NULL DEFAULT now(),
            expires_at      timestamptz NOT NULL DEFAULT now() + interval '15 minutes',
            approved_at     timestamptz,
            started_at      timestamptz,
            finished_at     timestamptz,
            aws_request_id  text,
            error           text,
            saved_usd_month numeric(12,4) CHECK (saved_usd_month >= 0),
            saving_ended_at timestamptz,
            -- Nothing can run without an approval, even if our code has a bug.
            CHECK (status NOT IN ('approved', 'running', 'succeeded') OR approved_at IS NOT NULL),
            CHECK (status <> 'succeeded'
                   OR (finished_at IS NOT NULL AND saved_usd_month IS NOT NULL))
        );
        CREATE UNIQUE INDEX cleanups_one_active_idx ON cleanups (finding_id)
            WHERE status IN ('awaiting_approval', 'approved', 'running');
        CREATE INDEX cleanups_queue_idx ON cleanups (approved_at) WHERE status = 'approved';
        CREATE INDEX cleanups_user_idx ON cleanups (requested_by);

        -- No foreign keys: the history stays when everything else is deleted.
        CREATE TABLE audit_log (
            id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            at         timestamptz NOT NULL DEFAULT now(),
            user_id    uuid,
            actor      text NOT NULL CHECK (actor IN ('user', 'system', 'admin')),
            event      text NOT NULL,
            subject_id uuid,
            details    jsonb NOT NULL DEFAULT '{}'
        );
        CREATE INDEX audit_log_user_idx ON audit_log (user_id, id DESC);

        CREATE FUNCTION audit_log_is_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_log is append-only';
        END $$;
        CREATE TRIGGER audit_log_no_change
            BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
            FOR EACH STATEMENT EXECUTE FUNCTION audit_log_is_append_only();

        -- Savings counter: the monthly saving, times the days it has lasted.
        CREATE VIEW user_savings AS
        SELECT c.requested_by AS user_id,
               count(*) AS cleanups,
               coalesce(sum(c.saved_usd_month) FILTER (WHERE c.saving_ended_at IS NULL), 0)
                   AS now_usd_month,
               sum(c.saved_usd_month / 30.0 * extract(
                       epoch FROM coalesce(c.saving_ended_at, now()) - c.finished_at) / 86400.0)
                   AS so_far_usd,
               bool_or(f.is_upper_bound) AS is_upper_bound
        FROM cleanups c JOIN findings f ON f.id = c.finding_id
        WHERE c.status = 'succeeded'
        GROUP BY c.requested_by;
    """)


def downgrade() -> None:
    op.execute("""
        DROP VIEW user_savings;
        DROP TABLE audit_log, cleanups;
        DROP FUNCTION audit_log_is_append_only;
        DROP TYPE cleanup_status, cleanup_action;
        ALTER TABLE aws_connections DROP COLUMN cleanup_external_id, DROP COLUMN cleanup_role_arn,
            DROP COLUMN cleanup_status, DROP COLUMN cleanup_error;
    """)
