# EasyDrive — Peer-to-Peer Vehicle Rental SaaS

**Current stage:** Milestone 2 — Backend contract and available implementation *(building on the Milestone 1 design draft in this same document)*.

---

## Project overview

**EasyDrive** is a peer-to-peer (P2P) and B2C car-sharing web application (inspired by Turo, Mobility, and Airbnb) that allows private vehicle owners and local companies to list their idle vehicles for rent, while enabling renters to search, filter, and book available vehicles by location and date range. It addresses the problem of privately owned cars sitting unused for most of the week while offering flexible, transparent, neighbourhood-based mobility for people who need temporary access to a vehicle without the fixed cost of car ownership.

### Team and responsibilities

| Member | Initial responsibility (Milestone 1) | Milestone 2 responsibility & next action |
|---|---|---|
| **Dominik Schraner** | Coordination, domain entities (`User`, `Vehicle`, `Booking`), and sample JSON payloads | Authored OpenAPI contract ([`docs/openapi.yaml`](docs/openapi.yaml)), JSON storage layer ([`app/storage.py`](app/storage.py)), and README integration |
| **Silvan Aichholz** | User roles, project scope, user stories, and screen navigation sketches | Organised UI mockups/wireframes in [`docs/sketches/`](docs/sketches/) and prepared frontend integration plan for Milestone 3 |
| **Samuel Albani** | Business rules, booking workflow steps, and planned CRUD operations | Implemented booking conflict & pricing rules in [`app/services.py`](app/services.py) and automated verification in [`tests/test_api.py`](tests/test_api.py) |

---

## 1. Analysis (Milestone 1)

### Scenario, users and goals

- **Situation or problem:** Individuals and local businesses own vehicles that remain parked and unused most of the week, while prospective drivers need convenient short-term access to a car (weekend trips, moving, errands) without rigid agency hours or double-booking risks.
- **Intended users:**
  - **Visitors (Unauthenticated):** Prospective users browsing available vehicles, cities, and daily rates.
  - **Renters (Authenticated Consumers):** Drivers searching for available vehicles over a specific date range, submitting booking requests, and managing their reservations.
  - **Vehicle Owners / Hosts (Authenticated Providers):** Car owners listing their vehicles, adjusting daily rates or availability, and approving (`CONFIRMED`) or declining (`CANCELLED`) incoming booking requests.
- **Proposed benefit:** Reliable conflict-free booking with transparent server-calculated CHF pricing for renters, and effortless fleet and reservation management for vehicle owners.
- **Initial scope:**
  - **In Scope (MVP):** Public vehicle discovery and filtering (by city and date range), vehicle listing CRUD operations for Owners, conflict-checked booking creation for Renters, booking status approval/cancellation (`PENDING` → `CONFIRMED` / `CANCELLED`), and role-aware validation rules.
  - **Out of Scope:** Live payment gateway charging (e.g. Stripe), automated driver's license OCR verification, real-time GPS telemetry, and dynamic insurance underwriting.

### User stories and first workflow

- **Public Discovery:** As a **Visitor**, I want to browse active vehicle listings and filter by city and date range without logging in, so that I can quickly see which cars are available for my trip.
- **Booking Creation & Management:** As a **Renter**, I want to submit a booking request for an available vehicle over a valid date range and view my calculated total price in CHF, so that I can reserve the car without double-booking.
- **Fleet Management (CRUD):** As a **Vehicle Owner**, I want to create, update, and deactivate or remove my vehicle listings (subject to active booking protection), so that my fleet information stays accurate.
- **Booking Approval:** As a **Vehicle Owner**, I want to review incoming `PENDING` bookings for my vehicles and set them to `CONFIRMED` or `CANCELLED`, so that I retain control over who rents my vehicle.

#### Primary Workflow: Searching and Booking a Vehicle

