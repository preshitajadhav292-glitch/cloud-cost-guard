"""What someone could do in the database after breaking into the app."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.database import engine
from migrations.app_login import RIGHTS, set_up


@pytest.mark.parametrize(
    "attack",
    [
        "UPDATE audit_log SET event = 'x'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
        "INSERT INTO audit_log (at, actor, event) VALUES ('2020-01-01', 'user', 'x')",
        "ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_change",
        "DROP TRIGGER audit_log_no_change ON audit_log",
        "DROP FUNCTION audit_log_is_append_only CASCADE",
        "DROP TABLE users",
        "TRUNCATE users CASCADE",
        "CREATE TABLE mine (id int)",
        "UPDATE alembic_version SET version_num = '0001'",
        "CREATE ROLE helper",
        "SET session_replication_role = replica",
    ],
)
def test_the_app_login_is_refused(attack):
    with (
        engine.connect() as db,
        pytest.raises(DBAPIError, match="permission denied|must be owner"),
    ):
        db.execute(text(attack))


def test_every_table_has_its_rights_written_down(owner):
    with owner.connect() as db:
        tables = db.scalars(
            text("""
                SELECT relname FROM pg_class
                WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'v')
            """)
        )
        assert set(tables) == {*RIGHTS, "alembic_version"}


def test_a_powerful_login_is_refused(owner):
    with owner.connect() as db, pytest.raises(RuntimeError, match="can do too much"):
        set_up(db, owner.url.username, "any password")


def test_the_password_can_be_changed(owner):
    strange = "it's 100% :new \\ {ok}"
    app = engine.url
    try:
        with owner.begin() as db:
            set_up(db, app.username, strange)
        with create_engine(app.set(password=strange)).connect() as db:
            assert db.scalar(text("SELECT count(*) FROM users")) == 0
    finally:
        command.upgrade(Config("alembic.ini"), "head")  # puts the first password back
    with create_engine(app).connect() as db:
        assert db.scalar(text("SELECT 1")) == 1
