# EasyDrive — Peer-to-Peer Vehicle Rental SaaS

**Current stage:** Final Release — Complete Full-Stack Web Application (Milestones 1, 2, and 3 integrated: FastAPI + Dual-Mode Supabase PostgreSQL / Local SQLite + Interactive Multi-Language Web UI + Proximity Map Search + Role- & Object-Level Access Control + Docker & Render Deployment).

- **Group Presentation Recording (≤ 20 min):** `[Add accessible Moodle / OneDrive / SwitchTube recording link before submission]`
- **Live Cloud Deployment (Render Free Tier + Supabase):** https://web-based-applications-project.onrender.com/ *(Note: Render Free Tier spins down after inactivity; the first page load may take ~30–50 seconds.)*

---

## Project Overview

**EasyDrive** is a peer-to-peer (P2P) and local B2C car-sharing web application (inspired by Turo, Mobility, and Airbnb) built with **Python, FastAPI, Pydantic v2, dual-mode SQLite / PostgreSQL**, and a responsive **HTML / CSS / JavaScript** single-page frontend (`app/static/`) supporting **4 languages (EN, DE, FR, IT)**.

Private vehicle owners can unlock their **Host Dashboard** (via a one-time informational "Become a Host" onboarding dialog) to list and manage cars, renters can discover vehicles by city, dates, or **nearest-car proximity search** (e.g., searching *"Binningen"* finds and sorts the closest cars in Basel with exact km distances), and platform administrators manage users, vehicles, and bookings via a protected **Admin Dashboard**.

### Team and Responsibilities

| Member | Initial responsibility (Milestone 1) | Implementation, Integration & Verification (Milestones 2–3) |
|---|---|---|
| **Dominik Schraner** | Coordination, domain entities (`User`, `Vehicle`, `Booking`), and sample JSON payloads | OpenAPI contract ([`docs/openapi.yaml`](docs/openapi.yaml)), dual-mode SQLite/Supabase persistence ([`app/storage.py`](app/storage.py)), deployment (`render.yaml`, `Dockerfile`), and documentation |
| **Silvan Aichholz** | User roles, project scope, user stories, and screen navigation sketches | UI mockups ([`docs/sketches/`](docs/sketches/)), connected web frontend ([`app/static/`](app/static/)), and EN/DE/FR/IT multi-language i18n ([`app/static/i18n.js`](app/static/i18n.js)) |
| **Samuel Albani** | Business rules, booking workflow steps, and planned CRUD operations | Business rules, past-date & payment validation, auth & role checks ([`app/services.py`](app/services.py), [`app/auth.py`](app/auth.py)), and automated tests ([`tests/test_api.py`](tests/test_api.py)) |

---

## 1. Analysis (Milestone 1)

### Scenario, Users, and Goals

- **Situation / Problem:** Many private cars across Switzerland sit unused most of the week while locals and visitors need flexible short-term vehicles in any Swiss city or town without complex rental-agency counters or opaque fees. Coordinating availability, pricing, driver's license checks, and key handovers manually via chat apps easily leads to double-bookings and disputes.
- **Intended Users:**
  - **Renters (Unified Members):** Search nearby cars by city, town (proximity), or dates, inspect transparent CHF pricing, pay via mock checkout, chat with the host, and track bookings in a simple **My Trips** list.
  - **Hosts (Unified Members after one-time Host Activation):** Confirm the **Become a Host** onboarding modal once to permanently unlock the **Host Dashboard**, publish cars with photos and pickup map pins, block personal dates, approve requests, and complete in-person handovers.
  - **Platform Administrators (`role == "admin"`):** Monitor platform KPIs, govern user accounts, moderate fleet listings, and oversee all bookings.
- **Proposed Benefit:** Prevent double-bookings automatically, calculate CHF totals server-side, surface the nearest available cars on an interactive map, and provide a structured in-person handover protocol.
- **Scope:** Core booking, search/map, host fleet management, 1-on-1 chat, manual handover protocol, reviews, 24h cancellation policy, notifications, and admin governance are implemented. Real payment gateways (Stripe/Twint), automated insurance underwriting, and SMTP email/push notifications remain outside course scope.

### User Stories & Core Workflow

