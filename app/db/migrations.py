"""Idempotent schema migrations and seed data for Oracle 19c and SQLite."""

from __future__ import annotations

import argparse
from typing import Any
from werkzeug.security import generate_password_hash

from app.config import Config
from app.db.connection import DatabaseManager


SEED_BRANCHES = [
    (1, "Newark", "120 Broad St"),
    (2, "Passaic", "121 Broadway Ave"),
    (3, "Paterson", "12 Main Ave"),
    (4, "Clifton", "1 Lexington Ave"),
    (5, "Wayne", "1st Street"),
]

SEED_BRANCH_CONTACTS = [
    (1, "973-555-0101"),
    (2, "973-555-0102"),
    (3, "973-555-0103"),
    (4, "973-555-0104"),
    (5, "973-555-0105"),
]

SEED_STAFF = [
    (1, "Olivia Martinez", "Manager", 75000.0, 1),
    (2, "Daniel Kim", "Clerk", 38000.0, 1),
    (3, "Marcus Green", "Mechanic", 45000.0, 2),
    (4, "Sofia Patel", "Clerk", 42000.0, 3),
    (5, "Lucas Rivera", "Clerk", 39000.0, 5),
]

SEED_CUSTOMERS = [
    (1, "Alice Thompson", "1990-04-12", "973-555-1001", "alice.t@email.com", "12 Oak St, Newark, NJ"),
    (2, "Brian Lee", "1985-09-30", "973-555-1002", "brian.lee@email.com", "98 Pine Ave, Paterson, NJ"),
    (3, "Carla Gomez", "1995-01-22", "201-555-1003", "carla.g@email.com", "55 Elm St, Jersey City, NJ"),
    (4, "David Nguyen", "1988-07-15", "201-555-1004", "david.n@email.com", "7 Maple Dr, Hoboken, NJ"),
    (5, "Eva Rossi", "2001-11-05", "908-555-1005", "eva.rossi@email.com", "230 River Rd, Elizabeth, NJ"),
    (6, "Frank Miller", "1979-03-18", "609-555-1006", "frank.m@email.com", "3 Lake Ln, Trenton, NJ"),
]

