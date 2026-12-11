"""Repository layer for ApexDrive NJ supporting both Oracle 19c and SQLite."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from app.db.connection import DatabaseManager


VALID_CAR_STATUSES = ("Available", "Rented", "Under Maintenance")

_SORT_MAP = {
    "id_asc": "c.car_id ASC",
    "price_asc": "c.daily_rate ASC, c.car_id ASC",
    "price_desc": "c.daily_rate DESC, c.car_id ASC",
    "year_desc": "c.year_of_manufacture DESC, c.car_id ASC",
    "name_asc": "c.brand ASC, c.model ASC, c.car_id ASC",
}


class BookingError(ValueError):
    """Raised when a booking or rental operation violates business rules."""


class ConflictError(ValueError):
    """Raised when an insert/update/delete hits a uniqueness or FK constraint."""


def _parse_iso_date(value: str, field_name: str = "date") -> date:
    if not value or not isinstance(value, str):
        raise BookingError(f"{field_name} is required in YYYY-MM-DD format.")
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise BookingError(f"Invalid {field_name} '{value}'. Expected YYYY-MM-DD.") from exc


def _one_or_none(db: DatabaseManager, cur: Any) -> dict[str, Any] | None:
    rows = db.rows_to_dicts(cur)
    return rows[0] if rows else None


# ---------------------------------------------------------------------------
# Fleet, Cars, and Branches
# ---------------------------------------------------------------------------


def list_branches(db: DatabaseManager) -> list[dict[str, Any]]:
    """Return all branches with contact info, car counts, and staff counts."""
    sql = """
        SELECT
            b.branch_id,
            b.branch_city,
            b.branch_address,
            COALESCE(bc.contact_info, '') AS contact_info,
            COUNT(DISTINCT c.car_id) AS car_count,
            COUNT(DISTINCT CASE WHEN c.rental_status = 'Available' THEN c.car_id END) AS available_car_count,
            COUNT(DISTINCT s.employee_id) AS staff_count
        FROM BRANCH b
        LEFT JOIN BRANCH_CONTACT bc ON bc.branch_id = b.branch_id
        LEFT JOIN CAR c ON c.branch_id = b.branch_id
        LEFT JOIN STAFF s ON s.branch_id = b.branch_id
        GROUP BY b.branch_id, b.branch_city, b.branch_address, bc.contact_info
        ORDER BY b.branch_id ASC
    """
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(sql)
        rows = db.rows_to_dicts(cur)
        for row in rows:
            row["car_count"] = int(row.get("car_count") or 0)
            row["available_car_count"] = int(row.get("available_car_count") or 0)
            row["staff_count"] = int(row.get("staff_count") or 0)
        return rows


def create_branch(
    db: DatabaseManager, *, branch_city: str, branch_address: str, contact_info: str
) -> dict[str, Any]:
    """Create a branch and its primary contact phone."""
    with db.connect() as conn:
        cur = conn.cursor()
        try:
            branch_id = db.next_id(cur, "SEQ_BRANCH", "BRANCH", "BRANCH_ID")
            cur.execute(
                """
                INSERT INTO BRANCH (BRANCH_ID, BRANCH_CITY, BRANCH_ADDRESS)
                VALUES (:branch_id, :branch_city, :branch_address)
                """,
                {
                    "branch_id": branch_id,
                    "branch_city": branch_city.strip(),
                    "branch_address": branch_address.strip(),
                },
            )
            cur.execute(
                """
                INSERT INTO BRANCH_CONTACT (BRANCH_ID, CONTACT_INFO)
                VALUES (:branch_id, :contact_info)
                """,
                {"branch_id": branch_id, "contact_info": contact_info.strip()},
            )
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError("Could not create branch due to a database constraint.") from exc
            raise

    branches = [b for b in list_branches(db) if b["branch_id"] == branch_id]
    return branches[0]


def update_branch(
    db: DatabaseManager,
    branch_id: int,
    *,
    branch_city: str,
    branch_address: str,
    contact_info: str,
) -> dict[str, Any] | None:
    """Update a branch and its contact info; returns None if branch does not exist."""
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE BRANCH
            SET BRANCH_CITY = :branch_city,
                BRANCH_ADDRESS = :branch_address
            WHERE BRANCH_ID = :branch_id
            """,
            {
                "branch_city": branch_city.strip(),
                "branch_address": branch_address.strip(),
                "branch_id": int(branch_id),
            },
        )
        if cur.rowcount == 0:
            return None

        cur.execute(
            """
            UPDATE BRANCH_CONTACT
            SET CONTACT_INFO = :contact_info
            WHERE BRANCH_ID = :branch_id
            """,
            {"contact_info": contact_info.strip(), "branch_id": int(branch_id)},
        )
        if cur.rowcount == 0:
            cur.execute(
                """
                INSERT INTO BRANCH_CONTACT (BRANCH_ID, CONTACT_INFO)
                VALUES (:branch_id, :contact_info)
                """,
                {"branch_id": int(branch_id), "contact_info": contact_info.strip()},
            )

    branches = [b for b in list_branches(db) if b["branch_id"] == int(branch_id)]
    return branches[0] if branches else None


