"""Database engine and session factory (synchronous SQLAlchemy 2.0 + psycopg 3).

Sync was chosen over async so that API, Celery workers and tests share the same
service code and transaction semantics (see docs/adr/0013-sync-sqlalchemy.md).
"""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def create_db_engine(database_url: str) -> Engine:
    return create_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        connect_args={
            "connect_timeout": 3,
            "options": "-c timezone=UTC",
            # Sandbox (phase-5): the embedded Postgres bridge (PGlite via
            # pglite-socket) serialises all connections through one shared
            # database, so psycopg's *named* prepared statements collide across
            # pooled connections ("DuplicatePreparedStatement _pg3_0").
            # Unnamed statements (prepare_threshold=None) are safe everywhere,
            # so this is set unconditionally; the perf loss is negligible.
            "prepare_threshold": None,
        },
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one session per request, rolled back unless committed by a service."""
    with request.app.state.session_factory() as session:
        yield session
