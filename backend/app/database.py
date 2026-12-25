from sqlalchemy import URL, create_engine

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
    pool_pre_ping=True,  # replace connections that died, e.g. after a database restart
    connect_args={"connect_timeout": 3},
)
