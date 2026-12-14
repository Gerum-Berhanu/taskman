"""FastAPI application entrypoint."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel.sql.expression import select

from app.auth import router as auth
from app.tasks import router as tasks
from app.workspaces import router as workspaces
from app.core.config import settings
from app.infrastructure.database.dependencies import SessionDep
from app.exceptions import ServiceUnavailableError, register_exception_handlers
from app.middleware.registry import register_middlewares
from app.infrastructure.database.session import engine
from app.infrastructure.redis.client import rc
from app.observability.setup import setup_logging


setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize Redis fail-open at startup; close Redis and dispose the engine on shutdown."""
    await rc.init_all_fail_open()
    yield
    await rc.close_all()
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="0.2.0",
    debug=settings.debug,
    lifespan=lifespan,
    **settings.docs_kwargs,
)
register_exception_handlers(app)
register_middlewares(app)
app.include_router(auth.router)
app.include_router(workspaces.router)
app.include_router(tasks.router)


@app.get("/health", tags=["health"])
async def health(session: SessionDep) -> dict[str, str]:
    """Return 503 when the database is unreachable."""
    try:
        await session.exec(select(1))
    except SQLAlchemyError as exc:
        raise ServiceUnavailableError from exc
    return {"status": "ok"}