- *"As a **renter**, I want to search for available cars near my town (e.g., Binningen) and book specific dates, so that I see transparent CHF totals and never face a double-booking."*
- *"As a **vehicle owner**, I want to activate my Host Dashboard once and list my car with photos, pickup pin, and blocked dates, so that I stay in control of when my car is rented."*
- *"As a **renter and host**, we want to chat 1-on-1 and sign off on mileage and condition photos during an in-person handover, so that pick-up and return are documented clearly."*
- *"As an **administrator**, I want a role-protected dashboard to view KPIs and moderate users, vehicles, and bookings."*

| Step | User / Role | Action | Information Needed | Expected Result / Feedback |
|---|---|---|---|---|
| 1 | Renter | Enter city/town (e.g., *Binningen*) & dates in Explore search | Location or coordinates, optional start/end dates & filters | Nearest available vehicles listed with `km` distance badges and CHF pins on the Leaflet map |
| 2 | Renter | Click a vehicle card or map pin | `vehicle_id` | Booking modal opens with photo carousel, pickup mini-map, reviews, and visual availability calendar |
| 3 | Renter | Select valid future dates and proceed to Step 2 (Checkout) | `start_date`, `end_date`, driver's license (if not saved in profile), mock card details | Live CHF calculation (`days × daily_rate_chf`); invalid/past dates or card formats blocked immediately |
| 4 | Renter | Submit **Confirm & Pay** | Authenticated session + booking payload | `201 Created`; booking saved to DB; *"Thank you for your payment!"* confirmation with direct chat access |
| 5 | Host | Open **Host** tab → confirm **Become a Host** (first time) → approve booking | Authenticated host (`is_host = true`), `booking_id` | Status transitions `PENDING → CONFIRMED`; renter receives in-app notification |
| 6 | Renter & Host | Coordinate via 1-on-1 Chat & complete Check-in / Check-out Handover | Messages, mileage, condition photos, physical license verification | Both parties confirm handover; after `COMPLETED`, renter can submit a 1–5★ review |

---

## 2. Design & Backend Contract (Milestones 1 & 2)

### Screens, Sketches & Evolution

| 1. Home & Search Sketch (`01-home-search.jpg`) | 2. Vehicle Overview Sketch (`02-vehicle-overview.jpg`) |
|---|---|
| ![Home and Search Mockup](docs/sketches/01-home-search.jpg) | ![Vehicle Overview Mockup](docs/sketches/02-vehicle-overview.jpg) |

**What evolved from the initial Milestone 1 sketches to the integrated Milestone 3 UI:**
- **Explore + Split Interactive Map:** Extended the search mockup into an Airbnb-style split view with Leaflet + OpenStreetMap CHF price pins and **nearest-car proximity search** (searching towns like *Binningen* geocodes the location and sorts the closest cars by Haversine distance in km).
- **Streamlined "My Trips" List:** Simplified from a heavy KPI dashboard into a clean, focused list of all bookings with status filters and quick actions (Chat, Handover, Leave Review, Cancel).
- **Host Onboarding Flow:** First-time hosts see a clean **"Become a Host"** call-to-action that opens an informational modal explaining hosting rules; confirming calls `POST /api/v1/auth/become-host` and permanently unlocks the Host Dashboard (`users.is_host = 1`).
- **Multi-Language UI (`EN / DE / FR / IT`):** Added a navbar & menu language switcher backed by [`app/static/i18n.js`](app/static/i18n.js) (500+ translated keys across all 4 languages).

### Domain Concepts & Sample JSON Data