SEED_CARS = [
    {
        "car_id": 1,
        "license_plate_number": "NJ-AB1234",
        "brand": "Toyota",
        "model": "Camry",
        "category": "Sedan",
        "year_of_manufacture": 2022,
        "rental_status": "Available",
        "branch_id": 1,
        "daily_rate": 58.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Gasoline",
        "image_url": "/static/images/cars/camry_sedan.png",
        "description": "Reliable midsize sedan with smooth highway comfort, Apple CarPlay, and adaptive cruise control.",
    },
    {
        "car_id": 2,
        "license_plate_number": "NJ-CD5678",
        "brand": "Honda",
        "model": "Civic",
        "category": "Hatchback",
        "year_of_manufacture": 2021,
        "rental_status": "Rented",
        "branch_id": 1,
        "daily_rate": 52.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Gasoline",
        "image_url": "/static/images/cars/civic_hatchback.png",
        "description": "Agile urban hatchback offering versatile cargo space and standout fuel efficiency for NJ commutes.",
    },
    {
        "car_id": 3,
        "license_plate_number": "NJ-AB1233",
        "brand": "Honda",
        "model": "Pilot",
        "category": "SUV",
        "year_of_manufacture": 2026,
        "rental_status": "Available",
        "branch_id": 2,
        "daily_rate": 89.0,
        "seats": 8,
        "transmission": "Automatic",
        "fuel_type": "Gasoline",
        "image_url": "/static/images/cars/pilot_suv.png",
        "description": "Full-size 8-passenger three-row SUV ideal for family road trips and group airport transfers.",
    },
    {
        "car_id": 4,
        "license_plate_number": "NJ-AB1235",
        "brand": "Hyundai",
        "model": "Elantra",
        "category": "Sedan",
        "year_of_manufacture": 2026,
        "rental_status": "Available",
        "branch_id": 3,
        "daily_rate": 54.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Gasoline",
        "image_url": "/static/images/cars/elantra_sedan.png",
        "description": "Modern compact sedan featuring dual digital displays, lane-keep assist, and generous legroom.",
    },
    {
        "car_id": 5,
        "license_plate_number": "NJ-AB1236",
        "brand": "Toyota",
        "model": "Corolla Cross",
        "category": "SUV",
        "year_of_manufacture": 2026,
        "rental_status": "Available",
        "branch_id": 4,
        "daily_rate": 68.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Hybrid",
        "image_url": "/static/images/cars/corolla_cross_suv.png",
        "description": "All-weather hybrid crossover blending elevated visibility with low-emission city economy.",
    },
    {
        "car_id": 6,
        "license_plate_number": "NJ-LX3301",
        "brand": "BMW",
        "model": "330i xDrive",
        "category": "Luxury",
        "year_of_manufacture": 2025,
        "rental_status": "Available",
        "branch_id": 1,
        "daily_rate": 125.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Gasoline",
        "image_url": "/static/images/cars/bmw3_luxury.png",
        "description": "Executive all-wheel-drive sport sedan with leather interior, panoramic moonroof, and twin-power turbo.",
    },
    {
        "car_id": 7,
        "license_plate_number": "NJ-EV3002",
        "brand": "Tesla",
        "model": "Model 3",
        "category": "EV",
        "year_of_manufacture": 2025,
        "rental_status": "Available",
        "branch_id": 1,
        "daily_rate": 95.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Electric",
        "image_url": "/static/images/cars/model3_ev.png",
        "description": "Zero-emission long-range electric sedan with instant torque, Autopilot hardware, and Supercharger access.",
    },
    {
        "car_id": 8,
        "license_plate_number": "NJ-SV4403",
        "brand": "Toyota",
        "model": "RAV4 Hybrid",
        "category": "SUV",
        "year_of_manufacture": 2025,
        "rental_status": "Available",
        "branch_id": 2,
        "daily_rate": 76.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Hybrid",
        "image_url": "/static/images/cars/rav4_suv.png",
        "description": "Versatile AWD hybrid SUV built for weekend escapes with roof rails and spacious rear cargo.",
    },
    {
        "car_id": 9,
        "license_plate_number": "NJ-EV5504",
        "brand": "Hyundai",
        "model": "Ioniq 5",
        "category": "EV",
        "year_of_manufacture": 2025,
        "rental_status": "Available",
        "branch_id": 3,
        "daily_rate": 92.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Electric",
        "image_url": "/static/images/cars/ioniq5_ev.png",
        "description": "Ultra-fast charging electric crossover with lounge-style flat floor cabin and whisper-quiet ride.",
    },
    {
        "car_id": 10,
        "license_plate_number": "NJ-LX5005",
        "brand": "Audi",
        "model": "Q5 Quattro",
        "category": "Luxury",
        "year_of_manufacture": 2024,
        "rental_status": "Available",
        "branch_id": 5,
        "daily_rate": 135.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Gasoline",
        "image_url": "/static/images/cars/audi_q5_luxury.png",
        "description": "Refined luxury SUV featuring Quattro AWD, Virtual Cockpit navigation, and acoustic glass cabin.",
    },
    {
        "car_id": 11,
        "license_plate_number": "NJ-SD2006",
        "brand": "Nissan",
        "model": "Altima",
        "category": "Sedan",
        "year_of_manufacture": 2024,
        "rental_status": "Available",
        "branch_id": 4,
        "daily_rate": 56.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Gasoline",
        "image_url": "/static/images/cars/elantra_sedan.png",
        "description": "Comfortable daily driver with Zero Gravity seating, blind-spot warning, and effortless highway poise.",
    },
    {
        "car_id": 12,
        "license_plate_number": "NJ-HB3007",
        "brand": "Mazda",
        "model": "Mazda3 Turbo",
        "category": "Hatchback",
        "year_of_manufacture": 2024,
        "rental_status": "Available",
        "branch_id": 5,
        "daily_rate": 62.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Gasoline",
        "image_url": "/static/images/cars/civic_hatchback.png",
        "description": "Sport-tuned hatchback combining upscale cabin finishes with responsive turbocharged acceleration.",
    },
    {
        "car_id": 13,
        "license_plate_number": "NJ-LX3008",
        "brand": "Mercedes-Benz",
        "model": "C300",
        "category": "Luxury",
        "year_of_manufacture": 2025,
        "rental_status": "Under Maintenance",
        "branch_id": 2,
        "daily_rate": 140.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Hybrid",
        "image_url": "/static/images/cars/bmw3_luxury.png",
        "description": "Mild-hybrid luxury sedan currently undergoing scheduled multi-point inspection and detailing.",
    },
    {
        "car_id": 14,
        "license_plate_number": "NJ-SV6009",
        "brand": "Subaru",
        "model": "Outback",
        "category": "SUV",
        "year_of_manufacture": 2024,
        "rental_status": "Available",
        "branch_id": 3,
        "daily_rate": 74.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Gasoline",
        "image_url": "/static/images/cars/rav4_suv.png",
        "description": "Symmetrical all-wheel-drive wagon SUV ready for mountain trails, rain, and NJ winter roads.",
    },
    {
        "car_id": 15,
        "license_plate_number": "NJ-EV6010",
        "brand": "Kia",
        "model": "EV6 GT-Line",
        "category": "EV",
        "year_of_manufacture": 2025,
        "rental_status": "Available",
        "branch_id": 4,
        "daily_rate": 98.0,
        "seats": 5,
        "transmission": "Automatic",
        "fuel_type": "Electric",
        "image_url": "/static/images/cars/ioniq5_ev.png",
        "description": "Sculpted electric grand tourer with dual-motor AWD, augmented reality HUD, and 800V DC fast charge.",
    },
]

