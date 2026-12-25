"""AWS connections, scans, findings, prices and exchange rates."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("""
        CREATE TYPE connection_status AS ENUM ('pending', 'active', 'failed', 'disconnected');
        CREATE TYPE scan_status AS ENUM ('queued', 'running', 'succeeded', 'partial', 'failed');
        CREATE TYPE waste_rule AS ENUM
            ('idle_ec2', 'unattached_ebs', 'unused_eip', 'old_snapshot', 'oversized_ec2');
        CREATE TYPE finding_status AS ENUM ('open', 'dismissed', 'resolved', 'cleaned');

        CREATE TABLE aws_connections (
            id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id        uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            aws_account_id text CHECK (aws_account_id ~ '^[0-9]{12}$'),
            external_id    text NOT NULL UNIQUE,
            scan_role_arn  text,
            status         connection_status NOT NULL DEFAULT 'pending',
            last_error     text,
            created_at     timestamptz NOT NULL DEFAULT now(),
            CHECK (status <> 'active' OR (scan_role_arn IS NOT NULL AND aws_account_id IS NOT NULL))
        );
        CREATE INDEX aws_connections_user_idx ON aws_connections (user_id);
        CREATE UNIQUE INDEX aws_connections_live_account_idx
            ON aws_connections (user_id, aws_account_id) WHERE status <> 'disconnected';

        CREATE TABLE fx_rates (
            rate_date  date PRIMARY KEY,
            usd_to_inr numeric(10,4) NOT NULL CHECK (usd_to_inr > 0),
            source     text NOT NULL
        );
        -- A real starting rate, used until the first scan fetches a newer one.
        INSERT INTO fx_rates VALUES ('2026-12-24', 92.89, 'frankfurter.dev');

        CREATE TABLE price_cache (
            region     text NOT NULL,
            item       text NOT NULL,
            usd        numeric(14,8) NOT NULL CHECK (usd >= 0),
            fetched_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (region, item)
        );

        CREATE TABLE scans (
            id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            connection_id uuid NOT NULL REFERENCES aws_connections(id) ON DELETE CASCADE,
            trigger       text NOT NULL CHECK (trigger IN ('daily', 'manual', 'first')),
            status        scan_status NOT NULL DEFAULT 'queued',
            attempts      int NOT NULL DEFAULT 0,
            queued_at     timestamptz NOT NULL DEFAULT now(),
            started_at    timestamptz,
            finished_at   timestamptz,
            region_errors jsonb NOT NULL DEFAULT '{}'
        );
        CREATE INDEX scans_queue_idx ON scans (queued_at) WHERE status = 'queued';
        CREATE INDEX scans_connection_idx ON scans (connection_id, queued_at DESC);
        CREATE UNIQUE INDEX scans_one_active_idx
            ON scans (connection_id) WHERE status IN ('queued', 'running');

        CREATE TABLE findings (
            id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            connection_id    uuid NOT NULL REFERENCES aws_connections(id) ON DELETE CASCADE,
            rule             waste_rule NOT NULL,
            region           text NOT NULL,
            resource_id      text NOT NULL,
            resource_name    text,
            monthly_cost_usd numeric(12,4) NOT NULL CHECK (monthly_cost_usd >= 0),
            is_upper_bound   boolean NOT NULL DEFAULT false,
            evidence         jsonb NOT NULL,
            status           finding_status NOT NULL DEFAULT 'open',
            first_seen_at    timestamptz NOT NULL DEFAULT now(),
            last_seen_at     timestamptz NOT NULL DEFAULT now(),
            closed_at        timestamptz,
            CHECK ((status IN ('resolved', 'cleaned')) = (closed_at IS NOT NULL))
        );
        CREATE UNIQUE INDEX findings_live_idx
            ON findings (connection_id, region, resource_id, rule)
            WHERE status IN ('open', 'dismissed');
        CREATE INDEX findings_ranked_idx
            ON findings (connection_id, monthly_cost_usd DESC) WHERE status = 'open';
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE findings, scans, price_cache, fx_rates, aws_connections;
        DROP TYPE finding_status, waste_rule, scan_status, connection_status;
    """)
