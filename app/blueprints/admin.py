"""Administrator operations portal blueprint for ApexDrive NJ."""

from __future__ import annotations

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for

from app.auth_utils import admin_required
from app.db.repositories import (
    BookingError,
    ConflictError,
    add_payment,
    create_booking_atomic,
    create_branch,
    create_car,
    create_customer,
    create_maintenance,
    create_staff,
    delete_car,
    delete_customer,
    delete_maintenance,
    delete_staff,
    get_admin_metrics,
    get_filter_options,
    list_all_rentals,
    list_branches,
    list_cars,
    list_customers,
    list_maintenance,
    list_staff,
    return_rental,
    update_branch,
    update_car,
    update_car_status,
    update_customer,
    update_staff,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _parse_int(val: str | None, default: int | None = None) -> int | None:
    if val is None or str(val).strip() == "":
        return default
    try:
        return int(val)
    except ValueError:
        return default


def _parse_float(val: str | None, default: float | None = None) -> float | None:
    if val is None or str(val).strip() == "":
        return default
    try:
        return float(val)
    except ValueError:
        return default


@admin_bp.route("")
@admin_bp.route("/")
@admin_required
def dashboard():
    """Render the executive KPI and analytics dashboard."""
    metrics = get_admin_metrics(current_app.db)
    recent_rentals = list_all_rentals(current_app.db)[:8]
    return render_template("admin/dashboard.html", metrics=metrics, recent_rentals=recent_rentals)


@admin_bp.route("/fleet")
@admin_required
def fleet():
    """Render the fleet inventory management page."""
    cars = list_cars(current_app.db, sort="id_asc")
    branches = list_branches(current_app.db)
    filter_options = get_filter_options(current_app.db)
    return render_template(
        "admin/fleet.html",
        cars=cars,
        branches=branches,
        filter_options=filter_options,
    )


@admin_bp.route("/fleet/add", methods=["POST"])
@admin_required
def fleet_add():
    """Add a new vehicle to the fleet."""
    brand = (request.form.get("brand") or request.form.get("make") or "").strip()
    model = request.form.get("model", "").strip()
    year = _parse_int(request.form.get("year_of_manufacture") or request.form.get("year"))
    plate = request.form.get("license_plate_number", "").strip().upper()
    category = request.form.get("category", "").strip()
    branch_id = _parse_int(request.form.get("branch_id"))

    if not all([brand, model, year, plate, category, branch_id]):
        flash("Brand, model, year, license plate, category, and branch are required.", "danger")
        return redirect(url_for("admin.fleet"))

    data = {
        "brand": brand,
        "model": model,
        "year_of_manufacture": year,
        "license_plate_number": plate,
        "category": category,
        "rental_status": request.form.get("rental_status", "Available").strip() or "Available",
        "branch_id": branch_id,
        "daily_rate": _parse_float(request.form.get("daily_rate"), 65.0),
        "seats": _parse_int(request.form.get("seats"), 5),
        "transmission": request.form.get("transmission", "Automatic").strip() or "Automatic",
        "fuel_type": request.form.get("fuel_type", "Gasoline").strip() or "Gasoline",
        "image_url": request.form.get("image_url", "").strip()
        or "/static/images/cars/camry_sedan.png",
        "description": request.form.get("description", "").strip()
        or "Well-maintained fleet vehicle ready for pickup.",
    }
    try:
        create_car(current_app.db, data)
        flash(f"Added {data['year_of_manufacture']} {data['brand']} {data['model']} to fleet.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.fleet"))


