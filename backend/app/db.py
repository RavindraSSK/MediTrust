from __future__ import annotations

import logging

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import settings

logger = logging.getLogger(__name__)

DATABASE_URL = settings.database_url
# SQLAlchemy 2.1 changed its implicit PostgreSQL driver. Use the installed
# psycopg2 driver explicitly for ordinary provider connection strings.
for prefix in ("postgresql://", "postgres://"):
    if DATABASE_URL.startswith(prefix):
        DATABASE_URL = DATABASE_URL.replace(prefix, "postgresql+psycopg2://", 1)
        break

engine_kwargs: dict = {"pool_pre_ping": True}
if settings.is_sqlite:
    engine_kwargs["connect_args"] = {"check_same_thread": False}
    logger.info("Using SQLite database")
else:
    # Keep connection demand bounded on small hosted PostgreSQL plans.
    engine_kwargs.update(
        pool_size=settings.db_pool_size, max_overflow=settings.db_max_overflow, pool_timeout=15, pool_recycle=300
    )

engine = create_engine(DATABASE_URL, **engine_kwargs)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
