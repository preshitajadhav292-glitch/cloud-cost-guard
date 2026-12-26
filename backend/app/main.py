from fastapi import FastAPI

from app import logs
from app.api import admin, alerts, auth, cleanups, connections, findings, health
from app.config import settings
from app.protect import LimitBody, check_request, log_request

logs.set_up()

# The website and the API share one address, so browsers let no other website read our replies.
app = FastAPI(
    title="Cloud Cost Guard API",
    docs_url="/docs" if settings.api_docs else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.api_docs else None,
)
app.middleware("http")(check_request)
app.middleware("http")(log_request)
app.add_middleware(LimitBody)

app.include_router(health.router)
for module in (auth, alerts, connections, findings, cleanups, admin):
    app.include_router(module.router, prefix="/api/v1")
