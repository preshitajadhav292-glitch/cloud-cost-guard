import os

from alembic import context
from sqlalchemy import create_engine

from app.database import engine as app_engine
from migrations.app_login import set_up

# Only this command knows the owner's password. The running app never gets it.
owner_engine = create_engine(
    app_engine.url.set(username=os.environ["DB_OWNER"], password=os.environ["DB_OWNER_PASSWORD"])
)

with owner_engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
        set_up(connection, app_engine.url.username, app_engine.url.password)
