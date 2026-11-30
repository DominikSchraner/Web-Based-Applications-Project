"""Automated API, authentication, role-control, and business rule tests for EasyDrive."""

from fastapi.testclient import TestClient

from app.main import app
from app.storage import load_store, reset_store

client = TestClient(app)


def setup_function() -> None:
    """Reset the SQLite database (`data/easydrive.db`) before each test for deterministic execution."""
    client.cookies.clear()
    reset_store()


def _login_headers(email: str, password: str) -> dict:
    """Helper to authenticate a user and return an Authorization Bearer header."""
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    client.cookies.clear()
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Existing Milestone 2 Regression Tests (Backwards Compatibility)
# ---------------------------------------------------------------------------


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


def test_create_booking_success_and_persists_to_store() -> None:
    """Creating a valid booking returns 201 Created, calculates price, and persists to SQLite."""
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

    store = load_store()
    saved_ids = [b["booking_id"] for b in store["bookings"]]
    assert 9012 in saved_ids


def test_create_booking_conflict_leaves_store_unchanged() -> None:
    """Rule 1: Overlapping dates return 409 Conflict and do not modify stored bookings."""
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


# ---------------------------------------------------------------------------
# Authentication & Session Tests
# ---------------------------------------------------------------------------


def test_register_login_me_and_logout_flow() -> None:
    """New users can register, access /auth/me via cookie/token, log out, and log back in."""
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Sophie Brunner",
            "email": "sophie.brunner@example.ch",
            "password": "password123",
            "role": "renter",
        },
    )
    assert reg.status_code == 201
    reg_data = reg.json()
    assert reg_data["user"]["email"] == "sophie.brunner@example.ch"
    assert reg_data["user"]["role"] == "renter"
    assert reg_data["access_token"]

    # Duplicate email returns 409 Conflict
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Duplicate Sophie",
            "email": "sophie.brunner@example.ch",
            "password": "password123",
            "role": "renter",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["detail"]["error"] == "EMAIL_ALREADY_REGISTERED"

    # Session cookie works on /auth/me
    me_resp = client.get("/api/v1/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "sophie.brunner@example.ch"

    # Logout invalidates session
    logout_resp = client.post("/api/v1/auth/logout")
    assert logout_resp.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401

    # Wrong password returns 401
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "sophie.brunner@example.ch", "password": "wrongpassword"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["detail"]["error"] == "INVALID_CREDENTIALS"


def test_renter_upgrade_to_host_and_vehicle_crud_role_guards() -> None:
    """Renters cannot list vehicles until upgrading to owner; owners can manage only their own fleet."""
    renter_headers = _login_headers("anna.keller@example.ch", "renter123")

    vehicle_payload = {
        "make": "Audi",
        "model": "Q4 e-tron",
        "year": 2025,
        "license_plate": "BS-77123",
        "location": "Basel",
        "category": "suv",
        "transmission": "automatic",
        "fuel_type": "electric",
        "seats": 5,
        "daily_rate_chf": 105.0,
    }

    # Pure renter gets 403 Forbidden
    forbidden = client.post("/api/v1/vehicles", json=vehicle_payload, headers=renter_headers)
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"]["error"] == "HOST_ROLE_REQUIRED"

    # Upgrade to host
    upgrade = client.post("/api/v1/auth/become-host", headers=renter_headers)
    assert upgrade.status_code == 200
    assert upgrade.json()["role"] == "owner"

    # Now creating a vehicle succeeds and binds owner_id to Anna (#42)
    created = client.post("/api/v1/vehicles", json=vehicle_payload, headers=renter_headers)
    assert created.status_code == 201
    vid = created.json()["vehicle_id"]
    assert created.json()["owner_id"] == 42

    # Another owner (Lukas #12) cannot edit or delete Anna's vehicle
    lukas_headers = _login_headers("lukas.meier@example.ch", "owner123")
    assert (
        client.put(f"/api/v1/vehicles/{vid}", json={"daily_rate_chf": 99.0}, headers=lukas_headers).status_code
        == 403
    )
    assert client.delete(f"/api/v1/vehicles/{vid}", headers=lukas_headers).status_code == 403

    # Anna can deactivate and delete her own unbooked vehicle
    upd = client.put(f"/api/v1/vehicles/{vid}", json={"is_active": False}, headers=renter_headers)
    assert upd.status_code == 200
    assert upd.json()["is_active"] is False

    deleted = client.delete(f"/api/v1/vehicles/{vid}", headers=renter_headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_authenticated_booking_workflow_and_permissions() -> None:
    """Renter creates booking (auto renter_id), cannot self-approve, owner approves and completes."""
    renter_headers = _login_headers("anna.keller@example.ch", "renter123")
    owner_headers = _login_headers("lukas.meier@example.ch", "owner123")

    create_resp = client.post(
        "/api/v1/bookings",
        json={
            "vehicle_id": 106,
            "start_date": "2026-12-20",
            "end_date": "2026-12-23",
            "notes": "Ski trip to Engelberg.",
        },
        headers=renter_headers,
    )
    assert create_resp.status_code == 201
    booking = create_resp.json()
    assert booking["renter_id"] == 42
    assert booking["rental_days"] == 3
    assert booking["total_price_chf"] == 195.00
    bid = booking["booking_id"]

    # Renter cannot approve their own booking
    self_approve = client.patch(
        f"/api/v1/bookings/{bid}", json={"status": "CONFIRMED"}, headers=renter_headers
    )
    assert self_approve.status_code == 403

    # Owner approves and then completes the booking
    approved = client.patch(
        f"/api/v1/bookings/{bid}", json={"status": "CONFIRMED"}, headers=owner_headers
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "CONFIRMED"

    completed = client.patch(
        f"/api/v1/bookings/{bid}", json={"status": "COMPLETED"}, headers=owner_headers
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "COMPLETED"


def test_enhanced_vehicle_filters_and_availability_endpoint() -> None:
    """Filtering by category, fuel_type, seats, max_daily_rate, and keyword works accurately."""
    ev_resp = client.get("/api/v1/vehicles", params={"fuel_type": "electric", "max_daily_rate": 80})
    assert ev_resp.status_code == 200
    ev_ids = [v["vehicle_id"] for v in ev_resp.json()]
    assert ev_ids == [105]

    van_resp = client.get("/api/v1/vehicles", params={"min_seats": 7, "category": "van"})
    assert van_resp.status_code == 200
    assert [v["vehicle_id"] for v in van_resp.json()] == [203]

    avail = client.get("/api/v1/vehicles/105/availability")
    assert avail.status_code == 200
    ranges = avail.json()
    assert len(ranges) == 1
    assert ranges[0]["start_date"] == "2026-12-01"
    assert ranges[0]["end_date"] == "2026-12-03"


# ---------------------------------------------------------------------------
# Admin Access Control & Dashboard API Tests
# ---------------------------------------------------------------------------


def test_admin_endpoints_reject_unauthenticated_and_non_admin_users() -> None:
    """Admin routes strictly return 401 when unauthenticated and 403 for renter/owner roles."""
    assert client.get("/api/v1/admin/stats").status_code == 401
    assert client.get("/api/v1/admin/users").status_code == 401

    renter_headers = _login_headers("anna.keller@example.ch", "renter123")
    owner_headers = _login_headers("lukas.meier@example.ch", "owner123")

    for headers in (renter_headers, owner_headers):
        resp = client.get("/api/v1/admin/stats", headers=headers)
        assert resp.status_code == 403
        assert resp.json()["detail"]["error"] == "ADMIN_REQUIRED"
        assert client.get("/api/v1/admin/users", headers=headers).status_code == 403
        assert client.get("/api/v1/admin/vehicles", headers=headers).status_code == 403
        assert client.get("/api/v1/admin/bookings", headers=headers).status_code == 403


def test_admin_full_management_kpis_users_vehicles_and_bookings() -> None:
    """Admin can read KPIs, manage user roles/status, moderate vehicles, and update bookings."""
    admin_headers = _login_headers("admin@easydrive.ch", "admin123")

    # 1. KPIs
    stats_resp = client.get("/api/v1/admin/stats", headers=admin_headers)
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["total_users"] == 5
    assert stats["total_vehicles"] == 6
    assert stats["total_bookings"] == 4
    assert stats["confirmed_revenue_chf"] == 580.0  # 190 + 150 + 240
    assert stats["total_volume_chf"] == 910.0       # 580 + 330 pending

    # 2. User management & admin self-protection
    self_demote = client.patch(
        "/api/v1/admin/users/1", json={"role": "renter"}, headers=admin_headers
    )
    assert self_demote.status_code == 400
    assert self_demote.json()["detail"]["error"] == "CANNOT_MODIFY_OWN_ADMIN_STATUS"

    deactivate = client.patch(
        "/api/v1/admin/users/48",
        json={"role": "owner", "is_active": False},
        headers=admin_headers,
    )
    assert deactivate.status_code == 200
    assert deactivate.json()["role"] == "owner"
    assert deactivate.json()["is_active"] is False

    # Deactivated user cannot log in
    blocked_login = client.post(
        "/api/v1/auth/login",
        json={"email": "marc.weber@example.ch", "password": "renter123"},
    )
    assert blocked_login.status_code == 403
    assert blocked_login.json()["detail"]["error"] == "ACCOUNT_DEACTIVATED"

    # 3. Vehicle moderation (Rule 5 still enforced for admin deletion)
    blocked_del = client.delete("/api/v1/admin/vehicles/105", headers=admin_headers)
    assert blocked_del.status_code == 409
    assert blocked_del.json()["detail"]["error"] == "ACTIVE_BOOKINGS_EXIST"

    toggle_veh = client.patch(
        "/api/v1/admin/vehicles/105", json={"is_active": False}, headers=admin_headers
    )
    assert toggle_veh.status_code == 200
    assert toggle_veh.json()["is_active"] is False

    del_ok = client.delete("/api/v1/admin/vehicles/106", headers=admin_headers)
    assert del_ok.status_code == 200
    assert del_ok.json()["deleted"] is True

    # 4. Booking status oversight
    confirm_pending = client.patch(
        "/api/v1/admin/bookings/9008", json={"status": "CONFIRMED"}, headers=admin_headers
    )
    assert confirm_pending.status_code == 200
    assert confirm_pending.json()["status"] == "CONFIRMED"

    # 5. Reset restores admin + clean baseline
    reset_resp = client.post("/api/v1/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["users_count"] == 5
    assert reset_resp.json()["vehicles_count"] == 6
    assert reset_resp.json()["bookings_count"] == 4


def test_frontend_and_health_endpoints_served() -> None:
    """Root route serves HTML Web UI and /api/v1/health reports SQLite service status."""
    root = client.get("/")
    assert root.status_code == 200
    assert "EasyDrive" in root.text

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
