# EasyDrive — Peer-to-Peer Vehicle Rental SaaS

**Current stage:** Milestone 3 — Frontend-Backend Integration & SQLite Persistence *(consolidating Milestone 1 Design, Milestone 2 Backend, and Milestone 3 Integration in this single document)*.

| Stage | What stays in this README | How it is connected now |
|---|---|---|
| **Milestone 1 — Design** | User goals, booking workflow, UI mockups ([`docs/sketches/`](docs/sketches/)), and sample data ([`docs/sample-data/`](docs/sample-data/)) | Implemented as a responsive web UI ([`app/static/index.html`](app/static/index.html), [`app/static/styles.css`](app/static/styles.css)) modeled directly on our two GUI mockups ([`01-home-search.jpg`](docs/sketches/01-home-search.jpg) and [`02-vehicle-overview.jpg`](docs/sketches/02-vehicle-overview.jpg)). |
| **Milestone 2 — Backend** | OpenAPI contract ([`docs/openapi.yaml`](docs/openapi.yaml)), business rules ([`app/services.py`](app/services.py)), and SQLite storage ([`app/storage.py`](app/storage.py)) | Upgraded persistence to a relational **SQLite database** ([`data/easydrive.db`](data/easydrive.db)) with `users`, `vehicles`, and `bookings` tables; all `/api/v1/*` endpoints are called live by [`app/static/app.js`](app/static/app.js). |
| **Milestone 3 — Integration** | End-to-end user journey across the browser UI, FastAPI routes, domain rules, and SQLite database | Searching cars, opening the booking `<dialog>`, calculating prices, saving bookings to SQLite, and handling `409 Conflict` / `422` errors with visible UI feedback. |

---

## Project overview

**EasyDrive** is a peer-to-peer (P2P) and B2C car-sharing web application (inspired by Turo, Mobility, and Airbnb) that allows private vehicle owners and local companies to list their idle vehicles for rent, while enabling renters to search, filter, and book available vehicles by location, car type, and date range.

### Team and responsibilities

| Member | Milestone 1 (Design) | Milestone 2 (Backend & API) | Milestone 3 (Integration & SQLite) |
|---|---|---|---|
| **Dominik Schraner** | Coordination, domain entities (`User`, `Vehicle`, `Booking`), and sample JSON payloads | OpenAPI contract ([`docs/openapi.yaml`](docs/openapi.yaml)) and initial storage layer | Migrated storage to relational SQLite ([`app/storage.py`](app/storage.py) → [`data/easydrive.db`](data/easydrive.db)) and updated README |
| **Silvan Aichholz** | User roles, project scope, user stories, and UI mockups in [`docs/sketches/`](docs/sketches/) | Prepared screen flow and frontend layout decisions | Built the connected HTML/CSS/JS frontend ([`app/static/index.html`](app/static/index.html), [`app/static/styles.css`](app/static/styles.css)) matching the mockups |
| **Samuel Albani** | Business rules, booking workflow steps, and planned CRUD operations | Implemented booking conflict & pricing rules in [`app/services.py`](app/services.py) and `pytest` suite | Wired client-side `fetch()` integration ([`app/static/app.js`](app/static/app.js)), error handling, and end-to-end tests ([`tests/test_api.py`](tests/test_api.py)) |

---

## 1. Analysis (Milestone 1)

### Scenario, users and goals

- **Situation or problem:** Privately owned vehicles sit parked most of the week, while drivers frequently need convenient short-term access to a car (weekend trips, moving, errands) without rigid agency hours or double-booking risks.
- **Intended users:**
  - **Visitors (Unauthenticated):** Prospective users browsing available vehicles, destinations, and daily rates.
  - **Renters (Authenticated Consumers, e.g. Anna Keller `#42`):** Drivers filtering available vehicles by city, dates, and car type, submitting booking requests, and managing their reservations.
  - **Vehicle Owners / Hosts (Authenticated Providers, e.g. Lukas Meier `#12`):** Car owners listing vehicles, toggling active availability, and approving (`CONFIRMED`) or declining (`CANCELLED`) incoming booking requests.