def list_cars(
    db: DatabaseManager,
    category: str | None = None,
    branch_id: int | str | None = None,
    status: str | None = None,
    min_price: float | str | None = None,
    max_price: float | str | None = None,
    search: str | None = None,
    sort: str = "id_asc",
) -> list[dict[str, Any]]:
    """Query cars with optional filters and whitelisted sorting."""
    clauses: list[str] = []
    params: dict[str, Any] = {}

    if category and category.strip() and category.strip().lower() != "all":
        clauses.append("LOWER(c.category) = LOWER(:category)")
        params["category"] = category.strip()

    if branch_id not in (None, "", "all", "All"):
        clauses.append("c.branch_id = :branch_id")
        params["branch_id"] = int(branch_id)

    if status and status.strip() and status.strip().lower() != "all":
        clauses.append("LOWER(c.rental_status) = LOWER(:status)")
        params["status"] = status.strip()

    if min_price not in (None, ""):
        clauses.append("c.daily_rate >= :min_price")
        params["min_price"] = float(min_price)

    if max_price not in (None, ""):
        clauses.append("c.daily_rate <= :max_price")
        params["max_price"] = float(max_price)

    if search and search.strip():
        clauses.append(
            "("
            "LOWER(c.brand) LIKE :search_like "
            "OR LOWER(c.model) LIKE :search_like "
            "OR LOWER(c.category) LIKE :search_like "
            "OR LOWER(c.license_plate_number) LIKE :search_like "
            "OR LOWER(b.branch_city) LIKE :search_like"
            ")"
        )
        params["search_like"] = f"%{search.strip().lower()}%"

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order_sql = _SORT_MAP.get((sort or "id_asc").strip(), _SORT_MAP["id_asc"])

    sql = f"""
        SELECT
            c.car_id,
            c.license_plate_number,
            c.model,
            c.brand,
            c.category,
            c.year_of_manufacture,
            c.rental_status,
            c.branch_id,
            c.daily_rate,
            c.seats,
            c.transmission,
            c.fuel_type,
            c.image_url,
            c.description,
            b.branch_city,
            b.branch_address,
            COALESCE(bc.contact_info, '') AS contact_info
        FROM CAR c
        JOIN BRANCH b ON b.branch_id = c.branch_id
        LEFT JOIN BRANCH_CONTACT bc ON bc.branch_id = b.branch_id
        {where_sql}
        ORDER BY {order_sql}
    """
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(sql, params)
        rows = db.rows_to_dicts(cur)
        for row in rows:
            row["daily_rate"] = float(row["daily_rate"])
        return rows


def get_car_detail(db: DatabaseManager, car_id: int) -> dict[str, Any] | None:
    """Return full details for a single car including branch and maintenance history."""
    sql = """
        SELECT
            c.car_id,
            c.license_plate_number,
            c.model,
            c.brand,
            c.category,
            c.year_of_manufacture,
            c.rental_status,
            c.branch_id,
            c.daily_rate,
            c.seats,
            c.transmission,
            c.fuel_type,
            c.image_url,
            c.description,
            b.branch_city,
            b.branch_address,
            COALESCE(bc.contact_info, '') AS contact_info
        FROM CAR c
        JOIN BRANCH b ON b.branch_id = c.branch_id
        LEFT JOIN BRANCH_CONTACT bc ON bc.branch_id = b.branch_id
        WHERE c.car_id = :car_id
    """
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(sql, {"car_id": int(car_id)})
        car = _one_or_none(db, cur)
        if not car:
            return None
        car["daily_rate"] = float(car["daily_rate"])

        cur.execute(
            """
            SELECT maintenance_id, car_id, maintenance_date, description, cost
            FROM MAINTENANCE
            WHERE car_id = :car_id
            ORDER BY maintenance_date DESC, maintenance_id DESC
            """,
            {"car_id": int(car_id)},
        )
        maint = db.rows_to_dicts(cur)
        for item in maint:
            item["cost"] = float(item["cost"])
        car["maintenance_history"] = maint

        cur.execute(
            """
            SELECT rental_id, start_date, end_date, daily_rate, total_cost, car_id, customer_id
            FROM RENTAL_AGREEMENT
            WHERE car_id = :car_id
            ORDER BY start_date DESC, rental_id DESC
            """,
            {"car_id": int(car_id)},
        )
        rentals = db.rows_to_dicts(cur)
        for item in rentals:
            item["daily_rate"] = float(item["daily_rate"])
            item["total_cost"] = float(item["total_cost"])
        car["recent_rentals"] = rentals
        return car


def get_filter_options(db: DatabaseManager) -> dict[str, Any]:
    """Return available categories, statuses, branches, and price bounds."""
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT DISTINCT category FROM CAR ORDER BY category ASC")
        categories = [row[0] for row in cur.fetchall() if row[0]]
        cur.execute("SELECT COALESCE(MIN(daily_rate), 0), COALESCE(MAX(daily_rate), 200) FROM CAR")
        min_rate, max_rate = cur.fetchone()
    return {
        "categories": categories,
        "statuses": list(VALID_CAR_STATUSES),
        "branches": list_branches(db),
        "min_price": float(min_rate or 0),
        "max_price": float(max_rate or 200),
    }


def create_car(db: DatabaseManager, data: dict[str, Any]) -> dict[str, Any]:
    """Insert a new vehicle into CAR."""
    rental_status = (data.get("rental_status") or "Available").strip()
    if rental_status not in VALID_CAR_STATUSES:
        raise ValueError(f"Invalid rental_status: {rental_status}")

    with db.connect() as conn:
        cur = conn.cursor()
        try:
            car_id = db.next_id(cur, "SEQ_CAR", "CAR", "CAR_ID")
            cur.execute(
                """
                INSERT INTO CAR (
                    CAR_ID, LICENSE_PLATE_NUMBER, MODEL, BRAND, CATEGORY, YEAR_OF_MANUFACTURE,
                    RENTAL_STATUS, BRANCH_ID, DAILY_RATE, SEATS, TRANSMISSION, FUEL_TYPE,
                    IMAGE_URL, DESCRIPTION
                ) VALUES (
                    :car_id, :license_plate_number, :model, :brand, :category, :year_of_manufacture,
                    :rental_status, :branch_id, :daily_rate, :seats, :transmission, :fuel_type,
                    :image_url, :description
                )
                """,
                {
                    "car_id": car_id,
                    "license_plate_number": str(data["license_plate_number"]).strip().upper(),
                    "model": str(data["model"]).strip(),
                    "brand": str(data["brand"]).strip(),
                    "category": str(data["category"]).strip(),
                    "year_of_manufacture": int(data["year_of_manufacture"]),
                    "rental_status": rental_status,
                    "branch_id": int(data["branch_id"]),
                    "daily_rate": float(data.get("daily_rate", 65)),
                    "seats": int(data.get("seats", 5)),
                    "transmission": str(data.get("transmission") or "Automatic").strip(),
                    "fuel_type": str(data.get("fuel_type") or "Gasoline").strip(),
                    "image_url": str(
                        data.get("image_url") or "/static/images/cars/camry_sedan.png"
                    ).strip(),
                    "description": str(
                        data.get("description") or "Well-maintained fleet vehicle ready for pickup."
                    ).strip(),
                },
            )
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError(
                    "Vehicle could not be added (duplicate license plate or invalid branch)."
                ) from exc
            raise

    created = get_car_detail(db, car_id)
    assert created is not None
    return created


