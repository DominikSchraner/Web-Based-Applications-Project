# EasyDrive — Peer-to-Peer Vehicle Rental SaaS

**Current stage:** Complete Full-Stack Application (FastAPI + SQLite + Interactive Web UI + Authentication + Role-Based Admin Dashboard).

---

## Project Overview

**EasyDrive** is a peer-to-peer (P2P) and local B2C car-sharing web application (inspired by Turo, Mobility, and Airbnb) built with **Python, FastAPI, Pydantic v2, SQLite (`data/easydrive.db`)**, and a static **HTML / CSS / JavaScript** frontend served directly by FastAPI under [`app/static/`](app/static/).

Private owners and local hosts can publish and manage their vehicles, renters can search, filter, and book cars with conflict-free date checks and server-calculated **CHF** totals, and platform administrators have a protected **Admin Dashboard** for platform KPIs, user governance, fleet moderation, and booking oversight.

### Team and Responsibilities

| Member | Initial responsibility (Milestone 1) | Implementation & Integration |
|---|---|---|
| **Dominik Schraner** | Coordination, domain entities (`User`, `Vehicle`, `Booking`), and sample JSON payloads | OpenAPI contract ([`docs/openapi.yaml`](docs/openapi.yaml)), SQLite storage layer ([`app/storage.py`](app/storage.py)), and documentation |
| **Silvan Aichholz** | User roles, project scope, user stories, and screen navigation sketches | UI mockups ([`docs/sketches/`](docs/sketches/)) and connected web frontend ([`app/static/`](app/static/)) |
| **Samuel Albani** | Business rules, booking workflow steps, and planned CRUD operations | Business rules, authentication, role checks ([`app/services.py`](app/services.py), [`app/auth.py`](app/auth.py)), and automated tests ([`tests/test_api.py`](tests/test_api.py)) |

---

## Key Features

### 1. Authentication, Sessions & Roles (`renter`, `owner`, `admin`)
- **Secure Password Hashing:** Uses Python standard-library `hashlib.pbkdf2_hmac("sha256", ...)` with per-user random salt and constant-time verification in [`app/auth.py`](app/auth.py) (zero extra system dependencies).
- **Dual Session Support:** Issues persistent SQLite sessions delivered via both an **HttpOnly session cookie (`easydrive_session`)** and a **Bearer token (`Authorization: Bearer <token>`)**.
- **Registration & Login:** Full sign-up (`renter` or `owner`), sign-in, logout, profile lookup (`/api/v1/auth/me`), and one-click renter-to-host upgrade (`/api/v1/auth/become-host`).
- **Quick Demo Switcher:** A navbar role selector lets reviewers switch instantaneously between Guest, Renter, Owner, and Admin accounts using real `/api/v1/auth/login` calls.

### 2. Renter & Host Rental Workflow
- **Multi-Filter Vehicle Discovery (`GET /api/v1/vehicles`):** Filter by city (`location`), date range (`start_date`, `end_date` with automatic overlap exclusion), `category`, `fuel_type`, `transmission`, `min_seats`, `max_daily_rate`, and free-text keyword (`q`). Displays daily CHF rate and computed total trip price directly on vehicle cards.
- **Vehicle Detail & Booking `<dialog>`:** Shows full vehicle specifications, live booked/unavailable date ranges (`GET /api/v1/vehicles/{vehicle_id}/availability`), live CHF price calculation (`days × CHF/day`), conflict previews, and inline handling of `201 Created`, `409 Conflict`, `422 Unprocessable Entity`, and `400 Bad Request`.
- **My Bookings (Renter View):** Displays KPIs, status filters (`PENDING`, `CONFIRMED`, `COMPLETED`, `CANCELLED`), trip details, and self-service cancellation.
- **Host Dashboard (Owner / Admin View):** Create new vehicle listings (`POST /api/v1/vehicles`), edit rates/details or toggle active status (`PUT /api/v1/vehicles/{vehicle_id}`), delete listings subject to Rule 5 (`DELETE /api/v1/vehicles/{vehicle_id}`), and approve (`CONFIRMED`), decline/cancel (`CANCELLED`), or complete (`COMPLETED`) incoming bookings (`PATCH /api/v1/bookings/{booking_id}`).