- **Proposed benefit:** Conflict-free vehicle reservations with transparent server-calculated CHF pricing for renters, and straightforward fleet and booking management for hosts.
- **Scope:**
  - **Implemented (Milestones 1–3):** Public vehicle discovery and filtering (by city, date range, and car type), vehicle listing CRUD for Hosts, conflict-checked booking creation for Renters, booking status approval/cancellation (`PENDING` → `CONFIRMED` / `CANCELLED`), relational SQLite persistence, and role switching in the UI.
  - **Out of Scope:** Real credit-card charging (Stripe), automated driver's license OCR verification, and live GPS telemetry.

### User stories and primary workflow

- **Public Discovery:** As a **Visitor**, I want to browse active vehicle listings and filter by city, dates, and car category, so that I can find an available car for my trip.
- **Booking Creation & Management:** As a **Renter**, I want to submit a booking request for an available car over a valid date range and see my server-calculated total price in CHF, so that I can reserve the car without double-booking.
- **Fleet Management (CRUD):** As a **Vehicle Owner**, I want to create, activate/deactivate, and delete my vehicle listings (subject to active booking protection), so that my fleet stays accurate.
- **Booking Approval:** As a **Vehicle Owner**, I want to review incoming `PENDING` bookings in the Host Dashboard and set them to `CONFIRMED` or `CANCELLED`, so that I control who rents my car.

| Step | User / role | Action | Information needed | Expected result or feedback |
|---|---|---|---|---|
| 1 | Visitor / Renter | Search available vehicles in Hero or Pill search bar | `location` (e.g. `Basel`), `start_date`, `end_date`, `car_type` | UI calls `GET /api/v1/vehicles`; displays available vehicle cards with daily & total CHF price |
| 2 | Visitor / Renter | Click a vehicle card | `vehicle_id` (e.g. `105`) | Native modal `<dialog>` opens showing vehicle specs, dates, and live price breakdown |
| 3 | Renter | Click **Request Booking** | `vehicle_id`, `renter_id`, `start_date`, `end_date`, `notes` | `POST /api/v1/bookings` validates dates & conflicts, saves row to SQLite `bookings`, and shows green confirmation (or red `409`/`422` alert) |
| 4 | Owner (Host) | Approve or decline request in **Host Dashboard** | `booking_id`, `status` (`CONFIRMED` or `CANCELLED`) | `PATCH /api/v1/bookings/{id}` updates SQLite row and refreshes status badge |
| 5 | Renter | Inspect **My Bookings** tab | Active user (`renter_id = 42`) | Displays updated booking status (`CONFIRMED`) and allows cancellation |

---

## 2. Design & Sketches (Milestone 1 & 2)

### Screens and navigation

Our sketches and mockups in [`docs/sketches/`](docs/sketches/) directly drive the implemented frontend at `http://127.0.0.1:8000/`:

| 1. Home & Search Mockup ([`01-home-search.jpg`](docs/sketches/01-home-search.jpg)) | 2. Vehicle Overview Mockup ([`02-vehicle-overview.jpg`](docs/sketches/02-vehicle-overview.jpg)) |
|---|---|
| ![Home and Search Mockup](docs/sketches/01-home-search.jpg) | ![Vehicle Overview Mockup](docs/sketches/02-vehicle-overview.jpg) |

| 3. Vehicle Detail & Booking Modal ([`03-vehicle-detail.svg`](docs/sketches/03-vehicle-detail.svg)) | 4. Bookings & Host Dashboard ([`04-bookings-dashboard.svg`](docs/sketches/04-bookings-dashboard.svg)) |
|---|---|
| ![Vehicle Detail Wireframe](docs/sketches/03-vehicle-detail.svg) | ![Bookings Dashboard Wireframe](docs/sketches/04-bookings-dashboard.svg) |

### Domain concepts, SQLite schema, and sample data

All entities are stored in the relational SQLite database [`data/easydrive.db`](data/easydrive.db) (defined in [`app/storage.py`](app/storage.py)) and seeded from [`docs/sample-data/`](docs/sample-data/):

