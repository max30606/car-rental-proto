"""Application entry point for ApexDrive NJ."""

from __future__ import annotations

import os

from app import create_app
from app.db.migrations import ensure_sqlite_ready

app = create_app()

if app.db.backend == "sqlite":
    ensure_sqlite_ready(app.db)

if __name__ == "__main__":
    print(f" * ApexDrive NJ starting with database backend: {app.db.label} ({app.db.backend})")
    if app.db.fallback_reason:
        print(f" * Oracle fallback reason: {app.db.fallback_reason}")
    use_reloader = os.environ.get("NO_RELOADER") != "1"
    app.run(host="127.0.0.1", port=5000, debug=True, use_reloader=use_reloader)
