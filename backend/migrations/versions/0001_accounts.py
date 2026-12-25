"""Users, sessions, email links and attempt counting."""

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("""
        CREATE EXTENSION IF NOT EXISTS citext;

        CREATE TYPE user_role AS ENUM ('user', 'admin');

        CREATE TABLE users (
            id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email             citext NOT NULL UNIQUE,
            password_hash     text NOT NULL,
            full_name         text NOT NULL,
            role              user_role NOT NULL DEFAULT 'user',
            email_verified_at timestamptz,
            alerts_enabled    boolean NOT NULL DEFAULT true,
            is_internal       boolean NOT NULL DEFAULT false,
            created_at        timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE sessions (
            token_hash bytea PRIMARY KEY,
            user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL
        );
        CREATE INDEX sessions_user_idx ON sessions (user_id);

        CREATE TABLE email_tokens (
            token_hash bytea PRIMARY KEY,
            user_id    uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            purpose    text NOT NULL CHECK (purpose IN ('verify_email', 'reset_password')),
            expires_at timestamptz NOT NULL,
            used_at    timestamptz
        );
        CREATE INDEX email_tokens_user_idx ON email_tokens (user_id);

        CREATE TABLE attempts (
            id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            key text NOT NULL,
            at  timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX attempts_key_idx ON attempts (key, at);
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE attempts, email_tokens, sessions, users;
        DROP TYPE user_role;
    """)
