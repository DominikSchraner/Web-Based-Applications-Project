"""Automated API, SQLite persistence, unified auth, mock checkout, chat, handover, and frontend tests for EasyDrive."""

from datetime import date, timedelta
import os
import tempfile

# Isolate pytest from the real local `data/easydrive.db` and any Supabase `DATABASE_URL`
os.environ.pop("DATABASE_URL", None)
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="easydrive_pytest_")

from fastapi.testclient import TestClient

from app.main import app
from app.storage import DEFAULT_DB_PATH, get_connection, load_store, reset_store

client = TestClient(app)


def _future_iso(days_from_today: int) -> str:
    return (date.today() + timedelta(days=days_from_today)).isoformat()


def _past_iso(days_ago: int) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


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
# Frontend & Core Business Rules Regression Tests
# ---------------------------------------------------------------------------


def test_frontend_served_with_required_ui_banners_and_modals() -> None:
    """GET / serves the web UI with checkout, driver's license hint banner, chat, and handover modals."""
    response = client.get("/")
    assert response.status_code == 200
    assert "Rent local cars" in response.text
    assert 'id="explore-map"' in response.text
    assert 'id="vehicle-detail-map"' in response.text
    assert 'id="booking-dialog"' in response.text
    assert 'id="chat-dialog"' in response.text
    assert 'id="handover-dialog"' in response.text
    assert "Upload your driver's license in your profile to save time during your next booking." in response.text
    assert "Thank you for your payment!" in response.text

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"


def test_filter_available_vehicles_by_city_and_dates() -> None:
    """Vehicle 105 is booked 2027-01-10..2027-01-12, so only Vehicle 106 is available in Basel then."""
    response = client.get(
        "/api/v1/vehicles",
        params={"location": "Basel", "start_date": "2027-01-10", "end_date": "2027-01-12"},
    )
    assert response.status_code == 200
    vehicles = response.json()
    vehicle_ids = [v["vehicle_id"] for v in vehicles]
    assert 105 not in vehicle_ids
    assert 106 in vehicle_ids