SEED_RENTALS = [
    (1, "2025-01-10", "2025-01-15", 45.0, 225.0, 1, 1),
    (2, "2025-02-01", "2025-02-08", 60.0, 420.0, 3, 2),
    (3, "2025-03-05", "2025-03-07", 55.0, 110.0, 4, 3),
    (4, "2025-03-20", "2025-03-30", 40.0, 400.0, 2, 5),
    (5, "2025-04-02", "2025-04-09", 85.0, 595.0, 5, 4),
]

SEED_PAYMENTS = [
    (1, "2025-01-10", 100.0, "Credit Card", 1),
    (2, "2025-01-15", 125.0, "Cash", 1),
    (3, "2025-02-01", 420.0, "Online Transfer", 2),
    (4, "2025-03-05", 110.0, "Credit Card", 3),
    (5, "2025-03-20", 400.0, "Cash", 4),
    (6, "2025-04-02", 595.0, "Credit Card", 5),
]

SEED_MAINTENANCE = [
    (1, 1, "2024-12-20", "Initial inspection and oil change", 60.0),
    (2, 2, "2025-01-05", "Tire rotation", 40.0),
    (3, 3, "2025-01-28", "Brake pad replacement", 220.0),
    (4, 4, "2025-03-10", "Engine diagnostic and repair", 540.0),
    (5, 5, "2025-03-15", "Battery replacement", 180.0),
]

ORACLE_CAR_COLUMNS = [
    ("DAILY_RATE", "DAILY_RATE NUMBER(8,2) DEFAULT 65 NOT NULL"),
    ("SEATS", "SEATS NUMBER(2) DEFAULT 5 NOT NULL"),
    ("TRANSMISSION", "TRANSMISSION VARCHAR2(20) DEFAULT 'Automatic' NOT NULL"),
    ("FUEL_TYPE", "FUEL_TYPE VARCHAR2(20) DEFAULT 'Gasoline' NOT NULL"),
    ("IMAGE_URL", "IMAGE_URL VARCHAR2(255) DEFAULT '/static/images/cars/camry_sedan.png' NOT NULL"),
    (
        "DESCRIPTION",
        "DESCRIPTION VARCHAR2(500) DEFAULT 'Well-maintained fleet vehicle ready for pickup.' NOT NULL",
    ),
]

ORACLE_SEQUENCES = [
    ("SEQ_BRANCH", "BRANCH", "BRANCH_ID"),
    ("SEQ_STAFF", "STAFF", "EMPLOYEE_ID"),
    ("SEQ_CUSTOMER", "CUSTOMER", "CUSTOMER_ID"),
    ("SEQ_CAR", "CAR", "CAR_ID"),
    ("SEQ_RENTAL", "RENTAL_AGREEMENT", "RENTAL_ID"),
    ("SEQ_PAYMENT", "PAYMENT", "PAYMENT_ID"),
    ("SEQ_MAINTENANCE", "MAINTENANCE", "MAINTENANCE_ID"),
    ("SEQ_APP_USER", "APP_USER", "USER_ID"),
]


