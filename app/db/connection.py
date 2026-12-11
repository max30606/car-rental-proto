"""Hybrid Oracle 19c / SQLite database connection manager and dialect helpers."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Callable, Iterator

try:
    import oracledb
except ImportError:  # pragma: no cover - optional if running SQLite-only without driver
    oracledb = None  # type: ignore[assignment]


class DatabaseManager:
    """Manages connections and SQL dialect differences between Oracle 19c and SQLite."""

    def __init__(
        self,
        mode: str = "auto",
        oracle_user: str = "",
        oracle_password: str = "",
        oracle_dsn: str = "",
        sqlite_path: str = "instance/apexdrive_demo.db",
        reprobe_interval: float = 60.0,
        on_sqlite_fallback: Callable[["DatabaseManager"], None] | None = None,
    ) -> None:
        normalized_mode = (mode or "auto").strip().lower()
        if normalized_mode not in {"auto", "oracle", "sqlite"}:
            raise ValueError(f"Unsupported DB_MODE: {mode!r}. Expected 'auto', 'oracle', or 'sqlite'.")

        self.mode = normalized_mode
        self.oracle_user = oracle_user or ""
        self.oracle_password = oracle_password or ""
        self.oracle_dsn = oracle_dsn or ""
        self.sqlite_path = sqlite_path or "instance/apexdrive_demo.db"
        self.reprobe_interval = float(reprobe_interval)
        self._on_sqlite_fallback = on_sqlite_fallback
        self._probe_lock = threading.Lock()
        self._last_probe_at = time.monotonic()
        self.fallback_reason: str | None = None

        if normalized_mode == "sqlite":
            self.backend = "sqlite"
            self.label = "SQLite Demo"
        elif normalized_mode == "oracle":
            self._probe_oracle(timeout=5)
            self.backend = "oracle"
            self.label = "Oracle 19c Live"
        else:
            try:
                self._probe_oracle(timeout=3)
                self.backend = "oracle"
                self.label = "Oracle 19c Live"
            except Exception as exc:
                self.backend = "sqlite"
                self.label = "SQLite Demo"
                self.fallback_reason = str(exc)

    def refresh_backend(self, force: bool = False) -> str:
        """In auto mode, re-probe Oracle at most once per reprobe_interval seconds."""
        if self.mode != "auto":
            return self.backend

        now = time.monotonic()
        if not force and (now - self._last_probe_at) < self.reprobe_interval:
            return self.backend

        with self._probe_lock:
            now = time.monotonic()
            if not force and (now - self._last_probe_at) < self.reprobe_interval:
                return self.backend

            self._last_probe_at = now
            try:
                self._probe_oracle(timeout=1.5)
                self.backend = "oracle"
                self.label = "Oracle 19c Live"
                self.fallback_reason = None
            except Exception as exc:
                self.backend = "sqlite"
                self.label = "SQLite Demo"
                self.fallback_reason = str(exc)
                if self._on_sqlite_fallback is not None:
                    self._on_sqlite_fallback(self)

        return self.backend

    def _probe_oracle(self, timeout: float = 3.0) -> None:
        if oracledb is None:
            raise RuntimeError("oracledb driver is not installed")
        if not (self.oracle_user and self.oracle_password and self.oracle_dsn):
            raise RuntimeError("Oracle credentials (DB_USER, DB_PASSWORD, DB_DSN) are not configured")
        conn = oracledb.connect(
            user=self.oracle_user,
            password=self.oracle_password,
            dsn=self.oracle_dsn,
            tcp_connect_timeout=timeout,
        )
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM DUAL")
            cur.fetchone()
            cur.close()
        finally:
            conn.close()

    @property
    def is_oracle(self) -> bool:
        return self.backend == "oracle"

    @contextmanager
    def connect(self) -> Iterator[Any]:
        """Yield an active DB connection with foreign keys enabled (SQLite) and clean commit/rollback."""
        if self.is_oracle:
            if oracledb is None:
                raise RuntimeError("oracledb driver is not installed")
            conn = oracledb.connect(
                user=self.oracle_user,
                password=self.oracle_password,
                dsn=self.oracle_dsn,
                tcp_connect_timeout=5,
            )
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        else:
            if self.sqlite_path != ":memory:":
                Path(self.sqlite_path).parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.sqlite_path, timeout=15)
            conn.execute("PRAGMA foreign_keys = ON")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def date_param(self, name: str) -> str:
        """Return dialect-specific SQL bind expression for YYYY-MM-DD date strings."""
        if self.is_oracle:
            return f"TO_DATE(:{name}, 'YYYY-MM-DD')"
        return f":{name}"

    def next_id(self, cur: Any, seq_name: str, table: str, pk_col: str) -> int:
        """Fetch next primary key using an Oracle sequence or SQLite MAX(pk)+1."""
        if self.is_oracle:
            cur.execute(f"SELECT {seq_name}.NEXTVAL FROM DUAL")
            row = cur.fetchone()
            return int(row[0])
        cur.execute(f"SELECT COALESCE(MAX({pk_col}), 0) + 1 FROM {table}")
        row = cur.fetchone()
        return int(row[0])

    def rows_to_dicts(self, cur: Any) -> list[dict[str, Any]]:
        """Convert cursor results into dicts with lowercase keys and YYYY-MM-DD dates."""
        if not cur.description:
            return []
        columns = [desc[0].lower() for desc in cur.description]
        results: list[dict[str, Any]] = []
        for row in cur.fetchall():
            item: dict[str, Any] = {}
            for col, val in zip(columns, row):
                if isinstance(val, (datetime, date)):
                    item[col] = val.strftime("%Y-%m-%d")
                elif isinstance(val, Decimal):
                    item[col] = float(val) if val % 1 != 0 else int(val)
                elif hasattr(val, "read"):
                    item[col] = val.read()
                else:
                    item[col] = val
            results.append(item)
        return results

    def is_integrity_error(self, exc: Exception) -> bool:
        """Return True when exc represents a relational integrity/constraint violation."""
        if isinstance(exc, sqlite3.IntegrityError):
            return True
        if oracledb is not None and isinstance(exc, oracledb.IntegrityError):
            return True
        return False