| Step | User / role | Action | Information needed | Expected result or feedback |
|---|---|---|---|---|
| 1 | Visitor / Renter | Search available vehicles | `location` (e.g. `Basel`), `start_date`, `end_date` | `200 OK` list of active vehicles in that city that have no overlapping `PENDING` or `CONFIRMED` bookings |
| 2 | Visitor / Renter | Inspect vehicle details | `vehicle_id` (e.g. `105`) | Full vehicle specifications (`make`, `model`, `transmission`, `fuel_type`, `seats`, `daily_rate_chf`) |
| 3 | Renter | Submit booking request | `vehicle_id`, `renter_id`, `start_date`, `end_date`, optional `notes` | Backend validates dates and availability, computes `rental_days` and `total_price_chf`, saves booking as `PENDING`, and returns `201 Created` (or `409 Conflict` if unavailable) |
| 4 | Owner | Approve or decline request | `booking_id`, target `status` (`CONFIRMED` or `CANCELLED`) | Booking status updated in persistent store; `200 OK` returned with updated booking |
| 5 | Renter | Check booking status | `renter_id` (e.g. `42`) | Updated reservation list showing `CONFIRMED` status and total price |

- **Exception / Open Question Explored:** *What happens if two renters attempt to book the same vehicle for overlapping dates, or if an owner tries to delete a vehicle that already has an upcoming reservation?*
  - **Resolution implemented in Milestone 2:** Overlapping date requests are rejected with `409 Conflict` (`VEHICLE_UNAVAILABLE`), and deleting a vehicle with active (`PENDING` or `CONFIRMED`) bookings is blocked with `409 Conflict` (`ACTIVE_BOOKINGS_EXIST`), guiding the owner to deactivate (`is_active: false`) the vehicle instead.

---

## 2. Design (Milestone 1 — Updated for Milestone 2)

### Screens and navigation

All mockups and wireframes for the primary workflow are stored in [`docs/sketches/`](docs/sketches/):

1. **Home & Search Screen ([`docs/sketches/01-home-search.jpg`](docs/sketches/01-home-search.jpg)):** Landing page with search inputs for **Location**, **Pick-up Date (`start_date`)**, **Return Date (`end_date`)**, and **Car Type**, triggering `GET /api/v1/vehicles`.
2. **Vehicle Overview & Results Grid ([`docs/sketches/02-vehicle-overview.jpg`](docs/sketches/02-vehicle-overview.jpg)):** Displays matching available vehicle cards with daily/total rates, host badges, and quick filtering.
3. **Vehicle Detail & Booking View ([`docs/sketches/03-vehicle-detail.svg`](docs/sketches/03-vehicle-detail.svg)):** Shows full specifications for the selected car (`GET /api/v1/vehicles/{vehicle_id}`), availability feedback banner, server-side price breakdown (`rental_days × daily_rate_chf`), and the **Request Booking** form (`POST /api/v1/bookings`).
4. **Renter & Owner Bookings Dashboard ([`docs/sketches/04-bookings-dashboard.svg`](docs/sketches/04-bookings-dashboard.svg)):** Split view showing the Renter's reservations (`GET /api/v1/bookings?renter_id=42`) with cancellation controls and the Owner's incoming booking requests (`PATCH /api/v1/bookings/{booking_id}`) and fleet controls.

#### Visual Previews

| 1. Home & Search (`01-home-search.jpg`) | 2. Vehicle Overview (`02-vehicle-overview.jpg`) |
|---|---|
| ![Home and Search Mockup](docs/sketches/01-home-search.jpg) | ![Vehicle Overview Mockup](docs/sketches/02-vehicle-overview.jpg) |

| 3. Vehicle Detail & Booking (`03-vehicle-detail.svg`) | 4. Bookings & Owner Dashboard (`04-bookings-dashboard.svg`) |
|---|---|
| ![Vehicle Detail Wireframe](docs/sketches/03-vehicle-detail.svg) | ![Bookings Dashboard Wireframe](docs/sketches/04-bookings-dashboard.svg) |

#### Screen & Navigation Flow

