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

### 1. Unified User Accounts (`user` & `admin`)
- **No Renter/Host Separation:** Every registered user (`role: "user"`) can both rent vehicles and immediately list/manage their own cars in the Host Dashboard without any account upgrade step.
- **Secure Password Hashing:** Uses Python standard-library `hashlib.pbkdf2_hmac("sha256", ...)` with per-user random salt and constant-time verification in [`app/auth.py`](app/auth.py).
- **Dual Session Support:** Issues persistent SQLite sessions delivered via both an **HttpOnly session cookie (`easydrive_session`)** and a **Bearer token (`Authorization: Bearer <token>`)**.
- **Quick Demo Switcher:** A navbar switcher lets reviewers test unified accounts (with and without saved driver's licenses) as well as the Admin account.

### 2. Driver's License & Profile Settings (`PATCH /api/v1/auth/me`)
- **Optional in Profile:** Users can optionally store their driver's license number and upload a license photo inside the **Profile** view.
- **Required at Checkout When Missing:** If no driver's license is saved in the user's profile, checkout requires providing it (with an option to save it to the profile for future bookings).
- **Clear UI Hint Banner:** Both the Profile view and Checkout modal display: *"Upload your driver's license in your profile to save time during your next booking."*

### 3. Dummy Payment System (Mock Checkout)
- **No Real Payment Gateways:** Zero Stripe/PayPal integrations. Checkout provides simple text input fields for Credit Card details (Cardholder, Card Number, Expiry, CVC).
- **Direct Database Storage:** Entered card strings are saved directly into the SQLite `bookings` table without processing any real payment.
- **Payment Success Screen:** Submitting checkout triggers a confirmation screen & alert stating **"Thank you for your payment!"** (*Vielen Dank für die Zahlung*) with direct access to 1-on-1 booking chat.

### 4. Search, Listing & 1-on-1 Booking Chat (No Push Notifications)
- **Multi-Filter Vehicle Discovery (`GET /api/v1/vehicles`):** Filter by city, date range (automatic overlap exclusion), category, fuel type, transmission, seats, max daily rate, and keyword.
- **1-on-1 Text Chat (`GET`/`POST /api/v1/bookings/{id}/messages`):** Shared text chat between renter and host once a booking is requested or confirmed to coordinate in-person handover details. No automated push notifications, emails, or SMS.

### 5. Web-Based Manual In-Person Handover Protocol (`GET`/`PUT /api/v1/bookings/{id}/handover`)
- **Browser-Only & In-Person:** No native mobile app features. Handover happens in person and the host manually inspects the renter's physical driver's license.
- **Check-in & Check-out Form:** Both renter and host can enter mileage (km), condition notes, upload condition/mileage photos from the browser, and click **Confirm Handover** for dual-party confirmation.

### 6. Interactive Maps, Multi-Photo Galleries & Host Availability Blocking
- **Airbnb-Style Split Explore Map (Leaflet + OpenStreetMap):** Displays floating CHF price pins for every filtered vehicle; hovering a card highlights its pin, and clicking a pin previews the car with a direct **Reserve** button.
- **Car Pickup Location Map & Host Pin Picker:** Every vehicle booking modal displays a mini-map of the exact pickup street address. Hosts can geocode street addresses via OpenStreetMap Nominatim (**Find on Map**) or click directly on the map when publishing/editing a car.
- **Multi-Photo Vehicle Uploads & Gallery Carousel:** Hosts can upload multiple vehicle photos directly from disk; renters browse them via an interactive carousel inside the vehicle modal.
- **Interactive Availability Calendar & Host Blocked Dates (`POST`/`DELETE /api/v1/vehicles/{id}/blocked-dates`):** Step 1 of the 2-step booking modal renders a monthly visual calendar graying out booked and host-blocked dates. Hosts can block personal unavailability ranges from the Host Dashboard.

### 7. Post-Trip Reviews, 24h Cancellation Policy & In-App Notifications
- **Post-Trip Reviews & Dynamic Ratings (`POST /api/v1/bookings/{id}/review`, `GET /api/v1/vehicles/{id}/reviews`):** Renters can submit a 1–5 star rating and comment once a trip is `COMPLETED`, dynamically updating each vehicle's average rating and review count.
- **24-Hour Cancellation & Refund Rules:** Cancelling > 24 hours before pick-up (or by Host/Admin) issues a **100% free refund** (`REFUNDED`); cancelling < 24 hours before pick-up issues a **50% partial refund** (`PARTIAL_REFUND`), recorded on the booking (`refund_amount_chf`, `cancellation_policy_applied`, `cancelled_at`).
- **In-App Notifications & Unread Chat Badges (`GET /api/v1/notifications`):** A navbar notification bell tracks booking requests, approvals, cancellations, new messages, and new reviews, while booking **Chat** buttons show unread message counters that clear automatically when opened.

### 8. Protected Admin Dashboard (`role == "admin"` only)
All `/api/v1/admin/*` routes enforce `401 Unauthorized` for unauthenticated requests and `403 Forbidden` (`ADMIN_REQUIRED`) for non-admin users:
- **Platform KPIs (`GET /api/v1/admin/stats`):** Total & active users, vehicles (active/inactive), bookings (by status), confirmed CHF revenue, and total platform CHF volume.
- **User Management (`GET /api/v1/admin/users`, `PATCH /api/v1/admin/users/{user_id}`):** View all users, driver's license status, assign `user`/`admin` roles, and activate/deactivate accounts (with self-lockout protection).
- **Vehicle Moderation & Booking Oversight:** Platform-wide visibility toggles, Rule-5-protected deletion, and booking status management.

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
- **[`app/storage.py`](app/storage.py):** Relational SQLite schema (`users`, `sessions`, `vehicles`, `bookings`, `messages`, `handover_protocols`, `reviews`, `vehicle_blocked_dates`, `notifications` with `PRAGMA foreign_keys = ON`) stored in `data/easydrive.db`, seeded from [`docs/sample-data/`](docs/sample-data/).
- **[`app/static/`](app/static/):** Modern Swiss SaaS single-page web UI (`index.html`, `styles.css`, `app.js`, `hero-art.jpg`) with a 2-step checkout flow and interactive OpenStreetMap maps.

### Seeded Demo & Admin Accounts

| Name | Email | Password | Role | User ID |
|---|---|---|---|---|
| **Admin User** | `admin@easydrive.ch` | `admin123` | `admin` | `1` |
| **Lukas Meier** | `lukas.meier@example.ch` | `owner123` | `user` (Licensed) | `12` |
| **Elena Rossi** | `elena.rossi@example.ch` | `owner123` | `user` (Licensed) | `15` |
| **Anna Keller** | `anna.keller@example.ch` | `renter123` | `user` (No License) | `42` |
| **Marc Weber** | `marc.weber@example.ch` | `renter123` | `user` (No License) | `48` |

Calling `POST /api/v1/reset` cleanly resets `data/easydrive.db` back to all seeded accounts, 8 vehicles (Basel, Zurich, Munich, Lake Como), and 4 sample bookings.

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
| **Vehicles** | `GET /api/v1/vehicles/{id}/availability` | List active reserved bookings and host-blocked date ranges | Public |
| **Vehicles** | `POST /api/v1/vehicles/{id}/blocked-dates` | Block personal unavailability dates on a vehicle | Owner / Admin |
| **Vehicles** | `DELETE /api/v1/vehicles/{id}/blocked-dates/{block_id}` | Remove a host-blocked unavailability range | Owner / Admin |
| **Vehicles** | `GET /api/v1/vehicles/{id}/reviews` | List all post-trip renter reviews for a vehicle | Public |
| **Vehicles** | `POST /api/v1/vehicles` | Publish a new vehicle listing (with multi-photos & pickup pin) | Authenticated |
| **Vehicles** | `PUT /api/v1/vehicles/{id}` | Update vehicle details, photos, coordinates, rate, or active flag | Owner / Admin |
| **Vehicles** | `DELETE /api/v1/vehicles/{id}` | Delete vehicle if no active bookings exist (Rule 5) | Owner / Admin |
| **Bookings** | `POST /api/v1/bookings` | Create conflict-checked booking with license, mock payment & server CHF price | Authenticated |
| **Bookings** | `GET /api/v1/bookings` | List bookings filtered by `renter_id`, `vehicle_id`, `owner_id`, `status` (with unread chat counts) | Public / Filtered |
| **Bookings** | `GET /api/v1/bookings/{id}` | Inspect a single booking | Public |
| **Bookings** | `PATCH /api/v1/bookings/{id}` | Approve (`CONFIRMED`), cancel (`CANCELLED` with 24h refund calculation), or complete (`COMPLETED`) | Renter (cancel) / Owner / Admin |
| **Reviews** | `POST /api/v1/bookings/{id}/review` | Submit a 1–5 star post-trip review on a `COMPLETED` booking | Renter / Admin |
| **Chat** | `GET / POST /api/v1/bookings/{id}/messages` | Read (marks incoming messages read) & send 1-on-1 booking messages | Renter / Host / Admin |
| **Handover** | `GET / PUT /api/v1/bookings/{id}/handover` | Inspect & submit check-in/check-out photos, mileage, license check & dual confirmation | Renter / Host / Admin |
| **Notifications** | `GET /api/v1/notifications` | List in-app notifications (`POST .../{id}/read`, `POST .../read-all`) | Authenticated |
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

`tests/test_api.py` (**19 passing tests**) verifies:
- All Milestone 2 & 3 core rules (city/date availability filtering, booking creation & SQLite persistence, double-booking `409`, invalid dates `422`, self-booking `400`, active-booking deletion protection `409`).
- Unified accounts (`user`/`admin`), profile & optional driver's license flow, mock payment checkout, 1-on-1 participant-guarded chat, and manual in-person handover protocol with dual confirmation.
- Post-trip reviews & dynamic vehicle rating updates, host blocked dates (`409 VEHICLE_BLOCKED`), 24-hour cancellation refund rules, in-app notifications, unread chat counters, multi-photo galleries, and custom pickup coordinates.
- Strict Admin access control (`401`/`403` for non-admins), KPI calculation, user governance, fleet moderation, booking oversight, and database reset.

### 4. Cloud Deployment (Render + Supabase PostgreSQL)

EasyDrive is deployed using **Render** (web hosting) and **Supabase** (hosted PostgreSQL database), while keeping all business logic in [`app/services.py`](app/services.py) and database queries in [`app/storage.py`](app/storage.py):

- **Cloud Deployment (Render Free Tier + Supabase):** When `DATABASE_URL` is set to our Supabase PostgreSQL Session Pooler URI (see [`.env.example`](.env.example) and [`render.yaml`](render.yaml)), EasyDrive automatically initializes all tables and persists all data in **Supabase PostgreSQL**.
  > **Note (Render Free Tier Cold Start):** Because the live deployment runs on Render's **free tier**, the web service spins down after periods of inactivity. When opening the deployed URL after idle time, the **initial page load may take ~30–50 seconds** while the container starts up again.
- **GitHub Codespaces & Local Dev (Zero Config):** When `DATABASE_URL` is unset, EasyDrive automatically falls back to local **SQLite (`data/easydrive.db`)** and seeds all demo data on startup—so it runs immediately in any GitHub Codespace without requiring secrets.

---

## Visual Mockups & References

| 1. Home & Search (`01-home-search.jpg`) | 2. Vehicle Overview (`02-vehicle-overview.jpg`) |
|---|---|
| ![Home and Search Mockup](docs/sketches/01-home-search.jpg) | ![Vehicle Overview Mockup](docs/sketches/02-vehicle-overview.jpg) |

- **Libraries:** [FastAPI](https://fastapi.tiangolo.com/), [Pydantic v2](https://docs.pydantic.dev/), [Uvicorn](https://www.uvicorn.org/), [SQLite3](https://docs.python.org/3/library/sqlite3.html), and [Pytest](https://docs.pytest.org/).
- **Domain Inspiration:** [Turo](https://turo.com/), [Mobility Carsharing](https://www.mobility.ch/), and [Airbnb](https://www.airbnb.com/).