@admin_bp.route("/fleet/<int:car_id>/edit", methods=["POST"])
@admin_required
def fleet_edit(car_id: int):
    """Update an existing vehicle record."""
    data = {
        "brand": (request.form.get("brand") or request.form.get("make") or "").strip(),
        "model": request.form.get("model", "").strip(),
        "year_of_manufacture": _parse_int(
            request.form.get("year_of_manufacture") or request.form.get("year")
        ),
        "license_plate_number": request.form.get("license_plate_number", "").strip().upper(),
        "category": request.form.get("category", "").strip(),
        "rental_status": request.form.get("rental_status", "").strip(),
        "branch_id": _parse_int(request.form.get("branch_id")),
        "daily_rate": _parse_float(request.form.get("daily_rate")),
        "seats": _parse_int(request.form.get("seats")),
        "transmission": request.form.get("transmission", "").strip(),
        "fuel_type": request.form.get("fuel_type", "").strip(),
        "image_url": request.form.get("image_url", "").strip(),
        "description": request.form.get("description", "").strip(),
    }
    try:
        updated = update_car(current_app.db, car_id, data)
        if updated is None:
            flash(f"Vehicle #{car_id} was not found.", "danger")
        else:
            flash(f"Updated vehicle #{car_id}.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.fleet"))


@admin_bp.route("/fleet/<int:car_id>/status", methods=["POST"])
@admin_required
def fleet_status(car_id: int):
    """Quick-update a vehicle's rental status."""
    status = (request.form.get("rental_status") or request.form.get("status") or "").strip()
    try:
        updated = update_car_status(current_app.db, car_id, status)
        if updated is None:
            flash(f"Vehicle #{car_id} was not found.", "danger")
        else:
            flash(f"Vehicle #{car_id} status set to {status}.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.fleet"))


@admin_bp.route("/fleet/<int:car_id>/delete", methods=["POST"])
@admin_required
def fleet_delete(car_id: int):
    """Delete a vehicle without rental/maintenance dependencies."""
    try:
        deleted = delete_car(current_app.db, car_id)
        if deleted:
            flash(f"Deleted vehicle #{car_id}.", "success")
        else:
            flash(f"Vehicle #{car_id} was not found.", "warning")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.fleet"))


@admin_bp.route("/rentals")
@admin_required
def rentals():
    """Render rental agreements and payment management page."""
    status_filter = request.args.get("status") or None
    all_rentals = list_all_rentals(current_app.db, status_filter=status_filter)
    cars = list_cars(current_app.db, sort="id_asc")
    customers = list_customers(current_app.db)
    return render_template(
        "admin/rentals.html",
        rentals=all_rentals,
        cars=cars,
        customers=customers,
        status_filter=status_filter or "",
    )


@admin_bp.route("/rentals/add", methods=["POST"])
@admin_required
def rental_add():
    """Create a manual rental agreement and initial payment."""
    car_id = _parse_int(request.form.get("car_id"))
    customer_id = _parse_int(request.form.get("customer_id"))
    start_date = request.form.get("start_date", "").strip()
    end_date = request.form.get("end_date", "").strip()
    payment_method = request.form.get("payment_method", "Credit Card").strip() or "Credit Card"
    daily_rate_override = _parse_float(request.form.get("daily_rate_override"))

    if not car_id or not customer_id:
        flash("Please select both a customer and a vehicle.", "danger")
        return redirect(url_for("admin.rentals"))

    try:
        result = create_booking_atomic(
            current_app.db,
            car_id=car_id,
            customer_id=customer_id,
            start_date=start_date,
            end_date=end_date,
            payment_method=payment_method,
            daily_rate_override=daily_rate_override,
        )
        flash(f"Created Rental Agreement #{result.get('rental_id')}.", "success")
    except (BookingError, ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.rentals"))


@admin_bp.route("/rentals/<int:rental_id>/return", methods=["POST"])
@admin_required
def rental_return(rental_id: int):
    """Mark an active rental as returned and restore car availability."""
    try:
        return_rental(current_app.db, rental_id)
        flash(f"Rental #{rental_id} marked as returned.", "success")
    except (BookingError, ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.rentals"))


@admin_bp.route("/payments/add", methods=["POST"])
@admin_required
def payment_add():
    """Record an additional payment against an existing rental agreement."""
    rental_id = _parse_int(request.form.get("rental_id"))
    payment_amount = _parse_float(request.form.get("payment_amount"))
    payment_method = request.form.get("payment_method", "Credit Card").strip() or "Credit Card"
    payment_date = request.form.get("payment_date", "").strip() or None

    if not rental_id or payment_amount is None:
        flash("Rental ID and payment amount are required.", "danger")
        return redirect(url_for("admin.rentals"))

    try:
        add_payment(
            current_app.db,
            rental_id=rental_id,
            payment_amount=payment_amount,
            payment_method=payment_method,
            payment_date=payment_date,
        )
        flash(f"Recorded payment of ${payment_amount:,.2f} for Rental #{rental_id}.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.rentals"))


@admin_bp.route("/maintenance")
@admin_required
def maintenance():
    """Render vehicle maintenance logs and status controls."""
    records = list_maintenance(current_app.db)
    cars = list_cars(current_app.db, sort="id_asc")
    return render_template("admin/maintenance.html", records=records, cars=cars)


@admin_bp.route("/maintenance/add", methods=["POST"])
@admin_required
def maintenance_add():
    """Log a new vehicle maintenance record."""
    car_id = _parse_int(request.form.get("car_id"))
    maintenance_date = request.form.get("maintenance_date", "").strip()
    description = request.form.get("description", "").strip()
    cost = _parse_float(request.form.get("cost"))
    set_under_maintenance = request.form.get("set_under_maintenance") in ("on", "true", "1", "yes")

    if not car_id or not maintenance_date or not description or cost is None:
        flash("Vehicle, maintenance date, description, and cost are required.", "danger")
        return redirect(url_for("admin.maintenance"))

    try:
        create_maintenance(
            current_app.db,
            car_id=car_id,
            maintenance_date=maintenance_date,
            description=description,
            cost=cost,
            set_under_maintenance=set_under_maintenance,
        )
        flash(f"Logged maintenance record for vehicle #{car_id}.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.maintenance"))