```text
[1. Home & Search Screen] ──(GET /api/v1/vehicles?location=...&start_date=...&end_date=...)──► [2. Vehicle Overview Grid]
                                                                                                         │
                                                                                      (Select Car: GET /api/v1/vehicles/105)
                                                                                                         ▼
[4. Renter & Owner Dashboard] ◄──(POST /api/v1/bookings → 201 Created)── [3. Vehicle Detail & Booking Request Form]
```

### Domain concepts and example data

Sample JSON files for all domain entities and API payloads are located in [`docs/sample-data/`](docs/sample-data/) and seeded into the live backend persistence file [`data/store.json`](data/store.json):

- **Users ([`docs/sample-data/users.json`](docs/sample-data/users.json)):** Platform accounts with `user_id` (`int`), `name` (`str`), `email` (`str`), and `role` (`"renter" | "owner" | "admin"`).
- **Vehicles ([`docs/sample-data/vehicles.json`](docs/sample-data/vehicles.json)):** Listed cars with `vehicle_id` (`int`), `owner_id` (`int`, references `User.user_id`), `make` (`str`), `model` (`str`), `year` (`int`), `license_plate` (`str`), `location` (`str`), `transmission` (`"automatic" | "manual"`), `fuel_type` (`"electric" | "hybrid" | "petrol" | "diesel"`), `seats` (`int`), `daily_rate_chf` (`float > 0`), and `is_active` (`bool`).
- **Bookings ([`docs/sample-data/bookings.json`](docs/sample-data/bookings.json)):** Rental transactions linking a renter and a vehicle: `booking_id` (`int`), `vehicle_id` (`int`, references `Vehicle.vehicle_id`), `renter_id` (`int`, references `User.user_id`), `start_date` (`YYYY-MM-DD`), `end_date` (`YYYY-MM-DD`), `rental_days` (`int`, server-computed), `total_price_chf` (`float`, server-computed), `status` (`"PENDING" | "CONFIRMED" | "CANCELLED" | "COMPLETED"`), `notes` (`str | null`), and `created_at` (ISO-8601 UTC timestamp).
- **Example Request & Responses:**
  - Booking creation request: [`docs/sample-data/booking_request.json`](docs/sample-data/booking_request.json)
  - Booking creation `201 Created` response: [`docs/sample-data/booking_response.json`](docs/sample-data/booking_response.json)
  - Overlapping booking `409 Conflict` response: [`docs/sample-data/booking_conflict.json`](docs/sample-data/booking_conflict.json)

### Business rules and operations

1. **Rule 1 — No Double-Booking (`409 Conflict`):** A vehicle cannot be booked for dates that overlap (`start_a < end_b` and `start_b < end_a`) with an existing booking on the same `vehicle_id` whose status is `PENDING` or `CONFIRMED`. Enforced in [`app/services.py`](app/services.py) (`create_booking` and `list_available_vehicles`).
2. **Rule 2 — Valid Date Ranges (`422 Unprocessable Entity` / `400 Bad Request`):** `end_date` must be strictly after `start_date` (minimum rental duration of 1 day). Enforced via `@model_validator` on `BookingCreate` in [`app/models.py`](app/models.py) and query validation in [`app/services.py`](app/services.py).
3. **Rule 3 — Server-Side Price Calculation:** Clients never submit `total_price_chf`. The backend calculates `rental_days = (end_date - start_date).days` and `total_price_chf = round(rental_days * vehicle.daily_rate_chf, 2)` in [`app/services.py`](app/services.py).
4. **Rule 4 — Ownership & Self-Booking Restriction (`400 Bad Request`):** A vehicle owner (`vehicle.owner_id == payload.renter_id`) cannot book their own vehicle. Enforced in [`app/services.py`](app/services.py) (`create_booking`).
5. **Rule 5 — Deletion Protection (`409 Conflict`):** A vehicle with any `PENDING` or `CONFIRMED` booking cannot be hard-deleted via `DELETE /api/v1/vehicles/{vehicle_id}`; owners must either cancel/complete active bookings first or deactivate the listing (`PUT /api/v1/vehicles/{vehicle_id}` with `{"is_active": false}`).

