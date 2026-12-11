"""Authenticated customer blueprint for ApexDrive NJ."""

from __future__ import annotations

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from app.auth_utils import get_current_user, login_required
from app.db.repositories import (
    BookingError,
    ConflictError,
    create_booking_atomic,
    get_customer,
    list_customer_rentals,
    return_rental as repo_return_rental,
    update_customer,
)

user_bp = Blueprint("user", __name__)


@user_bp.route("/book/<int:car_id>", methods=["POST"])
@login_required
def book_car(car_id: int):
    """Book a vehicle atomically for the signed-in customer."""
    user = get_current_user()
    customer_id = user.get("customer_id") if user else None
    if not customer_id:
        flash("Booking requires a customer profile. Please sign in as a customer.", "warning")
        return redirect(url_for("public.car_detail", car_id=car_id))

    start_date = request.form.get("start_date", "").strip()
    end_date = request.form.get("end_date", "").strip()
    payment_method = request.form.get("payment_method", "Credit Card").strip() or "Credit Card"

    try:
        result = create_booking_atomic(
            current_app.db,
            car_id=car_id,
            customer_id=customer_id,
            start_date=start_date,
            end_date=end_date,
            payment_method=payment_method,
        )
        rental_id = result.get("rental_id", "")
        flash(f"Reservation confirmed! Rental Agreement #{rental_id} is now active.", "success")
        return redirect(url_for("user.my_rentals"))
    except (BookingError, ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
        return redirect(
            url_for("public.car_detail", car_id=car_id, start_date=start_date, end_date=end_date)
        )


@user_bp.route("/my-rentals")
@login_required
def my_rentals():
    """Display the signed-in customer's rental agreements and payment history."""
    user = get_current_user()
    customer_id = user.get("customer_id") if user else None
    rentals = list_customer_rentals(current_app.db, customer_id) if customer_id else []
    return render_template("my_rentals.html", rentals=rentals)


@user_bp.route("/my-rentals/<int:rental_id>/return", methods=["POST"])
@login_required
def return_rental(rental_id: int):
    """Return an active rental owned by the signed-in customer."""
    user = get_current_user()
    customer_id = user.get("customer_id") if user else None
    if not customer_id:
        flash("Only customer accounts can return rentals from this page.", "warning")
        return redirect(url_for("user.my_rentals"))

    try:
        repo_return_rental(current_app.db, rental_id, customer_id_guard=customer_id)
        flash(f"Rental #{rental_id} marked as returned. Vehicle is now Available.", "success")
    except (BookingError, ConflictError, ValueError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("user.my_rentals"))


@user_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    """View and update the signed-in customer's profile."""
    user = get_current_user()
    customer_id = user.get("customer_id") if user else None
    customer = get_customer(current_app.db, customer_id) if customer_id else None

    if request.method == "POST":
        if not customer_id or not customer:
            flash("Administrator accounts do not have an editable customer profile here.", "warning")
            return redirect(url_for("user.profile"))

        data = {
            "customer_name": request.form.get("customer_name", "").strip(),
            "date_of_birth": request.form.get("date_of_birth", "").strip()
            or customer.get("date_of_birth", ""),
            "phone": request.form.get("phone", "").strip(),
            "customer_email": (
                request.form.get("customer_email") or request.form.get("email") or ""
            )
            .strip()
            .lower(),
            "customer_address": (
                request.form.get("customer_address") or request.form.get("address") or ""
            ).strip(),
        }
        if not all(
            [
                data["customer_name"],
                data["phone"],
                data["customer_email"],
                data["customer_address"],
            ]
        ):
            flash("Name, phone, email, and address are required.", "danger")
        else:
            try:
                update_customer(current_app.db, customer_id, data)
                flash("Profile updated successfully.", "success")
                return redirect(url_for("user.profile"))
            except (ConflictError, ValueError) as exc:
                flash(str(exc), "danger")
                customer = {**customer, **data}

    return render_template("profile.html", customer=customer)
