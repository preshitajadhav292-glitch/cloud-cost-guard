"""The login that the running app uses.

The owner makes and changes the tables. The app only works with what is in them, so someone who
breaks into the app cannot drop a table or erase the history.
"""

from psycopg import sql
from sqlalchemy import Connection, text

EXISTS = text("SELECT 1 FROM pg_roles WHERE rolname = :name")
TOO_POWERFUL = text("""
    SELECT 1 FROM pg_roles
    WHERE rolname = :name
      AND (rolsuper OR rolcreaterole OR rolcreatedb OR rolbypassrls
           OR oid IN (SELECT member FROM pg_auth_members)
           OR oid IN (SELECT relowner FROM pg_class))
""")

# A new table is missing here until someone decides what the app may do with it.
EVERYTHING = "SELECT, INSERT, UPDATE, DELETE"
RIGHTS = {
    "users": EVERYTHING,
    "sessions": EVERYTHING,
    "email_tokens": EVERYTHING,
    "attempts": EVERYTHING,
    "email_hours": EVERYTHING,
    "aws_connections": EVERYTHING,
    "fx_rates": EVERYTHING,
    "price_cache": EVERYTHING,
    "scans": EVERYTHING,
    "findings": EVERYTHING,
    "alerts": EVERYTHING,
    "alert_findings": EVERYTHING,
    "cleanups": EVERYTHING,
    "user_savings": "SELECT",
    # Add only. The time is left out, so the app cannot write an entry with a false date.
    "audit_log": "SELECT, INSERT (user_id, actor, event, subject_id, details)",
}


def set_up(connection: Connection, name: str, password: str) -> None:
    """Runs after every migration, so a changed password or a changed right is applied too."""
    if connection.scalar(TOO_POWERFUL, {"name": name}):
        raise RuntimeError(
            f"The database login {name} can do too much. Pick a new name in DB_USER."
        )

    def run(statement: str, **values: sql.Composable) -> None:
        query = sql.SQL(statement).format(app=sql.Identifier(name), **values)
        # Straight to the driver, because SQLAlchemy would read a % or : in the password.
        connection.connection.driver_connection.execute(query)

    exists = connection.scalar(EXISTS, {"name": name})
    run(
        ("ALTER" if exists else "CREATE") + " ROLE {app} LOGIN PASSWORD {password}",
        password=sql.Literal(password),
    )
    run("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {app}")
    run("GRANT USAGE ON SCHEMA public TO {app}")
    tables = connection.scalars(
        text("SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace")
    ).all()
    for table, rights in RIGHTS.items():
        if table in tables:  # some are not there after a downgrade
            run(f"GRANT {rights} ON {{table}} TO {{app}}", table=sql.Identifier(table))