#### Operations Overview Table

| User goal | HTTP route | Example input | Expected output | Implementation status |
|---|---|---|---|---|
| Search available cars | `GET /api/v1/vehicles` | `?location=Basel&start_date=2026-12-01&end_date=2026-12-03` | `200 OK` — Filtered list of available `Vehicle` objects | **Working** |
| View car details | `GET /api/v1/vehicles/{vehicle_id}` | `vehicle_id = 105` | `200 OK` — Single `Vehicle` object (or `404 Not Found`) | **Working** |
| List a new car | `POST /api/v1/vehicles` | `VehicleCreate` JSON (`owner_id`, `make`, `model`, `daily_rate_chf`, ...) | `201 Created` — Newly stored `Vehicle` with generated `vehicle_id` | **Working** |
| Update car rate / active status | `PUT /api/v1/vehicles/{vehicle_id}` | `{"daily_rate_chf": 85.0, "is_active": true}` | `200 OK` — Updated `Vehicle` persisted in `data/store.json` | **Working** |
| Remove car listing | `DELETE /api/v1/vehicles/{vehicle_id}` | `vehicle_id = 106` | `200 OK` if no active bookings; `409 Conflict` if `PENDING`/`CONFIRMED` bookings exist | **Working** |
| Request a booking | `POST /api/v1/bookings` | [`docs/sample-data/booking_request.json`](docs/sample-data/booking_request.json) | `201 Created` ([`booking_response.json`](docs/sample-data/booking_response.json)) or `409 Conflict` ([`booking_conflict.json`](docs/sample-data/booking_conflict.json)) | **Working** |
| List bookings | `GET /api/v1/bookings` | `?renter_id=42` or `?vehicle_id=105&status=CONFIRMED` | `200 OK` — Filtered list of `Booking` objects | **Working** |
| Inspect one booking | `GET /api/v1/bookings/{booking_id}` | `booking_id = 9005` | `200 OK` — Single `Booking` object | **Working** |
| Approve or cancel booking | `PATCH /api/v1/bookings/{booking_id}` | `{"status": "CONFIRMED"}` or `{"status": "CANCELLED"}` | `200 OK` — Updated `Booking` (blocks re-confirming a `CANCELLED` booking with `409`) | **Working** |

### Inspiration from existing apps and APIs

