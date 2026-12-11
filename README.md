# ApexDrive NJ — Car Rental Management System

A full-stack **Car Rental Management System** built with **Python 3.11**, **Flask**, **Chart.js**, and a **Hybrid Oracle 19c / SQLite Relational Database Adapter**. Designed around a 9-table normalized schema, ApexDrive NJ powers both a customer-facing vehicle booking storefront and a role-gated administrative operations console across five New Jersey branches.

---

## Overview

ApexDrive NJ streamlines the complete vehicle rental lifecycle:

- **Storefront & Self-Service Booking**: Customers browse a 15-vehicle multi-branch fleet (Sedans, SUVs, Hatchbacks, Luxury vehicles, and EVs), filter/sort inventory in real time via JSON APIs, check date-range availability with dynamic cost calculation, create accounts, book vehicles atomically, return active rentals, and manage profile details.
- **Operations & Executive Admin Console**: Managers inspect live revenue and fleet KPIs via Chart.js visualizations, manage vehicle specs and statuses, process walk-in rentals and split payments, log and resolve maintenance holds, administer the customer directory, and manage branches and staff.
- **Zero-Downtime Hybrid Persistence**: Automatically connects to live **Oracle 19c** (`oracledb` thin mode) when reachable, and seamlessly falls back to a local **SQLite** database with identical schema, constraints, and seed data when running offline or in portable demo environments.

---

## Architecture Diagram

```mermaid
flowchart LR
    U["Browser (Storefront & Admin UI)<br/>HTML5 / Modern Mobility CSS / JS + Chart.js"] -->|HTTP + CSRF Token| F["Flask Application Factory<br/>(app/__init__.py)"]

    subgraph Blueprints["Modular Blueprints & Auth"]
        PUB["public_bp<br/>/, /fleet, /cars/&lt;id&gt;, /locations"]
        AUTH["auth_bp<br/>/login, /signup, /logout, /demo-login"]
        USR["user_bp (@login_required)<br/>/book, /my-rentals, /profile"]
        ADM["admin_bp (@admin_required)<br/>/admin/*"]
        API["api_bp<br/>/api/health, /api/cars, /api/admin/metrics"]
    end

    F --> Blueprints
    Blueprints --> REPO["Repository & Transaction Layer<br/>(app/db/repositories.py)"]
    REPO --> DBM["Hybrid DatabaseManager<br/>(app/db/connection.py)"]

    DBM -->|DB_MODE=auto / oracle| ORA[("Oracle Database 19c<br/>(oracledb Thin Driver)")]
    DBM -->|Fallback / DB_MODE=sqlite| SQL[("SQLite Demo DB<br/>(instance/apexdrive_demo.db)")]
```

---

## 9-Table Relational Schema

All business entities and application accounts live in 9 normalized tables with enforced primary keys, foreign keys, `UNIQUE` constraints, and `CHECK` validations:

| Table | Primary Key | Key Columns & Relationships |
| :--- | :--- | :--- |
| **`BRANCH`** | `BRANCH_ID` | `BRANCH_CITY`, `BRANCH_ADDRESS` (5 NJ hubs: Newark, Passaic, Paterson, Clifton, Wayne) |
| **`BRANCH_CONTACT`** | `BRANCH_ID` (FK &rarr; `BRANCH`) | `CONTACT_INFO` (1:1 primary branch phone contact) |
| **`STAFF`** | `EMPLOYEE_ID` | `EMPLOYEE_NAME`, `ROLE`, `SALARY`, `BRANCH_ID` (FK &rarr; `BRANCH`) |
| **`CUSTOMER`** | `CUSTOMER_ID` | `CUSTOMER_NAME`, `DATE_OF_BIRTH`, `PHONE`, `CUSTOMER_EMAIL`, `CUSTOMER_ADDRESS` |
| **`CAR`** | `CAR_ID` | `LICENSE_PLATE_NUMBER` (UNIQUE), `BRAND`, `MODEL`, `CATEGORY`, `YEAR_OF_MANUFACTURE`, `RENTAL_STATUS` (`Available` \| `Rented` \| `Under Maintenance`), `DAILY_RATE`, `SEATS`, `TRANSMISSION`, `FUEL_TYPE`, `IMAGE_URL`, `DESCRIPTION`, `BRANCH_ID` (FK &rarr; `BRANCH`) |
| **`RENTAL_AGREEMENT`** | `RENTAL_ID` | `START_DATE`, `END_DATE` (`CHECK end_date >= start_date`), `DAILY_RATE`, `TOTAL_COST`, `CAR_ID` (FK &rarr; `CAR`), `CUSTOMER_ID` (FK &rarr; `CUSTOMER`) |
| **`PAYMENT`** | `PAYMENT_ID` | `PAYMENT_DATE`, `PAYMENT_AMOUNT`, `PAYMENT_METHOD`, `RENTAL_ID` (FK &rarr; `RENTAL_AGREEMENT`) |
| **`MAINTENANCE`** | `MAINTENANCE_ID` | `CAR_ID` (FK &rarr; `CAR`), `MAINTENANCE_DATE`, `DESCRIPTION`, `COST` |
| **`APP_USER`** | `USER_ID` | `EMAIL` (UNIQUE), `PASSWORD_HASH`, `ROLE` (`customer` \| `admin`), `CUSTOMER_ID` (FK &rarr; `CUSTOMER`), `EMPLOYEE_ID` (FK &rarr; `STAFF`), `CREATED_AT` |

---

## Hybrid Oracle 19c / SQLite Adapter