@admin_bp.route("/maintenance/<int:car_id>/resolve", methods=["POST"])
@admin_required
def maintenance_resolve(car_id: int):
    """Restore a vehicle from maintenance back to Available."""
    try:
        updated = update_car_status(current_app.db, car_id, "Available")
        if updated is None:
            flash(f"Vehicle #{car_id} was not found.", "danger")
        else:
            flash(f"Vehicle #{car_id} marked as Available.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.maintenance"))


@admin_bp.route("/maintenance/<int:maintenance_id>/delete", methods=["POST"])
@admin_required
def maintenance_delete(maintenance_id: int):
    """Delete a maintenance log entry."""
    try:
        deleted = delete_maintenance(current_app.db, maintenance_id)
        if deleted:
            flash(f"Deleted maintenance record #{maintenance_id}.", "success")
        else:
            flash(f"Maintenance record #{maintenance_id} was not found.", "warning")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.maintenance"))


@admin_bp.route("/customers")
@admin_required
def customers():
    """Render customer directory and CRUD management page."""
    customer_list = list_customers(current_app.db)
    return render_template("admin/customers.html", customers=customer_list)


@admin_bp.route("/customers/add", methods=["POST"])
@admin_required
def customer_add():
    """Create a new customer profile."""
    data = {
        "customer_name": request.form.get("customer_name", "").strip(),
        "date_of_birth": request.form.get("date_of_birth", "").strip(),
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
    if not all(data.values()):
        flash("All customer fields are required.", "danger")
        return redirect(url_for("admin.customers"))

    try:
        create_customer(current_app.db, data)
        flash(f"Added customer {data['customer_name']}.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.customers"))


@admin_bp.route("/customers/<int:customer_id>/edit", methods=["POST"])
@admin_required
def customer_edit(customer_id: int):
    """Update an existing customer profile."""
    data = {
        "customer_name": request.form.get("customer_name", "").strip(),
        "date_of_birth": request.form.get("date_of_birth", "").strip(),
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
    try:
        updated = update_customer(current_app.db, customer_id, data)
        if updated is None:
            flash(f"Customer #{customer_id} was not found.", "danger")
        else:
            flash(f"Updated customer #{customer_id}.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.customers"))