- **[Turo](https://turo.com/) & [Getaround](https://getaround.com/):** Adopted the two-sided P2P vehicle attributes (transmission, fuel type, seats, daily rate) and the host approval step (`PENDING` → `CONFIRMED`).
- **[Mobility Carsharing](https://www.mobility.ch/):** Adopted Swiss city-based filtering (`Basel`, `Zurich`), cantonal license plate formatting (`BS-48291`), and transparent CHF rate calculation.
- **[Airbnb](https://www.airbnb.com/):** Adopted the location + date-range discovery bar at the top of the search flow.

---

## Milestone 2 — Backend Implementation & Coaching Documentation

### 1. Current workflow and backend progress

- **Supported user goal:** Our implemented FastAPI backend supports the complete primary workflow end-to-end:
  1. Visitors/Renters filter available cars by city and date range (`GET /api/v1/vehicles`) and inspect a specific car (`GET /api/v1/vehicles/{vehicle_id}`).
  2. Renters submit a booking request (`POST /api/v1/bookings`) which validates the date range, checks for overlapping bookings and self-booking, computes `rental_days` and `total_price_chf` on the server, and persists the new booking to [`data/store.json`](data/store.json).
  3. Owners and Renters view bookings (`GET /api/v1/bookings`) and Owners approve (`CONFIRMED`) or decline/cancel (`CANCELLED`) reservations (`PATCH /api/v1/bookings/{booking_id}`), as well as manage their vehicle fleet (`POST`, `PUT`, `DELETE /api/v1/vehicles`).
- **Working vs. Planned Operations:**
  - **Working now:** All 9 core REST endpoints across `Vehicles` and `Bookings` (plus `GET /` health check and `POST /api/v1/reset` for repeatable testing), backed by persistent JSON storage ([`data/store.json`](data/store.json)) and verified by automated `pytest` tests ([`tests/test_api.py`](tests/test_api.py)).
  - **Still planned for Milestone 3 (Integration):** Connecting the HTML/JS frontend screens to the REST API and replacing the explicit `renter_id` / `owner_id` request fields with session/token authentication.
- **What changed since Milestone 1:**
  1. **Standardised API versioning:** All routes now consistently use the `/api/v1/...` prefix as documented in [`docs/openapi.yaml`](docs/openapi.yaml).
  2. **Explicit `renter_id` in `POST /api/v1/bookings`:** Until session authentication is wired up in Milestone 3, `BookingCreate` requires `renter_id` in the JSON request body so Rule 4 (self-booking restriction) and renter filtering can be tested deterministically.
  3. **Persistent JSON storage with reset endpoint:** Instead of volatile in-memory lists, all changes are persisted to [`data/store.json`](data/store.json), with `POST /api/v1/reset` restoring the initial seed state from [`docs/sample-data/`](docs/sample-data/).

### 2. Trace one API operation: `POST /api/v1/bookings`

Below is the end-to-end trace of creating a booking (**API request → input validation → business rule → storage → response**):

| Part | What happens in our project | Relevant code or data |
|---|---|---|
| **API** | Client sends `POST /api/v1/bookings` with JSON body `{"vehicle_id": 105, "renter_id": 42, "start_date": "2026-12-10", "end_date": "2026-12-12", "notes": "Weekend trip, pickup at 09:00."}`. FastAPI routes the request to `create_booking_endpoint`. | [`app/main.py`](app/main.py) (`create_booking_endpoint`), sample payload [`docs/sample-data/booking_request.json`](docs/sample-data/booking_request.json) |
| **Input validation** | Pydantic parses the JSON body into `BookingCreate`, verifying field types (`int`, ISO `date`) and running `@model_validator` `validate_date_range` (**Rule 2**: `end_date > start_date`). If `end_date <= start_date`, FastAPI immediately returns `422 Unprocessable Entity` before touching storage. | [`app/models.py`](app/models.py) (`BookingCreate.validate_date_range`) |
| **Business logic** | `services.create_booking` loads current state and checks: (1) vehicle exists (`404` if missing) and `is_active` is `True` (`409` if inactive); (2) **Rule 4**: `vehicle["owner_id"] != payload.renter_id` (`400 SELF_BOOKING_NOT_ALLOWED`); (3) **Rule 1**: iterates over `bookings` for `vehicle_id == 105` with status `PENDING` or `CONFIRMED` and checks `dates_overlap` (`409 VEHICLE_UNAVAILABLE` if overlapping); (4) **Rule 3**: calculates `rental_days = 2` and `total_price_chf = 2 * 75.00 = 150.00`. | [`app/services.py`](app/services.py) (`create_booking`, `dates_overlap`) |
| **Storage** | `load_store()` reads [`data/store.json`](data/store.json) from disk; if all rules pass, the new booking (`booking_id: 9012`, `status: "PENDING"`) is appended to `store["bookings"]` and written back to [`data/store.json`](data/store.json) via `save_store()`. If any validation or business rule fails, `save_store()` is never called and the file on disk remains untouched. | [`app/storage.py`](app/storage.py) (`load_store`, `save_store`), [`data/store.json`](data/store.json) |
| **Response** | FastAPI serialises the newly created booking dictionary against the `Booking` response model and returns HTTP `201 Created` with calculated `rental_days: 2`, `total_price_chf: 150.0`, and `status: "PENDING"`. | [`docs/sample-data/booking_response.json`](docs/sample-data/booking_response.json) |

#### Separation of responsibilities & memory vs. persistent state

- **Route layer ([`app/main.py`](app/main.py)):** Declares HTTP verbs, paths, status codes, query parameters, and OpenAPI response models.
- **Validation & schema layer ([`app/models.py`](app/models.py)):** Enforces structural types, value constraints (`daily_rate_chf > 0`), and date ordering (`end_date > start_date`).
- **Service layer ([`app/services.py`](app/services.py)):** Enforces cross-entity domain rules (date-overlap detection, owner self-booking prevention, server-side price computation, active-booking deletion guard).
- **Storage layer ([`app/storage.py`](app/storage.py)):** Encapsulates reading, writing, and resetting [`data/store.json`](data/store.json).
- **In-memory vs. Persistent across restarts:** Request payloads (`BookingCreate`), filtered lists, and intermediate price calculations exist **only in memory** for the duration of a single HTTP request. All `users`, `vehicles`, and `bookings` records are written synchronously to [`data/store.json`](data/store.json) and **remain persisted after restarting the application**.

### 3. Run and inspect the backend

#### Environment and dependencies

- **Python version:** Python 3.10+ (tested with Python 3.11 / 3.12)
- **Dependencies ([`requirements.txt`](requirements.txt)):** `fastapi`, `uvicorn[standard]`, `pydantic`, `pytest`, `httpx`

```bash
# From the repository root (Web-Based-Applications-Project/)
python -m venv .venv

# Activate virtual environment (Windows PowerShell)
.\.venv\Scripts\Activate.ps1
# Or on macOS / Linux / GitHub Codespaces:
# source .venv/bin/activate

pip install -r requirements.txt
```

#### Startup command

Run from the repository root directory:

```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- **Local API base URL:** `http://127.0.0.1:8000`
- **Interactive Swagger UI:** `http://127.0.0.1:8000/docs`
- **OpenAPI JSON schema:** `http://127.0.0.1:8000/openapi.json` (static YAML contract also in [`docs/openapi.yaml`](docs/openapi.yaml))
- **GitHub Codespaces:** Run `uvicorn app.main:app --reload --host 0.0.0.0 --port 8000`. Open the **Ports** tab in Codespaces, click the forwarded URL for port `8000`, and append `/docs` to open Swagger UI.

#### Reproducing the traced operation & inspecting saved state

1. **Reset sample data to a clean baseline (optional):**
   ```bash
   curl -X POST http://127.0.0.1:8000/api/v1/reset
   ```
2. **Send a valid booking request (`201 Created`):**
   ```bash
   curl -X POST http://127.0.0.1:8000/api/v1/bookings \
     -H "Content-Type: application/json" \
     -d @docs/sample-data/booking_request.json
   ```
3. **Verify the saved booking via the API (`200 OK`) or in [`data/store.json`](data/store.json):**
   ```bash
   curl http://127.0.0.1:8000/api/v1/bookings/9012
   ```
4. **Run the automated test suite:**
   ```bash
   pytest -v
   ```

### 4. Record what we checked

| Case | Request or input | Expected result | Observed result / stored state verification |
|---|---|---|---|
| **Success 1 — Create valid booking** | `POST /api/v1/bookings` with `vehicle_id: 105`, `renter_id: 42`, `start_date: "2026-12-10"`, `end_date: "2026-12-12"` | `201 Created` with `booking_id: 9012`, `rental_days: 2`, `total_price_chf: 150.0`, `status: "PENDING"`; persisted in `data/store.json` | Matches expected `201 Created` response; `GET /api/v1/bookings/9012` and `data/store.json` both contain booking `9012`. Verified in `test_create_booking_success_and_persists_to_store`. |
| **Success 2 — Filter available cars by city & date** | `GET /api/v1/vehicles?location=Basel&start_date=2026-12-01&end_date=2026-12-03` | `200 OK` returning only Basel cars without conflicting bookings (`vehicle_id: 106` returned; `105` excluded due to booking `9005`) | Observed `200 OK` containing only `vehicle_id: 106`. Verified in `test_filter_available_vehicles_by_city_and_dates`. |
| **Error 1 — Overlapping booking dates (Rule 1)** | `POST /api/v1/bookings` with `vehicle_id: 105`, `renter_id: 42`, `start_date: "2026-12-01"`, `end_date: "2026-12-03"` | `409 Conflict` (`VEHICLE_UNAVAILABLE`); `data/store.json` booking count remains unchanged | Observed `409 Conflict` with message identifying existing booking dates `2026-12-01 to 2026-12-03`; `data/store.json` remains unchanged. Verified in `test_create_booking_conflict_leaves_store_unchanged`. |
| **Error 2 — Invalid date range (Rule 2)** | `POST /api/v1/bookings` with `start_date: "2026-12-15"`, `end_date: "2026-12-14"` | `422 Unprocessable Entity` from Pydantic validator; no write to `data/store.json` | Observed `422 Unprocessable Entity` explaining `end_date must be after start_date`; `data/store.json` unchanged. Verified in `test_create_booking_invalid_date_range_rejected`. |
| **Error 3 — Owner self-booking (Rule 4)** | `POST /api/v1/bookings` with `vehicle_id: 105`, `renter_id: 12` (Owner of car 105) | `400 Bad Request` (`SELF_BOOKING_NOT_ALLOWED`); no write to `data/store.json` | Observed `400 Bad Request`; `data/store.json` unchanged. Verified in `test_self_booking_rejected`. |
| **Error 4 — Delete car with active booking (Rule 5)** | `DELETE /api/v1/vehicles/105` while booking `9005` is `CONFIRMED` | `409 Conflict` (`ACTIVE_BOOKINGS_EXIST`); vehicle `105` remains in `data/store.json` | Observed `409 Conflict` advising deactivation (`is_active: false`); vehicle `105` remains intact in `data/store.json`. Verified in `test_delete_vehicle_with_active_booking_rejected`. |

### 5. Progress and questions for coaching

- **Changed since Milestone 1:**
  - Formalised all endpoints under `/api/v1` and documented them in [`docs/openapi.yaml`](docs/openapi.yaml).
  - Implemented persistent JSON file storage ([`data/store.json`](data/store.json)) with seed/reset support ([`docs/sample-data/`](docs/sample-data/)) instead of volatile in-memory state.
  - Added explicit `renter_id` to `BookingCreate` so multi-user booking rules can be tested prior to Milestone 3 authentication.
- **Working now:**
  - Full vehicle discovery (`GET /api/v1/vehicles` with city and date-overlap filtering) and fleet CRUD (`POST`, `PUT`, `DELETE /api/v1/vehicles`).
  - Conflict-checked booking creation (`POST /api/v1/bookings`), server-side CHF pricing, booking status transitions (`PATCH /api/v1/bookings/{booking_id}`), and automated `pytest` tests ([`tests/test_api.py`](tests/test_api.py)).
- **Open issue:**
  - Concurrent write locking on `data/store.json` is not yet implemented (acceptable for single-process prototype, or we can migrate to SQLite/SQLModel if recommended for Milestone 3).
- **Questions for coaching:**
  1. For Milestone 3 integration, do you recommend keeping the JSON-file storage (`data/store.json`) or switching to SQLite while keeping the same service interface?
  2. For role switching between Renter (`#42`) and Owner (`#12`) in the Milestone 3 UI, is a lightweight role/user selector header sufficient instead of full password login?
- **Next step:**
  - Connect the Search → Vehicle Detail → Booking Request & Owner Approval workflow to a lightweight web frontend for Milestone 3 (*Responsible: Silvan Aichholz & Dominik Schraner; verified by end-to-end browser walkthrough and API tests*).

---

## 3. Project management

### Decisions, open questions and next steps

| Question / decision | Current position | Next step / person |
|---|---|---|
| Should bookings require owner approval? | **Decided:** New bookings start in `PENDING` status and owners approve (`CONFIRMED`) or decline (`CANCELLED`) via `PATCH /api/v1/bookings/{id}`. | Connect Owner approval button in Milestone 3 UI / **Samuel Albani** |
| How are prices calculated and validated? | **Decided:** Calculated strictly on the backend (`rental_days * daily_rate_chf`) in `services.create_booking`. | Display live preview in UI backed by server response / **Dominik Schraner** |
| How should vehicles with active bookings be removed? | **Decided:** Hard deletion (`DELETE`) is blocked with `409 Conflict`; owners set `is_active: false` via `PUT /api/v1/vehicles/{id}`. | Add "Deactivate Listing" toggle in Owner UI / **Silvan Aichholz** |
| Which frontend architecture will we use for Milestone 3? | FastAPI serving static HTML/CSS/JS (or Jinja2 templates) calling `/api/v1/*` via `fetch()`. | Build connected frontend screens after M2 coaching / **All** |

### Milestone progress

| Milestone | Available evidence | Status / next step |
|---|---|---|
| **1 — Design draft** | Scenario, user stories, workflow, UI mockups/wireframes ([`docs/sketches/`](docs/sketches/)), sample JSON ([`docs/sample-data/`](docs/sample-data/)), and business rules documented in Sections 1–2. | **Completed** |
| **2 — Contract and available implementation** | OpenAPI 3.0 contract ([`docs/openapi.yaml`](docs/openapi.yaml)), FastAPI implementation ([`app/`](app/)), JSON persistence ([`data/store.json`](data/store.json)), operation trace, and automated tests ([`tests/test_api.py`](tests/test_api.py)). | **Completed — Ready for Milestone 2 coaching** |
| **3 — Integration** | Connected frontend workflow consuming `/api/v1/vehicles` and `/api/v1/bookings`. | *Planned next after Milestone 2 coaching* |

---

## 4. References and acknowledgements

- **Template lineage:** Adapted from the [Pizzeria Reference Project](https://github.com/FHNW-INT/Pizzeria_Reference_Project) for the FHNW HS26 Python/FastAPI Web-based Applications module.
- **Libraries used:** [FastAPI](https://fastapi.tiangolo.com/), [Pydantic v2](https://docs.pydantic.dev/), [Uvicorn](https://www.uvicorn.org/), and [Pytest](https://docs.pytest.org/).
- **Domain inspiration:** [Turo](https://turo.com/), [Getaround](https://getaround.com/), [Mobility Carsharing](https://www.mobility.ch/), and [Airbnb](https://www.airbnb.com/).

---

## Worked example — Adapted for EasyDrive

- **Need:** Renters want to reserve an available car for specific dates without double-booking or manual price miscalculations.
- **Workflow:** Enter city & dates (`GET /api/v1/vehicles`) → inspect vehicle (`GET /api/v1/vehicles/105`) → submit booking (`POST /api/v1/bookings`) → receive `201 Created` confirmation (`booking_id: 9012`, `total_price_chf: 150.0`). Owner can then approve (`PATCH /api/v1/bookings/9012`).
- **Sketches:** Embedded and linked in Section 2 ([`docs/sketches/01-home-search.jpg`](docs/sketches/01-home-search.jpg) through [`docs/sketches/04-bookings-dashboard.svg`](docs/sketches/04-bookings-dashboard.svg)).
- **Data:** [`docs/sample-data/booking_request.json`](docs/sample-data/booking_request.json) → [`docs/sample-data/booking_response.json`](docs/sample-data/booking_response.json), persisted in [`data/store.json`](data/store.json).
- **Implemented operation:** `POST /api/v1/bookings` in [`app/main.py`](app/main.py) and [`app/services.py`](app/services.py), enforcing Rules 1–4.
