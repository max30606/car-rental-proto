"""JSON API blueprint for ApexDrive NJ."""

from __future__ import annotations

from flask import Blueprint, current_app, jsonify, request

from app.auth_utils import admin_required
from app.db.repositories import (
    check_car_availability,
    get_admin_metrics,
    get_health_summary,
    list_cars,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")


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


@api_bp.route("/health")
def health():
    """Return active database backend health and record counts."""
    summary = get_health_summary(current_app.db)
    return jsonify(summary)


@api_bp.route("/cars")
def cars():
    """Return filtered and sorted fleet vehicles as JSON."""
    category = request.args.get("category") or None
    branch_id = _parse_int(request.args.get("branch_id"))
    status = request.args.get("status") or None
    min_price = _parse_float(request.args.get("min_price"))
    max_price = _parse_float(request.args.get("max_price"))
    search = request.args.get("search", "").strip() or None
    sort = request.args.get("sort") or "id_asc"

    car_list = list_cars(
        current_app.db,
        category=category,
        branch_id=branch_id,
        status=status,
        min_price=min_price,
        max_price=max_price,
        search=search,
        sort=sort,
    )
    return jsonify({"cars": car_list, "count": len(car_list)})


@api_bp.route("/cars/<int:car_id>/availability")
def car_availability(car_id: int):
    """Check vehicle availability and calculate pricing for a date range."""
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()
    if not start_date or not end_date:
        return jsonify({"available": False, "error": "start_date and end_date are required."}), 400

    try:
        result = check_car_availability(current_app.db, car_id, start_date, end_date)
        return jsonify(result)
    except ValueError as exc:
        return jsonify({"available": False, "reason": str(exc), "error": str(exc)}), 400


@api_bp.route("/admin/metrics")
@admin_required
def admin_metrics():
    """Return live dashboard analytics and breakdown series for admin charts."""
    metrics = get_admin_metrics(current_app.db)
    return jsonify(metrics)