@admin_bp.route("/customers/<int:customer_id>/delete", methods=["POST"])
@admin_required
def customer_delete(customer_id: int):
    """Delete a customer if no rental or user dependencies exist."""
    try:
        deleted = delete_customer(current_app.db, customer_id)
        if deleted:
            flash(f"Deleted customer #{customer_id}.", "success")
        else:
            flash(f"Customer #{customer_id} was not found.", "warning")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.customers"))


@admin_bp.route("/operations")
@admin_required
def operations():
    """Render branches and staff operations management page."""
    branches = list_branches(current_app.db)
    staff_list = list_staff(current_app.db)
    return render_template("admin/operations.html", branches=branches, staff_list=staff_list)


@admin_bp.route("/branches/add", methods=["POST"])
@admin_required
def branch_add():
    """Create a new branch and contact entry."""
    branch_city = request.form.get("branch_city", "").strip()
    branch_address = request.form.get("branch_address", "").strip()
    contact_info = request.form.get("contact_info", "").strip()
    if not all([branch_city, branch_address, contact_info]):
        flash("City, address, and contact info are required.", "danger")
        return redirect(url_for("admin.operations"))

    try:
        create_branch(
            current_app.db,
            branch_city=branch_city,
            branch_address=branch_address,
            contact_info=contact_info,
        )
        flash(f"Added branch in {branch_city}.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.operations"))


@admin_bp.route("/branches/<int:branch_id>/edit", methods=["POST"])
@admin_required
def branch_edit(branch_id: int):
    """Update a branch and its primary contact info."""
    branch_city = request.form.get("branch_city", "").strip()
    branch_address = request.form.get("branch_address", "").strip()
    contact_info = request.form.get("contact_info", "").strip()
    if not all([branch_city, branch_address, contact_info]):
        flash("City, address, and contact info are required.", "danger")
        return redirect(url_for("admin.operations"))

    try:
        updated = update_branch(
            current_app.db,
            branch_id,
            branch_city=branch_city,
            branch_address=branch_address,
            contact_info=contact_info,
        )
        if updated is None:
            flash(f"Branch #{branch_id} was not found.", "danger")
        else:
            flash(f"Updated branch #{branch_id}.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.operations"))


@admin_bp.route("/staff/add", methods=["POST"])
@admin_required
def staff_add():
    """Add a new staff member."""
    employee_name = request.form.get("employee_name", "").strip()
    role = (request.form.get("role") or request.form.get("employee_role") or "").strip()
    salary = _parse_float(request.form.get("salary") or request.form.get("employee_salary"))
    branch_id = _parse_int(request.form.get("branch_id"))

    if not employee_name or not role or salary is None or not branch_id:
        flash("Employee name, role, salary, and branch are required.", "danger")
        return redirect(url_for("admin.operations"))

    data = {
        "employee_name": employee_name,
        "role": role,
        "salary": salary,
        "branch_id": branch_id,
    }
    try:
        create_staff(current_app.db, data)
        flash(f"Added staff member {data['employee_name']}.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.operations"))


@admin_bp.route("/staff/<int:employee_id>/edit", methods=["POST"])
@admin_required
def staff_edit(employee_id: int):
    """Update an existing staff member."""
    data = {
        "employee_name": request.form.get("employee_name", "").strip(),
        "role": (request.form.get("role") or request.form.get("employee_role") or "").strip(),
        "salary": _parse_float(request.form.get("salary") or request.form.get("employee_salary")),
        "branch_id": _parse_int(request.form.get("branch_id")),
    }
    try:
        updated = update_staff(current_app.db, employee_id, data)
        if updated is None:
            flash(f"Staff member #{employee_id} was not found.", "danger")
        else:
            flash(f"Updated staff member #{employee_id}.", "success")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.operations"))


@admin_bp.route("/staff/<int:employee_id>/delete", methods=["POST"])
@admin_required
def staff_delete(employee_id: int):
    """Delete a staff member without linked admin user accounts."""
    try:
        deleted = delete_staff(current_app.db, employee_id)
        if deleted:
            flash(f"Removed staff member #{employee_id}.", "success")
        else:
            flash(f"Staff member #{employee_id} was not found.", "warning")
    except (ConflictError, ValueError) as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.operations"))