1. **`users` table ([`docs/sample-data/users.json`](docs/sample-data/users.json)):** `user_id` (`INTEGER PRIMARY KEY`), `name`, `email`, `role` (`'renter' | 'owner' | 'admin'`).
2. **`vehicles` table ([`docs/sample-data/vehicles.json`](docs/sample-data/vehicles.json)):** `vehicle_id` (`INTEGER PRIMARY KEY`), `owner_id` (`FOREIGN KEY REFERENCES users(user_id)`), `make`, `model`, `year`, `license_plate`, `location`, `transmission`, `fuel_type`, `seats`, `daily_rate_chf` (`REAL CHECK (daily_rate_chf > 0)`), `is_active` (`INTEGER`), `category`, `rating`, `image_url`.
3. **`bookings` table ([`docs/sample-data/bookings.json`](docs/sample-data/bookings.json)):** `booking_id` (`INTEGER PRIMARY KEY`), `vehicle_id` (`FOREIGN KEY REFERENCES vehicles(vehicle_id)`), `renter_id` (`FOREIGN KEY REFERENCES users(user_id)`), `start_date` (`TEXT`), `end_date` (`TEXT`), `rental_days` (`INTEGER`), `total_price_chf` (`REAL`), `status` (`'PENDING' | 'CONFIRMED' | 'CANCELLED' | 'COMPLETED'`), `notes`, `created_at`.

### Business rules and API operations

- **Rule 1 — No Double-Booking (`409 Conflict`):** A vehicle cannot be booked for dates overlapping (`start_a < end_b` and `start_b < end_a`) with an existing `PENDING` or `CONFIRMED` booking on the same `vehicle_id` ([`app/services.py`](app/services.py)).
- **Rule 2 — Valid Date Ranges (`422 Unprocessable Entity` / `400 Bad Request`):** `end_date` must be strictly after `start_date` (minimum 1 day), enforced by `BookingCreate.validate_date_range` in [`app/models.py`](app/models.py).
- **Rule 3 — Server-Side Price Calculation:** `rental_days` and `total_price_chf = round(rental_days * daily_rate_chf, 2)` are always computed on the server in [`app/services.py`](app/services.py).
- **Rule 4 — Ownership & Self-Booking Restriction (`400 Bad Request`):** A vehicle owner (`vehicle.owner_id == payload.renter_id`) cannot book their own vehicle.
- **Rule 5 — Deletion Protection (`409 Conflict`):** A vehicle with active (`PENDING` or `CONFIRMED`) bookings cannot be deleted via `DELETE /api/v1/vehicles/{id}`; hosts can deactivate it (`PUT /api/v1/vehicles/{id}` with `{"is_active": false}`) instead.

| User goal | HTTP route | Used by frontend in `app/static/app.js` | Status |
|---|---|---|---|
| Serve web interface | `GET /` | Browser entry point ([`app/static/index.html`](app/static/index.html)) | **Working** |
| Search & filter available cars | `GET /api/v1/vehicles` | `fetchFilteredVehicles()` (Hero form, Pill bar, City chips) | **Working** |
| List a new car | `POST /api/v1/vehicles` | `addVehicleForm` in **Host Dashboard** | **Working** |
| Toggle active status / edit rate | `PUT /api/v1/vehicles/{vehicle_id}` | `Deactivate / Activate Listing` button in **Host Dashboard** | **Working** |
| Delete car listing | `DELETE /api/v1/vehicles/{vehicle_id}` | `Delete Vehicle (Rule 5 Check)` button in **Host Dashboard** | **Working** |
| Create a booking | `POST /api/v1/bookings` | `modalForm` inside `<dialog id="booking-dialog">` | **Working** |
| List bookings | `GET /api/v1/bookings` | `loadBookings()` in **My Bookings** and **Host Dashboard** | **Working** |
| Approve or cancel booking | `PATCH /api/v1/bookings/{booking_id}` | `Approve (CONFIRMED)` and `Cancel Booking` buttons | **Working** |
| Reset SQLite demo state | `POST /api/v1/reset` | `Reset DB` button in top navigation bar | **Working** |

---

## Milestone 3 — Frontend Integration & End-to-End Trace

### 1. Current workflow and frontend choice