### 3. Protected Admin Dashboard (`role == "admin"` only)
All `/api/v1/admin/*` routes enforce `401 Unauthorized` for unauthenticated requests and `403 Forbidden` (`ADMIN_REQUIRED`) for non-admin roles:
- **Platform KPIs (`GET /api/v1/admin/stats`):** Total & active users (by role), vehicles (active/inactive), bookings (by status), confirmed CHF revenue, and total platform CHF volume.
- **User Management (`GET /api/v1/admin/users`, `PATCH /api/v1/admin/users/{user_id}`):** View all users, change roles (`renter`, `owner`, `admin`), and activate/deactivate accounts (with self-lockout protection).
- **Vehicle Moderation (`GET /api/v1/admin/vehicles`, `PATCH` / `DELETE /api/v1/admin/vehicles/{vehicle_id}`):** Platform-wide visibility toggles and Rule-5-protected vehicle deletion.
- **Booking Oversight (`GET /api/v1/admin/bookings`, `PATCH /api/v1/admin/bookings/{booking_id}`):** View all platform bookings with status filter and direct status updates.

---

## Business Rules (Rules 1–5 — Fully Preserved)

1. **Rule 1 — No Double-Booking (`409 Conflict`):** A vehicle cannot be booked for dates overlapping (`start_a < end_b` and `start_b < end_a`) any existing `PENDING` or `CONFIRMED` booking on the same `vehicle_id` (`VEHICLE_UNAVAILABLE`).
2. **Rule 2 — Valid Date Ranges (`422 Unprocessable Entity` / `400 Bad Request`):** `end_date` must be strictly after `start_date` (minimum rental duration of 1 day).
3. **Rule 3 — Server-Side CHF Price Calculation:** The backend computes `rental_days = (end_date - start_date).days` and `total_price_chf = round(rental_days * vehicle.daily_rate_chf, 2)`.
4. **Rule 4 — Ownership & Self-Booking Restriction (`400 Bad Request`):** Vehicle owners cannot book their own vehicles (`SELF_BOOKING_NOT_ALLOWED`).
5. **Rule 5 — Deletion Protection (`409 Conflict`):** Vehicles with any `PENDING` or `CONFIRMED` booking cannot be deleted (`ACTIVE_BOOKINGS_EXIST`); hosts and admins must deactivate (`is_active: false`) instead.

---

## Architecture & Persistence (`data/easydrive.db`)

- **[`app/main.py`](app/main.py):** FastAPI application, authentication dependencies (`get_optional_user`, `get_current_user`, `require_admin`), all REST endpoints, and static frontend serving (`/` and `/static/*`).
- **[`app/auth.py`](app/auth.py):** PBKDF2-HMAC-SHA256 password hashing/verification and secure session token generation.
- **[`app/models.py`](app/models.py):** Pydantic v2 request/response schemas and date/email validators.
- **[`app/services.py`](app/services.py):** Domain rules, role authorization, filtering, and admin analytics.
- **[`app/storage.py`](app/storage.py):** Relational SQLite schema (`users`, `sessions`, `vehicles`, `bookings` with `PRAGMA foreign_keys = ON`) stored in `data/easydrive.db`, seeded from [`docs/sample-data/`](docs/sample-data/).
- **[`app/static/`](app/static/):** Single-page web UI (`index.html`, `styles.css`, `app.js`) styled after [`docs/sketches/01-home-search.jpg`](docs/sketches/01-home-search.jpg) and [`docs/sketches/02-vehicle-overview.jpg`](docs/sketches/02-vehicle-overview.jpg).

### Seeded Demo & Admin Accounts

| Name | Email | Password | Role | User ID |
|---|---|---|---|---|
| **Admin User** | `admin@easydrive.ch` | `admin123` | `admin` | `1` |
| **Lukas Meier** | `lukas.meier@example.ch` | `owner123` | `owner` | `12` |
| **Elena Rossi** | `elena.rossi@example.ch` | `owner123` | `owner` | `15` |
| **Anna Keller** | `anna.keller@example.ch` | `renter123` | `renter` | `42` |
| **Marc Weber** | `marc.weber@example.ch` | `renter123` | `renter` | `48` |

Calling `POST /api/v1/reset` cleanly resets `data/easydrive.db` back to all seeded accounts, 6 Swiss vehicles (Basel, Zurich, Bern, Lucerne, Geneva), and 4 sample bookings.

---

## API Endpoints Summary

Full OpenAPI 3.0 contract: [`docs/openapi.yaml`](docs/openapi.yaml) (and live Swagger UI at `/docs`).

