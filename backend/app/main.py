"""FastAPI application entrypoint for RamAIn Growth Engine."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1 import api_router
from app.core.config import get_settings
from app.core.logging import get_logger, setup_logging
from app.core.rate_limit import enforce_api_rate_limit
from app.db.base import Base
from app.db.session import AsyncSessionLocal, engine
import app.models  # noqa: F401
from app.services.job_worker import run_worker_loop

settings = get_settings()
setup_logging("DEBUG" if settings.debug else "INFO")
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.validate_production_secrets()
    # Ensure schema exists in local SQLite dev; production uses Alembic migrations
    if settings.is_sqlite:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    stop_event = asyncio.Event()
    worker_task = None
    if settings.enable_research_worker:
        worker_task = asyncio.create_task(run_worker_loop(stop_event))
    logger.info("RamAIn Growth Engine backend started")
    yield
    if worker_task is not None:
        stop_event.set()
        try:
            await asyncio.wait_for(worker_task, timeout=5.0)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            worker_task.cancel()
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="B2B Customer Discovery, Operational Problem Intelligence, Scoring, Outreach & Pipeline Platform for RamAIn.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server exception", extra={"extra_data": {"error": str(exc)}})
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected internal error occurred. Please check server logs."},
    )


@app.get("/health", tags=["Health"])
async def health_check():
    db_ok = False
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
            db_ok = True
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "environment": settings.app_env,
    }


app.include_router(api_router, prefix="/api/v1", dependencies=[Depends(enforce_api_rate_limit)])