def update_car(db: DatabaseManager, car_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
    """Update an existing vehicle record."""
    existing = get_car_detail(db, car_id)
    if not existing:
        return None

    rental_status = str(data.get("rental_status") or existing["rental_status"]).strip()
    if rental_status not in VALID_CAR_STATUSES:
        raise ValueError(f"Invalid rental_status: {rental_status}")

    with db.connect() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                UPDATE CAR
                SET LICENSE_PLATE_NUMBER = :license_plate_number,
                    MODEL = :model,
                    BRAND = :brand,
                    CATEGORY = :category,
                    YEAR_OF_MANUFACTURE = :year_of_manufacture,
                    RENTAL_STATUS = :rental_status,
                    BRANCH_ID = :branch_id,
                    DAILY_RATE = :daily_rate,
                    SEATS = :seats,
                    TRANSMISSION = :transmission,
                    FUEL_TYPE = :fuel_type,
                    IMAGE_URL = :image_url,
                    DESCRIPTION = :description
                WHERE CAR_ID = :car_id
                """,
                {
                    "license_plate_number": str(
                        data.get("license_plate_number") or existing["license_plate_number"]
                    )
                    .strip()
                    .upper(),
                    "model": str(data.get("model") or existing["model"]).strip(),
                    "brand": str(data.get("brand") or existing["brand"]).strip(),
                    "category": str(data.get("category") or existing["category"]).strip(),
                    "year_of_manufacture": int(
                        data.get("year_of_manufacture") or existing["year_of_manufacture"]
                    ),
                    "rental_status": rental_status,
                    "branch_id": int(data.get("branch_id") or existing["branch_id"]),
                    "daily_rate": float(
                        data["daily_rate"]
                        if data.get("daily_rate") not in (None, "")
                        else existing["daily_rate"]
                    ),
                    "seats": int(
                        data["seats"] if data.get("seats") not in (None, "") else existing["seats"]
                    ),
                    "transmission": str(
                        data.get("transmission") or existing["transmission"]
                    ).strip(),
                    "fuel_type": str(data.get("fuel_type") or existing["fuel_type"]).strip(),
                    "image_url": str(data.get("image_url") or existing["image_url"]).strip(),
                    "description": str(data.get("description") or existing["description"]).strip(),
                    "car_id": int(car_id),
                },
            )
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError(
                    "Vehicle update failed due to duplicate license plate or invalid branch."
                ) from exc
            raise

    return get_car_detail(db, car_id)


def update_car_status(db: DatabaseManager, car_id: int, status: str) -> dict[str, Any] | None:
    """Update only a vehicle's rental_status."""
    clean_status = (status or "").strip()
    if clean_status not in VALID_CAR_STATUSES:
        raise ValueError(f"Invalid rental_status: {status!r}")
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(
            "UPDATE CAR SET RENTAL_STATUS = :status WHERE CAR_ID = :car_id",
            {"status": clean_status, "car_id": int(car_id)},
        )
        if cur.rowcount == 0:
            return None
    return get_car_detail(db, car_id)


def delete_car(db: DatabaseManager, car_id: int) -> bool:
    """Delete a vehicle unless referenced by rental agreements or maintenance records."""
    with db.connect() as conn:
        cur = conn.cursor()
        try:
            cur.execute("DELETE FROM CAR WHERE CAR_ID = :car_id", {"car_id": int(car_id)})
            return cur.rowcount > 0
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError(
                    "Cannot delete vehicle because it has existing rental agreements or maintenance records."
                ) from exc
            raise


# ---------------------------------------------------------------------------
# Users & Customers
# ---------------------------------------------------------------------------


_USER_SELECT = """
    SELECT
        u.user_id,
        u.email,
        u.password_hash,
        u.role,
        u.customer_id,
        u.employee_id,
        u.created_at,
        c.customer_name,
        c.date_of_birth,
        c.phone,
        c.customer_address,
        s.employee_name,
        s.role AS staff_role,
        s.branch_id
    FROM APP_USER u
    LEFT JOIN CUSTOMER c ON c.customer_id = u.customer_id
    LEFT JOIN STAFF s ON s.employee_id = u.employee_id
"""


def _enrich_user(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    row["display_name"] = row.get("customer_name") or row.get("employee_name") or row["email"]
    return row


def get_user_by_email(db: DatabaseManager, email: str) -> dict[str, Any] | None:
    """Look up an APP_USER record by email (case-insensitive)."""
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(
            f"{_USER_SELECT} WHERE LOWER(u.email) = LOWER(:email)",
            {"email": (email or "").strip()},
        )
        return _enrich_user(_one_or_none(db, cur))


def get_user_by_id(db: DatabaseManager, user_id: int) -> dict[str, Any] | None:
    """Look up an APP_USER record by user_id."""
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(f"{_USER_SELECT} WHERE u.user_id = :user_id", {"user_id": int(user_id)})
        return _enrich_user(_one_or_none(db, cur))


def register_customer_user(
    db: DatabaseManager,
    *,
    customer_name: str,
    date_of_birth: str,
    phone: str,
    email: str,
    address: str,
    password_hash: str,
) -> dict[str, Any]:
    """Atomically create a CUSTOMER row and linked APP_USER row."""
    clean_email = email.strip().lower()
    _parse_iso_date(date_of_birth, "date_of_birth")

    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT 1 FROM APP_USER WHERE LOWER(EMAIL) = LOWER(:email)",
            {"email": clean_email},
        )
        if cur.fetchone() is not None:
            raise ConflictError("An account with that email address already exists.")

        try:
            customer_id = db.next_id(cur, "SEQ_CUSTOMER", "CUSTOMER", "CUSTOMER_ID")
            dob_expr = db.date_param("date_of_birth")
            cur.execute(
                f"""
                INSERT INTO CUSTOMER (
                    CUSTOMER_ID, CUSTOMER_NAME, DATE_OF_BIRTH, PHONE, CUSTOMER_EMAIL, CUSTOMER_ADDRESS
                ) VALUES (
                    :customer_id, :customer_name, {dob_expr}, :phone, :customer_email, :customer_address
                )
                """,
                {
                    "customer_id": customer_id,
                    "customer_name": customer_name.strip(),
                    "date_of_birth": date_of_birth.strip(),
                    "phone": phone.strip(),
                    "customer_email": clean_email,
                    "customer_address": address.strip(),
                },
            )

            user_id = db.next_id(cur, "SEQ_APP_USER", "APP_USER", "USER_ID")
            cur.execute(
                """
                INSERT INTO APP_USER (
                    USER_ID, EMAIL, PASSWORD_HASH, ROLE, CUSTOMER_ID, EMPLOYEE_ID
                ) VALUES (
                    :user_id, :email, :password_hash, 'customer', :customer_id, NULL
                )
                """,
                {
                    "user_id": user_id,
                    "email": clean_email,
                    "password_hash": password_hash,
                    "customer_id": customer_id,
                },
            )
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError("An account with that email address already exists.") from exc
            raise

    created = get_user_by_id(db, user_id)
    assert created is not None
    return created


def get_customer(db: DatabaseManager, customer_id: int) -> dict[str, Any] | None:
    """Return a single CUSTOMER record by ID."""
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT customer_id, customer_name, date_of_birth, phone, customer_email, customer_address
            FROM CUSTOMER
            WHERE customer_id = :customer_id
            """,
            {"customer_id": int(customer_id)},
        )
        return _one_or_none(db, cur)


def list_customers(db: DatabaseManager) -> list[dict[str, Any]]:
    """Return all customers with rental counts."""
    sql = """
        SELECT
            c.customer_id,
            c.customer_name,
            c.date_of_birth,
            c.phone,
            c.customer_email,
            c.customer_address,
            COUNT(r.rental_id) AS rental_count
        FROM CUSTOMER c
        LEFT JOIN RENTAL_AGREEMENT r ON r.customer_id = c.customer_id
        GROUP BY
            c.customer_id,
            c.customer_name,
            c.date_of_birth,
            c.phone,
            c.customer_email,
            c.customer_address
        ORDER BY c.customer_id ASC
    """
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(sql)
        rows = db.rows_to_dicts(cur)
        for row in rows:
            row["rental_count"] = int(row.get("rental_count") or 0)
        return rows


def create_customer(db: DatabaseManager, data: dict[str, Any]) -> dict[str, Any]:
    """Create a CUSTOMER record (admin directory)."""
    dob = str(data["date_of_birth"]).strip()
    _parse_iso_date(dob, "date_of_birth")

    with db.connect() as conn:
        cur = conn.cursor()
        try:
            customer_id = db.next_id(cur, "SEQ_CUSTOMER", "CUSTOMER", "CUSTOMER_ID")
            dob_expr = db.date_param("date_of_birth")
            cur.execute(
                f"""
                INSERT INTO CUSTOMER (
                    CUSTOMER_ID, CUSTOMER_NAME, DATE_OF_BIRTH, PHONE, CUSTOMER_EMAIL, CUSTOMER_ADDRESS
                ) VALUES (
                    :customer_id, :customer_name, {dob_expr}, :phone, :customer_email, :customer_address
                )
                """,
                {
                    "customer_id": customer_id,
                    "customer_name": str(data["customer_name"]).strip(),
                    "date_of_birth": dob,
                    "phone": str(data["phone"]).strip(),
                    "customer_email": str(data["customer_email"]).strip(),
                    "customer_address": str(data["customer_address"]).strip(),
                },
            )
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError("Could not create customer due to a database constraint.") from exc
            raise

    created = get_customer(db, customer_id)
    assert created is not None
    return created


def update_customer(
    db: DatabaseManager, customer_id: int, data: dict[str, Any]
) -> dict[str, Any] | None:
    """Update a CUSTOMER record."""
    existing = get_customer(db, customer_id)
    if not existing:
        return None

    dob = str(data.get("date_of_birth") or existing["date_of_birth"]).strip()
    _parse_iso_date(dob, "date_of_birth")

    with db.connect() as conn:
        cur = conn.cursor()
        try:
            dob_expr = db.date_param("date_of_birth")
            cur.execute(
                f"""
                UPDATE CUSTOMER
                SET CUSTOMER_NAME = :customer_name,
                    DATE_OF_BIRTH = {dob_expr},
                    PHONE = :phone,
                    CUSTOMER_EMAIL = :customer_email,
                    CUSTOMER_ADDRESS = :customer_address
                WHERE CUSTOMER_ID = :customer_id
                """,
                {
                    "customer_name": str(
                        data.get("customer_name") or existing["customer_name"]
                    ).strip(),
                    "date_of_birth": dob,
                    "phone": str(data.get("phone") or existing["phone"]).strip(),
                    "customer_email": str(
                        data.get("customer_email") or existing["customer_email"]
                    ).strip(),
                    "customer_address": str(
                        data.get("customer_address") or existing["customer_address"]
                    ).strip(),
                    "customer_id": int(customer_id),
                },
            )
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError("Could not update customer due to a database constraint.") from exc
            raise

    return get_customer(db, customer_id)


def delete_customer(db: DatabaseManager, customer_id: int) -> bool:
    """Delete a CUSTOMER unless referenced by rentals or user accounts."""
    with db.connect() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                "DELETE FROM CUSTOMER WHERE CUSTOMER_ID = :customer_id",
                {"customer_id": int(customer_id)},
            )
            return cur.rowcount > 0
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError(
                    "Cannot delete customer because they have existing rental agreements or a login account."
                ) from exc
            raise


# ---------------------------------------------------------------------------
# Availability, Atomic Bookings, Rentals, and Payments
# ---------------------------------------------------------------------------


def check_car_availability(
    db: DatabaseManager, car_id: int, start_date: str, end_date: str
) -> dict[str, Any]:
    """Check vehicle status, date validity, overlap conflicts, and pricing."""
    car = get_car_detail(db, car_id)
    if not car:
        return {
            "available": False,
            "reason": "Vehicle not found.",
            "days": 0,
            "daily_rate": 0.0,
            "total_cost": 0.0,
        }

    daily_rate = float(car["daily_rate"])
    try:
        start_dt = _parse_iso_date(start_date, "start_date")
        end_dt = _parse_iso_date(end_date, "end_date")
    except BookingError as exc:
        return {
            "available": False,
            "reason": str(exc),
            "days": 0,
            "daily_rate": daily_rate,
            "total_cost": 0.0,
        }

    if end_dt < start_dt:
        return {
            "available": False,
            "reason": "Return date must be on or after pickup date.",
            "days": 0,
            "daily_rate": daily_rate,
            "total_cost": 0.0,
        }

    days = max(1, (end_dt - start_dt).days)
    total_cost = round(days * daily_rate, 2)

    if car["rental_status"] == "Under Maintenance":
        return {
            "available": False,
            "reason": "Vehicle is currently under maintenance.",
            "days": days,
            "daily_rate": daily_rate,
            "total_cost": total_cost,
        }
    if car["rental_status"] == "Rented":
        return {
            "available": False,
            "reason": "Vehicle is currently rented out.",
            "days": days,
            "daily_rate": daily_rate,
            "total_cost": total_cost,
        }

    start_expr = db.date_param("start_date")
    end_expr = db.date_param("end_date")
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(
            f"""
            SELECT COUNT(*)
            FROM RENTAL_AGREEMENT
            WHERE CAR_ID = :car_id
              AND START_DATE <= {end_expr}
              AND END_DATE >= {start_expr}
            """,
            {
                "car_id": int(car_id),
                "start_date": start_dt.strftime("%Y-%m-%d"),
                "end_date": end_dt.strftime("%Y-%m-%d"),
            },
        )
        overlap_count = int(cur.fetchone()[0])

    if overlap_count > 0:
        return {
            "available": False,
            "reason": "Vehicle is already reserved for overlapping dates.",
            "days": days,
            "daily_rate": daily_rate,
            "total_cost": total_cost,
        }

    return {
        "available": True,
        "reason": None,
        "days": days,
        "daily_rate": daily_rate,
        "total_cost": total_cost,
    }


def create_booking_atomic(
    db: DatabaseManager,
    *,
    car_id: int,
    customer_id: int,
    start_date: str,
    end_date: str,
    payment_method: str,
    daily_rate_override: float | None = None,
) -> dict[str, Any]:
    """Atomically create a rental agreement, initial payment, and mark car Rented."""
    start_dt = _parse_iso_date(start_date, "start_date")
    end_dt = _parse_iso_date(end_date, "end_date")
    if end_dt < start_dt:
        raise BookingError("Return date must be on or after pickup date.")

    method = (payment_method or "").strip()
    if not method:
        raise BookingError("Payment method is required.")

    start_str = start_dt.strftime("%Y-%m-%d")
    end_str = end_dt.strftime("%Y-%m-%d")
    today_str = date.today().strftime("%Y-%m-%d")

    with db.connect() as conn:
        if not db.is_oracle:
            conn.execute("BEGIN IMMEDIATE")
        cur = conn.cursor()

        lock_clause = " FOR UPDATE" if db.is_oracle else ""
        cur.execute(
            f"SELECT car_id, rental_status, daily_rate FROM CAR WHERE car_id = :car_id{lock_clause}",
            {"car_id": int(car_id)},
        )
        car_row = _one_or_none(db, cur)
        if not car_row:
            raise BookingError("Selected vehicle does not exist.")
        if car_row["rental_status"] != "Available":
            raise BookingError(
                f"Vehicle is currently '{car_row['rental_status']}' and cannot be booked."
            )

        start_expr = db.date_param("start_date")
        end_expr = db.date_param("end_date")
        cur.execute(
            f"""
            SELECT COUNT(*)
            FROM RENTAL_AGREEMENT
            WHERE CAR_ID = :car_id
              AND START_DATE <= {end_expr}
              AND END_DATE >= {start_expr}
            """,
            {"car_id": int(car_id), "start_date": start_str, "end_date": end_str},
        )
        if int(cur.fetchone()[0]) > 0:
            raise BookingError("Vehicle already has a reservation overlapping those dates.")

        cur.execute(
            "SELECT customer_id FROM CUSTOMER WHERE customer_id = :customer_id",
            {"customer_id": int(customer_id)},
        )
        if cur.fetchone() is None:
            raise BookingError("Customer record does not exist.")

        days = max(1, (end_dt - start_dt).days)
        rate = (
            float(daily_rate_override)
            if daily_rate_override not in (None, "")
            else float(car_row["daily_rate"])
        )
        if rate <= 0:
            raise BookingError("Daily rate must be positive.")
        total_cost = round(days * rate, 2)

        rental_id = db.next_id(cur, "SEQ_RENTAL", "RENTAL_AGREEMENT", "RENTAL_ID")
        cur.execute(
            f"""
            INSERT INTO RENTAL_AGREEMENT (
                RENTAL_ID, START_DATE, END_DATE, DAILY_RATE, TOTAL_COST, CAR_ID, CUSTOMER_ID
            ) VALUES (
                :rental_id, {start_expr}, {end_expr}, :daily_rate, :total_cost, :car_id, :customer_id
            )
            """,
            {
                "rental_id": rental_id,
                "start_date": start_str,
                "end_date": end_str,
                "daily_rate": rate,
                "total_cost": total_cost,
                "car_id": int(car_id),
                "customer_id": int(customer_id),
            },
        )

        payment_id = db.next_id(cur, "SEQ_PAYMENT", "PAYMENT", "PAYMENT_ID")
        pay_expr = db.date_param("payment_date")
        cur.execute(
            f"""
            INSERT INTO PAYMENT (
                PAYMENT_ID, PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, RENTAL_ID
            ) VALUES (
                :payment_id, {pay_expr}, :payment_amount, :payment_method, :rental_id
            )
            """,
            {
                "payment_id": payment_id,
                "payment_date": today_str,
                "payment_amount": total_cost,
                "payment_method": method,
                "rental_id": rental_id,
            },
        )

        cur.execute(
            "UPDATE CAR SET RENTAL_STATUS = 'Rented' WHERE CAR_ID = :car_id",
            {"car_id": int(car_id)},
        )

    return {
        "rental_id": rental_id,
        "car_id": int(car_id),
        "customer_id": int(customer_id),
        "start_date": start_str,
        "end_date": end_str,
        "days": days,
        "daily_rate": rate,
        "total_cost": total_cost,
        "payment_id": payment_id,
        "payment_amount": total_cost,
        "payment_method": method,
        "payment_date": today_str,
        "rental_status": "Rented",
    }


def _fetch_rentals(
    db: DatabaseManager, customer_id: int | None = None
) -> list[dict[str, Any]]:
    where_sql = "WHERE r.customer_id = :customer_id" if customer_id is not None else ""
    params: dict[str, Any] = {"customer_id": int(customer_id)} if customer_id is not None else {}

    sql = f"""
        SELECT
            r.rental_id,
            r.start_date,
            r.end_date,
            r.daily_rate,
            r.total_cost,
            r.car_id,
            r.customer_id,
            c.brand,
            c.model,
            c.category,
            c.license_plate_number,
            c.year_of_manufacture,
            c.image_url,
            c.rental_status,
            c.branch_id,
            b.branch_city,
            cu.customer_name,
            cu.customer_email,
            cu.phone,
            COALESCE(SUM(p.payment_amount), 0) AS amount_paid,
            COUNT(p.payment_id) AS payment_count
        FROM RENTAL_AGREEMENT r
        JOIN CAR c ON c.car_id = r.car_id
        JOIN BRANCH b ON b.branch_id = c.branch_id
        JOIN CUSTOMER cu ON cu.customer_id = r.customer_id
        LEFT JOIN PAYMENT p ON p.rental_id = r.rental_id
        {where_sql}
        GROUP BY
            r.rental_id,
            r.start_date,
            r.end_date,
            r.daily_rate,
            r.total_cost,
            r.car_id,
            r.customer_id,
            c.brand,
            c.model,
            c.category,
            c.license_plate_number,
            c.year_of_manufacture,
            c.image_url,
            c.rental_status,
            c.branch_id,
            b.branch_city,
            cu.customer_name,
            cu.customer_email,
            cu.phone
        ORDER BY r.rental_id DESC
    """
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(sql, params)
        rows = db.rows_to_dicts(cur)

        # Determine latest rental_id per currently rented car so only the active agreement can be returned
        cur.execute(
            """
            SELECT r.car_id, MAX(r.rental_id) AS latest_rental_id
            FROM RENTAL_AGREEMENT r
            JOIN CAR c ON c.car_id = r.car_id
            WHERE c.rental_status = 'Rented'
            GROUP BY r.car_id
            """
        )
        active_map = {int(row[0]): int(row[1]) for row in cur.fetchall()}

    for row in rows:
        row["daily_rate"] = float(row["daily_rate"])
        row["total_cost"] = float(row["total_cost"])
        row["amount_paid"] = float(row.get("amount_paid") or 0)
        row["payment_count"] = int(row.get("payment_count") or 0)
        row["balance_due"] = round(max(0.0, row["total_cost"] - row["amount_paid"]), 2)
        row["is_active"] = active_map.get(int(row["car_id"])) == int(row["rental_id"])

    return rows


def list_customer_rentals(db: DatabaseManager, customer_id: int) -> list[dict[str, Any]]:
    """Return rental agreements for a single customer."""
    return _fetch_rentals(db, customer_id=customer_id)


def list_all_rentals(
    db: DatabaseManager, status_filter: str | None = None
) -> list[dict[str, Any]]:
    """Return all rental agreements, optionally filtered by active/completed or car status."""
    rows = _fetch_rentals(db, customer_id=None)
    if not status_filter or status_filter.strip().lower() == "all":
        return rows
    f = status_filter.strip().lower()
    if f == "active":
        return [r for r in rows if r["is_active"]]
    if f == "completed":
        return [r for r in rows if not r["is_active"]]
    return [r for r in rows if r["rental_status"].lower() == f]


def return_rental(
    db: DatabaseManager, rental_id: int, customer_id_guard: int | None = None
) -> dict[str, Any]:
    """Complete a rental and restore the vehicle's rental_status to Available."""
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT r.rental_id, r.car_id, r.customer_id, c.rental_status
            FROM RENTAL_AGREEMENT r
            JOIN CAR c ON c.car_id = r.car_id
            WHERE r.rental_id = :rental_id
            """,
            {"rental_id": int(rental_id)},
        )
        row = _one_or_none(db, cur)
        if not row:
            raise BookingError("Rental agreement not found.")
        if customer_id_guard is not None and int(row["customer_id"]) != int(customer_id_guard):
            raise BookingError("You are not authorized to return this rental.")
        if row["rental_status"] != "Rented":
            raise BookingError("This vehicle is already returned or not currently rented.")

        cur.execute(
            "UPDATE CAR SET RENTAL_STATUS = 'Available' WHERE CAR_ID = :car_id",
            {"car_id": int(row["car_id"])},
        )

    return {
        "rental_id": int(row["rental_id"]),
        "car_id": int(row["car_id"]),
        "rental_status": "Available",
    }


def add_payment(
    db: DatabaseManager,
    *,
    rental_id: int,
    payment_amount: float,
    payment_method: str,
    payment_date: str | None = None,
) -> dict[str, Any]:
    """Record a payment against an existing rental agreement."""
    amount = float(payment_amount)
    if amount <= 0:
        raise ValueError("Payment amount must be greater than zero.")
    method = (payment_method or "").strip()
    if not method:
        raise ValueError("Payment method is required.")

    pay_date = (payment_date or date.today().strftime("%Y-%m-%d")).strip()
    _parse_iso_date(pay_date, "payment_date")

    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT rental_id FROM RENTAL_AGREEMENT WHERE rental_id = :rental_id",
            {"rental_id": int(rental_id)},
        )
        if cur.fetchone() is None:
            raise BookingError("Rental agreement not found.")

        payment_id = db.next_id(cur, "SEQ_PAYMENT", "PAYMENT", "PAYMENT_ID")
        pay_expr = db.date_param("payment_date")
        cur.execute(
            f"""
            INSERT INTO PAYMENT (
                PAYMENT_ID, PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, RENTAL_ID
            ) VALUES (
                :payment_id, {pay_expr}, :payment_amount, :payment_method, :rental_id
            )
            """,
            {
                "payment_id": payment_id,
                "payment_date": pay_date,
                "payment_amount": round(amount, 2),
                "payment_method": method,
                "rental_id": int(rental_id),
            },
        )

    return {
        "payment_id": payment_id,
        "rental_id": int(rental_id),
        "payment_date": pay_date,
        "payment_amount": round(amount, 2),
        "payment_method": method,
    }


# ---------------------------------------------------------------------------
# Maintenance & Staff
# ---------------------------------------------------------------------------


def list_maintenance(db: DatabaseManager) -> list[dict[str, Any]]:
    """Return all maintenance logs joined with car and branch info."""
    sql = """
        SELECT
            m.maintenance_id,
            m.car_id,
            m.maintenance_date,
            m.description,
            m.cost,
            c.brand,
            c.model,
            c.license_plate_number,
            c.rental_status,
            b.branch_city
        FROM MAINTENANCE m
        JOIN CAR c ON c.car_id = m.car_id
        JOIN BRANCH b ON b.branch_id = c.branch_id
        ORDER BY m.maintenance_date DESC, m.maintenance_id DESC
    """
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(sql)
        rows = db.rows_to_dicts(cur)
        for row in rows:
            row["cost"] = float(row["cost"])
        return rows


def create_maintenance(
    db: DatabaseManager,
    *,
    car_id: int,
    maintenance_date: str,
    description: str,
    cost: float,
    set_under_maintenance: bool = True,
) -> dict[str, Any]:
    """Log a maintenance record and optionally mark the vehicle Under Maintenance."""
    maint_date = maintenance_date.strip()
    _parse_iso_date(maint_date, "maintenance_date")
    cost_val = float(cost)
    if cost_val < 0:
        raise ValueError("Maintenance cost cannot be negative.")

    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT car_id FROM CAR WHERE car_id = :car_id", {"car_id": int(car_id)})
        if cur.fetchone() is None:
            raise BookingError("Selected vehicle does not exist.")

        maintenance_id = db.next_id(cur, "SEQ_MAINTENANCE", "MAINTENANCE", "MAINTENANCE_ID")
        date_expr = db.date_param("maintenance_date")
        cur.execute(
            f"""
            INSERT INTO MAINTENANCE (
                MAINTENANCE_ID, CAR_ID, MAINTENANCE_DATE, DESCRIPTION, COST
            ) VALUES (
                :maintenance_id, :car_id, {date_expr}, :description, :cost
            )
            """,
            {
                "maintenance_id": maintenance_id,
                "car_id": int(car_id),
                "maintenance_date": maint_date,
                "description": description.strip(),
                "cost": round(cost_val, 2),
            },
        )
        if set_under_maintenance:
            cur.execute(
                "UPDATE CAR SET RENTAL_STATUS = 'Under Maintenance' WHERE CAR_ID = :car_id",
                {"car_id": int(car_id)},
            )

    return {
        "maintenance_id": maintenance_id,
        "car_id": int(car_id),
        "maintenance_date": maint_date,
        "description": description.strip(),
        "cost": round(cost_val, 2),
    }


def delete_maintenance(db: DatabaseManager, maintenance_id: int) -> bool:
    """Delete a maintenance log entry."""
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM MAINTENANCE WHERE MAINTENANCE_ID = :maintenance_id",
            {"maintenance_id": int(maintenance_id)},
        )
        return cur.rowcount > 0


def list_staff(db: DatabaseManager) -> list[dict[str, Any]]:
    """Return all staff members with branch city."""
    sql = """
        SELECT
            s.employee_id,
            s.employee_name,
            s.role,
            s.salary,
            s.branch_id,
            b.branch_city
        FROM STAFF s
        JOIN BRANCH b ON b.branch_id = s.branch_id
        ORDER BY s.employee_id ASC
    """
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute(sql)
        rows = db.rows_to_dicts(cur)
        for row in rows:
            row["salary"] = float(row["salary"])
        return rows


def create_staff(db: DatabaseManager, data: dict[str, Any]) -> dict[str, Any]:
    """Create a new STAFF record."""
    with db.connect() as conn:
        cur = conn.cursor()
        try:
            employee_id = db.next_id(cur, "SEQ_STAFF", "STAFF", "EMPLOYEE_ID")
            cur.execute(
                """
                INSERT INTO STAFF (EMPLOYEE_ID, EMPLOYEE_NAME, ROLE, SALARY, BRANCH_ID)
                VALUES (:employee_id, :employee_name, :role, :salary, :branch_id)
                """,
                {
                    "employee_id": employee_id,
                    "employee_name": str(data["employee_name"]).strip(),
                    "role": str(data["role"]).strip(),
                    "salary": float(data["salary"]),
                    "branch_id": int(data["branch_id"]),
                },
            )
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError("Could not create staff member (invalid branch).") from exc
            raise

    matches = [s for s in list_staff(db) if s["employee_id"] == employee_id]
    return matches[0]


def update_staff(
    db: DatabaseManager, employee_id: int, data: dict[str, Any]
) -> dict[str, Any] | None:
    """Update an existing STAFF record."""
    existing_list = [s for s in list_staff(db) if s["employee_id"] == int(employee_id)]
    if not existing_list:
        return None
    existing = existing_list[0]

    with db.connect() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                UPDATE STAFF
                SET EMPLOYEE_NAME = :employee_name,
                    ROLE = :role,
                    SALARY = :salary,
                    BRANCH_ID = :branch_id
                WHERE EMPLOYEE_ID = :employee_id
                """,
                {
                    "employee_name": str(
                        data.get("employee_name") or existing["employee_name"]
                    ).strip(),
                    "role": str(data.get("role") or existing["role"]).strip(),
                    "salary": float(
                        data["salary"]
                        if data.get("salary") not in (None, "")
                        else existing["salary"]
                    ),
                    "branch_id": int(data.get("branch_id") or existing["branch_id"]),
                    "employee_id": int(employee_id),
                },
            )
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError("Could not update staff member (invalid branch).") from exc
            raise

    matches = [s for s in list_staff(db) if s["employee_id"] == int(employee_id)]
    return matches[0] if matches else None