The persistence layer (`app/db/connection.py` & `app/db/migrations.py`) eliminates vendor lock-in while preserving strict relational parity:

- **`DB_MODE=auto` (Default)**: Probes the configured Oracle 19c instance (`tcp_connect_timeout=3`). On success, runs against **Oracle 19c Live** (`db_badge.label = "Oracle 19c Live"`). If the Oracle host or VPN is unreachable, it cleanly falls back to **SQLite Demo** (`db_badge.label = "SQLite Demo"`) and records `fallback_reason`.
- **`DB_MODE=oracle` / `DB_MODE=sqlite`**: Explicitly pins the backend for deterministic testing or production deployment.
- **Dialect Normalization**: `DatabaseManager` exposes `date_param()`, `next_id()` (Oracle `SEQ_*.NEXTVAL` vs. SQLite `MAX(pk) + 1`), `rows_to_dicts()` (normalizing column keys to lowercase and dates to `YYYY-MM-DD`), and `is_integrity_error()`.
- **Idempotent Migrations**: Running `py -3.11 -m app.db.migrations --target both` safely creates missing tables, columns, Oracle sequences, and seed records without duplicating data or overwriting live edits.

---

## Features

### User End (Customer Storefront)
- **Landing & Featured Fleet (`/`)**: Hero quick-search by branch/category, live fleet availability stats, and featured vehicle showcase.
- **Live Fleet Explorer (`/fleet`)**: Asynchronous filter & sort (`GET /api/cars`) by category, NJ branch, availability status, price range, and keyword search with SSR fallback.
- **Vehicle Detail & Price Calculator (`/cars/<id>`)**: Full specs, maintenance history, and live date-range conflict checking (`GET /api/cars/<id>/availability`) showing `days x daily_rate = total_cost`.
- **Atomic Booking (`/book/<id>`)**: Single-transaction validation of vehicle status and date overlaps, inserting `RENTAL_AGREEMENT`, recording initial `PAYMENT`, and updating `CAR.RENTAL_STATUS = 'Rented'`.
- **Self-Service Portal (`/my-rentals`, `/profile`, `/locations`)**: Return active rentals (restoring `Available` status), update contact profile, and inspect NJ branch addresses and availability.

### Admin End (Operations Console)
- **Executive Dashboard (`/admin`)**: Four live KPI tiles (Total Revenue, Active Rentals, Fleet Availability, Maintenance Spend), three Chart.js visualizations fed by `GET /api/admin/metrics` (Revenue by Payment Method, Revenue by Category, Fleet Status Breakdown), plus Recent Rentals and Revenue by Branch tables.
- **Fleet Manager (`/admin/fleet`)**: Add vehicles with studio imagery, quick-toggle vehicle statuses (`Available`, `Rented`, `Under Maintenance`), inline-edit any vehicle attribute, or delete unused units.
- **Rentals & Payments (`/admin/rentals`)**: Create manual walk-in rental agreements (with optional daily rate override), record supplemental or split payments, filter active vs. completed rentals, and mark rentals returned.
- **Maintenance Console (`/admin/maintenance`)**: Log repair/service entries with optional automatic `Under Maintenance` hold, resolve vehicles back to `Available`, and delete log entries.
- **Customer Directory (`/admin/customers`)**: Add, inline-edit, and FK-safe delete customer profiles.
- **Branches & Staff (`/admin/operations`)**: Add/edit `BRANCH` + `BRANCH_CONTACT` records and manage `STAFF` assignments and salaries.

### Security & Integrity
- **CSRF Protection**: Every `POST` form and action validates a session-bound token via `hmac.compare_digest` (returning `403` on missing or invalid tokens).
- **Password Hashing & RBAC**: `werkzeug.security` hashed passwords in `APP_USER` with `@login_required` and `@admin_required` route guards.
- **Parameterized SQL**: 100% named bind parameters (`:param`) across all queries.

---

## Quickstart

### 1. Prerequisites
- Python **3.11**
- Optional: Access to an Oracle 19c database (otherwise SQLite Demo mode runs automatically with zero setup)

### 2. Install Dependencies
```powershell
py -3.11 -m pip install -r requirements.txt
```

### 3. Configure Environment
Copy `.env.example` to `.env` and adjust `DB_MODE`, Oracle credentials, or `SECRET_KEY` as needed (defaults to `DB_MODE=auto` with local SQLite fallback at `instance/apexdrive_demo.db`):
```powershell
Copy-Item .env.example .env
```

### 4. Initialize / Verify Database Migrations (Optional)
```powershell
py -3.11 -m app.db.migrations --target sqlite
```
*(Or `--target oracle` / `--target both` when connected to Oracle 19c.)*

### 5. Run the Application
```powershell
py -3.11 run.py
```
Open **http://127.0.0.1:5000** in your browser. The active backend pill in the navbar and admin topbar displays either **`Oracle 19c Live`** or **`SQLite Demo`**.

---

## Demo Credentials

The login page (`/login`) provides both manual credential sign-in and 1-click demo login buttons:

| Role | Name | Email | Password |
| :--- | :--- | :--- | :--- |
| **Customer** | Alice Thompson | `alice.t@email.com` | `Customer123!` |
| **Admin (Manager)** | Olivia Martinez | `olivia.m@apexdrive.com` | `Admin123!` |

---

## Running Tests

Run the full automated `unittest` suite against isolated temporary SQLite databases:

```powershell
py -3.11 -m unittest discover -s tests -v
```

You can also inspect runtime health and table counts via JSON:
```text
GET http://127.0.0.1:5000/api/health
```
