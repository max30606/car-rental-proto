"""Comprehensive unit and integration tests for ApexDrive NJ."""

from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from app.db.connection import DatabaseManager
from app.db.migrations import migrate_sqlite
from app.db.repositories import (
    BookingError,
    ConflictError,
    check_car_availability,
    create_booking_atomic,
    delete_customer,
    get_car_detail,
    get_customer,
    get_user_by_email,
    list_branches,
    list_cars,
    list_customer_rentals,
    list_maintenance,
    list_staff,
)


def _extract_csrf_token(html: str) -> str:
    """Extract the hidden csrf_token value from rendered HTML."""
    match = re.search(
        r'name=["\']csrf_token["\']\s+value=["\']([^"\']+)["\']',
        html,
    )
    if not match:
        match = re.search(
            r'value=["\']([^"\']+)["\']\s+name=["\']csrf_token["\']',
            html,
        )
    if not match:
        raise AssertionError("Could not find csrf_token hidden input in HTML response.")
    return match.group(1)


class ApexDriveTestBase(unittest.TestCase):
    """Base test case provisioning an isolated temporary SQLite database per test."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self._tmpdir.name) / "test_apexdrive.db")
        self.app = create_app(
            {
                "TESTING": True,
                "DB_MODE": "sqlite",
                "SQLITE_PATH": self.db_path,
                "SECRET_KEY": "test-secret-key-for-unit-tests",
                "WTF_CSRF_ENABLED": True,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _get_csrf(self, path: str = "/login") -> str:
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200)
        return _extract_csrf_token(resp.get_data(as_text=True))

    def _login_demo(self, role: str) -> None:
        csrf = self._get_csrf("/login")
        resp = self.client.post(
            f"/demo-login/{role}",
            data={"csrf_token": csrf},
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)


class TestMigrationsAndSeed(ApexDriveTestBase):
    """Verify schema creation, seed counts, and idempotency."""

    def test_sqlite_migration_is_idempotent(self) -> None:
        db = DatabaseManager(mode="sqlite", sqlite_path=self.db_path)
        migrate_sqlite(db)
        migrate_sqlite(db)

        with db.connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
            tables = {row[0].upper() for row in cur.fetchall()}

        expected_tables = {
            "BRANCH",
            "BRANCH_CONTACT",
            "STAFF",
            "CUSTOMER",
            "CAR",
            "RENTAL_AGREEMENT",
            "PAYMENT",
            "MAINTENANCE",
            "APP_USER",
        }
        self.assertEqual(tables, expected_tables)
        self.assertEqual(len(list_cars(db)), 15)
        self.assertEqual(len(list_branches(db)), 5)

        customer_user = get_user_by_email(db, "alice.t@email.com")
        admin_user = get_user_by_email(db, "olivia.m@apexdrive.com")
        self.assertIsNotNone(customer_user)
        self.assertIsNotNone(admin_user)
        self.assertEqual(customer_user["role"], "customer")
        self.assertEqual(admin_user["role"], "admin")
        self.assertNotEqual(customer_user["password_hash"], "Customer123!")
        self.assertNotEqual(admin_user["password_hash"], "Admin123!")

    def test_branch_car_and_staff_counts_no_fanout(self) -> None:
        """Regression test ensuring multi-join in list_branches does not inflate counts."""
        branches = list_branches(self.app.db)
        self.assertEqual(len(branches), 5)
        self.assertEqual(sum(b["car_count"] for b in branches), 15)
        for branch in branches:
            self.assertGreaterEqual(branch["available_car_count"], 0)
            self.assertLessEqual(branch["available_car_count"], branch["car_count"])

        newark = next(b for b in branches if b["branch_city"] == "Newark")
        self.assertEqual(newark["car_count"], 4)
        self.assertEqual(newark["available_car_count"], 3)
        self.assertEqual(newark["staff_count"], 2)

    def test_auto_mode_circuit_breaker_reprobes_every_60_seconds(self) -> None:
        """Auto mode falls back to SQLite and re-probes Oracle once per 60s interval."""
        fallback_calls: list[str] = []
        now = [100.0]

        def fake_monotonic() -> float:
            return now[0]

        with patch("app.db.connection.time.monotonic", side_effect=fake_monotonic), patch.object(
            DatabaseManager, "_probe_oracle", side_effect=OSError("VPN unreachable")
        ) as mock_probe:
            db = DatabaseManager(
                mode="auto",
                sqlite_path=self.db_path,
                reprobe_interval=60.0,
                on_sqlite_fallback=lambda mgr: fallback_calls.append(mgr.backend),
            )
            self.assertEqual(db.backend, "sqlite")
            self.assertEqual(mock_probe.call_count, 1)

            # Within 60s window: should NOT re-probe Oracle
            now[0] = 130.0
            self.assertEqual(db.refresh_backend(), "sqlite")
            self.assertEqual(mock_probe.call_count, 1)

            # After 60s when VPN reconnects: switches live to Oracle
            now[0] = 161.0
            mock_probe.side_effect = None
            mock_probe.return_value = None
            self.assertEqual(db.refresh_backend(), "oracle")
            self.assertEqual(db.label, "Oracle 19c Live")
            self.assertIsNone(db.fallback_reason)
            self.assertEqual(mock_probe.call_count, 2)

            # After another 60s when VPN drops: falls back to SQLite and invokes hook
            now[0] = 222.0
            mock_probe.side_effect = OSError("VPN disconnected")
            self.assertEqual(db.refresh_backend(), "sqlite")
            self.assertEqual(db.label, "SQLite Demo")
            self.assertIn("VPN disconnected", db.fallback_reason or "")
            self.assertEqual(fallback_calls, ["sqlite"])
            self.assertEqual(mock_probe.call_count, 3)


class TestAuthAndSecurity(ApexDriveTestBase):
    """Verify signup, login/logout, demo login, CSRF protection, and RBAC."""

    def test_signup_creates_customer_and_hashed_user_and_logs_in(self) -> None:
        csrf = self._get_csrf("/signup")
        raw_pw = "MySecretPass99!"
        resp = self.client.post(
            "/signup",
            data={
                "csrf_token": csrf,
                "customer_name": "Jordan Blake",
                "date_of_birth": "1994-06-15",
                "phone": "973-555-2299",
                "email": "jordan.blake@example.com",
                "address": "44 Market St, Newark, NJ",
                "password": raw_pw,
                "confirm_password": raw_pw,
            },
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/fleet", resp.headers["Location"])

        user = get_user_by_email(self.app.db, "jordan.blake@example.com")
        self.assertIsNotNone(user)
        self.assertEqual(user["role"], "customer")
        self.assertNotEqual(user["password_hash"], raw_pw)
        self.assertIsNotNone(user["customer_id"])

        customer = get_customer(self.app.db, user["customer_id"])
        self.assertIsNotNone(customer)
        self.assertEqual(customer["customer_name"], "Jordan Blake")
        self.assertEqual(customer["customer_email"], "jordan.blake@example.com")

        # Logout and log back in with the newly registered credentials
        csrf = self._get_csrf("/fleet")
        logout_resp = self.client.post("/logout", data={"csrf_token": csrf})
        self.assertEqual(logout_resp.status_code, 302)

        csrf = self._get_csrf("/login")
        login_resp = self.client.post(
            "/login",
            data={
                "csrf_token": csrf,
                "email": "jordan.blake@example.com",
                "password": raw_pw,
            },
            follow_redirects=False,
        )
        self.assertEqual(login_resp.status_code, 302)

    def test_demo_customer_and_admin_logins(self) -> None:
        self._login_demo("customer")
        rentals_resp = self.client.get("/my-rentals")
        self.assertEqual(rentals_resp.status_code, 200)
        self.assertIn("Alice Thompson", rentals_resp.get_data(as_text=True))

        csrf = self._get_csrf("/my-rentals")
        self.client.post("/logout", data={"csrf_token": csrf})

        self._login_demo("admin")
        admin_resp = self.client.get("/admin")
        self.assertEqual(admin_resp.status_code, 200)
        self.assertIn("Olivia Martinez", admin_resp.get_data(as_text=True))

    def test_csrf_missing_returns_403(self) -> None:
        resp_login = self.client.post(
            "/login",
            data={"email": "alice.t@email.com", "password": "Customer123!"},
        )
        self.assertEqual(resp_login.status_code, 403)

        resp_demo = self.client.post("/demo-login/customer", data={})
        self.assertEqual(resp_demo.status_code, 403)

    def test_rbac_unauthenticated_redirects_and_customer_gets_403_on_admin(self) -> None:
        resp_rentals = self.client.get("/my-rentals", follow_redirects=False)
        self.assertEqual(resp_rentals.status_code, 302)
        self.assertIn("/login", resp_rentals.headers["Location"])

        resp_admin = self.client.get("/admin", follow_redirects=False)
        self.assertEqual(resp_admin.status_code, 302)
        self.assertIn("/login", resp_admin.headers["Location"])

        resp_metrics_anon = self.client.get("/api/admin/metrics")
        self.assertEqual(resp_metrics_anon.status_code, 401)

        # Log in as customer and try admin endpoints
        self._login_demo("customer")
        resp_admin_cust = self.client.get("/admin")
        self.assertEqual(resp_admin_cust.status_code, 403)

        resp_metrics_cust = self.client.get("/api/admin/metrics")
        self.assertEqual(resp_metrics_cust.status_code, 403)


class TestBookingLifecycle(ApexDriveTestBase):
    """Verify atomic booking, overlap prevention, maintenance block, and returns."""

    def test_atomic_booking_and_return_flow(self) -> None:
        self._login_demo("customer")
        car_before = get_car_detail(self.app.db, 1)
        self.assertEqual(car_before["rental_status"], "Available")
        rentals_before = list_customer_rentals(self.app.db, 1)

        csrf = self._get_csrf("/cars/1")
        book_resp = self.client.post(
            "/book/1",
            data={
                "csrf_token": csrf,
                "start_date": "2027-07-10",
                "end_date": "2027-07-13",
                "payment_method": "Credit Card",
            },
            follow_redirects=False,
        )
        self.assertEqual(book_resp.status_code, 302)
        self.assertIn("/my-rentals", book_resp.headers["Location"])

        car_after = get_car_detail(self.app.db, 1)
        self.assertEqual(car_after["rental_status"], "Rented")

        rentals_after = list_customer_rentals(self.app.db, 1)
        self.assertEqual(len(rentals_after), len(rentals_before) + 1)
        newest = rentals_after[0]
        self.assertEqual(newest["car_id"], 1)
        self.assertEqual(newest["start_date"], "2027-07-10")
        self.assertEqual(newest["end_date"], "2027-07-13")
        self.assertAlmostEqual(float(newest["total_cost"]), 3 * 58.0, places=2)
        self.assertAlmostEqual(float(newest["amount_paid"]), 3 * 58.0, places=2)
        self.assertTrue(newest["is_active"])

        # Return rental restores Available
        csrf = self._get_csrf("/my-rentals")
        ret_resp = self.client.post(
            f"/my-rentals/{newest['rental_id']}/return",
            data={"csrf_token": csrf},
            follow_redirects=False,
        )
        self.assertEqual(ret_resp.status_code, 302)
        self.assertEqual(get_car_detail(self.app.db, 1)["rental_status"], "Available")

    def test_overlapping_dates_and_maintenance_cars_rejected(self) -> None:
        # Car 1 already has seeded rental 2025-01-10..2025-01-15 in RENTAL_AGREEMENT
        avail_overlap = check_car_availability(self.app.db, 1, "2025-01-12", "2025-01-14")
        self.assertFalse(avail_overlap["available"])
        self.assertIn("overlapping", avail_overlap["reason"].lower())

        with self.assertRaises(BookingError):
            create_booking_atomic(
                self.app.db,
                car_id=1,
                customer_id=1,
                start_date="2025-01-12",
                end_date="2025-01-14",
                payment_method="Credit Card",
            )

        # Car 13 is Under Maintenance
        car_maint = get_car_detail(self.app.db, 13)
        self.assertEqual(car_maint["rental_status"], "Under Maintenance")
        avail_maint = check_car_availability(self.app.db, 13, "2027-08-01", "2027-08-03")
        self.assertFalse(avail_maint["available"])

        with self.assertRaises(BookingError):
            create_booking_atomic(
                self.app.db,
                car_id=13,
                customer_id=1,
                start_date="2027-08-01",
                end_date="2027-08-03",
                payment_method="Credit Card",
            )


class TestAdminCrudOperations(ApexDriveTestBase):
    """Verify Admin CRUD for fleet, maintenance, rentals/payments, branches, staff, and customers."""

    def setUp(self) -> None:
        super().setUp()
        self._login_demo("admin")

    def test_car_crud_lifecycle(self) -> None:
        csrf = self._get_csrf("/admin/fleet")
        # Create
        resp_add = self.client.post(
            "/admin/fleet/add",
            data={
                "csrf_token": csrf,
                "brand": "Volvo",
                "model": "XC60",
                "year_of_manufacture": "2026",
                "license_plate_number": "NJ-TEST99",
                "category": "SUV",
                "rental_status": "Available",
                "branch_id": "1",
                "daily_rate": "110.00",
                "seats": "5",
                "transmission": "Automatic",
                "fuel_type": "Hybrid",
            },
        )
        self.assertEqual(resp_add.status_code, 302)
        cars = list_cars(self.app.db, search="NJ-TEST99")
        self.assertEqual(len(cars), 1)
        new_car_id = cars[0]["car_id"]

        # Edit
        resp_edit = self.client.post(
            f"/admin/fleet/{new_car_id}/edit",
            data={
                "csrf_token": csrf,
                "brand": "Volvo",
                "model": "XC60 Recharge",
                "year_of_manufacture": "2026",
                "license_plate_number": "NJ-TEST99",
                "category": "SUV",
                "rental_status": "Available",
                "branch_id": "2",
                "daily_rate": "115.00",
                "seats": "5",
                "transmission": "Automatic",
                "fuel_type": "Hybrid",
            },
        )
        self.assertEqual(resp_edit.status_code, 302)
        updated = get_car_detail(self.app.db, new_car_id)
        self.assertEqual(updated["model"], "XC60 Recharge")
        self.assertAlmostEqual(float(updated["daily_rate"]), 115.0, places=2)

        # Status toggle
        resp_status = self.client.post(
            f"/admin/fleet/{new_car_id}/status",
            data={"csrf_token": csrf, "rental_status": "Under Maintenance"},
        )
        self.assertEqual(resp_status.status_code, 302)
        self.assertEqual(get_car_detail(self.app.db, new_car_id)["rental_status"], "Under Maintenance")

        # Delete
        resp_del = self.client.post(
            f"/admin/fleet/{new_car_id}/delete",
            data={"csrf_token": csrf},
        )
        self.assertEqual(resp_del.status_code, 302)
        self.assertIsNone(get_car_detail(self.app.db, new_car_id))

    def test_maintenance_log_resolve_and_delete(self) -> None:
        csrf = self._get_csrf("/admin/maintenance")
        resp_add = self.client.post(
            "/admin/maintenance/add",
            data={
                "csrf_token": csrf,
                "car_id": "6",
                "maintenance_date": "2026-06-15",
                "description": "Brake fluid flush",
                "cost": "145.50",
                "set_under_maintenance": "on",
            },
        )
        self.assertEqual(resp_add.status_code, 302)
        self.assertEqual(get_car_detail(self.app.db, 6)["rental_status"], "Under Maintenance")

        records = [r for r in list_maintenance(self.app.db) if r["description"] == "Brake fluid flush"]
        self.assertEqual(len(records), 1)
        maint_id = records[0]["maintenance_id"]

        # Resolve back to Available
        resp_resolve = self.client.post(
            "/admin/maintenance/6/resolve",
            data={"csrf_token": csrf},
        )
        self.assertEqual(resp_resolve.status_code, 302)
        self.assertEqual(get_car_detail(self.app.db, 6)["rental_status"], "Available")

        # Delete maintenance entry
        resp_del = self.client.post(
            f"/admin/maintenance/{maint_id}/delete",
            data={"csrf_token": csrf},
        )
        self.assertEqual(resp_del.status_code, 302)
        remaining = [r for r in list_maintenance(self.app.db) if r["maintenance_id"] == maint_id]
        self.assertEqual(len(remaining), 0)

    def test_manual_rental_add_payment_and_return(self) -> None:
        csrf = self._get_csrf("/admin/rentals")
        resp_add = self.client.post(
            "/admin/rentals/add",
            data={
                "csrf_token": csrf,
                "car_id": "3",
                "customer_id": "2",
                "start_date": "2027-09-01",
                "end_date": "2027-09-03",
                "payment_method": "Cash",
            },
        )
        self.assertEqual(resp_add.status_code, 302)
        rentals = list_customer_rentals(self.app.db, 2)
        created = [r for r in rentals if r["car_id"] == 3 and r["start_date"] == "2027-09-01"]
        self.assertEqual(len(created), 1)
        rental_id = created[0]["rental_id"]

        # Add extra payment
        resp_pay = self.client.post(
            "/admin/payments/add",
            data={
                "csrf_token": csrf,
                "rental_id": str(rental_id),
                "payment_amount": "50.00",
                "payment_method": "Credit Card",
                "payment_date": "2027-09-02",
            },
        )
        self.assertEqual(resp_pay.status_code, 302)
        updated_rental = [r for r in list_customer_rentals(self.app.db, 2) if r["rental_id"] == rental_id][0]
        self.assertEqual(updated_rental["payment_count"], 2)

        # Return rental via admin
        resp_ret = self.client.post(
            f"/admin/rentals/{rental_id}/return",
            data={"csrf_token": csrf},
        )
        self.assertEqual(resp_ret.status_code, 302)
        self.assertEqual(get_car_detail(self.app.db, 3)["rental_status"], "Available")

    def test_branch_and_staff_crud(self) -> None:
        csrf = self._get_csrf("/admin/operations")
        # Add branch
        resp_b_add = self.client.post(
            "/admin/branches/add",
            data={
                "csrf_token": csrf,
                "branch_city": "Hoboken",
                "branch_address": "100 Washington St",
                "contact_info": "201-555-0199",
            },
        )
        self.assertEqual(resp_b_add.status_code, 302)
        branches = [b for b in list_branches(self.app.db) if b["branch_city"] == "Hoboken"]
        self.assertEqual(len(branches), 1)
        branch_id = branches[0]["branch_id"]

        # Edit branch
        resp_b_edit = self.client.post(
            f"/admin/branches/{branch_id}/edit",
            data={
                "csrf_token": csrf,
                "branch_city": "Hoboken Terminal",
                "branch_address": "1 Hudson Pl",
                "contact_info": "201-555-0188",
            },
        )
        self.assertEqual(resp_b_edit.status_code, 302)
        updated_b = [b for b in list_branches(self.app.db) if b["branch_id"] == branch_id][0]
        self.assertEqual(updated_b["branch_city"], "Hoboken Terminal")
        self.assertEqual(updated_b["contact_info"], "201-555-0188")

        # Add staff
        resp_s_add = self.client.post(
            "/admin/staff/add",
            data={
                "csrf_token": csrf,
                "employee_name": "Elena Brooks",
                "role": "Clerk",
                "salary": "44000",
                "branch_id": str(branch_id),
            },
        )
        self.assertEqual(resp_s_add.status_code, 302)
        staff = [s for s in list_staff(self.app.db) if s["employee_name"] == "Elena Brooks"]
        self.assertEqual(len(staff), 1)
        emp_id = staff[0]["employee_id"]

        # Edit staff
        resp_s_edit = self.client.post(
            f"/admin/staff/{emp_id}/edit",
            data={
                "csrf_token": csrf,
                "employee_name": "Elena Brooks",
                "role": "Manager",
                "salary": "62000",
                "branch_id": str(branch_id),
            },
        )
        self.assertEqual(resp_s_edit.status_code, 302)
        updated_s = [s for s in list_staff(self.app.db) if s["employee_id"] == emp_id][0]
        self.assertEqual(updated_s["role"], "Manager")

        # Delete staff
        resp_s_del = self.client.post(
            f"/admin/staff/{emp_id}/delete",
            data={"csrf_token": csrf},
        )
        self.assertEqual(resp_s_del.status_code, 302)
        self.assertEqual(
            len([s for s in list_staff(self.app.db) if s["employee_id"] == emp_id]), 0
        )

    def test_fk_protected_customer_delete_graceful_error(self) -> None:
        # Repository raises ConflictError cleanly
        with self.assertRaises(ConflictError):
            delete_customer(self.app.db, 1)

        # HTTP route flashes friendly error and preserves customer record
        csrf = self._get_csrf("/admin/customers")
        resp = self.client.post(
            "/admin/customers/1/delete",
            data={"csrf_token": csrf},
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Cannot delete customer", html)
        self.assertIsNotNone(get_customer(self.app.db, 1))

    def test_customer_add_edit_and_delete_unreferenced(self) -> None:
        csrf = self._get_csrf("/admin/customers")
        resp_add = self.client.post(
            "/admin/customers/add",
            data={
                "csrf_token": csrf,
                "customer_name": "Noah Sterling",
                "date_of_birth": "1992-03-20",
                "phone": "973-555-7777",
                "customer_email": "noah.sterling@example.com",
                "customer_address": "88 Bergen St, Newark, NJ",
            },
        )
        self.assertEqual(resp_add.status_code, 302)

        resp_list = self.client.get("/admin/customers")
        self.assertEqual(resp_list.status_code, 200)
        self.assertIn("Noah Sterling", resp_list.get_data(as_text=True))

        # Find created customer ID via repository
        from app.db.repositories import list_customers

        matches = [c for c in list_customers(self.app.db) if c["customer_email"] == "noah.sterling@example.com"]
        self.assertEqual(len(matches), 1)
        cid = matches[0]["customer_id"]

        resp_edit = self.client.post(
            f"/admin/customers/{cid}/edit",
            data={
                "csrf_token": csrf,
                "customer_name": "Noah Sterling Jr.",
                "date_of_birth": "1992-03-20",
                "phone": "973-555-8888",
                "customer_email": "noah.sterling@example.com",
                "customer_address": "90 Bergen St, Newark, NJ",
            },
        )
        self.assertEqual(resp_edit.status_code, 302)
        self.assertEqual(get_customer(self.app.db, cid)["customer_name"], "Noah Sterling Jr.")

        resp_del = self.client.post(
            f"/admin/customers/{cid}/delete",
            data={"csrf_token": csrf},
        )
        self.assertEqual(resp_del.status_code, 302)
        self.assertIsNone(get_customer(self.app.db, cid))


class TestJsonApiEndpoints(ApexDriveTestBase):
    """Verify public and admin JSON API endpoints."""

    def test_api_health(self) -> None:
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["backend"], "sqlite")
        self.assertEqual(data["counts"]["cars"], 15)
        self.assertEqual(data["counts"]["branches"], 5)
        self.assertEqual(data["counts"]["users"], 2)

    def test_api_cars_filters(self) -> None:
        resp_all = self.client.get("/api/cars")
        self.assertEqual(resp_all.status_code, 200)
        self.assertEqual(resp_all.get_json()["count"], 15)

        resp_ev = self.client.get("/api/cars?category=EV&sort=price_asc")
        self.assertEqual(resp_ev.status_code, 200)
        ev_data = resp_ev.get_json()
        self.assertEqual(ev_data["count"], 3)
        prices = [c["daily_rate"] for c in ev_data["cars"]]
        self.assertEqual(prices, sorted(prices))

        resp_search = self.client.get("/api/cars?search=Model+3")
        self.assertEqual(resp_search.status_code, 200)
        self.assertEqual(resp_search.get_json()["count"], 1)
        self.assertEqual(resp_search.get_json()["cars"][0]["brand"], "Tesla")

    def test_api_car_availability(self) -> None:
        resp = self.client.get(
            "/api/cars/1/availability?start_date=2027-07-01&end_date=2027-07-05"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["available"])
        self.assertEqual(data["days"], 4)
        self.assertAlmostEqual(data["daily_rate"], 58.0, places=2)
        self.assertAlmostEqual(data["total_cost"], 232.0, places=2)

        resp_bad = self.client.get("/api/cars/1/availability")
        self.assertEqual(resp_bad.status_code, 400)

    def test_api_admin_metrics(self) -> None:
        self._login_demo("admin")
        resp = self.client.get("/api/admin/metrics")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        for key in (
            "total_revenue",
            "maintenance_spend",
            "active_rentals",
            "total_cars",
            "revenue_by_payment_method",
            "revenue_by_category",
            "fleet_status_breakdown",
            "revenue_by_branch",
        ):
            self.assertIn(key, data)
        self.assertEqual(data["total_cars"], 15)


class TestStaticAssetsAndPages(ApexDriveTestBase):
    """Verify public pages render cleanly and all 10 studio car PNGs exist."""

    def test_all_10_car_pngs_exist_and_non_empty(self) -> None:
        cars_dir = Path(__file__).resolve().parent.parent / "app" / "static" / "images" / "cars"
        expected_pngs = [
            "camry_sedan.png",
            "civic_hatchback.png",
            "pilot_suv.png",
            "elantra_sedan.png",
            "corolla_cross_suv.png",
            "bmw3_luxury.png",
            "model3_ev.png",
            "rav4_suv.png",
            "ioniq5_ev.png",
            "audi_q5_luxury.png",
        ]
        for filename in expected_pngs:
            fpath = cars_dir / filename
            self.assertTrue(fpath.is_file(), f"Missing car PNG: {fpath}")
            self.assertGreater(fpath.stat().st_size, 0, f"Empty car PNG: {fpath}")

    def test_public_pages_render_200(self) -> None:
        for path in ("/", "/fleet", "/cars/1", "/locations", "/login", "/signup"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"Expected 200 for {path}")

    def test_3d_showroom_and_storefront_assets_exist_and_non_empty(self) -> None:
        static_dir = Path(__file__).resolve().parent.parent / "app" / "static"
        expected_assets = [
            "models/showroom_gt.glb",
            "models/showroom_gt_ao.png",
            "models/studio_env.hdr",
            "js/car3d.js",
            "css/storefront.css",
            "vendor/three/three.module.min.js",
            "vendor/three/loaders/GLTFLoader.js",
            "vendor/three/loaders/DRACOLoader.js",
            "vendor/three/loaders/RGBELoader.js",
            "vendor/three/utils/BufferGeometryUtils.js",
            "vendor/three/environments/RoomEnvironment.js",
            "vendor/three/controls/OrbitControls.js",
            "vendor/draco/draco_decoder.js",
            "vendor/draco/draco_wasm_wrapper.js",
            "vendor/draco/draco_decoder.wasm",
        ]
        for rel_path in expected_assets:
            fpath = static_dir / rel_path
            self.assertTrue(fpath.is_file(), f"Missing 3D/storefront asset: {fpath}")
            self.assertGreater(fpath.stat().st_size, 0, f"Empty 3D/storefront asset: {fpath}")

    def test_storefront_and_admin_editorial_markup(self) -> None:
        home_resp = self.client.get("/")
        self.assertEqual(home_resp.status_code, 200)
        home_html = home_resp.get_data(as_text=True)
        self.assertNotIn("db-pill-dot", home_html)
        self.assertNotIn("db-pill", home_html)
        self.assertIn('id="hero-car-stage"', home_html)
        self.assertIn("car3d.js", home_html)

        fleet_resp = self.client.get("/fleet")
        self.assertEqual(fleet_resp.status_code, 200)
        fleet_html = fleet_resp.get_data(as_text=True)
        self.assertNotIn("db-pill-dot", fleet_html)
        self.assertNotIn("db-pill", fleet_html)

        self._login_demo("admin")
        admin_resp = self.client.get("/admin")
        self.assertEqual(admin_resp.status_code, 200)
        admin_html = admin_resp.get_data(as_text=True)
        self.assertNotIn("db-pill-dot", admin_html)


if __name__ == "__main__":
    unittest.main()
