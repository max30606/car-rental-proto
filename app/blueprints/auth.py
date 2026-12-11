"""Authentication blueprint for ApexDrive NJ."""

from __future__ import annotations

from urllib.parse import urlparse

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from app.auth_utils import get_current_user, login_user_session, logout_user_session
from app.db.repositories import ConflictError, get_user_by_email, register_customer_user

auth_bp = Blueprint("auth", __name__)

DEMO_ACCOUNTS = {
    "customer": "alice.t@email.com",
    "admin": "olivia.m@apexdrive.com",
}


def _safe_next_url(next_url: str | None) -> str | None:
    """Allow only local relative redirect targets."""
    if not next_url:
        return None
    parsed = urlparse(next_url)
    if parsed.scheme or parsed.netloc:
        return None
    if not next_url.startswith("/"):
        return None
    return next_url


def _default_home_for_user(user: dict) -> str:
    if user.get("role") == "admin":
        return url_for("admin.dashboard")
    return url_for("public.index")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing customer or admin user."""
    existing = get_current_user()
    next_url = _safe_next_url(request.args.get("next") or request.form.get("next"))

    if request.method == "GET" and existing is not None:
        return redirect(next_url or _default_home_for_user(existing))

    email = ""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = get_user_by_email(current_app.db, email) if email else None
        if user and check_password_hash(user["password_hash"], password):
            login_user_session(user)
            flash("Signed in successfully.", "success")
            return redirect(next_url or _default_home_for_user(user))

        flash("Invalid email address or password.", "danger")

    return render_template("login.html", email=email, next_url=next_url or "")


@auth_bp.route("/signup", methods=["GET", "POST"])
def signup():
    """Register a new customer profile and application user account."""
    existing = get_current_user()
    if request.method == "GET" and existing is not None:
        return redirect(_default_home_for_user(existing))

    form_data: dict[str, str] = {}
    if request.method == "POST":
        customer_name = request.form.get("customer_name", "").strip()
        date_of_birth = request.form.get("date_of_birth", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip().lower()
        address = request.form.get("address", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        form_data = {
            "customer_name": customer_name,
            "date_of_birth": date_of_birth,
            "phone": phone,
            "email": email,
            "address": address,
        }

        if not all([customer_name, date_of_birth, phone, email, address, password]):
            flash("Please complete all required fields.", "danger")
        elif len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
        elif confirm_password and password != confirm_password:
            flash("Passwords do not match.", "danger")
        else:
            try:
                user = register_customer_user(
                    current_app.db,
                    customer_name=customer_name,
                    date_of_birth=date_of_birth,
                    phone=phone,
                    email=email,
                    address=address,
                    password_hash=generate_password_hash(password),
                )
                login_user_session(user)
                flash("Account created! Welcome to ApexDrive NJ.", "success")
                return redirect(url_for("public.fleet"))
            except (ConflictError, ValueError) as exc:
                flash(str(exc), "danger")

    return render_template("signup.html", form_data=form_data)


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """End the active user session."""
    logout_user_session()
    flash("You have been signed out.", "info")
    return redirect(url_for("public.index"))


@auth_bp.route("/demo-login/<role>", methods=["POST"])
def demo_login(role: str):
    """One-click demo sign-in for portfolio evaluation."""
    email = DEMO_ACCOUNTS.get(role)
    if not email:
        abort(404)

    user = get_user_by_email(current_app.db, email)
    if user is None:
        flash("Demo account is not available. Run database migrations first.", "danger")
        return redirect(url_for("auth.login"))

    login_user_session(user)
    if role == "admin":
        flash("Signed in as Demo Admin (Olivia Martinez).", "success")
        return redirect(url_for("admin.dashboard"))

    flash("Signed in as Demo Customer (Alice Thompson).", "success")
    return redirect(url_for("user.my_rentals"))
