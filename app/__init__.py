"""Flask application factory for ApexDrive NJ."""

from __future__ import annotations

import hmac
from typing import Any

from flask import Flask, abort, jsonify, render_template, request, session

from app.auth_utils import get_current_user, get_csrf_token
from app.blueprints import admin_bp, api_bp, auth_bp, public_bp, user_bp
from app.config import Config
from app.db.connection import DatabaseManager
from app.db.migrations import ensure_sqlite_ready


def format_currency(value: Any) -> str:
    """Format a numeric amount as USD currency (e.g., $1,234.00)."""
    if value is None or value == "":
        return "$0.00"
    try:
        num = float(value)
    except (TypeError, ValueError):
        return str(value)
    if num < 0:
        return f"-${abs(num):,.2f}"
    return f"${num:,.2f}"


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create and configure the ApexDrive NJ Flask application."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = "apexdrive-nj-local-secret-key-2026-change-me"

    app.db = DatabaseManager(
        mode=app.config.get("DB_MODE", "auto"),
        oracle_user=app.config.get("DB_USER", ""),
        oracle_password=app.config.get("DB_PASSWORD", ""),
        oracle_dsn=app.config.get("DB_DSN", ""),
        sqlite_path=app.config.get("SQLITE_PATH", "instance/apexdrive_demo.db"),
        reprobe_interval=60.0,
        on_sqlite_fallback=ensure_sqlite_ready,
    )

    if app.db.backend == "sqlite":
        ensure_sqlite_ready(app.db)

    @app.before_request
    def refresh_db_backend_on_request() -> None:
        if request.endpoint == "static" or request.path.startswith("/static/"):
            return
        app.db.refresh_backend()

    @app.before_request
    def verify_csrf_on_post() -> None:
        if request.method != "POST":
            return
        if app.config.get("WTF_CSRF_ENABLED", True) is False:
            return
        expected = session.get("csrf_token")
        submitted = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
        if not expected or not submitted or not hmac.compare_digest(str(submitted), str(expected)):
            abort(403)

    @app.context_processor
    def inject_template_globals() -> dict[str, Any]:
        return {
            "current_user": get_current_user(),
            "db_badge": {
                "backend": app.db.backend,
                "label": app.db.label,
            },
            "csrf_token": get_csrf_token,
        }

    app.jinja_env.filters["currency"] = format_currency

    @app.errorhandler(403)
    def handle_403(error: Any) -> Any:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Forbidden"}), 403
        return render_template("errors/403.html", error=error), 403

    @app.errorhandler(404)
    def handle_404(error: Any) -> Any:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Not found"}), 404
        return render_template("errors/404.html", error=error), 404

    @app.errorhandler(500)
    def handle_500(error: Any) -> Any:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Internal server error"}), 500
        return render_template("errors/500.html", error=error), 500

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)

    return app