def _demo_users() -> list[dict[str, Any]]:
    return [
        {
            "user_id": 1,
            "email": "alice.t@email.com",
            "password_hash": generate_password_hash("Customer123!"),
            "role": "customer",
            "customer_id": 1,
            "employee_id": None,
        },
        {
            "user_id": 2,
            "email": "olivia.m@apexdrive.com",
            "password_hash": generate_password_hash("Admin123!"),
            "role": "admin",
            "customer_id": None,
            "employee_id": 1,
        },
    ]


def migrate_sqlite(db: DatabaseManager) -> None:
    """Create all 9 tables and idempotently seed demo data on SQLite."""
    with db.connect() as conn:
        cur = conn.cursor()
        cur.executescript(
            """
            PRAGMA foreign_keys = ON;

            CREATE TABLE IF NOT EXISTS BRANCH (
                BRANCH_ID INTEGER PRIMARY KEY,
                BRANCH_CITY TEXT NOT NULL,
                BRANCH_ADDRESS TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS BRANCH_CONTACT (
                BRANCH_ID INTEGER PRIMARY KEY,
                CONTACT_INFO TEXT NOT NULL,
                FOREIGN KEY (BRANCH_ID) REFERENCES BRANCH(BRANCH_ID)
            );

            CREATE TABLE IF NOT EXISTS STAFF (
                EMPLOYEE_ID INTEGER PRIMARY KEY,
                EMPLOYEE_NAME TEXT,
                ROLE TEXT NOT NULL,
                SALARY REAL NOT NULL,
                BRANCH_ID INTEGER NOT NULL,
                FOREIGN KEY (BRANCH_ID) REFERENCES BRANCH(BRANCH_ID)
            );

            CREATE TABLE IF NOT EXISTS CUSTOMER (
                CUSTOMER_ID INTEGER PRIMARY KEY,
                CUSTOMER_NAME TEXT NOT NULL,
                DATE_OF_BIRTH TEXT NOT NULL,
                PHONE TEXT NOT NULL,
                CUSTOMER_EMAIL TEXT NOT NULL,
                CUSTOMER_ADDRESS TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS CAR (
                CAR_ID INTEGER PRIMARY KEY,
                LICENSE_PLATE_NUMBER TEXT NOT NULL UNIQUE,
                MODEL TEXT NOT NULL,
                BRAND TEXT NOT NULL,
                CATEGORY TEXT NOT NULL,
                YEAR_OF_MANUFACTURE INTEGER NOT NULL,
                RENTAL_STATUS TEXT NOT NULL DEFAULT 'Available'
                    CHECK (rental_status IN ('Available', 'Rented', 'Under Maintenance')),
                BRANCH_ID INTEGER NOT NULL,
                DAILY_RATE REAL NOT NULL DEFAULT 65,
                SEATS INTEGER NOT NULL DEFAULT 5,
                TRANSMISSION TEXT NOT NULL DEFAULT 'Automatic',
                FUEL_TYPE TEXT NOT NULL DEFAULT 'Gasoline',
                IMAGE_URL TEXT NOT NULL DEFAULT '/static/images/cars/camry_sedan.png',
                DESCRIPTION TEXT NOT NULL DEFAULT 'Well-maintained fleet vehicle ready for pickup.',
                FOREIGN KEY (BRANCH_ID) REFERENCES BRANCH(BRANCH_ID)
            );

            CREATE TABLE IF NOT EXISTS RENTAL_AGREEMENT (
                RENTAL_ID INTEGER PRIMARY KEY,
                START_DATE TEXT NOT NULL,
                END_DATE TEXT NOT NULL,
                DAILY_RATE REAL NOT NULL,
                TOTAL_COST REAL NOT NULL,
                CAR_ID INTEGER NOT NULL,
                CUSTOMER_ID INTEGER NOT NULL,
                CHECK (end_date >= start_date),
                FOREIGN KEY (CAR_ID) REFERENCES CAR(CAR_ID),
                FOREIGN KEY (CUSTOMER_ID) REFERENCES CUSTOMER(CUSTOMER_ID)
            );

            CREATE TABLE IF NOT EXISTS PAYMENT (
                PAYMENT_ID INTEGER PRIMARY KEY,
                PAYMENT_DATE TEXT NOT NULL,
                PAYMENT_AMOUNT REAL NOT NULL,
                PAYMENT_METHOD TEXT NOT NULL,
                RENTAL_ID INTEGER NOT NULL,
                FOREIGN KEY (RENTAL_ID) REFERENCES RENTAL_AGREEMENT(RENTAL_ID)
            );

            CREATE TABLE IF NOT EXISTS MAINTENANCE (
                MAINTENANCE_ID INTEGER PRIMARY KEY,
                CAR_ID INTEGER NOT NULL,
                MAINTENANCE_DATE TEXT NOT NULL,
                DESCRIPTION TEXT NOT NULL,
                COST REAL NOT NULL,
                FOREIGN KEY (CAR_ID) REFERENCES CAR(CAR_ID)
            );

            CREATE TABLE IF NOT EXISTS APP_USER (
                USER_ID INTEGER PRIMARY KEY,
                EMAIL TEXT NOT NULL UNIQUE,
                PASSWORD_HASH TEXT NOT NULL,
                ROLE TEXT NOT NULL CHECK (role IN ('customer', 'admin')),
                CUSTOMER_ID INTEGER REFERENCES CUSTOMER(CUSTOMER_ID),
                EMPLOYEE_ID INTEGER REFERENCES STAFF(EMPLOYEE_ID),
                CREATED_AT TEXT NOT NULL DEFAULT (DATE('now'))
            );
            """
        )

        # Seed only if table is currently empty so live deletions/edits are preserved across restarts
        cur.execute("SELECT COUNT(*) FROM BRANCH")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                "INSERT OR IGNORE INTO BRANCH (BRANCH_ID, BRANCH_CITY, BRANCH_ADDRESS) VALUES (?, ?, ?)",
                SEED_BRANCHES,
            )

        cur.execute("SELECT COUNT(*) FROM BRANCH_CONTACT")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                "INSERT OR IGNORE INTO BRANCH_CONTACT (BRANCH_ID, CONTACT_INFO) VALUES (?, ?)",
                SEED_BRANCH_CONTACTS,
            )

        cur.execute("SELECT COUNT(*) FROM STAFF")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                "INSERT OR IGNORE INTO STAFF (EMPLOYEE_ID, EMPLOYEE_NAME, ROLE, SALARY, BRANCH_ID) VALUES (?, ?, ?, ?, ?)",
                SEED_STAFF,
            )

        cur.execute("SELECT COUNT(*) FROM CUSTOMER")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                """
                INSERT OR IGNORE INTO CUSTOMER
                    (CUSTOMER_ID, CUSTOMER_NAME, DATE_OF_BIRTH, PHONE, CUSTOMER_EMAIL, CUSTOMER_ADDRESS)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                SEED_CUSTOMERS,
            )

        cur.execute("SELECT COUNT(*) FROM CAR")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                """
                INSERT OR IGNORE INTO CAR (
                    CAR_ID, LICENSE_PLATE_NUMBER, MODEL, BRAND, CATEGORY, YEAR_OF_MANUFACTURE,
                    RENTAL_STATUS, BRANCH_ID, DAILY_RATE, SEATS, TRANSMISSION, FUEL_TYPE,
                    IMAGE_URL, DESCRIPTION
                ) VALUES (
                    :car_id, :license_plate_number, :model, :brand, :category, :year_of_manufacture,
                    :rental_status, :branch_id, :daily_rate, :seats, :transmission, :fuel_type,
                    :image_url, :description
                )
                """,
                SEED_CARS,
            )

        cur.execute("SELECT COUNT(*) FROM RENTAL_AGREEMENT")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                """
                INSERT OR IGNORE INTO RENTAL_AGREEMENT
                    (RENTAL_ID, START_DATE, END_DATE, DAILY_RATE, TOTAL_COST, CAR_ID, CUSTOMER_ID)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                SEED_RENTALS,
            )

        cur.execute("SELECT COUNT(*) FROM PAYMENT")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                """
                INSERT OR IGNORE INTO PAYMENT
                    (PAYMENT_ID, PAYMENT_DATE, PAYMENT_AMOUNT, PAYMENT_METHOD, RENTAL_ID)
                VALUES (?, ?, ?, ?, ?)
                """,
                SEED_PAYMENTS,
            )

        cur.execute("SELECT COUNT(*) FROM MAINTENANCE")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                """
                INSERT OR IGNORE INTO MAINTENANCE
                    (MAINTENANCE_ID, CAR_ID, MAINTENANCE_DATE, DESCRIPTION, COST)
                VALUES (?, ?, ?, ?, ?)
                """,
                SEED_MAINTENANCE,
            )

        for user in _demo_users():
            cur.execute("SELECT 1 FROM APP_USER WHERE LOWER(EMAIL) = LOWER(:email)", {"email": user["email"]})
            if cur.fetchone() is None:
                cur.execute(
                    "SELECT COALESCE(MAX(USER_ID), 0) + 1 FROM APP_USER"
                )
                next_uid = int(cur.fetchone()[0])
                cur.execute(
                    """
                    INSERT INTO APP_USER (USER_ID, EMAIL, PASSWORD_HASH, ROLE, CUSTOMER_ID, EMPLOYEE_ID)
                    VALUES (:user_id, :email, :password_hash, :role, :customer_id, :employee_id)
                    """,
                    {
                        "user_id": next_uid,
                        "email": user["email"],
                        "password_hash": user["password_hash"],
                        "role": user["role"],
                        "customer_id": user["customer_id"],
                        "employee_id": user["employee_id"],
                    },
                )


