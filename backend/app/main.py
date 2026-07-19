"""FastAPI application entry point for the Singapore Red Cross Society HRIS."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.requests import Request

from app.config import settings, warn_on_insecure_defaults
from app.database import Base, engine

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Create the schema and seed demonstration data on first boot."""
    warn_on_insecure_defaults()

    import app.models  # noqa: F401  (imported for Base.metadata side effects)

    Base.metadata.create_all(bind=engine)

    if settings.demo_mode:
        try:
            from app.seed import seed_if_empty

            seed_if_empty()
        except Exception:  # pragma: no cover - seeding must never block boot
            logger.exception(
                "Demo seeding failed; the API is up but data may be empty."
            )

    yield


app = FastAPI(
    title="SRC HRIS API",
    description=(
        "Human Resource Information System for the Singapore Red Cross Society. "
        "Statutory values (CPF, IRAS, GIRO) are demonstration configuration and require "
        "review before production use."
    ),
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(
    _request: Request, exc: Exception
) -> JSONResponse:
    """Return a structured error body instead of a bare stack trace on an unexpected error."""
    logger.exception("Unhandled application error", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    """Liveness probe.

    Returns:
        The service status, version and demo-mode flag.
    """
    return {
        "status": "ok",
        "version": settings.app_version,
        "demo_mode": str(settings.demo_mode).lower(),
    }


# ---------------------------------------------------------------------------
# ROUTERS MOUNTED IN step_15b — SINGLE WRITER, DO NOT EDIT IN PARALLEL
# ---------------------------------------------------------------------------
from app.routers import ALL_ROUTERS  # noqa: E402

for _router in ALL_ROUTERS:
    app.include_router(_router, prefix="/api")
