"""Application configuration and pure-stdlib .env loader."""

from __future__ import annotations

import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def load_dotenv(path: str | os.PathLike[str] | None = None) -> dict[str, str]:
    """Load KEY=VALUE pairs from a .env file into os.environ using setdefault.

    Supports blank lines, '#' comments, optional 'export ' prefix, and single/double quotes.
    """
    env_path = Path(path) if path is not None else BASE_DIR / ".env"
    loaded: dict[str, str] = {}
    if not env_path.is_file():
        return loaded

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and (
            (value[0] == '"' and value[-1] == '"')
            or (value[0] == "'" and value[-1] == "'")
        ):
            value = value[1:-1]
        os.environ.setdefault(key, value)
        loaded[key] = value
    return loaded


load_dotenv()


class Config:
    """Flask and database configuration loaded from environment variables."""

    DB_MODE: str = os.environ.get("DB_MODE", "auto")
    DB_USER: str = os.environ.get("DB_USER", "")
    DB_PASSWORD: str = os.environ.get("DB_PASSWORD", "")
    DB_DSN: str = os.environ.get("DB_DSN", "")
    SQLITE_PATH: str = os.environ.get("SQLITE_PATH", "instance/apexdrive_demo.db")
    SECRET_KEY: str = os.environ.get("SECRET_KEY", "apexdrive-nj-local-secret-key-2026-change-me")
    WTF_CSRF_ENABLED: bool = True