def migrate_oracle(db: DatabaseManager) -> None:
    """Non-destructively evolve and seed the existing Oracle 19c schema."""
    with db.connect() as conn:
        cur = conn.cursor()

        # 1. Add missing columns on CAR individually
        cur.execute("SELECT COLUMN_NAME FROM USER_TAB_COLUMNS WHERE TABLE_NAME = 'CAR'")
        existing_car_cols = {row[0].upper() for row in cur.fetchall()}
        for col_name, col_ddl in ORACLE_CAR_COLUMNS:
            if col_name not in existing_car_cols:
                cur.execute(f"ALTER TABLE CAR ADD ({col_ddl})")

        # 2. Create APP_USER table if missing
        cur.execute("SELECT TABLE_NAME FROM USER_TABLES WHERE TABLE_NAME = 'APP_USER'")
        if cur.fetchone() is None:
            cur.execute(
                """
                CREATE TABLE APP_USER (
                    USER_ID NUMBER PRIMARY KEY,
                    EMAIL VARCHAR2(120) UNIQUE NOT NULL,
                    PASSWORD_HASH VARCHAR2(255) NOT NULL,
                    ROLE VARCHAR2(20) NOT NULL CHECK (ROLE IN ('customer', 'admin')),
                    CUSTOMER_ID NUMBER REFERENCES CUSTOMER(CUSTOMER_ID),
                    EMPLOYEE_ID NUMBER REFERENCES STAFF(EMPLOYEE_ID),
                    CREATED_AT DATE DEFAULT SYSDATE NOT NULL
                )
                """
            )

        # 3. Fix 3 known seed typos cleanly
        cur.execute(
            """
            UPDATE BRANCH
            SET BRANCH_ADDRESS = '121 Broadway Ave'
            WHERE BRANCH_ID = 2 AND BRANCH_ADDRESS = '121 Brodway Ave'
            """
        )
        cur.execute(
            """
            UPDATE CAR
            SET BRAND = 'Hyundai', MODEL = 'Elantra'
            WHERE CAR_ID = 4 AND (BRAND = 'Huyndai' OR MODEL = 'Elentra')
            """
        )
        cur.execute(
            """
            UPDATE CAR
            SET MODEL = 'Corolla Cross'
            WHERE CAR_ID = 5 AND LOWER(MODEL) = 'corolla'
            """
        )

        # 4. Update metadata on Cars 1-5 (preserving any live rental_status changes)
        for car in SEED_CARS[:5]:
            cur.execute(
                """
                UPDATE CAR
                SET DAILY_RATE = :daily_rate,
                    SEATS = :seats,
                    TRANSMISSION = :transmission,
                    FUEL_TYPE = :fuel_type,
                    IMAGE_URL = :image_url,
                    DESCRIPTION = :description
                WHERE LICENSE_PLATE_NUMBER = :license_plate_number
                """,
                {
                    "daily_rate": car["daily_rate"],
                    "seats": car["seats"],
                    "transmission": car["transmission"],
                    "fuel_type": car["fuel_type"],
                    "image_url": car["image_url"],
                    "description": car["description"],
                    "license_plate_number": car["license_plate_number"],
                },
            )

        # 5. Insert Cars 6-15 if not already present by LICENSE_PLATE_NUMBER
        for car in SEED_CARS[5:]:
            cur.execute(
                "SELECT 1 FROM CAR WHERE LICENSE_PLATE_NUMBER = :plate",
                {"plate": car["license_plate_number"]},
            )
            if cur.fetchone() is None:
                cur.execute("SELECT COALESCE(MAX(CAR_ID), 0) + 1 FROM CAR")
                next_car_id = int(cur.fetchone()[0])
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
                    {**car, "car_id": next_car_id},
                )

        # 6. Seed 2 demo APP_USER rows if email not present
        for user in _demo_users():
            cur.execute(
                "SELECT 1 FROM APP_USER WHERE LOWER(EMAIL) = LOWER(:email)",
                {"email": user["email"]},
            )
            if cur.fetchone() is None:
                cur.execute("SELECT COALESCE(MAX(USER_ID), 0) + 1 FROM APP_USER")
                next_user_id = int(cur.fetchone()[0])
                cur.execute(
                    """
                    INSERT INTO APP_USER (USER_ID, EMAIL, PASSWORD_HASH, ROLE, CUSTOMER_ID, EMPLOYEE_ID)
                    VALUES (:user_id, :email, :password_hash, :role, :customer_id, :employee_id)
                    """,
                    {
                        "user_id": next_user_id,
                        "email": user["email"],
                        "password_hash": user["password_hash"],
                        "role": user["role"],
                        "customer_id": user["customer_id"],
                        "employee_id": user["employee_id"],
                    },
                )

        # 7. Create missing Oracle sequences with START WITH (MAX(pk) + 1) NOCACHE
        cur.execute("SELECT SEQUENCE_NAME FROM USER_SEQUENCES")
        existing_sequences = {row[0].upper() for row in cur.fetchall()}
        for seq_name, table_name, pk_col in ORACLE_SEQUENCES:
            if seq_name not in existing_sequences:
                cur.execute(f"SELECT COALESCE(MAX({pk_col}), 0) + 1 FROM {table_name}")
                start_val = int(cur.fetchone()[0])
                cur.execute(
                    f"CREATE SEQUENCE {seq_name} START WITH {start_val} INCREMENT BY 1 NOCACHE"
                )