- **User and goal served:** Our integrated workflow serves both **Renters** (searching available cars by city/dates/type, inspecting specifications and price breakdown in a modal dialog, submitting a conflict-checked booking, and viewing/cancelling bookings) and **Vehicle Owners / Hosts** (approving or declining incoming `PENDING` bookings, adding new vehicles, and toggling/deleting fleet listings).
- **Interface approach chosen:** FastAPI serves a single-page semantic HTML5, CSS3, and Vanilla JavaScript frontend at `GET /` ([`app/static/index.html`](app/static/index.html), [`app/static/styles.css`](app/static/styles.css), [`app/static/app.js`](app/static/app.js)) that communicates asynchronously with our `/api/v1/*` REST endpoints via `fetch()`.
  - *Why it fits:* It runs in a single Uvicorn process without requiring a separate Node.js dev server, directly implements our two high-fidelity mockup designs ([`01-home-search.jpg`](docs/sketches/01-home-search.jpg) and [`02-vehicle-overview.jpg`](docs/sketches/02-vehicle-overview.jpg)), and uses the native HTML `<dialog closedby="any">` element for accessible modal booking interactions.
- **What changed since Milestone 1 & Milestone 2:**
  1. **SQLite Relational Database (`data/easydrive.db`):** Upgraded backend persistence from a flat JSON file to a relational SQLite database ([`app/storage.py`](app/storage.py)) with foreign-key constraints across `users`, `vehicles`, and `bookings` (while also keeping [`data/store.json`](data/store.json) updated as a readable snapshot).
  2. **Role Switcher & Coaching Test Presets in UI:** Added an active user selector in the top navbar (`Anna Keller (Renter #42)`, `Marc Weber (Renter #48)`, `Lukas Meier (Host #12)`, `Elena Rossi (Host #15)`) and quick test preset buttons inside the booking modal so both valid and rejected (`409` / `422`) operations can be demonstrated with one click during coaching.
- **Connected vs. simulated/planned:**
  - **Connected end-to-end:** Vehicle search & date-overlap filtering, modal booking creation (`POST /api/v1/bookings`), My Bookings list & cancellation (`GET`/`PATCH /api/v1/bookings`), Host booking approvals (`PATCH /api/v1/bookings/{id}`), Fleet creation/deactivation/deletion (`POST`/`PUT`/`DELETE /api/v1/vehicles`), and SQLite reset (`POST /api/v1/reset`).
  - **Simulated for prototype:** User authentication is simulated via the top-right user/role dropdown (`active-user-select`) rather than password/JWT login; vehicle favorite hearts (`♥`) are stored in client memory.

### 2. Trace one interaction (End-to-End UI → API → SQLite → UI)

Below is the complete trace when **Anna Keller (`renter_id: 42`)** books the **VW ID.3 Pro (`vehicle_id: 105`)** from the web interface:

**User action → interface → API request → business rule → SQLite storage → response → visible result**

| Step | What happens in our project | Relevant code or data |
|---|---|---|
| **1. User action** | On `http://127.0.0.1:8000/`, the user clicks the **VW ID.3 Pro in Basel** card. `openBookingModal(vehicle)` populates `<dialog id="booking-dialog">` and calls `bookingDialog.showModal()`. The user selects `2026-12-10` to `2026-12-12` and clicks **Request Booking (Save to SQLite)**. | [`app/static/index.html`](app/static/index.html) (`#booking-dialog`, `#modal-booking-form`), [`app/static/app.js`](app/static/app.js) (`openBookingModal`) |
| **2. Interface & Request** | The `submit` listener on `#modal-booking-form` calls `e.preventDefault()`, disables the submit button to prevent double-posts, and sends an asynchronous `fetch("/api/v1/bookings", { method: "POST", body: JSON.stringify({ vehicle_id: 105, renter_id: 42, start_date: "2026-12-10", end_date: "2026-12-12", notes: "Weekend trip, pickup at 09:00." }) })`. | [`app/static/app.js`](app/static/app.js) (`modalForm` submit handler), [`app/main.py`](app/main.py) (`create_booking_endpoint`) |
| **3. Processing & SQLite storage** | FastAPI validates `BookingCreate` (`end_date > start_date` in [`app/models.py`](app/models.py)). `services.create_booking` ([`app/services.py`](app/services.py)) checks **Rule 4** (owner `#12 != renter #42`), **Rule 1** (no overlapping `PENDING`/`CONFIRMED` bookings for car `105` in SQLite), and **Rule 3** (`2 days × CHF 75.00 = CHF 150.00`). `save_store()` in [`app/storage.py`](app/storage.py) executes `INSERT INTO bookings ...` in [`data/easydrive.db`](data/easydrive.db). | [`app/models.py`](app/models.py) (`BookingCreate`), [`app/services.py`](app/services.py) (`create_booking`), [`app/storage.py`](app/storage.py) (`save_store`), [`data/easydrive.db`](data/easydrive.db) |
| **4. Result & visible feedback** | Backend returns `201 Created` with `booking_id: 9012`, `total_price_chf: 150.0`, and `status: "PENDING"`. `app.js` displays the green confirmation banner inside the modal (`✓ Saved to SQLite! Booking #9012 created...`), increments the **My Bookings** badge in the navbar, and refreshes the vehicle list and bookings view from SQLite. | [`app/static/app.js`](app/static/app.js) (`#modal-feedback`, `showToast`, `loadBookings`) |

