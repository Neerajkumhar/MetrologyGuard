from collections.abc import Generator
from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings

_engine: Engine | None = None


def get_engine() -> Engine:
    """Create or return the singleton SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
        _engine = create_engine(settings.database_url, connect_args=connect_args)
    return _engine


def set_engine(engine: Engine | None) -> None:
    """Override the database engine (used by tests)."""
    global _engine
    _engine = engine


def init_db(engine: Engine | None = None) -> None:
    """Create all database tables if they do not exist."""
    target = engine or get_engine()
    SQLModel.metadata.create_all(target)


def get_session() -> Generator[Session, None, None]:
    """Yield a SQLModel session."""
    with Session(get_engine()) as session:
        yield session
