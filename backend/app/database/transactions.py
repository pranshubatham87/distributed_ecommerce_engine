from contextlib import contextmanager
from typing import Generator, Optional
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.database.router import db_router, RoutedSession


@contextmanager
def atomic_write_transaction(
    shard_key: Optional[int] = None,
    explicit_shard_id: Optional[str] = None,
    isolation_level: Optional[str] = None,
) -> Generator[RoutedSession, None, None]:
    """
    Context manager enforcing ACID transaction boundaries on the authoritative shard primary.
    Commits atomically on clean exit or rolls back completely on any exception.
    """
    routed = db_router.get_write_session(shard_key=shard_key, explicit_shard_id=explicit_shard_id)
    session: Session = routed.session
    try:
        if isolation_level and not str(session.bind.url).startswith("sqlite"):
            session.execute(text(f"SET TRANSACTION ISOLATION LEVEL {isolation_level}"))
        yield routed
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def read_only_session(
    shard_key: Optional[int] = None,
    explicit_shard_id: Optional[str] = None,
    force_primary: bool = False,
) -> Generator[RoutedSession, None, None]:
    routed = db_router.get_read_session(
        shard_key=shard_key,
        explicit_shard_id=explicit_shard_id,
        force_primary=force_primary,
    )
    try:
        yield routed
    finally:
        routed.session.close()
