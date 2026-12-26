from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import alerts, auth, cleanups, connections, findings, health
from app.config import settings

app = FastAPI(title="Cloud Cost Guard API")


@app.middleware("http")
async def refuse_other_websites(request: Request, call_next):
    """Another website must not be able to change anything using a visitor's login."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin not in (
        None,
        settings.frontend_origin,
    ):
        return JSONResponse({"detail": "This website may not use the API."}, status_code=403)
    return await call_next(request)


# Browsers let only our own website read replies from this API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)

app.include_router(health.router)
for module in (auth, alerts, connections, findings, cleanups):
    app.include_router(module.router, prefix="/api/v1")