Initial seed data and domain payload examples live in [`docs/sample-data/`](docs/sample-data/):
- [`docs/sample-data/users.json`](docs/sample-data/users.json) — Member accounts (`user_id`, `name`, `email`, `role`, `is_host`, optional driver's license).
- [`docs/sample-data/vehicles.json`](docs/sample-data/vehicles.json) — 8 sample vehicles distributed across all language regions of Switzerland (Basel, Zurich, Bern, Lucerne, Geneva, Lausanne, and Lugano), while proximity search supports **any Swiss city, town, or village** (`vehicle_id`, `owner_id`, `daily_rate_chf`, `latitude`, `longitude`, `pickup_address`, specs).
- [`docs/sample-data/bookings.json`](docs/sample-data/bookings.json) — Sample bookings linking `vehicle_id` and `renter_id` with `start_date`, `end_date`, `total_price_chf`, and `status`.

### Business Rules (Enforced Server-Side in `app/services.py` & `app/models.py`)

1. **Rule 1 — No Double-Booking (`409 Conflict`):** A vehicle cannot be booked for dates overlapping (`start_a < end_b` and `start_b < end_a`) any existing `PENDING`/`CONFIRMED` booking (`VEHICLE_UNAVAILABLE`) or host-blocked range (`VEHICLE_BLOCKED`).
2. **Rule 2 — Valid Future Date Ranges (`422 Unprocessable Entity` / `400 Bad Request`):** `end_date` must be strictly after `start_date` (minimum 1 day), and neither bookings nor host-blocked ranges may start in the past.
3. **Rule 3 — Server-Side CHF Price Calculation & Payment Format Validation:** The backend computes `rental_days = (end_date - start_date).days` and `total_price_chf = round(rental_days * vehicle.daily_rate_chf, 2)`, and enforces strict numeric/expiry validation on mock card fields.
4. **Rule 4 — Ownership & Self-Booking Restriction (`400 Bad Request`):** Vehicle owners cannot book their own vehicles (`SELF_BOOKING_NOT_ALLOWED`).
5. **Rule 5 — Deletion Protection (`409 Conflict`):** Vehicles with any `PENDING` or `CONFIRMED` booking cannot be deleted (`ACTIVE_BOOKINGS_EXIST`); hosts/admins must deactivate (`is_active: false`) instead.
6. **Cancellation & Refund Policy:** Cancelling > 24h before pick-up (or by Host/Admin) records a **100% refund (`REFUNDED`)**; cancelling < 24h before pick-up records a **50% partial refund (`PARTIAL_REFUND`)**.

### API Contract (`docs/openapi.yaml`)

Full OpenAPI 3.1 contract: [`docs/openapi.yaml`](docs/openapi.yaml) (and live Swagger UI at `/docs`).

| Area | Method & Route | Description | Auth / Role |
|---|---|---|---|
| **Web UI** | `GET /` | Serves the EasyDrive web frontend (`app/static/index.html`) | Public |
| **Health** | `GET /api/v1/health` | Service status & active database backend check | Public |
| **Auth** | `POST /api/v1/auth/register` | Register a unified member account | Public |
| **Auth** | `POST /api/v1/auth/login` | Authenticate and set `HttpOnly` session cookie + Bearer token | Public |
| **Auth** | `POST /api/v1/auth/logout` | Invalidate session and clear cookie | Any |
| **Auth** | `GET / PATCH /api/v1/auth/me` | Read or update authenticated user profile & driver's license | Authenticated |
| **Auth** | `POST /api/v1/auth/become-host` | Permanently activate the Host Dashboard (`is_host = true`) | Authenticated |
| **Vehicles** | `GET /api/v1/vehicles` | Filter by city, dates, category, fuel, transmission, seats, max rate, keyword, or proximity (`near_lat`, `near_lng`, `radius_km`) | Public |
| **Vehicles** | `GET /api/v1/vehicles/{id}` | Retrieve full vehicle specifications | Public |
| **Vehicles** | `GET /api/v1/vehicles/{id}/availability` | List active reserved bookings and host-blocked date ranges | Public |
| **Vehicles** | `POST / DELETE /api/v1/vehicles/{id}/blocked-dates` | Add or remove host personal unavailability dates | Owner / Admin |
| **Vehicles** | `GET /api/v1/vehicles/{id}/reviews` | List all post-trip renter reviews for a vehicle | Public |
| **Vehicles** | `POST / PUT / DELETE /api/v1/vehicles` | Publish, edit, or delete (Rule 5) a vehicle listing | Owner / Admin |
| **Bookings** | `POST /api/v1/bookings` | Create conflict-checked booking with license, mock payment & server CHF price | Authenticated |
| **Bookings** | `GET /api/v1/bookings` | List bookings filtered by `renter_id`, `vehicle_id`, `owner_id`, `status` | Filtered |
| **Bookings** | `GET /api/v1/bookings/{id}` | Inspect a single booking (OWASP API1 ownership enforced) | Renter / Owner / Admin (`401`/`403`) |
| **Bookings** | `PATCH /api/v1/bookings/{id}` | Approve (`CONFIRMED`), cancel (`CANCELLED` + 24h refund), or complete (`COMPLETED`) | Renter (cancel) / Owner / Admin |
| **Reviews** | `POST /api/v1/bookings/{id}/review` | Submit a 1–5★ post-trip review on a `COMPLETED` booking | Renter / Admin |
| **Chat** | `GET / POST /api/v1/bookings/{id}/messages` | Read (marks incoming read) & send 1-on-1 booking messages | Renter / Host / Admin |
| **Handover** | `GET / PUT /api/v1/bookings/{id}/handover` | Inspect & submit check-in/check-out photos, mileage, license check & dual confirmation | Renter / Host / Admin |
| **Notifications** | `GET / POST /api/v1/notifications` | List in-app notifications & mark as read | Authenticated |
| **Admin** | `/api/v1/admin/*` | Platform KPIs, user governance, fleet moderation, booking oversight | **Admin only (`401`/`403`)** |
| **Dev** | `POST /api/v1/reset` | Reset database to initial demo seed data | Public (Dev/Demo only) |

---

## 3. Integration & Architecture (Milestone 3)

### Architecture: Logical Layers vs. Deployment Tiers

#### Logical Layers
- **Presentation Layer ([`app/static/`](app/static/)):** Static single-page HTML/CSS/JavaScript frontend (`index.html`, `styles.css`, `app.js`, `i18n.js`, `hero-art.jpg`) served directly by FastAPI (chosen for zero build step, instant Codespaces startup, and direct `fetch()` integration with the REST API).
- **API / Transport Layer ([`app/main.py`](app/main.py), [`app/models.py`](app/models.py)):** FastAPI routes, Pydantic v2 validation, OpenAPI schema generation, and authentication dependencies (`get_optional_user`, `get_current_user`, `require_admin`).
- **Business Logic & Auth Layer ([`app/services.py`](app/services.py), [`app/auth.py`](app/auth.py)):** Domain rules (Rules 1–5, Haversine distance sorting, 24h cancellation refund logic, OWASP API1 ownership checks, PBKDF2-HMAC-SHA256 password hashing).
- **Persistence Layer ([`app/storage.py`](app/storage.py)):** Parameterized SQL queries across 9 relational tables (`users`, `sessions`, `vehicles`, `bookings`, `messages`, `handover_protocols`, `reviews`, `vehicle_blocked_dates`, `notifications`). Automatically uses **Supabase PostgreSQL** when `DATABASE_URL` is set, or falls back to local **SQLite (`DATA_DIR/easydrive.db`, default `data/easydrive.db`)**.

#### Deployment Tiers
1. **Local / GitHub Codespaces (2-Tier):** Browser ↔ FastAPI + local SQLite (`data/easydrive.db`) — zero secrets required for grading and reproducibility.
2. **Docker Container (2-Tier with Volume):** Browser ↔ Docker container ([`Dockerfile`](Dockerfile), `DATA_DIR=/data` mounted volume).
3. **Cloud Production (3-Tier):** Browser ↔ Render Web Service ([`render.yaml`](render.yaml), HTTPS) ↔ Supabase Managed PostgreSQL (`DATABASE_URL`).

### End-to-End Interaction Trace (Milestone 3)

**Example 1 — Creating a Booking (`User action → interface → API request → business rule → storage → response → visible result`):**

| Step | What happens in EasyDrive | Relevant Code / Data |
|---|---|---|
| **User action** | Signed-in renter selects a car, picks valid future dates in the calendar, enters driver's license (if missing) & mock card details, and clicks **Confirm & Pay**. | [`app/static/index.html`](app/static/index.html) (`#booking-dialog`) & [`app/static/app.js`](app/static/app.js) (`handleBookingSubmit`) |
| **Request** | Browser sends `POST /api/v1/bookings` with JSON body `{vehicle_id, start_date, end_date, drivers_license_number, payment_*}` and automatic `HttpOnly` session cookie. | `apiFetch("/api/v1/bookings", { method: "POST", ... })` in `app.js` → `create_booking_endpoint` in [`app/main.py`](app/main.py) |
| **Processing & storage** | Pydantic validates future dates & numeric card format; `services.create_booking` checks Rules 1–4 (no overlap with bookings/blocked dates, not own car, server CHF price); `insert_booking_row` writes to `bookings` table in SQLite or Supabase PostgreSQL and creates a host notification. | [`app/models.py`](app/models.py) (`BookingCreate`), [`app/services.py`](app/services.py) (`create_booking`), [`app/storage.py`](app/storage.py) (`insert_booking_row`) |
| **Result** | API returns `201 Created` with the persisted `Booking` JSON (`booking_id`, `total_price_chf`, `payment_status: "PAID"`). Frontend displays *"Thank you for your payment!"*, updates My Trips, and grays out those dates on the calendar. | `renderBookingSuccessSummary` in [`app/static/app.js`](app/static/app.js) |

**Example 2 — Proximity Search (e.g., searching `"Binningen"`):**
- User enters *"Binningen"* in the Hero search bar → `resolvePlaceToCoords("Binningen")` resolves coordinates (`47.5378, 7.5731`) via built-in Swiss town coordinates / OpenStreetMap Nominatim → browser calls `GET /api/v1/vehicles?near_lat=47.5378&near_lng=7.5731` → `services.list_available_vehicles` computes Haversine `distance_km` for every available car and sorts nearest-first → UI displays the proximity banner, `~2.7 km away` badges on Basel cars, and pins both *Binningen* and the nearest cars on the Leaflet map.

### Demo Accounts (Purpose & Real-World Production Note)

> **Why we include demo accounts:** For convenient testing, coaching demos, and grading, EasyDrive seeds 5 ready-to-use demo accounts (including a quick navbar Demo Switcher and `POST /api/v1/reset`) so reviewers can immediately test renter flows (with and without a saved driver's license), host onboarding (`is_host = false` vs. `is_host = true`), and Admin governance without creating accounts from scratch.
>
> **Real-world production note:** In a real-world production deployment, **all hardcoded demo accounts, default demo passwords, the navbar Demo Account Switcher, the public `POST /api/v1/reset` endpoint, and the developer footer links (`Swagger API Docs` & `API Health`) would obviously be removed** from the end-user UI, and replaced with standard email verification, password reset flows, and rate limiting. The `Swagger API Docs` (`/docs`) and `API Health` (`/api/v1/health`) links are intentionally kept in the footer here so reviewers and lecturers can inspect the OpenAPI contract and verify the active database backend (Supabase vs. SQLite) in one click.

| Name | Email | Password | Role | Host Status | User ID |
|---|---|---|---|---|---|
| **Admin User** | `admin@easydrive.ch` | `admin123` | `admin` | Active Host | `1` |
| **Lukas Meier** | `lukas.meier@example.ch` | `owner123` | `user` (Licensed) | Active Host | `12` |
| **Elena Rossi** | `elena.rossi@example.ch` | `owner123` | `user` (Licensed) | Active Host | `15` |
| **Anna Keller** | `anna.keller@example.ch` | `renter123` | `user` (No License) | Not Host yet *(shows "Become a Host")* | `42` |
| **Marc Weber** | `marc.weber@example.ch` | `renter123` | `user` (No License) | Not Host yet *(shows "Become a Host")* | `48` |

---

## 4. Running Locally, Docker & Cloud Deployment

### 1. Local / GitHub Codespaces Setup (Zero Config)

Requires **Python 3.10+**. From the repository root:

```bash
python -m venv .venv

# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux / GitHub Codespaces:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- **Web Application UI:** [http://127.0.0.1:8000](http://127.0.0.1:8000)
- **Interactive Swagger Docs:** [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **OpenAPI JSON:** [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json)

*(In GitHub Codespaces, forward port `8000` and open the forwarded URL; when `DATABASE_URL` is unset, EasyDrive automatically creates and seeds `data/easydrive.db` without needing any secrets.)*

### 2. Running with Docker (Optional)

A [`Dockerfile`](Dockerfile) and [`.dockerignore`](.dockerignore) are included using `DATA_DIR=/data` for SQLite persistence:

```bash
docker build -t easydrive .
docker run --rm -p 8000:8000 -v easydrive_data:/data easydrive
```

### 3. Cloud Deployment (Render Free Tier + Supabase PostgreSQL)

EasyDrive is live at **https://web-based-applications-project.onrender.com/** using **Render** (web hosting) and **Supabase** (managed PostgreSQL database), while keeping all business logic in [`app/services.py`](app/services.py) and parameterized SQL queries in [`app/storage.py`](app/storage.py):

- When `DATABASE_URL` is set to our Supabase PostgreSQL Session Pooler URI (see [`.env.example`](.env.example) and [`render.yaml`](render.yaml)), EasyDrive automatically initializes all 9 tables and persists all data in **Supabase PostgreSQL**.
- **Independent Environments (Shared Initial Seed):** Both the live Render deployment and local/GitHub Codespaces start from the exact same initial seed data in [`docs/sample-data/`](docs/sample-data/) (8 vehicles, 5 demo accounts, 4 sample bookings). After startup, each environment persists changes independently: data created on Render stays permanently in **Supabase** (surviving Render restarts), while local/Codespaces runs against its own isolated **SQLite (`data/easydrive.db`)** so grading or local testing never interferes with the live deployment.
- **Note (Render Free Tier Cold Start):** Because the live deployment runs on Render's **free tier**, the web service spins down after inactivity. The **initial page load may take ~30–50 seconds** while the container starts up again.

---

## 5. Testing, Security Policy & Known Limitations

### Automated Test Suite (`pytest -v`)

```bash
pytest -v
```

### Recorded Checks (Milestone 3 & Security Verification)

| Case | Action or Input | Expected Result | Observed Result |
|---|---|---|---|
| **Success — Booking & Persistence** | `POST /api/v1/bookings` with valid future dates, license & mock card | `201 Created`, server-calculated CHF total, persisted in DB | Passed (`test_create_booking_with_mock_payment_and_license_persists_to_sqlite`) |
| **Success — Nearest-Car Search** | `GET /api/v1/vehicles?near_lat=47.5378&near_lng=7.5731` (*Binningen*) | Returns Basel cars sorted nearest-first with `distance_km` (~2–4 km) | Passed (`test_proximity_search_returns_nearest_cars_sorted_by_distance`) |
| **Success — Permanent Host Activation** | `POST /api/v1/auth/become-host` as Anna (`is_host: false`) | `200 OK`, `is_host` becomes `true` permanently in DB | Passed (`test_become_host_persists_permanently_for_user`) |
| **Error — Double-Booking (Rule 1)** | `POST /api/v1/bookings` overlapping an active booking | `409 Conflict` (`VEHICLE_UNAVAILABLE`), DB unchanged | Passed (`test_create_booking_conflict_leaves_sqlite_unchanged`) |
| **Error — Past Dates & Invalid Card** | Past `start_date` or letters in card/expiry/CVC | `422 Unprocessable Entity`, rejected by Pydantic & UI | Passed (`test_booking_and_blocking_in_the_past_rejected`, `test_payment_fields_reject_letters_and_invalid_formats`) |
| **Security — OWASP API1 & API5** | Unrelated user reads `GET /api/v1/bookings/9001` or `/api/v1/admin/stats` | `401` unauthenticated, `403 Forbidden` for unauthorized users | Passed (`test_booking_detail_enforces_object_level_ownership_owasp_api1`, `test_admin_endpoints_reject_unauthenticated_and_non_admin_users`) |

### Security Policy & Known Limitations

| Area | Policy / Control Implemented | Reproducible Check |
|---|---|---|
| **Password Storage** | Per-user salted `PBKDF2-HMAC-SHA256` (100,000 iterations) with constant-time `hmac.compare_digest` in [`app/auth.py`](app/auth.py). | `test_unified_user_can_both_rent_and_list_vehicles_immediately` |
| **Session Cookies & Tokens** | Server-side DB sessions (`sessions` table) via `HttpOnly`, `SameSite=Lax`, and automatic `Secure` flag over HTTPS (`X-Forwarded-Proto: https`) + Bearer token header. | Inspect `Set-Cookie` header on `POST /api/v1/auth/login` |
| **Object-Level Auth (OWASP API1)** | `GET /api/v1/bookings/{id}`, `/messages`, `/handover`, and status updates verify renter, vehicle owner, or admin (`401`/`403`). | `test_booking_detail_enforces_object_level_ownership_owasp_api1` |
| **Function-Level Auth (OWASP API5)** | All `/api/v1/admin/*` routes use `Depends(require_admin)` returning `401`/`403 ADMIN_REQUIRED`. | `test_admin_endpoints_reject_unauthenticated_and_non_admin_users` |
| **SQL Injection & Validation** | Parameterized SQLite/PostgreSQL queries in [`app/storage.py`](app/storage.py); strict Pydantic v2 models in [`app/models.py`](app/models.py). | Full `pytest -v` suite |
| **Secrets Management** | `DATABASE_URL` injected via environment variables (`.env` gitignored; see [`.env.example`](.env.example)). No credentials committed. | Inspect `.gitignore` & `.env.example` |

**Known Limitations (Course Scope):**
- **Mock Payment:** Credit card details are stored as demo text fields—no real PCI-DSS payment gateway (Stripe/Twint) is integrated.
- **Demo Accounts, Reset Route & Developer Footer Links:** Seeded demo accounts, `POST /api/v1/reset`, and the footer links to `Swagger API Docs` (`/docs`) and `API Health` (`/api/v1/health`) are included strictly for coursework testing, API inspection, and grading; in a real-world production app they would be removed from the consumer UI.
- **In-App Notifications Only:** No SMTP email or mobile push notifications are connected.

---

## 6. Project Management & Milestone Progress

| Milestone | Deliverable / Evidence | Status |
|---|---|---|
| **Milestone 1 — Design Draft** | Scenario, user stories, workflow, sketches ([`docs/sketches/`](docs/sketches/)), sample JSON ([`docs/sample-data/`](docs/sample-data/)), business rules | Completed |
| **Milestone 2 — API Contract & Backend** | OpenAPI contract ([`docs/openapi.yaml`](docs/openapi.yaml)), FastAPI REST API, relational SQLite/PostgreSQL persistence, automated `pytest` tests | Completed |
| **Milestone 3 — Integration & Final Release** | Connected multi-language frontend (`EN/DE/FR/IT`), proximity map search, streamlined My Trips list, Host onboarding modal, OWASP API1/API5 security, Docker & Render + Supabase deployment | Completed |

---

## 7. Libraries, Services & References

### Backend Python Libraries (`requirements.txt` & Standard Library)
- **[FastAPI](https://fastapi.tiangolo.com/)** (`fastapi>=0.110.0`) — Web framework, routing, dependency injection, and OpenAPI generation.
- **[Uvicorn](https://www.uvicorn.org/)** (`uvicorn[standard]>=0.29.0`) — ASGI server running FastAPI locally, in Docker, and on Render.
- **[Pydantic v2](https://docs.pydantic.dev/)** (`pydantic>=2.6.0`) — Request/response schema validation, date checks, and card format validation.
- **[Psycopg 3](https://www.psycopg.org/psycopg3/)** (`psycopg[binary]>=3.2.0`) — PostgreSQL driver connecting EasyDrive to Supabase PostgreSQL.
- **[python-dotenv](https://github.com/theskumar/python-dotenv)** (`python-dotenv>=1.0.0`) — Loads optional local `.env` configuration without hardcoding secrets.
- **[Pytest](https://docs.pytest.org/)** (`pytest>=8.0.0`) & **[HTTPX](https://www.python-httpx.org/)** (`httpx>=0.27.0`) — Automated API, business-rule, and security test suite via FastAPI `TestClient`.
- **Python Standard Library:** `sqlite3` (zero-config local/Codespaces relational database), `hashlib` & `hmac` & `secrets` (PBKDF2-HMAC-SHA256 password hashing and session tokens), `math` (Haversine great-circle distance calculation for nearest-car search), `json`, `datetime`, `pathlib`.

### Frontend Libraries & External Services
- **[Leaflet.js 1.9.4](https://leafletjs.com/)** — Interactive map library powering the Airbnb-style Explore split map, car pickup mini-map, and Host map pin picker.
- **[OpenStreetMap](https://www.openstreetmap.org/)** — Free map tiles (`tile.openstreetmap.org`) and **[Nominatim Geocoding API](https://nominatim.org/)** for resolving searched towns (e.g., *Binningen*) and host pickup street addresses into coordinates (paired with a built-in Swiss town fallback table).
- **[Google Fonts](https://fonts.google.com/)** — `Inter` and `Plus Jakarta Sans` typography.
- **Hosting & Managed Database (Optional Cloud Tier):** **[Render](https://render.com/)** (Free Tier Web Service) and **[Supabase](https://supabase.com/)** (Managed PostgreSQL).

### Domain & Template References
- **Domain Inspiration:** [Turo](https://turo.com/), [Mobility Carsharing](https://www.mobility.ch/), and [Airbnb](https://www.airbnb.com/).
- **Course Template Lineage:** FHNW *Web-based Applications (HS26)* Python/FastAPI project template (adapted from the [Pizzeria Reference Project](https://github.com/FHNW-INT/Pizzeria_Reference_Project)).