def ensure_sqlite_ready(db: DatabaseManager) -> None:
    """Ensure SQLite database is created and seeded when running in SQLite mode."""
    if not db.is_oracle:
        migrate_sqlite(db)


def run_migrations(target: str = "auto") -> dict[str, str]:
    """Run idempotent migrations against auto, oracle, sqlite, or both targets."""
    normalized = (target or "auto").strip().lower()
    if normalized not in {"auto", "oracle", "sqlite", "both"}:
        raise ValueError(f"Unsupported migration target: {target!r}")

    results: dict[str, str] = {}

    if normalized == "auto":
        db = DatabaseManager(
            mode="auto",
            oracle_user=Config.DB_USER,
            oracle_password=Config.DB_PASSWORD,
            oracle_dsn=Config.DB_DSN,
            sqlite_path=Config.SQLITE_PATH,
        )
        if db.is_oracle:
            migrate_oracle(db)
            results["oracle"] = "migrated"
        else:
            migrate_sqlite(db)
            results["sqlite"] = f"migrated (fallback: {db.fallback_reason})"
        return results

    if normalized in {"sqlite", "both"}:
        sqlite_db = DatabaseManager(mode="sqlite", sqlite_path=Config.SQLITE_PATH)
        migrate_sqlite(sqlite_db)
        results["sqlite"] = "migrated"

    if normalized in {"oracle", "both"}:
        oracle_db = DatabaseManager(
            mode="oracle",
            oracle_user=Config.DB_USER,
            oracle_password=Config.DB_PASSWORD,
            oracle_dsn=Config.DB_DSN,
            sqlite_path=Config.SQLITE_PATH,
        )
        migrate_oracle(oracle_db)
        results["oracle"] = "migrated"

    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ApexDrive NJ database migrations.")
    parser.add_argument(
        "--target",
        choices=["auto", "oracle", "sqlite", "both"],
        default="auto",
        help="Target database backend to migrate.",
    )
    args = parser.parse_args()
    results = run_migrations(args.target)
    for backend, status in results.items():
        print(f"[{backend}] {status}")


if __name__ == "__main__":
    main()
