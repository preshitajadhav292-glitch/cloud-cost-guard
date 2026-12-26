"""The name and password are chosen after the email is confirmed, not before."""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.execute("""
        ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL,
                          ALTER COLUMN full_name DROP NOT NULL;
        -- Whoever typed these may not own the inbox. The owner chooses their own.
        UPDATE users SET password_hash = NULL, full_name = NULL WHERE email_verified_at IS NULL;
        ALTER TABLE users ADD CONSTRAINT users_confirmed_are_complete CHECK (
            email_verified_at IS NULL OR (password_hash IS NOT NULL AND full_name IS NOT NULL));
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE users DROP CONSTRAINT users_confirmed_are_complete;
        DELETE FROM users WHERE email_verified_at IS NULL;
        ALTER TABLE users ALTER COLUMN password_hash SET NOT NULL,
                          ALTER COLUMN full_name SET NOT NULL;
    """)
