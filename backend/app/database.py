from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings

engine = create_engine(
    URL.create(
        "postgresql+psycopg",
        username=settings.db_user,
        password=settings.db_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    ),
    hide_parameters=True,  # errors must not write names or email addresses into the log
    pool_pre_ping=True,  # replace connections that died, e.g. after a database restart
    connect_args={"connect_timeout": 3},
)

new_session = sessionmaker(engine)


def get_db() -> Iterator[Session]:
    """One database session per request."""
    with new_session() as db:
        yield db


Db = Annotated[Session, Depends(get_db)]
