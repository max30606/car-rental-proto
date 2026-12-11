"""Public storefront blueprint for ApexDrive NJ."""

from __future__ import annotations

from datetime import date, timedelta

from flask import Blueprint, abort, current_app, render_template, request

from app.db.repositories import (
    check_car_availability,
    get_car_detail,
    get_filter_options,
    list_branches,
    list_cars,
)

public_bp = Blueprint("public", __name__)


def _parse_int(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _parse_float(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None


@public_bp.route("/")
def index():
    """Render the storefront landing page."""
    all_cars = list_cars(current_app.db, sort="id_asc")
    available_cars = [c for c in all_cars if c.get("rental_status") == "Available"]
    featured_cars = (available_cars or all_cars)[:6]
    branches = list_branches(current_app.db)
    filter_options = get_filter_options(current_app.db)
    stats = {
        "total_cars": len(all_cars),
        "available_cars": len(available_cars),
        "total_branches": len(branches),
    }
    return render_template(
        "index.html",
        featured_cars=featured_cars,
        branches=branches,
        filter_options=filter_options,
        stats=stats,
    )


@public_bp.route("/fleet")
def fleet():
    """Render the filterable vehicle fleet catalog."""
    category = request.args.get("category") or None
    branch_id = _parse_int(request.args.get("branch_id"))
    status = request.args.get("status") or None
    min_price = _parse_float(request.args.get("min_price"))
    max_price = _parse_float(request.args.get("max_price"))
    search = request.args.get("search", "").strip() or None
    sort = request.args.get("sort") or "id_asc"

    cars = list_cars(
        current_app.db,
        category=category,
        branch_id=branch_id,
        status=status,
        min_price=min_price,
        max_price=max_price,
        search=search,
        sort=sort,
    )
    filter_options = get_filter_options(current_app.db)
    branches = list_branches(current_app.db)
    filters = {
        "category": category or "",
        "branch_id": str(branch_id) if branch_id is not None else "",
        "status": status or "",
        "min_price": request.args.get("min_price", ""),
        "max_price": request.args.get("max_price", ""),
        "search": search or "",
        "sort": sort,
    }
    return render_template(
        "fleet.html",
        cars=cars,
        filter_options=filter_options,
        branches=branches,
        filters=filters,
    )


@public_bp.route("/cars/<int:car_id>")
def car_detail(car_id: int):
    """Render vehicle specification, availability checker, and booking form."""
    car = get_car_detail(current_app.db, car_id)
    if car is None:
        abort(404)

    today = date.today()
    default_start = request.args.get("start_date") or today.isoformat()
    default_end = request.args.get("end_date") or (today + timedelta(days=3)).isoformat()
    try:
        availability = check_car_availability(current_app.db, car_id, default_start, default_end)
    except ValueError as exc:
        availability = {
            "available": False,
            "reason": str(exc),
            "days": 0,
            "daily_rate": float(car.get("daily_rate", 0)),
            "total_cost": 0.0,
        }

    return render_template(
        "car_detail.html",
        car=car,
        default_start=default_start,
        default_end=default_end,
        availability=availability,
    )


@public_bp.route("/locations")
def locations():
    """Render New Jersey branch directory and fleet counts."""
    branches = list_branches(current_app.db)
    return render_template("locations.html", branches=branches)
