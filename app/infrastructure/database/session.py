"""Database engine and session helpers."""

from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import DbPoolClass, Settings, settings


def _engine_kwargs(cfg: Settings) -> dict:
    """Build engine kwargs from pool settings.

    SQLite always uses NullPool regardless of DB_POOL_CLASS.
    """
    pool = (
        DbPoolClass.NULL
        if cfg.database_url.startswith("sqlite")
        else cfg.db_pool_class
    )
    match pool:
        case DbPoolClass.NULL:
            return {
                "poolclass": NullPool,
                "pool_pre_ping": cfg.db_pool_pre_ping,
            }
        case DbPoolClass.QUEUE:
            return {
                "pool_size": cfg.db_pool_size,
                "max_overflow": cfg.db_max_overflow,
                "pool_timeout": cfg.db_pool_timeout,
                "pool_recycle": cfg.db_pool_recycle,
                "pool_pre_ping": cfg.db_pool_pre_ping,
            }


engine = create_async_engine(
    url=settings.database_url,
    **_engine_kwargs(settings),
)


# SQLite ignores foreign keys unless enabled on each connection.
if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_fk(dbapi_connection, connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


# expire_on_commit=False and autoflush=False so services control flushes and can read objects after commit.
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    autoflush=False,
    expire_on_commit=False,
)
