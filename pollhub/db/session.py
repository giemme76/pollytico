"""Setup connessione database (SQLAlchemy engine/session)."""

from __future__ import annotations

import os
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "mysql+pymysql://pollhub:pollhub@localhost:3306/pollhub",
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_db() -> Generator[Session, None, None]:
    """Dependency FastAPI: fornisce una sessione DB per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