| Area | Method & Route | Description | Auth / Role |
|---|---|---|---|
| **Web UI** | `GET /` | Serves the EasyDrive web frontend (`app/static/index.html`) | Public |
| **Health** | `GET /api/v1/health` | Service status & SQLite storage check | Public |
| **Auth** | `POST /api/v1/auth/register` | Register a `renter` or `owner` account | Public |
| **Auth** | `POST /api/v1/auth/login` | Authenticate and set session cookie + Bearer token | Public |
| **Auth** | `POST /api/v1/auth/logout` | Invalidate session and clear cookie | Any |
| **Auth** | `GET /api/v1/auth/me` | Return authenticated user profile | Authenticated |
| **Auth** | `POST /api/v1/auth/become-host` | Upgrade a renter account to `owner` | Authenticated |
| **Vehicles** | `GET /api/v1/vehicles` | Filter vehicles by city, dates, category, fuel, transmission, seats, max rate, keyword | Public |
| **Vehicles** | `GET /api/v1/vehicles/{id}` | Retrieve full vehicle specifications | Public |
| **Vehicles** | `GET /api/v1/vehicles/{id}/availability` | List active reserved date ranges for a vehicle | Public |
| **Vehicles** | `POST /api/v1/vehicles` | Publish a new vehicle listing | Owner / Admin (or legacy `owner_id`) |
| **Vehicles** | `PUT /api/v1/vehicles/{id}` | Update vehicle details, daily rate, or active flag | Owner / Admin |
| **Vehicles** | `DELETE /api/v1/vehicles/{id}` | Delete vehicle if no active bookings exist (Rule 5) | Owner / Admin |
| **Bookings** | `POST /api/v1/bookings` | Create conflict-checked booking with server CHF price | Authenticated (or legacy `renter_id`) |
| **Bookings** | `GET /api/v1/bookings` | List bookings filtered by `renter_id`, `vehicle_id`, `owner_id`, `status` | Public / Filtered |
| **Bookings** | `GET /api/v1/bookings/{id}` | Inspect a single booking | Public |
| **Bookings** | `PATCH /api/v1/bookings/{id}` | Approve (`CONFIRMED`), cancel (`CANCELLED`), or complete (`COMPLETED`) | Renter (cancel) / Owner / Admin |
| **Admin** | `GET /api/v1/admin/stats` | Platform KPIs & CHF revenue/volume | **Admin only (403)** |
| **Admin** | `GET /api/v1/admin/users` | List all users with fleet & booking stats | **Admin only (403)** |
| **Admin** | `PATCH /api/v1/admin/users/{id}` | Update user role or active status | **Admin only (403)** |
| **Admin** | `GET /api/v1/admin/vehicles` | List all vehicles platform-wide | **Admin only (403)** |
| **Admin** | `PATCH /api/v1/admin/vehicles/{id}` | Toggle vehicle status or edit fields | **Admin only (403)** |
| **Admin** | `DELETE /api/v1/admin/vehicles/{id}` | Remove vehicle (enforces Rule 5) | **Admin only (403)** |
| **Admin** | `GET /api/v1/admin/bookings` | List all bookings across all users | **Admin only (403)** |
| **Admin** | `PATCH /api/v1/admin/bookings/{id}` | Update any booking's status | **Admin only (403)** |
| **Dev** | `POST /api/v1/reset` | Reset `data/easydrive.db` to initial demo seed data | Public (Dev) |

---

## Running Locally & Testing

### 1. Setup Environment

Requires **Python 3.10+**. From the repository root:

```bash
python -m venv .venv

# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux / Codespaces:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Start the Application

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

- **Web Application UI:** [http://127.0.0.1:8000](http://127.0.0.1:8000)
- **Interactive Swagger Docs:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **OpenAPI JSON:** [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json)

### 3. Run the Automated Test Suite

```bash
pytest -v
```

`tests/test_api.py` verifies:
- All original Milestone 2 tests (city/date availability filtering, booking creation & SQLite persistence, double-booking `409`, invalid dates `422`, self-booking `400`, active-booking deletion protection `409`).
- User registration, duplicate email rejection, login, cookie/Bearer `/auth/me`, logout, and invalid credentials.
- Renter-to-host upgrade, owner-only fleet CRUD authorization, and renter/owner booking transition permissions.
- Extended vehicle filters (`category`, `fuel_type`, `min_seats`, `max_daily_rate`) and `/availability` ranges.
- Strict Admin access control (`401`/`403` for non-admins), KPI calculation, user role & activation management, admin self-protection, fleet moderation, booking oversight, and database reset.

---

## Visual Mockups & References

| 1. Home & Search (`01-home-search.jpg`) | 2. Vehicle Overview (`02-vehicle-overview.jpg`) |
|---|---|
| ![Home and Search Mockup](docs/sketches/01-home-search.jpg) | ![Vehicle Overview Mockup](docs/sketches/02-vehicle-overview.jpg) |

- **Libraries:** [FastAPI](https://fastapi.tiangolo.com/), [Pydantic v2](https://docs.pydantic.dev/), [Uvicorn](https://www.uvicorn.org/), [SQLite3](https://docs.python.org/3/library/sqlite3.html), and [Pytest](https://docs.pytest.org/).
- **Domain Inspiration:** [Turo](https://turo.com/), [Mobility Carsharing](https://www.mobility.ch/), and [Airbnb](https://www.airbnb.com/).