### 3. Run the current version

A **single FastAPI/Uvicorn process** serves both the web frontend (`GET /`) and the SQLite-backed REST API (`/api/v1/*`).

#### Environment & dependencies

- **Python version:** Python 3.10+ (tested on Python 3.13 on Windows)
- **Dependencies ([`requirements.txt`](requirements.txt)):** `fastapi`, `uvicorn[standard]`, `pydantic`, `pytest`, `httpx` (SQLite uses Python's built-in `sqlite3` library).

```powershell
# From the repository root (Web-Based-Applications-Project/)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

#### Startup command

Run from the repository root directory (`c:\Users\Dominik Schraner\Web-Based-Applications-Project`):

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

- **Web Application Entry Point (Frontend UI):** `http://127.0.0.1:8000/`
- **Interactive Swagger UI (API Docs):** `http://127.0.0.1:8000/docs`
- **SQLite Database File:** `data/easydrive.db` (seeded automatically on startup from [`docs/sample-data/`](docs/sample-data/); click **Reset DB** in the top-right navbar at any time to restore the clean initial dataset).
- **GitHub Codespaces:** Run `uvicorn app.main:app --reload --host 0.0.0.0 --port 8000` and open the forwarded address for port `8000` from the **Ports** tab.

### 4. Record what we checked

| Case | Action or input in the UI / API | Expected result | Observed result (UI vs. SQLite verification) |
|---|---|---|---|
| **Success 1 — End-to-end vehicle booking** | Select **Anna Keller (Renter #42)**, click **VW ID.3 Pro in Basel**, keep dates `2026-12-10` to `2026-12-12`, and click **Request Booking (Save to SQLite)** | `201 Created`; green confirmation banner in modal; new row `booking_id = 9012` (`CHF 150.00`, `PENDING`) saved in `data/easydrive.db` and visible under **My Bookings** | Modal displays `✓ Saved to SQLite! Booking #9012 created (2 days · CHF 150.00 · Status: PENDING)`. Reloading the page or querying `SELECT * FROM bookings WHERE booking_id = 9012` in `data/easydrive.db` confirms the row is persisted on disk. |
| **Success 2 — Host approval & Fleet CRUD** | Click **Host Dashboard**, click **Approve (CONFIRMED)** on Booking `#9012`, and submit the **List a New Vehicle** form | `PATCH /api/v1/bookings/9012` updates status to `CONFIRMED` in SQLite; `POST /api/v1/vehicles` inserts new car `#306` into SQLite `vehicles` | Status badge immediately updates to green `CONFIRMED` across both Host and Renter views; new car `#306` appears in the catalog and persists across server restarts. |
| **Error 1 — Overlapping booking dates (`409 Conflict`)** | Open **VW ID.3 Pro (#105)** modal, click the **Trigger 409 Conflict (Dec 01–03)** preset button (which overlaps existing booking `#9005`), and submit | Backend rejects with `409 Conflict` (`VEHICLE_UNAVAILABLE`); SQLite `bookings` table is unchanged; UI displays clear red error banner | Modal shows `❌ 409 VEHICLE_UNAVAILABLE: Vehicle 105 is already booked for the selected dates (2026-12-01 to 2026-12-03).` No row is added to `data/easydrive.db`. |
| **Error 2 — Invalid date range (`422 Validation Error`)** | In the booking modal, click **Trigger Date Error (Dec 15→14)** where `end_date < start_date` and submit | Pydantic validator rejects with `422 Unprocessable Entity`; SQLite remains unchanged; UI displays validation error | Modal shows `❌ 422 Validation Error: Value error, end_date must be after start_date (minimum rental duration is 1 day).` No row is written to `data/easydrive.db`. |
| **Error 3 — Owner self-booking (`400 Bad Request`)** | Switch navbar user to **Lukas Meier (Host #12)** and try to book his own **VW ID.3 Pro (#105)** | Backend rejects with `400 SELF_BOOKING_NOT_ALLOWED`; SQLite remains unchanged | Modal shows `❌ 400 SELF_BOOKING_NOT_ALLOWED: Vehicle owners cannot create a booking for their own vehicle.` |
| **Error 4 — Delete vehicle with active booking (`409 Conflict`)** | In **Host Dashboard → Manage Existing Fleet**, click **Delete Vehicle (Rule 5 Check)** on `#105 VW ID.3 Pro` | Backend rejects with `409 ACTIVE_BOOKINGS_EXIST`; car `#105` remains in SQLite | Red toast banner explains that car `#105` has active booking `#9005` and advises clicking **Deactivate Listing** instead. |

All 7 automated integration and SQLite tests in [`tests/test_api.py`](tests/test_api.py) can be executed at any time via `.\.venv\Scripts\pytest.exe -v`.

### 5. Progress and questions for coaching

- **Changed since Milestone 2:**
  - Built and connected the full web frontend ([`app/static/index.html`](app/static/index.html), [`app/static/styles.css`](app/static/styles.css), [`app/static/app.js`](app/static/app.js)) matching our two mockup images ([`01-home-search.jpg`](docs/sketches/01-home-search.jpg) and [`02-vehicle-overview.jpg`](docs/sketches/02-vehicle-overview.jpg)).
  - Replaced flat JSON-only persistence with a relational **SQLite database** ([`data/easydrive.db`](data/easydrive.db)) managed by [`app/storage.py`](app/storage.py).
  - Added an interactive Role/User switcher and 1-click error preset buttons to demonstrate all validation and conflict rules live in the browser.
- **Working now:**
  - Complete end-to-end Renter and Host workflows (search/filter → modal price preview & booking creation → SQLite persistence → Host approval/cancellation → Fleet creation/deactivation/deletion).
- **Open issue / current limitation:**
  - Role switching currently uses the navbar user selector (`#active-user-select`) rather than session cookies or JWT login.
- **Questions for coaching:**
  1. Is our current navbar role/user switcher (`Renter #42` vs. `Host #12`) sufficient for the final submission, or should we add a session-based login screen for Milestone 4?
  2. Are there any additional edge cases you would like us to cover in `tests/test_api.py` before final submission readiness?
- **Next step:**
  - Incorporate Milestone 3 coaching feedback and finalize Milestone 4 submission readiness checks (*Responsible: Dominik Schraner, Silvan Aichholz & Samuel Albani*).

---

## 3. Project management & References

### Milestone progress

| Milestone | Available evidence | Status |
|---|---|---|
| **1 — Design draft** | Scenario, user stories, workflow, UI mockups ([`docs/sketches/`](docs/sketches/)), and sample JSON ([`docs/sample-data/`](docs/sample-data/)). | **Completed** |
| **2 — Contract and available implementation** | OpenAPI 3.0 contract ([`docs/openapi.yaml`](docs/openapi.yaml)), FastAPI endpoints ([`app/main.py`](app/main.py)), domain logic ([`app/services.py`](app/services.py)), and `pytest` suite ([`tests/test_api.py`](tests/test_api.py)). | **Completed** |
| **3 — Integration & SQLite** | Connected web frontend ([`app/static/`](app/static/)), relational SQLite database ([`data/easydrive.db`](data/easydrive.db)), and end-to-end interaction trace. | **Completed — Ready for Milestone 3 coaching** |

### References and acknowledgements

- **Template lineage:** Adapted from the [Pizzeria Reference Project](https://github.com/FHNW-INT/Pizzeria_Reference_Project) for the FHNW HS26 Python/FastAPI Web-based Applications module.
- **Libraries & Standards:** [FastAPI](https://fastapi.tiangolo.com/), [Pydantic v2](https://docs.pydantic.dev/), Python `sqlite3`, [Uvicorn](https://www.uvicorn.org/), and [Pytest](https://docs.pytest.org/).
- **Domain inspiration:** [Turo](https://turo.com/), [Getaround](https://getaround.com/), [Mobility Carsharing](https://www.mobility.ch/), and [Airbnb](https://www.airbnb.com/).
