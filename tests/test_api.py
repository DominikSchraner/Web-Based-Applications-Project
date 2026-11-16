"""Automated API, SQLite persistence, and frontend integration tests for EasyDrive (Milestones 2 & 3)."""

from fastapi.testclient import TestClient

from app.main import app
from app.storage import DEFAULT_DB_PATH, get_connection, load_store, reset_store

client = TestClient(app)


def setup_function() -> None:
    """Reset the SQLite database and JSON snapshot before each test."""
    reset_store()


def test_frontend_served_at_root() -> None:
    """Milestone 3: GET / serves the connected EasyDrive HTML frontend."""
    response = client.get("/")
    assert response.status_code == 200
    assert "Find the Perfect Car to Rent on EasyDrive" in response.text
    assert 'id="booking-dialog"' in response.text


def test_filter_available_vehicles_by_city_and_dates() -> None:
    """Vehicle 105 is booked 2026-12-01..2026-12-03, so only Vehicle 106 is available in Basel then."""
    response = client.get(
        "/api/v1/vehicles",
        params={"location": "Basel", "start_date": "2026-12-01", "end_date": "2026-12-03"},
    )
    assert response.status_code == 200
    vehicles = response.json()
    vehicle_ids = [v["vehicle_id"] for v in vehicles]
    assert 105 not in vehicle_ids
    assert 106 in vehicle_ids


def test_create_booking_success_and_persists_to_sqlite() -> None:
    """Creating a valid booking returns 201 Created, calculates price, and saves to SQLite (`data/easydrive.db`)."""
    payload = {
        "vehicle_id": 105,
        "renter_id": 42,
        "start_date": "2026-12-10",
        "end_date": "2026-12-12",
        "notes": "Weekend trip, pickup at 09:00.",
    }
    response = client.post("/api/v1/bookings", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["booking_id"] == 9012
    assert data["rental_days"] == 2
    assert data["total_price_chf"] == 150.00
    assert data["status"] == "PENDING"

    # Verify persistence directly in the SQLite database table `bookings`
    assert DEFAULT_DB_PATH.exists()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT booking_id, total_price_chf, status FROM bookings WHERE booking_id = 9012"
        ).fetchone()
        assert row is not None
        assert row["booking_id"] == 9012
        assert float(row["total_price_chf"]) == 150.00
        assert row["status"] == "PENDING"


def test_create_booking_conflict_leaves_sqlite_unchanged() -> None:
    """Rule 1: Overlapping dates return 409 Conflict and do not modify SQLite bookings."""
    before_count = len(load_store()["bookings"])
    payload = {
        "vehicle_id": 105,
        "renter_id": 42,
        "start_date": "2026-12-01",
        "end_date": "2026-12-03",
        "notes": "Overlapping with existing booking 9005.",
    }
    response = client.post("/api/v1/bookings", json=payload)
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "VEHICLE_UNAVAILABLE"

    after_count = len(load_store()["bookings"])
    assert after_count == before_count


def test_create_booking_invalid_date_range_rejected() -> None:
    """Rule 2: end_date <= start_date is rejected by Pydantic input validation (422)."""
    before_count = len(load_store()["bookings"])
    payload = {
        "vehicle_id": 105,
        "renter_id": 42,
        "start_date": "2026-12-15",
        "end_date": "2026-12-14",
    }
    response = client.post("/api/v1/bookings", json=payload)
    assert response.status_code == 422
    assert len(load_store()["bookings"]) == before_count


def test_self_booking_rejected() -> None:
    """Rule 4: Owner #12 cannot book their own vehicle #105 (400 Bad Request)."""
    payload = {
        "vehicle_id": 105,
        "renter_id": 12,
        "start_date": "2026-12-18",
        "end_date": "2026-12-20",
    }
    response = client.post("/api/v1/bookings", json=payload)
    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "SELF_BOOKING_NOT_ALLOWED"


def test_delete_vehicle_with_active_booking_rejected() -> None:
    """Rule 5: Deleting vehicle #105 fails with 409 Conflict because booking #9005 is CONFIRMED."""
    response = client.delete("/api/v1/vehicles/105")
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "ACTIVE_BOOKINGS_EXIST"