def delete_staff(db: DatabaseManager, employee_id: int) -> bool:
    """Delete a STAFF member unless linked to an APP_USER login account."""
    with db.connect() as conn:
        cur = conn.cursor()
        try:
            cur.execute(
                "DELETE FROM STAFF WHERE EMPLOYEE_ID = :employee_id",
                {"employee_id": int(employee_id)},
            )
            return cur.rowcount > 0
        except Exception as exc:
            if db.is_integrity_error(exc):
                raise ConflictError(
                    "Cannot delete staff member because they are linked to an admin login account."
                ) from exc
            raise


# ---------------------------------------------------------------------------
# Admin Analytics & Health Summary
# ---------------------------------------------------------------------------


def get_admin_metrics(db: DatabaseManager) -> dict[str, Any]:
    """Return KPIs and breakdown datasets for the admin dashboard and charts."""
    with db.connect() as conn:
        cur = conn.cursor()

        cur.execute("SELECT COALESCE(SUM(payment_amount), 0) FROM PAYMENT")
        total_revenue = float(cur.fetchone()[0] or 0)

        cur.execute("SELECT COALESCE(SUM(cost), 0) FROM MAINTENANCE")
        maintenance_spend = float(cur.fetchone()[0] or 0)

        cur.execute("SELECT COUNT(*) FROM RENTAL_AGREEMENT")
        total_rentals = int(cur.fetchone()[0] or 0)

        cur.execute("SELECT COUNT(*) FROM CUSTOMER")
        total_customers = int(cur.fetchone()[0] or 0)

        cur.execute(
            """
            SELECT rental_status AS status, COUNT(*) AS count
            FROM CAR
            GROUP BY rental_status
            ORDER BY rental_status ASC
            """
        )
        status_rows = db.rows_to_dicts(cur)
        status_counts = {row["status"]: int(row["count"]) for row in status_rows}
        fleet_status_breakdown = [
            {"status": status, "count": status_counts.get(status, 0)}
            for status in VALID_CAR_STATUSES
        ]

        cur.execute(
            """
            SELECT payment_method, COALESCE(SUM(payment_amount), 0) AS total, COUNT(*) AS count
            FROM PAYMENT
            GROUP BY payment_method
            ORDER BY total DESC
            """
        )
        revenue_by_payment_method = [
            {
                "payment_method": row["payment_method"],
                "total": float(row["total"] or 0),
                "count": int(row["count"] or 0),
            }
            for row in db.rows_to_dicts(cur)
        ]

        cur.execute(
            """
            SELECT
                c.category,
                COALESCE(SUM(r.total_cost), 0) AS total,
                COUNT(r.rental_id) AS rentals
            FROM CAR c
            LEFT JOIN RENTAL_AGREEMENT r ON r.car_id = c.car_id
            GROUP BY c.category
            ORDER BY total DESC, c.category ASC
            """
        )
        revenue_by_category = [
            {
                "category": row["category"],
                "total": float(row["total"] or 0),
                "rentals": int(row["rentals"] or 0),
            }
            for row in db.rows_to_dicts(cur)
        ]

        cur.execute(
            """
            SELECT
                b.branch_id,
                b.branch_city,
                COUNT(DISTINCT c.car_id) AS car_count,
                COUNT(r.rental_id) AS rental_count,
                COALESCE(SUM(r.total_cost), 0) AS total_revenue
            FROM BRANCH b
            LEFT JOIN CAR c ON c.branch_id = b.branch_id
            LEFT JOIN RENTAL_AGREEMENT r ON r.car_id = c.car_id
            GROUP BY b.branch_id, b.branch_city
            ORDER BY total_revenue DESC, b.branch_id ASC
            """
        )
        revenue_by_branch = [
            {
                "branch_id": int(row["branch_id"]),
                "branch_city": row["branch_city"],
                "car_count": int(row["car_count"] or 0),
                "rental_count": int(row["rental_count"] or 0),
                "total_revenue": float(row["total_revenue"] or 0),
            }
            for row in db.rows_to_dicts(cur)
        ]

    available_cars = status_counts.get("Available", 0)
    rented_cars = status_counts.get("Rented", 0)
    maintenance_cars = status_counts.get("Under Maintenance", 0)
    total_cars = available_cars + rented_cars + maintenance_cars

    return {
        "total_revenue": round(total_revenue, 2),
        "maintenance_spend": round(maintenance_spend, 2),
        "active_rentals": rented_cars,
        "total_rentals": total_rentals,
        "total_customers": total_customers,
        "available_cars": available_cars,
        "rented_cars": rented_cars,
        "maintenance_cars": maintenance_cars,
        "total_cars": total_cars,
        "revenue_by_payment_method": revenue_by_payment_method,
        "revenue_by_category": revenue_by_category,
        "fleet_status_breakdown": fleet_status_breakdown,
        "revenue_by_branch": revenue_by_branch,
        "recent_rentals": list_all_rentals(db)[:5],
    }


def get_health_summary(db: DatabaseManager) -> dict[str, Any]:
    """Verify active database connectivity and return table row counts."""
    with db.connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM CAR")
        cars = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM BRANCH")
        branches = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM APP_USER")
        users = int(cur.fetchone()[0])
    return {
        "status": "ok",
        "backend": db.backend,
        "label": db.label,
        "fallback_reason": db.fallback_reason,
        "counts": {
            "cars": cars,
            "branches": branches,
            "users": users,
        },
    }
