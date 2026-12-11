"""Database package exports."""

from app.db.connection import DatabaseManager


def ensure_sqlite_ready(db: DatabaseManager) -> None:
    """Ensure SQLite schema and demo seed data exist when using SQLite."""
    from app.db.migrations import ensure_sqlite_ready as _ensure_sqlite_ready

    _ensure_sqlite_ready(db)


__all__ = ["DatabaseManager", "ensure_sqlite_ready"]