def test_create_booking_with_mock_payment_and_license_persists_to_sqlite() -> None:
    """Mock checkout saves credit card text and driver's license directly to SQLite without real payment processing."""
    payload = {
        "vehicle_id": 105,
        "renter_id": 42,
        "start_date": _future_iso(40),
        "end_date": _future_iso(42),
        "notes": "Weekend trip, pickup at 09:00.",
        "drivers_license_number": "CH-BS-420199",
        "payment_cardholder": "Anna Keller",
        "payment_card_number": "4111 2222 3333 4444",
        "payment_expiry": "09/29",
        "payment_cvc": "789",
    }
    response = client.post("/api/v1/bookings", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["booking_id"] == 9012
    assert data["rental_days"] == 2
    assert data["total_price_chf"] == 150.00
    assert data["status"] == "PENDING"
    assert data["drivers_license_number"] == "CH-BS-420199"
    assert data["payment_cardholder"] == "Anna Keller"
    assert data["payment_card_number"] == "4111 2222 3333 4444"
    assert data["payment_status"] == "PAID"

    assert DEFAULT_DB_PATH.exists()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT booking_id, total_price_chf, status, drivers_license_number,
                   payment_card_number, payment_expiry, payment_cvc, payment_status
            FROM bookings WHERE booking_id = 9012
            """
        ).fetchone()
        assert row is not None
        assert row["booking_id"] == 9012
        assert float(row["total_price_chf"]) == 150.00
        assert row["status"] == "PENDING"
        assert row["drivers_license_number"] == "CH-BS-420199"
        assert row["payment_card_number"] == "4111 2222 3333 4444"
        assert row["payment_expiry"] == "09/29"
        assert row["payment_cvc"] == "789"
        assert row["payment_status"] == "PAID"


def test_create_booking_conflict_leaves_sqlite_unchanged() -> None:
    """Rule 1: Overlapping dates return 409 Conflict and do not modify SQLite bookings."""
    before_count = len(load_store()["bookings"])
    payload = {
        "vehicle_id": 105,
        "renter_id": 42,
        "start_date": "2027-01-10",
        "end_date": "2027-01-12",
        "drivers_license_number": "CH-BS-420199",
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
        "start_date": _future_iso(15),
        "end_date": _future_iso(14),
        "drivers_license_number": "CH-BS-420199",
    }
    response = client.post("/api/v1/bookings", json=payload)
    assert response.status_code == 422
    assert len(load_store()["bookings"]) == before_count


def test_self_booking_rejected() -> None:
    """Rule 4: Owner #12 cannot book their own vehicle #105 (400 Bad Request)."""
    payload = {
        "vehicle_id": 105,
        "renter_id": 12,
        "start_date": _future_iso(18),
        "end_date": _future_iso(20),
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
# Unified User Accounts & Driver's License (Profile vs. Checkout) Tests
# ---------------------------------------------------------------------------


def test_unified_user_can_both_rent_and_list_vehicles_immediately() -> None:
    """Every newly registered unified user can list their own cars and rent other cars without role upgrades."""
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Sophie Brunner",
            "email": "sophie.brunner@example.ch",
            "password": "password123",
        },
    )
    assert reg.status_code == 201
    reg_data = reg.json()
    assert reg_data["user"]["email"] == "sophie.brunner@example.ch"
    assert reg_data["user"]["role"] == "user"
    assert reg_data["user"]["has_drivers_license"] is False
    sophie_headers = {"Authorization": f"Bearer {reg_data['access_token']}"}
    sophie_id = reg_data["user"]["user_id"]
    client.cookies.clear()

    # Duplicate email still returns 409 Conflict
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Duplicate Sophie",
            "email": "sophie.brunner@example.ch",
            "password": "password123",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["detail"]["error"] == "EMAIL_ALREADY_REGISTERED"

    # Sophie can IMMEDIATELY list her own vehicle (no "become-host" step required!)
    vehicle_payload = {
        "make": "Audi",
        "model": "Q4 e-tron",
        "year": 2025,
        "license_plate": "BS-77123",
        "location": "Basel",
        "category": "SUV",
        "transmission": "automatic",
        "fuel_type": "electric",
        "seats": 5,
        "daily_rate_chf": 105.0,
    }
    created = client.post("/api/v1/vehicles", json=vehicle_payload, headers=sophie_headers)
    assert created.status_code == 201
    vid = created.json()["vehicle_id"]
    assert created.json()["owner_id"] == sophie_id

    # Another unified user (Lukas #12) cannot edit or delete Sophie's vehicle
    lukas_headers = _login_headers("lukas.meier@example.ch", "owner123")
    assert (
        client.put(f"/api/v1/vehicles/{vid}", json={"daily_rate_chf": 99.0}, headers=lukas_headers).status_code
        == 403
    )
    assert client.delete(f"/api/v1/vehicles/{vid}", headers=lukas_headers).status_code == 403

    # Sophie can update and delete her own unbooked vehicle
    upd = client.put(f"/api/v1/vehicles/{vid}", json={"is_active": False}, headers=sophie_headers)
    assert upd.status_code == 200
    assert upd.json()["is_active"] is False

    deleted = client.delete(f"/api/v1/vehicles/{vid}", headers=sophie_headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_drivers_license_optional_in_profile_required_at_checkout_when_missing() -> None:
    """If a user has no license in profile, checkout requires it; if saved in profile, checkout uses it automatically."""
    # Anna Keller (#42) starts with NO driver's license in her profile
    anna_headers = _login_headers("anna.keller@example.ch", "renter123")
    me = client.get("/api/v1/auth/me", headers=anna_headers)
    assert me.status_code == 200
    assert me.json()["has_drivers_license"] is False

    # Checkout WITHOUT driver's license fails with 400 DRIVERS_LICENSE_REQUIRED
    missing_dl = client.post(
        "/api/v1/bookings",
        json={
            "vehicle_id": 106,
            "start_date": "2026-12-20",
            "end_date": "2026-12-22",
            "payment_cardholder": "Anna Keller",
            "payment_card_number": "4242 4242 4242 4242",
        },
        headers=anna_headers,
    )
    assert missing_dl.status_code == 400
    assert missing_dl.json()["detail"]["error"] == "DRIVERS_LICENSE_REQUIRED"

    # Providing driver's license at checkout with save_license_to_profile=True succeeds and updates profile
    with_dl = client.post(
        "/api/v1/bookings",
        json={
            "vehicle_id": 106,
            "start_date": "2026-12-20",
            "end_date": "2026-12-22",
            "drivers_license_number": "CH-BS-998877",
            "save_license_to_profile": True,
            "payment_cardholder": "Anna Keller",
            "payment_card_number": "4242 4242 4242 4242",
            "payment_expiry": "12/29",
            "payment_cvc": "321",
        },
        headers=anna_headers,
    )
    assert with_dl.status_code == 201
    assert with_dl.json()["drivers_license_number"] == "CH-BS-998877"

    # Profile now stores the driver's license
    me_after = client.get("/api/v1/auth/me", headers=anna_headers).json()
    assert me_after["has_drivers_license"] is True
    assert me_after["drivers_license_number"] == "CH-BS-998877"

    # Next booking succeeds WITHOUT re-entering driver's license at checkout!
    second_booking = client.post(
        "/api/v1/bookings",
        json={
            "vehicle_id": 106,
            "start_date": "2026-12-25",
            "end_date": "2026-12-27",
            "payment_cardholder": "Anna Keller",
            "payment_card_number": "4242 4242 4242 4242",
        },
        headers=anna_headers,
    )
    assert second_booking.status_code == 201
    assert second_booking.json()["drivers_license_number"] == "CH-BS-998877"

    # User can also clear their optional driver's license in profile settings
    cleared = client.patch(
        "/api/v1/auth/me",
        json={"drivers_license_number": None, "drivers_license_image": None},
        headers=anna_headers,
    )
    assert cleared.status_code == 200
    assert cleared.json()["has_drivers_license"] is False


# ---------------------------------------------------------------------------
# 1-on-1 Chat & Manual In-Person Handover Protocol Tests
# ---------------------------------------------------------------------------


def test_booking_chat_between_renter_and_host_with_participant_guard() -> None:
    """Renter and host can exchange 1-on-1 messages on a booking; unrelated users get 403."""
    # Booking #9005: renter = Marc Weber (#48), host = Lukas Meier (#12, owner of vehicle #105)
    marc_headers = _login_headers("marc.weber@example.ch", "renter123")
    lukas_headers = _login_headers("lukas.meier@example.ch", "owner123")
    elena_headers = _login_headers("elena.rossi@example.ch", "owner123")

    # Unauthenticated fails with 401
    assert client.get("/api/v1/bookings/9005/messages").status_code == 401

    # Unrelated user (Elena) gets 403
    forbidden = client.get("/api/v1/bookings/9005/messages", headers=elena_headers)
    assert forbidden.status_code == 403
    assert forbidden.json()["detail"]["error"] == "BOOKING_PARTICIPANT_REQUIRED"

    # Marc (renter) reads seeded messages and posts a reply
    initial = client.get("/api/v1/bookings/9005/messages", headers=marc_headers)
    assert initial.status_code == 200
    assert len(initial.json()) >= 2

    sent = client.post(
        "/api/v1/bookings/9005/messages",
        json={"content": "Great, see you at Basel SBB South Exit at 08:30!"},
        headers=marc_headers,
    )
    assert sent.status_code == 201
    assert sent.json()["sender_party"] == "Renter"

    # Lukas (host) sees Marc's message and replies
    lukas_view = client.get("/api/v1/bookings/9005/messages", headers=lukas_headers)
    assert lukas_view.status_code == 200
    assert lukas_view.json()[-1]["content"] == "Great, see you at Basel SBB South Exit at 08:30!"

    host_reply = client.post(
        "/api/v1/bookings/9005/messages",
        json={"content": "Perfect, I will have the keys ready."},
        headers=lukas_headers,
    )
    assert host_reply.status_code == 201
    assert host_reply.json()["sender_party"] == "Host"


def test_manual_in_person_handover_protocol_photos_license_check_and_dual_confirm() -> None:
    """Host and renter can upload check-in/check-out photos, verify license in person, and both confirm handover."""
    marc_headers = _login_headers("marc.weber@example.ch", "renter123")
    lukas_headers = _login_headers("lukas.meier@example.ch", "owner123")
    elena_headers = _login_headers("elena.rossi@example.ch", "owner123")

    # Unrelated user denied
    assert client.get("/api/v1/bookings/9005/handover", headers=elena_headers).status_code == 403

    # Fetch initial handover state
    initial = client.get("/api/v1/bookings/9005/handover", headers=lukas_headers)
    assert initial.status_code == 200
    h_data = initial.json()
    assert h_data["renter_drivers_license_number"] == "CH-BL-480312"
    assert h_data["check_in"]["both_confirmed"] is False

    # Renter cannot check the host-only physical license inspection checkbox
    renter_license_attempt = client.put(
        "/api/v1/bookings/9005/handover/CHECK_IN",
        json={"license_checked_by_host": True},
        headers=marc_headers,
    )
    assert renter_license_attempt.status_code == 403
    assert renter_license_attempt.json()["detail"]["error"] == "HOST_ONLY_LICENSE_CHECK"

    # Host checks license, enters mileage, uploads odometer photo, and confirms check-in
    dummy_img = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aN5sAAAAASUVORK5CYII="
    host_checkin = client.put(
        "/api/v1/bookings/9005/handover/CHECK_IN",
        json={
            "mileage_km": 24500,
            "condition_notes": "Full charge, clean exterior.",
            "license_checked_by_host": True,
            "new_photos": [{"label": "Odometer Check-in", "image_data": dummy_img}],
            "confirm": True,
        },
        headers=lukas_headers,
    )
    assert host_checkin.status_code == 200
    hc = host_checkin.json()
    assert hc["mileage_km"] == 24500
    assert hc["license_checked_by_host"] is True
    assert hc["host_confirmed"] is True
    assert hc["renter_confirmed"] is False
    assert hc["both_confirmed"] is False
    assert len(hc["photos"]) == 1

    # Renter uploads exterior photo and confirms check-in -> both_confirmed becomes True!
    renter_checkin = client.put(
        "/api/v1/bookings/9005/handover/CHECK_IN",
        json={
            "new_photos": [{"label": "Front Exterior", "image_data": dummy_img}],
            "confirm": True,
        },
        headers=marc_headers,
    )
    assert renter_checkin.status_code == 200
    rc = renter_checkin.json()
    assert rc["host_confirmed"] is True
    assert rc["renter_confirmed"] is True
    assert rc["both_confirmed"] is True
    assert len(rc["photos"]) == 2


def test_authenticated_booking_workflow_and_permissions() -> None:
    """Renter creates booking (auto renter_id), cannot self-approve, host approves and completes."""
    renter_headers = _login_headers("anna.keller@example.ch", "renter123")
    owner_headers = _login_headers("lukas.meier@example.ch", "owner123")

    create_resp = client.post(
        "/api/v1/bookings",
        json={
            "vehicle_id": 106,
            "start_date": "2026-12-20",
            "end_date": "2026-12-23",
            "notes": "Ski trip to Engelberg.",
            "drivers_license_number": "CH-BS-420199",
            "payment_cardholder": "Anna Keller",
            "payment_card_number": "4242 4242 4242 4242",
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

    # Host approves and then completes the booking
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


def test_enhanced_vehicle_filters_users_and_availability_endpoint() -> None:
    """Filtering by car_type/category, fuel_type, max_daily_rate, /users, and /availability works."""
    users_resp = client.get("/api/v1/users")
    assert users_resp.status_code == 200
    assert len(users_resp.json()) == 5

    ev_resp = client.get("/api/v1/vehicles", params={"fuel_type": "electric", "max_daily_rate": 80})
    assert ev_resp.status_code == 200
    assert [v["vehicle_id"] for v in ev_resp.json()] == [105]

    conv_resp = client.get("/api/v1/vehicles", params={"car_type": "Convertible"})
    assert conv_resp.status_code == 200
    assert sorted(v["vehicle_id"] for v in conv_resp.json()) == [305]

    avail = client.get("/api/v1/vehicles/105/availability")
    assert avail.status_code == 200
    ranges = avail.json()
    assert len(ranges) == 1
    assert ranges[0]["start_date"] == "2027-01-10"
    assert ranges[0]["end_date"] == "2027-01-12"


# ---------------------------------------------------------------------------
# Admin Access Control & Dashboard API Tests
# ---------------------------------------------------------------------------


def test_admin_endpoints_reject_unauthenticated_and_non_admin_users() -> None:
    """Admin routes strictly return 401 when unauthenticated and 403 for standard unified users."""
    assert client.get("/api/v1/admin/stats").status_code == 401
    assert client.get("/api/v1/admin/users").status_code == 401

    anna_headers = _login_headers("anna.keller@example.ch", "renter123")
    lukas_headers = _login_headers("lukas.meier@example.ch", "owner123")

    for headers in (anna_headers, lukas_headers):
        resp = client.get("/api/v1/admin/stats", headers=headers)
        assert resp.status_code == 403
        assert resp.json()["detail"]["error"] == "ADMIN_REQUIRED"
        assert client.get("/api/v1/admin/users", headers=headers).status_code == 403
        assert client.get("/api/v1/admin/vehicles", headers=headers).status_code == 403
        assert client.get("/api/v1/admin/bookings", headers=headers).status_code == 403


def test_admin_full_management_kpis_users_vehicles_and_bookings() -> None:
    """Admin can read KPIs, manage user roles/status, moderate vehicles, and update bookings."""
    admin_headers = _login_headers("admin@easydrive.ch", "admin123")

    stats_resp = client.get("/api/v1/admin/stats", headers=admin_headers)
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["total_users"] == 5
    assert stats["users_by_role"] == {"user": 4, "admin": 1}
    assert stats["total_vehicles"] == 8
    assert stats["total_bookings"] == 4
    assert stats["confirmed_revenue_chf"] == 456.0
    assert stats["total_volume_chf"] == 681.0

    # Admin self-protection
    self_demote = client.patch(
        "/api/v1/admin/users/1", json={"role": "user"}, headers=admin_headers
    )
    assert self_demote.status_code == 400
    assert self_demote.json()["detail"]["error"] == "CANNOT_MODIFY_OWN_ADMIN_STATUS"

    deactivate = client.patch(
        "/api/v1/admin/users/48",
        json={"role": "user", "is_active": False},
        headers=admin_headers,
    )
    assert deactivate.status_code == 200
    assert deactivate.json()["role"] == "user"
    assert deactivate.json()["is_active"] is False

    blocked_login = client.post(
        "/api/v1/auth/login",
        json={"email": "marc.weber@example.ch", "password": "renter123"},
    )
    assert blocked_login.status_code == 403
    assert blocked_login.json()["detail"]["error"] == "ACCOUNT_DEACTIVATED"

    # Vehicle moderation (Rule 5 still enforced)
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

    # Booking oversight
    confirm_pending = client.patch(
        "/api/v1/admin/bookings/9008", json={"status": "CONFIRMED"}, headers=admin_headers
    )
    assert confirm_pending.status_code == 200
    assert confirm_pending.json()["status"] == "CONFIRMED"

    # Reset restores clean baseline
    reset_resp = client.post("/api/v1/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["users_count"] == 5
    assert reset_resp.json()["vehicles_count"] == 8
    assert reset_resp.json()["bookings_count"] == 4


# ---------------------------------------------------------------------------
# New Feature Tests: Reviews, Multi-Photos, Blocked Dates, Cancellation Policy,
# Unread Chat Badges, Notifications & Custom Pickup Coordinates
# ---------------------------------------------------------------------------


def test_post_trip_reviews_update_vehicle_average_rating() -> None:
    """Renters can review COMPLETED bookings once; vehicle rating & reviews_count update dynamically."""
    anna_headers = _login_headers("anna.keller@example.ch", "renter123")

    created = client.post(
        "/api/v1/bookings",
        json={
            "vehicle_id": 105,
            "start_date": _future_iso(45),
            "end_date": _future_iso(47),
            "drivers_license_number": "CH-ANNA-999",
            "payment_cardholder": "Anna Keller",
            "payment_card_number": "4242 4242 4242 4242",
            "payment_expiry": "12/28",
            "payment_cvc": "123",
        },
        headers=anna_headers,
    )
    assert created.status_code == 201
    booking_id = created.json()["booking_id"]

    # Review before COMPLETED should be rejected with 409
    early = client.post(
        f"/api/v1/bookings/{booking_id}/review",
        json={"rating": 4, "comment": "Too early"},
        headers=anna_headers,
    )
    assert early.status_code == 409

    # Owner approves and completes booking
    lukas_headers = _login_headers("lukas.meier@example.ch", "owner123")
    assert client.patch(f"/api/v1/bookings/{booking_id}", json={"status": "CONFIRMED"}, headers=lukas_headers).status_code == 200
    assert client.patch(f"/api/v1/bookings/{booking_id}", json={"status": "COMPLETED"}, headers=lukas_headers).status_code == 200

    # Anna submits 4-star review
    rev = client.post(
        f"/api/v1/bookings/{booking_id}/review",
        json={"rating": 4, "comment": "Smooth electric drive!"},
        headers=anna_headers,
    )
    assert rev.status_code == 201
    assert rev.json()["rating"] == 4

    # Vehicle #105 dynamically reflects rating=4.0 and reviews_count=1
    car = client.get("/api/v1/vehicles/105").json()
    assert car["rating"] == 4.0
    assert car["reviews_count"] == 1

    # Reviews endpoint lists it
    reviews_list = client.get("/api/v1/vehicles/105/reviews").json()
    assert len(reviews_list) == 1
    assert reviews_list[0]["comment"] == "Smooth electric drive!"


def test_host_blocked_dates_block_search_and_booking() -> None:
    """Host-blocked dates exclude the car from search and reject overlapping bookings with 409."""
    lukas_headers = _login_headers("lukas.meier@example.ch", "owner123")

    blk = client.post(
        "/api/v1/vehicles/105/blocked-dates",
        json={"start_date": "2026-12-20", "end_date": "2026-12-23", "reason": "Ski weekend"},
        headers=lukas_headers,
    )
    assert blk.status_code == 201
    block_id = blk.json()["block_id"]

    # Availability endpoint includes the BLOCKED range
    avail = client.get("/api/v1/vehicles/105/availability").json()
    assert any(r["status"] == "BLOCKED" and r["block_id"] == block_id for r in avail)

    # Search for Basel Dec 20-22 excludes car 105
    search = client.get(
        "/api/v1/vehicles",
        params={"location": "Basel", "start_date": "2026-12-20", "end_date": "2026-12-22"},
    ).json()
    assert all(v["vehicle_id"] != 105 for v in search)

    # Booking attempt during blocked dates returns 409 VEHICLE_BLOCKED
    anna_headers = _login_headers("anna.keller@example.ch", "renter123")
    conflict = client.post(
        "/api/v1/bookings",
        json={
            "vehicle_id": 105,
            "start_date": "2026-12-21",
            "end_date": "2026-12-22",
            "drivers_license_number": "CH-ANNA-999",
        },
        headers=anna_headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["error"] == "VEHICLE_BLOCKED"

    # Unblocking restores availability
    unblk = client.delete(f"/api/v1/vehicles/105/blocked-dates/{block_id}", headers=lukas_headers)
    assert unblk.status_code == 200


def test_cancellation_policy_refund_and_notifications_and_unread_chat() -> None:
    """Verify 24h cancellation refund calculation, in-app notifications, and unread chat counter."""
    anna_headers = _login_headers("anna.keller@example.ch", "renter123")
    lukas_headers = _login_headers("lukas.meier@example.ch", "owner123")

    # Create a future booking (>24h away)
    created = client.post(
        "/api/v1/bookings",
        json={
            "vehicle_id": 105,
            "start_date": "2027-02-10",
            "end_date": "2027-02-12",
            "drivers_license_number": "CH-ANNA-999",
            "payment_cardholder": "Anna Keller",
            "payment_card_number": "4242 4242 4242 4242",
            "payment_expiry": "12/28",
            "payment_cvc": "123",
        },
        headers=anna_headers,
    )
    assert created.status_code == 201
    booking_id = created.json()["booking_id"]

    # Lukas received a BOOKING_REQUEST notification
    lukas_notifs = client.get("/api/v1/notifications", headers=lukas_headers).json()
    assert any(n["type"] == "BOOKING_REQUEST" and n["booking_id"] == booking_id for n in lukas_notifs)

    # Anna sends a chat message -> Lukas sees unread_messages_count == 1 until he opens chat
    msg_res = client.post(
        f"/api/v1/bookings/{booking_id}/messages",
        json={"content": "Hi Lukas, is 09:00 okay?"},
        headers=anna_headers,
    )
    assert msg_res.status_code == 201
    lukas_bookings = client.get("/api/v1/bookings?owner_id=12", headers=lukas_headers).json()
    target = next(b for b in lukas_bookings if b["booking_id"] == booking_id)
    assert target["unread_messages_count"] == 1

    # Lukas reads chat -> unread count resets to 0
    client.get(f"/api/v1/bookings/{booking_id}/messages", headers=lukas_headers)
    lukas_bookings_after = client.get("/api/v1/bookings?owner_id=12", headers=lukas_headers).json()
    target_after = next(b for b in lukas_bookings_after if b["booking_id"] == booking_id)
    assert target_after["unread_messages_count"] == 0

    # Anna cancels >24h before pick-up -> 100% free refund
    cancelled = client.patch(
        f"/api/v1/bookings/{booking_id}",
        json={"status": "CANCELLED"},
        headers=anna_headers,
    )
    assert cancelled.status_code == 200
    c_data = cancelled.json()
    assert c_data["payment_status"] == "REFUNDED"
    assert c_data["refund_amount_chf"] == 150.0


def test_vehicle_multi_photo_gallery_and_custom_pickup_pin() -> None:
    """Hosts can publish a vehicle with multiple photos and exact map coordinates."""
    lukas_headers = _login_headers("lukas.meier@example.ch", "owner123")
    res = client.post(
        "/api/v1/vehicles",
        json={
            "make": "Audi",
            "model": "Q4 e-tron",
            "year": 2025,
            "license_plate": "BS-99911",
            "location": "Basel",
            "pickup_address": "Barfüsserplatz 3, 4051 Basel",
            "latitude": 47.5546,
            "longitude": 7.5898,
            "daily_rate_chf": 88.0,
            "photos": [
                "data:image/jpeg;base64,AAA111",
                "data:image/jpeg;base64,BBB222",
            ],
        },
        headers=lukas_headers,
    )
    assert res.status_code == 201
    car = res.json()
    assert len(car["photos"]) == 2
    assert car["image_url"] == "data:image/jpeg;base64,AAA111"
    assert car["latitude"] == 47.5546
    assert car["pickup_address"] == "Barfüsserplatz 3, 4051 Basel"


# ---------------------------------------------------------------------------
# Past Date Protection & Strict Numeric Payment Validation Tests
# ---------------------------------------------------------------------------


def test_booking_and_blocking_in_the_past_rejected() -> None:
    """Bookings and host blocked-dates starting before today must be rejected with 422."""
    before_count = len(load_store()["bookings"])
    anna_headers = _login_headers("anna.keller@example.ch", "renter123")
    lukas_headers = _login_headers("lukas.meier@example.ch", "owner123")

    # Yesterday's pick-up date is rejected
    past_resp = client.post(
        "/api/v1/bookings",
        json={
            "vehicle_id": 106,
            "start_date": _past_iso(1),
            "end_date": _future_iso(1),
            "drivers_license_number": "CH-BS-420199",
            "payment_cardholder": "Anna Keller",
            "payment_card_number": "4242 4242 4242 4242",
            "payment_expiry": "12/28",
            "payment_cvc": "123",
        },
        headers=anna_headers,
    )
    assert past_resp.status_code == 422
    assert len(load_store()["bookings"]) == before_count

    # Blocking past dates as a host is also rejected
    past_blk = client.post(
        "/api/v1/vehicles/105/blocked-dates",
        json={"start_date": _past_iso(2), "end_date": _future_iso(1), "reason": "Past"},
        headers=lukas_headers,
    )
    assert past_blk.status_code == 422

    # Booking starting TODAY is valid and accepted
    today_resp = client.post(
        "/api/v1/bookings",
        json={
            "vehicle_id": 106,
            "start_date": _future_iso(0),
            "end_date": _future_iso(2),
            "drivers_license_number": "CH-BS-420199",
            "payment_cardholder": "Anna Keller",
            "payment_card_number": "4242 4242 4242 4242",
            "payment_expiry": "12/28",
            "payment_cvc": "123",
        },
        headers=anna_headers,
    )
    assert today_resp.status_code == 201


def test_payment_fields_reject_letters_and_invalid_formats() -> None:
    """Card number, expiry, and CVC reject letters, short/malformed values, and expired dates (422)."""
    anna_headers = _login_headers("anna.keller@example.ch", "renter123")
    base = {
        "vehicle_id": 106,
        "start_date": _future_iso(30),
        "end_date": _future_iso(32),
        "drivers_license_number": "CH-BS-420199",
        "payment_cardholder": "Anna Keller",
        "payment_card_number": "4242 4242 4242 4242",
        "payment_expiry": "12/28",
        "payment_cvc": "123",
    }

    invalid_cases = [
        {"payment_card_number": "abcd efgh ijkl mnop"},
        {"payment_card_number": "4242 4242 4242 abcd"},
        {"payment_card_number": "4242"},
        {"payment_expiry": "ab/cd"},
        {"payment_expiry": "13/28"},
        {"payment_expiry": "00/28"},
        {"payment_expiry": "01/20"},
        {"payment_cvc": "abc"},
        {"payment_cvc": "12a"},
        {"payment_cvc": "12"},
        {"payment_cvc": "12345"},
    ]

    for overrides in invalid_cases:
        resp = client.post("/api/v1/bookings", json={**base, **overrides}, headers=anna_headers)
        assert resp.status_code == 422, f"Expected 422 for {overrides}, got {resp.status_code}"

    # Verify HTML inputs enforce numeric mode and patterns
    html = client.get("/").text
    assert 'id="bd-cc-number"' in html and 'inputmode="numeric"' in html
    assert 'id="bd-cc-expiry"' in html and 'pattern="(0[1-9]|1[0-2])/[0-9]{2}"' in html
    assert 'id="bd-cc-cvc"' in html and 'pattern="[0-9]{3,4}"' in html


def test_booking_detail_enforces_object_level_ownership_owasp_api1() -> None:
    """OWASP API1: GET /api/v1/bookings/{id} requires auth (401) and participant/admin ownership (403)."""
    # Seeded booking 9001: renter = Anna (42), vehicle owner = Elena (15), unrelated = Marc (48)
    client.cookies.clear()
    unauth = client.get("/api/v1/bookings/9001")
    assert unauth.status_code == 401

    marc_headers = _login_headers("marc.weber@example.ch", "renter123")
    client.cookies.clear()
    unrelated = client.get("/api/v1/bookings/9001", headers=marc_headers)
    assert unrelated.status_code == 403
    assert unrelated.json()["detail"]["error"] == "BOOKING_PARTICIPANT_REQUIRED"

    # Renter (Anna) can view her own booking
    anna_headers = _login_headers("anna.keller@example.ch", "renter123")
    client.cookies.clear()
    renter_ok = client.get("/api/v1/bookings/9001", headers=anna_headers)
    assert renter_ok.status_code == 200
    assert renter_ok.json()["booking_id"] == 9001

    # Vehicle owner (Elena) can view bookings for her vehicle
    elena_headers = _login_headers("elena.rossi@example.ch", "owner123")
    client.cookies.clear()
    owner_ok = client.get("/api/v1/bookings/9001", headers=elena_headers)
    assert owner_ok.status_code == 200
    assert owner_ok.json()["booking_id"] == 9001

    # Admin can view any booking
    admin_headers = _login_headers("admin@easydrive.ch", "admin123")
    client.cookies.clear()
    admin_ok = client.get("/api/v1/bookings/9001", headers=admin_headers)
    assert admin_ok.status_code == 200
    assert admin_ok.json()["booking_id"] == 9001


def test_become_host_persists_permanently_for_user() -> None:
    """Non-host users start with is_host=False and permanently unlock Host Dashboard via POST /api/v1/auth/become-host."""
    anna_headers = _login_headers("anna.keller@example.ch", "renter123")
    client.cookies.clear()

    me_before = client.get("/api/v1/auth/me", headers=anna_headers)
    assert me_before.status_code == 200
    assert me_before.json()["is_host"] is False

    activate = client.post("/api/v1/auth/become-host", headers=anna_headers)
    assert activate.status_code == 200
    assert activate.json()["is_host"] is True

    # Persists on subsequent profile fetches
    me_after = client.get("/api/v1/auth/me", headers=anna_headers)
    assert me_after.status_code == 200
    assert me_after.json()["is_host"] is True


def test_proximity_search_returns_nearest_cars_sorted_by_distance() -> None:
    """Searching near Binningen (47.5378, 7.5731) returns nearby Basel cars first sorted by distance_km."""
    resp = client.get("/api/v1/vehicles", params={"near_lat": 47.5378, "near_lng": 7.5731})
    assert resp.status_code == 200
    cars = resp.json()
    assert len(cars) >= 2
    distances = [c["distance_km"] for c in cars]
    assert all(d is not None for d in distances)
    assert distances == sorted(distances)
    # Closest car to Binningen should be in Basel (< 10 km away)
    assert cars[0]["location"] == "Basel"
    assert cars[0]["distance_km"] < 10.0


