"""Authentication, session, and CSRF helpers for ApexDrive NJ."""

from __future__ import annotations

import secrets
from functools import wraps
from typing import Any, Callable

from flask import abort, current_app, flash, g, jsonify, redirect, request, session, url_for

_MISSING = object()


def get_csrf_token() -> str:
    """Return the per-session CSRF token, creating one if absent."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def login_user_session(user: dict[str, Any]) -> None:
    """Persist authenticated user identity in the Flask session."""
    csrf_token = session.get("csrf_token")
    session.clear()
    if csrf_token:
        session["csrf_token"] = csrf_token
    session["user_id"] = user["user_id"]
    session["role"] = user["role"]
    session["email"] = user.get("email")
    session["customer_id"] = user.get("customer_id")
    session["employee_id"] = user.get("employee_id")
    g._current_user = user


def logout_user_session() -> None:
    """Clear the current user session."""
    session.clear()
    g._current_user = None


def get_current_user() -> dict[str, Any] | None:
    """Return the active user record for the current request, or None."""
    cached = getattr(g, "_current_user", _MISSING)
    if cached is not _MISSING:
        return cached

    user_id = session.get("user_id")
    if user_id is None:
        g._current_user = None
        return None

    from app.db.repositories import get_user_by_id

    user = get_user_by_id(current_app.db, user_id)
    if user is None:
        session.pop("user_id", None)
        session.pop("role", None)
        session.pop("customer_id", None)
        session.pop("employee_id", None)
        g._current_user = None
        return None

    g._current_user = user
    return user


def _is_api_request() -> bool:
    """Return True when the request targets the JSON API."""
    return request.path.startswith("/api/")


def login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    """Require an authenticated user session for the wrapped route."""

    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        user = get_current_user()
        if user is None:
            if _is_api_request():
                return jsonify({"error": "Authentication required."}), 401
            flash("Please sign in to continue.", "warning")
            next_url = request.full_path.rstrip("?") if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_url))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view: Callable[..., Any]) -> Callable[..., Any]:
    """Require an authenticated admin user session for the wrapped route."""

    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        user = get_current_user()
        if user is None:
            if _is_api_request():
                return jsonify({"error": "Authentication required."}), 401
            flash("Please sign in with an administrator account.", "warning")
            next_url = request.full_path.rstrip("?") if request.query_string else request.path
            return redirect(url_for("auth.login", next=next_url))
        if user.get("role") != "admin":
            if _is_api_request():
                return jsonify({"error": "Administrator privileges required."}), 403
            abort(403)
        return view(*args, **kwargs)

    return wrapped
