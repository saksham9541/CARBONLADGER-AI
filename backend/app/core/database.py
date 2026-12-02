"""
CarbonLedger AI — Database Session Management
===============================================
SQLAlchemy engine + session factory.
All models inherit from Base.

The engine is created lazily (on first call to get_engine()) so that
test suites can override DATABASE_URL via os.environ before importing
any module that calls get_db().
"""

from __future__ import annotations

from typing import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""
    pass


_engine = None
_SessionLocal = None


def get_engine():
    """Return the singleton SQLAlchemy engine, creating it on first call."""
    global _engine
    if _engine is None:
        settings = get_settings()
        connect_args = {}
        engine_kwargs = {
            "pool_pre_ping": True,
            "echo": settings.debug,
        }
        if "sqlite" in settings.database_url:
            connect_args["check_same_thread"] = False
        elif "postgresql" in settings.database_url:
            connect_args["connect_timeout"] = 5
            engine_kwargs["pool_size"] = settings.db_pool_size
            engine_kwargs["max_overflow"] = settings.db_max_overflow
            engine_kwargs["pool_recycle"] = settings.db_pool_recycle
            engine_kwargs["pool_timeout"] = settings.db_pool_timeout
        _engine = create_engine(
            settings.database_url,
            connect_args=connect_args,
            **engine_kwargs,
        )
        logger.info("Database engine created", url=settings.database_url.split("@")[-1])
    return _engine


def get_session_factory():
    """Return the singleton session factory."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=get_engine(),
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency: yields a database session and closes it after the request.

    Test suites override this dependency via app.dependency_overrides[get_db].
    """
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
