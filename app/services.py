"""Business logic, authentication, unified accounts, checkout, chat, and handover rules for EasyDrive."""

from __future__ import annotations

from datetime import date, datetime, timezone
import math
from pathlib import Path
import secrets
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status

from app.auth import generate_session_token, hash_password, verify_password
from app.models import (
    AdminUserUpdate,
    BlockedDateCreate,
    BookingCreate,
    BookingStatusUpdate,
    HandoverUpdate,
    LoginRequest,
    MessageCreate,
    ProfileUpdate,
    RegisterRequest,
    ReviewCreate,
    VehicleCreate,
    VehicleUpdate,
)
from app.storage import (
    DEFAULT_DB_PATH,
    create_notification_row,
    create_session_record,
    create_user_record,
    delete_blocked_date_row,
    delete_session_token,
    delete_vehicle_row,
    get_booking_row,
    get_handover_protocol_row,
    get_review_by_booking,
    get_unread_message_counts_for_user,
    get_user_by_email,
    get_user_by_id,
    get_user_by_session_token,
    get_vehicle_row,
    insert_blocked_date_row,
    insert_booking_row,
    insert_message_row,
    insert_review_row,
    insert_vehicle_row,
    list_all_blocked_dates,
    list_blocked_dates_for_vehicle,
    list_bookings_rows,
    list_messages_for_booking,
    list_notifications_for_user,
    list_reviews_for_vehicle,
    list_users_with_stats,
    list_vehicles_rows,
    mark_all_notifications_read_row,
    mark_booking_messages_read_for_user,
    mark_notification_read_row,
    update_booking_cancellation_row,
    update_booking_status_row,
    update_user_record,
    update_vehicle_row,
    upsert_handover_protocol_row,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def dates_overlap(start_a: date, end_a: date, start_b: date, end_b: date) -> bool:
    """Return True if two date intervals [start_a, end_a) and [start_b, end_b) overlap."""
    return start_a < end_b and start_b < end_a


# ---------------------------------------------------------------------------
# Authentication & Unified User Profile Services
# ---------------------------------------------------------------------------


def register_user(
    payload: RegisterRequest, db_path: Path = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Register a unified EasyDrive user account (can both rent and list vehicles)."""
    existing = get_user_by_email(payload.email, db_path=db_path)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "EMAIL_ALREADY_REGISTERED",
                "message": f"An account with email '{payload.email}' already exists.",
            },
        )

    pw_hash = hash_password(payload.password)
    user = create_user_record(
        name=payload.name,
        email=payload.email,
        role="user",
        password_hash=pw_hash,
        is_active=True,
        drivers_license_number=payload.drivers_license_number,
        drivers_license_image=payload.drivers_license_image,
        db_path=db_path,
    )
    token, created_at, expires_at = generate_session_token()
    create_session_record(token, user["user_id"], created_at, expires_at, db_path=db_path)
    return {"access_token": token, "token_type": "bearer", "user": user}


def login_user(payload: LoginRequest, db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Authenticate a user by email and password and issue a session token."""
    user = get_user_by_email(payload.email, include_hash=True, db_path=db_path)
    if user is None or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "INVALID_CREDENTIALS",
                "message": "Invalid email address or password.",
            },
        )

    if not user.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "ACCOUNT_DEACTIVATED",
                "message": "Your account has been deactivated by an administrator.",
            },
        )

    public_user = {k: v for k, v in user.items() if k != "password_hash"}
    token, created_at, expires_at = generate_session_token()
    create_session_record(token, public_user["user_id"], created_at, expires_at, db_path=db_path)
    return {"access_token": token, "token_type": "bearer", "user": public_user}


def logout_session(token: Optional[str], db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Invalidate a session token if present."""
    if token:
        delete_session_token(token, db_path=db_path)
    return {"status": "logged_out"}


def resolve_user_from_token(
    token: Optional[str], db_path: Path = DEFAULT_DB_PATH
) -> Optional[Dict[str, Any]]:
    """Return the active user associated with a session token, or None."""
    if not token:
        return None
    user = get_user_by_session_token(token, db_path=db_path)
    if user is None or not user.get("is_active", True):
        return None
    return user


def list_users(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    """Return public user profiles for demo switching and host attribution."""
    return [
        {
            "user_id": u["user_id"],
            "name": u["name"],
            "email": u["email"],
            "role": u["role"],
            "is_active": u["is_active"],
            "is_host": u.get("is_host", False),
            "drivers_license_number": u.get("drivers_license_number"),
            "drivers_license_image": u.get("drivers_license_image"),
            "has_drivers_license": u.get("has_drivers_license", False),
            "created_at": u.get("created_at"),
        }
        for u in list_users_with_stats(db_path=db_path)
    ]


def update_my_profile(
    current_user: Dict[str, Any],
    payload: ProfileUpdate,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Update the authenticated user's profile name and optional driver's license fields."""
    fields_set = payload.model_fields_set
    updated = update_user_record(
        user_id=current_user["user_id"],
        name=payload.name if "name" in fields_set else None,
        drivers_license_number=payload.drivers_license_number if "drivers_license_number" in fields_set else ...,
        drivers_license_image=payload.drivers_license_image if "drivers_license_image" in fields_set else ...,
        db_path=db_path,
    )
    assert updated is not None
    return updated


def upgrade_to_host(
    current_user: Dict[str, Any], db_path: Path = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Permanently unlock the Host Dashboard for this user account (`is_host = True`)."""
    updated = update_user_record(
        user_id=current_user["user_id"],
        is_host=True,
        db_path=db_path,
    )
    assert updated is not None
    return updated


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 coordinates."""
    r_km = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lng = math.radians(lng2 - lng1)
    a = (
        math.sin(d_lat / 2.0) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lng / 2.0) ** 2
    )
    return 2.0 * r_km * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


# ---------------------------------------------------------------------------
# Vehicle Services
# ---------------------------------------------------------------------------


def list_available_vehicles(
    location: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    car_type: Optional[str] = None,
    include_inactive: bool = False,
    category: Optional[str] = None,
    transmission: Optional[str] = None,
    fuel_type: Optional[str] = None,
    min_seats: Optional[int] = None,
    min_daily_rate: Optional[float] = None,
    max_daily_rate: Optional[float] = None,
    owner_id: Optional[int] = None,
    q: Optional[str] = None,
    near_lat: Optional[float] = None,
    near_lng: Optional[float] = None,
    radius_km: Optional[float] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    """Filter vehicles by active status, location, attributes, search query, and date availability."""
    if start_date and end_date and end_date <= start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "INVALID_DATE_RANGE", "message": "end_date must be after start_date."},
        )

    vehicles = list_vehicles_rows(db_path=db_path)
    bookings = list_bookings_rows(db_path=db_path)
    blocked_dates = list_all_blocked_dates(db_path=db_path)

    loc_filter = location.strip().lower() if location else None
    raw_cat = category or car_type
    cat_filter = raw_cat.strip().lower() if raw_cat and raw_cat.strip().lower() != "any" else None
    trans_filter = transmission.strip().lower() if transmission else None
    fuel_filter = fuel_type.strip().lower() if fuel_type else None
    query_filter = q.strip().lower() if q else None

    results: List[Dict[str, Any]] = []
    for vehicle in vehicles:
        if not include_inactive and not vehicle.get("is_active", True):
            continue
        if owner_id is not None and vehicle["owner_id"] != owner_id:
            continue
        if loc_filter and loc_filter not in vehicle.get("location", "").lower():
            continue
        if cat_filter:
            veh_cat = vehicle.get("category", "Compact").lower()
            veh_fuel = vehicle.get("fuel_type", "").lower()
            if veh_cat != cat_filter and veh_fuel != cat_filter:
                continue
        if trans_filter and vehicle.get("transmission", "").lower() != trans_filter:
            continue
        if fuel_filter and vehicle.get("fuel_type", "").lower() != fuel_filter:
            continue
        if min_seats is not None and int(vehicle.get("seats", 0)) < min_seats:
            continue
        if min_daily_rate is not None and float(vehicle["daily_rate_chf"]) < min_daily_rate:
            continue
        if max_daily_rate is not None and float(vehicle["daily_rate_chf"]) > max_daily_rate:
            continue
        if query_filter:
            haystack = " ".join(
                str(vehicle.get(field) or "")
                for field in (
                    "make",
                    "model",
                    "location",
                    "license_plate",
                    "category",
                    "fuel_type",
                    "transmission",
                    "description",
                    "owner_name",
                )
            ).lower()
            if query_filter not in haystack:
                continue

        if start_date and end_date:
            has_conflict = False
            for booking in bookings:
                if booking["vehicle_id"] != vehicle["vehicle_id"]:
                    continue
                if booking["status"] not in ("PENDING", "CONFIRMED"):
                    continue
                b_start = date.fromisoformat(str(booking["start_date"]))
                b_end = date.fromisoformat(str(booking["end_date"]))
                if dates_overlap(start_date, end_date, b_start, b_end):
                    has_conflict = True
                    break
            if not has_conflict:
                for blk in blocked_dates:
                    if blk["vehicle_id"] != vehicle["vehicle_id"]:
                        continue
                    blk_start = date.fromisoformat(str(blk["start_date"]))
                    blk_end = date.fromisoformat(str(blk["end_date"]))
                    if dates_overlap(start_date, end_date, blk_start, blk_end):
                        has_conflict = True
                        break
            if has_conflict:
                continue

        results.append(vehicle)

    if near_lat is not None and near_lng is not None:
        enriched: List[Dict[str, Any]] = []
        for v in results:
            v_lat = v.get("latitude")
            v_lng = v.get("longitude")
            if v_lat is not None and v_lng is not None:
                dist = round(_haversine_km(near_lat, near_lng, float(v_lat), float(v_lng)), 1)
            else:
                dist = 9999.0
            enriched.append({**v, "distance_km": dist})
        enriched.sort(key=lambda item: item["distance_km"])
        if radius_km is not None:
            within = [item for item in enriched if item["distance_km"] <= radius_km]
            if within:
                return within
        return enriched

    return results


def get_vehicle_by_id(vehicle_id: int, db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Retrieve a single vehicle by its ID or raise 404."""
    vehicle = get_vehicle_row(vehicle_id, db_path=db_path)
    if vehicle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "VEHICLE_NOT_FOUND", "message": f"Vehicle {vehicle_id} was not found."},
        )
    return vehicle


def get_vehicle_availability(
    vehicle_id: int, db_path: Path = DEFAULT_DB_PATH
) -> List[Dict[str, Any]]:
    """Return active (PENDING/CONFIRMED) bookings AND host-blocked dates for a vehicle."""
    get_vehicle_by_id(vehicle_id, db_path=db_path)
    bookings = list_bookings_rows(db_path=db_path)
    blocked = list_blocked_dates_for_vehicle(vehicle_id, db_path=db_path)
    ranges: List[Dict[str, Any]] = [
        {
            "booking_id": b["booking_id"],
            "block_id": None,
            "start_date": b["start_date"],
            "end_date": b["end_date"],
            "status": b["status"],
            "reason": None,
        }
        for b in bookings
        if b["vehicle_id"] == vehicle_id and b["status"] in ("PENDING", "CONFIRMED")
    ]
    for blk in blocked:
        ranges.append(
            {
                "booking_id": None,
                "block_id": blk["block_id"],
                "start_date": blk["start_date"],
                "end_date": blk["end_date"],
                "status": "BLOCKED",
                "reason": blk.get("reason") or "Host unavailable",
            }
        )
    ranges.sort(key=lambda item: item["start_date"])
    return ranges


def add_vehicle_blocked_date(
    vehicle_id: int,
    payload: BlockedDateCreate,
    current_user: Dict[str, Any],
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Allow a vehicle owner (or admin) to block personal unavailability dates."""
    vehicle = get_vehicle_by_id(vehicle_id, db_path=db_path)
    if current_user["role"] != "admin" and vehicle["owner_id"] != current_user["user_id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "FORBIDDEN_VEHICLE_ACTION",
                "message": "Only the vehicle owner or an admin can block dates on this vehicle.",
            },
        )
    # Prevent blocking over existing active bookings
    for b in list_bookings_rows(db_path=db_path):
        if b["vehicle_id"] == vehicle_id and b["status"] in ("PENDING", "CONFIRMED"):
            if dates_overlap(
                payload.start_date,
                payload.end_date,
                date.fromisoformat(str(b["start_date"])),
                date.fromisoformat(str(b["end_date"])),
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "error": "ACTIVE_BOOKING_CONFLICT",
                        "message": f"Cannot block dates overlapping active booking #{b['booking_id']} ({b['start_date']} to {b['end_date']}).",
                    },
                )
    return insert_blocked_date_row(
        vehicle_id=vehicle_id,
        start_date=payload.start_date.isoformat(),
        end_date=payload.end_date.isoformat(),
        reason=(payload.reason or "Host unavailable").strip(),
        created_at=_utc_now_iso(),
        db_path=db_path,
    )


def remove_vehicle_blocked_date(
    vehicle_id: int,
    block_id: int,
    current_user: Dict[str, Any],
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Remove a previously blocked unavailability range for a vehicle."""
    vehicle = get_vehicle_by_id(vehicle_id, db_path=db_path)
    if current_user["role"] != "admin" and vehicle["owner_id"] != current_user["user_id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "FORBIDDEN_VEHICLE_ACTION",
                "message": "Only the vehicle owner or an admin can unblock dates on this vehicle.",
            },
        )
    deleted = delete_blocked_date_row(block_id, vehicle_id, db_path=db_path)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "BLOCK_NOT_FOUND", "message": f"Blocked date #{block_id} was not found."},
        )
    return {"deleted": True, "block_id": block_id}


def create_vehicle(
    payload: VehicleCreate,
    current_user: Optional[Dict[str, Any]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Create a new vehicle listing for any authenticated unified user (or admin)."""
    data = payload.model_dump()

    if current_user is not None:
        if current_user["role"] == "admin" and data.get("owner_id") is not None:
            resolved_owner_id = int(data["owner_id"])
        else:
            if data.get("owner_id") is not None and int(data["owner_id"]) != current_user["user_id"]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={
                        "error": "OWNER_MISMATCH",
                        "message": "You can only create vehicle listings under your own account.",
                    },
                )
            resolved_owner_id = current_user["user_id"]
    else:
        if data.get("owner_id") is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={
                    "error": "AUTHENTICATION_REQUIRED",
                    "message": "Please log in to list a vehicle or provide owner_id.",
                },
            )
        resolved_owner_id = int(data["owner_id"])

    owner = get_user_by_id(resolved_owner_id, db_path=db_path)
    if owner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "OWNER_NOT_FOUND",
                "message": f"Owner user {resolved_owner_id} was not found.",
            },
        )

    data["owner_id"] = resolved_owner_id
    created = insert_vehicle_row(data, db_path=db_path)
    if not owner.get("is_host"):
        update_user_record(user_id=resolved_owner_id, is_host=True, db_path=db_path)
    return created


def update_vehicle(
    vehicle_id: int,
    payload: VehicleUpdate,
    current_user: Optional[Dict[str, Any]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Update an existing vehicle's mutable fields (rate, location, active status, specs)."""
    vehicle = get_vehicle_by_id(vehicle_id, db_path=db_path)

    if current_user is not None:
        if current_user["role"] != "admin" and vehicle["owner_id"] != current_user["user_id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "FORBIDDEN_VEHICLE_ACTION",
                    "message": "You do not have permission to edit this vehicle.",
                },
            )

    updates = payload.model_dump(exclude_unset=True)
    updated = update_vehicle_row(vehicle_id, updates, db_path=db_path)
    assert updated is not None
    return updated


def delete_vehicle(
    vehicle_id: int,
    current_user: Optional[Dict[str, Any]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Rule 5 (Deletion Protection): Reject deletion if vehicle has PENDING or CONFIRMED bookings."""
    vehicle = get_vehicle_by_id(vehicle_id, db_path=db_path)

    if current_user is not None:
        if current_user["role"] != "admin" and vehicle["owner_id"] != current_user["user_id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "FORBIDDEN_VEHICLE_ACTION",
                    "message": "You do not have permission to delete this vehicle.",
                },
            )

    bookings = list_bookings_rows(db_path=db_path)
    for booking in bookings:
        if booking["vehicle_id"] == vehicle_id and booking["status"] in ("PENDING", "CONFIRMED"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "ACTIVE_BOOKINGS_EXIST",
                    "message": (
                        f"Cannot delete vehicle {vehicle_id} while active booking "
                        f"{booking['booking_id']} ({booking['status']}) exists. "
                        "Deactivate the vehicle (is_active: false) instead."
                    ),
                },
            )

    delete_vehicle_row(vehicle_id, db_path=db_path)
    return {"deleted": True, "vehicle_id": vehicle_id}


# ---------------------------------------------------------------------------
# Booking & Mock Checkout Services
# ---------------------------------------------------------------------------


def create_booking(
    payload: BookingCreate,
    current_user: Optional[Dict[str, Any]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """
    Validate and create a new booking in SQLite enforcing:
    - Rule 1: No double-booking for overlapping PENDING or CONFIRMED bookings (409 Conflict)
    - Rule 3: Server-side total_price_chf calculation (rental_days * daily_rate_chf)
    - Rule 4: Self-booking restriction (owner cannot rent their own vehicle)
    - Driver's license requirement: required at checkout if not already stored in user profile
    - Mock payment persistence: stores inputted credit card strings directly without processing
    """
    if current_user is not None:
        if current_user["role"] == "admin" and payload.renter_id is not None:
            resolved_renter_id = int(payload.renter_id)
        else:
            if payload.renter_id is not None and payload.renter_id != current_user["user_id"]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={
                        "error": "RENTER_MISMATCH",
                        "message": "You can only create bookings for your own account.",
                    },
                )
            resolved_renter_id = current_user["user_id"]
    else:
        if payload.renter_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={
                    "error": "AUTHENTICATION_REQUIRED",
                    "message": "Please log in to create a booking.",
                },
            )
        resolved_renter_id = int(payload.renter_id)

    renter = get_user_by_id(resolved_renter_id, db_path=db_path)
    if renter is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "RENTER_NOT_FOUND",
                "message": f"User {resolved_renter_id} was not found.",
            },
        )
    if not renter.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "ACCOUNT_DEACTIVATED",
                "message": "This user account is deactivated and cannot create bookings.",
            },
        )

    vehicle = get_vehicle_row(payload.vehicle_id, db_path=db_path)
    if vehicle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "VEHICLE_NOT_FOUND",
                "message": f"Vehicle {payload.vehicle_id} was not found.",
            },
        )

    if not vehicle.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "VEHICLE_INACTIVE",
                "message": f"Vehicle {payload.vehicle_id} is currently deactivated and unavailable.",
            },
        )

    # Rule 4: Ownership & Self-Booking Restriction
    if vehicle["owner_id"] == resolved_renter_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "SELF_BOOKING_NOT_ALLOWED",
                "message": "Vehicle owners cannot create a booking for their own vehicle.",
            },
        )

    # Driver's License Check: optional in profile, mandatory during checkout if missing from profile
    effective_dl_number = payload.drivers_license_number or renter.get("drivers_license_number")
    effective_dl_image = payload.drivers_license_image or renter.get("drivers_license_image")
    if not effective_dl_number and not effective_dl_image:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "DRIVERS_LICENSE_REQUIRED",
                "message": (
                    "Please provide your driver's license during checkout, or upload your driver's "
                    "license in your profile to save time during your next booking."
                ),
            },
        )

    # Rule 1: No Double-Booking check against PENDING or CONFIRMED bookings
    bookings = list_bookings_rows(db_path=db_path)
    for existing in bookings:
        if existing["vehicle_id"] != payload.vehicle_id:
            continue
        if existing["status"] not in ("PENDING", "CONFIRMED"):
            continue
        existing_start = date.fromisoformat(str(existing["start_date"]))
        existing_end = date.fromisoformat(str(existing["end_date"]))
        if dates_overlap(payload.start_date, payload.end_date, existing_start, existing_end):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "VEHICLE_UNAVAILABLE",
                    "message": (
                        f"Vehicle {payload.vehicle_id} is already booked for the selected dates "
                        f"({existing['start_date']} to {existing['end_date']})."
                    ),
                },
            )

    # Also check host-blocked unavailability dates
    for blk in list_blocked_dates_for_vehicle(payload.vehicle_id, db_path=db_path):
        blk_start = date.fromisoformat(str(blk["start_date"]))
        blk_end = date.fromisoformat(str(blk["end_date"]))
        if dates_overlap(payload.start_date, payload.end_date, blk_start, blk_end):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "VEHICLE_BLOCKED",
                    "message": (
                        f"Vehicle {payload.vehicle_id} is blocked by the host for those dates "
                        f"({blk['start_date']} to {blk['end_date']}: {blk.get('reason') or 'Unavailable'})."
                    ),
                },
            )

    # Optionally save newly supplied checkout driver's license back to the user profile
    if payload.save_license_to_profile and (payload.drivers_license_number or payload.drivers_license_image):
        update_user_record(
            user_id=resolved_renter_id,
            drivers_license_number=effective_dl_number,
            drivers_license_image=effective_dl_image,
            db_path=db_path,
        )

    # Rule 3: Server-Side Pricing Calculation
    rental_days = (payload.end_date - payload.start_date).days
    total_price_chf = round(rental_days * float(vehicle["daily_rate_chf"]), 2)

    has_payment_input = any(
        [
            payload.payment_cardholder,
            payload.payment_card_number,
            payload.payment_expiry,
            payload.payment_cvc,
        ]
    )

    new_booking: Dict[str, Any] = {
        "vehicle_id": payload.vehicle_id,
        "renter_id": resolved_renter_id,
        "start_date": payload.start_date.isoformat(),
        "end_date": payload.end_date.isoformat(),
        "rental_days": rental_days,
        "total_price_chf": total_price_chf,
        "status": "PENDING",
        "notes": payload.notes,
        "drivers_license_number": effective_dl_number,
        "drivers_license_image": effective_dl_image,
        "payment_cardholder": payload.payment_cardholder,
        "payment_card_number": payload.payment_card_number,
        "payment_expiry": payload.payment_expiry,
        "payment_cvc": payload.payment_cvc,
        "payment_status": "PAID" if has_payment_input else "UNPAID",
        "created_at": _utc_now_iso(),
    }
    created = insert_booking_row(new_booking, db_path=db_path)
    # Notify the vehicle host about the new booking request
    create_notification_row(
        user_id=int(vehicle["owner_id"]),
        notif_type="BOOKING_REQUEST",
        title=f"New booking request #{created['booking_id']}",
        message=(
            f"{renter['name']} requested {vehicle['make']} {vehicle['model']} "
            f"({created['start_date']} to {created['end_date']}, CHF {created['total_price_chf']:.2f})."
        ),
        booking_id=created["booking_id"],
        db_path=db_path,
    )
    return created


def list_bookings(
    renter_id: Optional[int] = None,
    vehicle_id: Optional[int] = None,
    owner_id: Optional[int] = None,
    status_filter: Optional[str] = None,
    viewer_user_id: Optional[int] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    """List bookings with optional filters and per-viewer unread chat counts."""
    bookings = list_bookings_rows(db_path=db_path)
    unread_map = (
        get_unread_message_counts_for_user(viewer_user_id, db_path=db_path)
        if viewer_user_id is not None
        else {}
    )
    results: List[Dict[str, Any]] = []
    for b in bookings:
        if renter_id is not None and b["renter_id"] != renter_id:
            continue
        if vehicle_id is not None and b["vehicle_id"] != vehicle_id:
            continue
        if owner_id is not None and b.get("owner_id") != owner_id:
            continue
        if status_filter is not None and b["status"].upper() != status_filter.upper():
            continue
        b["unread_messages_count"] = unread_map.get(b["booking_id"], 0)
        results.append(b)
    return results


def get_booking_by_id(
    booking_id: int,
    current_user: Optional[Dict[str, Any]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Retrieve a single booking by ID or raise 404. Enforces OWASP API1 ownership when current_user is provided."""
    booking = get_booking_row(booking_id, db_path=db_path)
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "BOOKING_NOT_FOUND", "message": f"Booking {booking_id} was not found."},
        )
    if current_user is not None:
        is_admin = current_user.get("role") == "admin"
        is_owner = booking.get("owner_id") == current_user["user_id"]
        is_renter = booking["renter_id"] == current_user["user_id"]
        if not (is_admin or is_owner or is_renter):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "BOOKING_PARTICIPANT_REQUIRED",
                    "message": "Only the renter, vehicle owner, or an administrator can view this booking.",
                },
            )
    return booking


def update_booking_status(
    booking_id: int,
    payload: BookingStatusUpdate,
    current_user: Optional[Dict[str, Any]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Approve (CONFIRMED), cancel (CANCELLED), or complete (COMPLETED) an existing booking."""
    booking = get_booking_by_id(booking_id, db_path=db_path)

    if current_user is not None:
        is_admin = current_user["role"] == "admin"
        is_owner = booking.get("owner_id") == current_user["user_id"]
        is_renter = booking["renter_id"] == current_user["user_id"]

        if not (is_admin or is_owner or is_renter):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "FORBIDDEN_BOOKING_ACTION",
                    "message": "You do not have permission to update this booking.",
                },
            )
        if is_renter and not (is_admin or is_owner) and payload.status != "CANCELLED":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "FORBIDDEN_BOOKING_ACTION",
                    "message": "Renters can only cancel their own bookings.",
                },
            )

    current_status = booking["status"]
    target_status = payload.status

    if current_status == "CANCELLED" and target_status != "CANCELLED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "INVALID_STATUS_TRANSITION",
                "message": "A cancelled booking cannot be re-confirmed or modified.",
            },
        )
    if current_status == "COMPLETED" and target_status != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "INVALID_STATUS_TRANSITION",
                "message": "A completed booking cannot change status.",
            },
        )
    if current_status == "PENDING" and target_status == "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "INVALID_STATUS_TRANSITION",
                "message": "A pending booking must be confirmed before it can be marked completed.",
            },
        )

    if target_status == "CANCELLED" and current_status != "CANCELLED":
        # Cancellation Policy & Refund Calculation (24-hour window before start_date 00:00 UTC)
        pickup_dt = datetime.fromisoformat(f"{booking['start_date']}T00:00:00+00:00")
        now_dt = datetime.now(timezone.utc)
        hours_until_pickup = (pickup_dt - now_dt).total_seconds() / 3600.0
        total_chf = float(booking["total_price_chf"])
        was_paid = booking.get("payment_status") == "PAID"

        actor_is_renter_only = (
            current_user is not None
            and current_user["user_id"] == booking["renter_id"]
            and current_user["role"] != "admin"
            and current_user["user_id"] != booking.get("owner_id")
        )

        if not actor_is_renter_only:
            refund_amount = total_chf if was_paid else 0.0
            pay_status = "REFUNDED" if was_paid else "UNPAID"
            policy_note = "Host/Admin cancellation — 100% full refund."
        elif hours_until_pickup >= 24.0:
            refund_amount = total_chf if was_paid else 0.0
            pay_status = "REFUNDED" if was_paid else "UNPAID"
            policy_note = "Free cancellation (>24h before pick-up) — 100% refund."
        else:
            refund_amount = round(total_chf * 0.5, 2) if was_paid else 0.0
            pay_status = "PARTIAL_REFUND" if was_paid else "UNPAID"
            policy_note = "Late cancellation (<24h before pick-up) — 50% partial refund."

        updated = update_booking_cancellation_row(
            booking_id=booking_id,
            payment_status=pay_status,
            refund_amount_chf=refund_amount,
            policy_note=policy_note,
            cancelled_at=_utc_now_iso(),
            db_path=db_path,
        )
        assert updated is not None
        # Notify the other party
        recipient_id = (
            int(booking["owner_id"])
            if actor_is_renter_only and booking.get("owner_id")
            else int(booking["renter_id"])
        )
        create_notification_row(
            user_id=recipient_id,
            notif_type="BOOKING_CANCELLED",
            title=f"Booking #{booking_id} cancelled",
            message=f"{booking.get('vehicle_name') or 'Vehicle'} ({booking['start_date']}–{booking['end_date']}). {policy_note}",
            booking_id=booking_id,
            db_path=db_path,
        )
        return updated

    updated = update_booking_status_row(booking_id, target_status, db_path=db_path)
    assert updated is not None

    if target_status == "CONFIRMED" and current_status != "CONFIRMED":
        create_notification_row(
            user_id=int(booking["renter_id"]),
            notif_type="BOOKING_CONFIRMED",
            title=f"Booking #{booking_id} approved!",
            message=f"Your trip in {booking.get('vehicle_name') or 'your car'} ({booking['start_date']}–{booking['end_date']}) is confirmed.",
            booking_id=booking_id,
            db_path=db_path,
        )
    elif target_status == "COMPLETED" and current_status != "COMPLETED":
        create_notification_row(
            user_id=int(booking["renter_id"]),
            notif_type="BOOKING_COMPLETED",
            title=f"Trip #{booking_id} completed — leave a review!",
            message=f"How was your drive in {booking.get('vehicle_name') or 'the car'}? Share a 1–5 star rating in My Trips.",
            booking_id=booking_id,
            db_path=db_path,
        )
    return updated


# ---------------------------------------------------------------------------
# 1-on-1 Booking Chat Services (No Push Notifications)
# ---------------------------------------------------------------------------


def _assert_booking_participant(booking: Dict[str, Any], current_user: Dict[str, Any]) -> str:
    """Ensure the user is the booking renter, vehicle host, or admin; return party label."""
    if current_user["user_id"] == booking["renter_id"]:
        return "Renter"
    if current_user["user_id"] == booking.get("owner_id"):
        return "Host"
    if current_user["role"] == "admin":
        return "Admin"
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "error": "BOOKING_PARTICIPANT_REQUIRED",
            "message": "Only the renter and host of this booking can access its chat and handover protocol.",
        },
    )


def _sender_party_label(booking: Dict[str, Any], sender_id: int) -> str:
    if sender_id == booking["renter_id"]:
        return "Renter"
    if sender_id == booking.get("owner_id"):
        return "Host"
    return "Admin"


def list_booking_messages(
    booking_id: int,
    current_user: Dict[str, Any],
    db_path: Path = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    """Return 1-on-1 chat history for a booking and mark incoming messages as read."""
    booking = get_booking_by_id(booking_id, db_path=db_path)
    _assert_booking_participant(booking, current_user)
    mark_booking_messages_read_for_user(booking_id, current_user["user_id"], db_path=db_path)
    messages = list_messages_for_booking(booking_id, db_path=db_path)
    for msg in messages:
        msg["sender_party"] = _sender_party_label(booking, msg["sender_id"])
    return messages


def create_booking_message(
    booking_id: int,
    payload: MessageCreate,
    current_user: Dict[str, Any],
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Post a new 1-on-1 chat message between renter and host and notify the recipient."""
    booking = get_booking_by_id(booking_id, db_path=db_path)
    party = _assert_booking_participant(booking, current_user)

    if booking["status"] == "CANCELLED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "CHAT_CLOSED",
                "message": "Cannot send new messages on a cancelled booking.",
            },
        )

    created = insert_message_row(
        booking_id=booking_id,
        sender_id=current_user["user_id"],
        content=payload.content,
        created_at=_utc_now_iso(),
        db_path=db_path,
    )
    created["sender_party"] = party

    # Notify the other booking participant
    other_id = (
        int(booking["owner_id"])
        if current_user["user_id"] == booking["renter_id"] and booking.get("owner_id")
        else int(booking["renter_id"])
    )
    if other_id != current_user["user_id"]:
        preview = payload.content[:80] + ("…" if len(payload.content) > 80 else "")
        create_notification_row(
            user_id=other_id,
            notif_type="NEW_MESSAGE",
            title=f"New message from {current_user['name']} (Booking #{booking_id})",
            message=preview,
            booking_id=booking_id,
            db_path=db_path,
        )
    return created


# ---------------------------------------------------------------------------
# Post-Trip Reviews & In-App Notification Services
# ---------------------------------------------------------------------------


def create_booking_review(
    booking_id: int,
    payload: ReviewCreate,
    current_user: Dict[str, Any],
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Allow the renter of a COMPLETED booking to rate (1-5 stars) and review the vehicle."""
    booking = get_booking_by_id(booking_id, db_path=db_path)
    if current_user["role"] != "admin" and booking["renter_id"] != current_user["user_id"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"error": "FORBIDDEN_REVIEW", "message": "Only the renter of this trip can leave a review."},
        )
    if booking["status"] != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "BOOKING_NOT_COMPLETED",
                "message": "You can only leave a review after the trip status is COMPLETED.",
            },
        )
    if get_review_by_booking(booking_id, db_path=db_path) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "REVIEW_ALREADY_EXISTS", "message": "A review has already been submitted for this booking."},
        )

    review = insert_review_row(
        booking_id=booking_id,
        vehicle_id=int(booking["vehicle_id"]),
        renter_id=int(booking["renter_id"]),
        rating=payload.rating,
        comment=(payload.comment or "").strip() or None,
        created_at=_utc_now_iso(),
        db_path=db_path,
    )
    if booking.get("owner_id"):
        create_notification_row(
            user_id=int(booking["owner_id"]),
            notif_type="NEW_REVIEW",
            title=f"New {payload.rating}★ review on {booking.get('vehicle_name') or 'your car'}",
            message=review["comment"] or f"{current_user['name']} rated your car {payload.rating}/5 stars.",
            booking_id=booking_id,
            db_path=db_path,
        )
    return review


def list_vehicle_reviews(vehicle_id: int, db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    """Return all post-trip reviews for a vehicle."""
    get_vehicle_by_id(vehicle_id, db_path=db_path)
    return list_reviews_for_vehicle(vehicle_id, db_path=db_path)


def list_user_notifications(current_user: Dict[str, Any], db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    return list_notifications_for_user(current_user["user_id"], db_path=db_path)


def mark_user_notification_read(
    notification_id: int, current_user: Dict[str, Any], db_path: Path = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    mark_notification_read_row(notification_id, current_user["user_id"], db_path=db_path)
    return {"ok": True}


def mark_all_user_notifications_read(
    current_user: Dict[str, Any], db_path: Path = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    mark_all_notifications_read_row(current_user["user_id"], db_path=db_path)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Manual In-Person Handover Protocol Services (Web-based)
# ---------------------------------------------------------------------------


def _empty_handover(booking_id: int, phase: str) -> Dict[str, Any]:
    return {
        "booking_id": booking_id,
        "phase": phase,
        "mileage_km": None,
        "condition_notes": None,
        "license_checked_by_host": False,
        "photos": [],
        "renter_confirmed": False,
        "renter_confirmed_at": None,
        "host_confirmed": False,
        "host_confirmed_at": None,
        "both_confirmed": False,
        "updated_at": None,
    }


def get_booking_handover(
    booking_id: int,
    current_user: Dict[str, Any],
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Return both check-in and check-out handover protocol states for a booking."""
    booking = get_booking_by_id(booking_id, db_path=db_path)
    _assert_booking_participant(booking, current_user)

    renter = get_user_by_id(booking["renter_id"], db_path=db_path)
    dl_number = booking.get("drivers_license_number") or (renter.get("drivers_license_number") if renter else None)
    dl_image = booking.get("drivers_license_image") or (renter.get("drivers_license_image") if renter else None)

    check_in = get_handover_protocol_row(booking_id, "CHECK_IN", db_path=db_path) or _empty_handover(
        booking_id, "CHECK_IN"
    )
    check_out = get_handover_protocol_row(booking_id, "CHECK_OUT", db_path=db_path) or _empty_handover(
        booking_id, "CHECK_OUT"
    )

    return {
        "booking_id": booking["booking_id"],
        "booking_status": booking["status"],
        "vehicle_name": booking.get("vehicle_name"),
        "renter_id": booking["renter_id"],
        "renter_name": booking.get("renter_name"),
        "owner_id": booking.get("owner_id"),
        "owner_name": booking.get("owner_name"),
        "renter_drivers_license_number": dl_number,
        "renter_drivers_license_image": dl_image,
        "check_in": check_in,
        "check_out": check_out,
    }


def update_booking_handover(
    booking_id: int,
    phase_raw: str,
    payload: HandoverUpdate,
    current_user: Dict[str, Any],
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Save mileage, condition notes, check-in/check-out photos, license check, and party confirmation."""
    phase = phase_raw.strip().upper().replace("-", "_")
    if phase not in ("CHECK_IN", "CHECK_OUT"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "INVALID_HANDOVER_PHASE",
                "message": "Handover phase must be 'CHECK_IN' or 'CHECK_OUT'.",
            },
        )

    booking = get_booking_by_id(booking_id, db_path=db_path)
    party = _assert_booking_participant(booking, current_user)

    if booking["status"] == "CANCELLED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "HANDOVER_NOT_ALLOWED",
                "message": "Handover protocol is not available for cancelled bookings.",
            },
        )

    existing = get_handover_protocol_row(booking_id, phase, db_path=db_path) or _empty_handover(
        booking_id, phase
    )
    fields_set = payload.model_fields_set
    now = _utc_now_iso()

    mileage_km = payload.mileage_km if "mileage_km" in fields_set else existing["mileage_km"]
    condition_notes = (
        (payload.condition_notes.strip() or None)
        if "condition_notes" in fields_set and payload.condition_notes is not None
        else (None if "condition_notes" in fields_set else existing["condition_notes"])
    )

    license_checked_by_host = existing["license_checked_by_host"]
    if "license_checked_by_host" in fields_set and payload.license_checked_by_host is not None:
        if party == "Renter" and payload.license_checked_by_host != existing["license_checked_by_host"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "HOST_ONLY_LICENSE_CHECK",
                    "message": "Only the host can confirm manual in-person inspection of the renter's driver's license.",
                },
            )
        if party in ("Host", "Admin"):
            license_checked_by_host = bool(payload.license_checked_by_host)

    photos = list(existing["photos"])
    for new_photo in payload.new_photos:
        photos.append(
            {
                "photo_id": secrets.token_hex(6),
                "label": new_photo.label.strip() or "Condition photo",
                "image_data": new_photo.image_data,
                "uploaded_by_id": current_user["user_id"],
                "uploaded_by_name": current_user["name"],
                "uploaded_by_party": party,
                "created_at": now,
            }
        )

    renter_confirmed = existing["renter_confirmed"]
    renter_confirmed_at = existing["renter_confirmed_at"]
    host_confirmed = existing["host_confirmed"]
    host_confirmed_at = existing["host_confirmed_at"]

    if payload.confirm:
        if party == "Renter":
            renter_confirmed = True
            renter_confirmed_at = now
        elif party in ("Host", "Admin"):
            host_confirmed = True
            host_confirmed_at = now

    return upsert_handover_protocol_row(
        booking_id=booking_id,
        phase=phase,
        mileage_km=mileage_km,
        condition_notes=condition_notes,
        license_checked_by_host=license_checked_by_host,
        photos=photos,
        renter_confirmed=renter_confirmed,
        renter_confirmed_at=renter_confirmed_at,
        host_confirmed=host_confirmed,
        host_confirmed_at=host_confirmed_at,
        updated_at=now,
        db_path=db_path,
    )


# ---------------------------------------------------------------------------
# Admin Services
# ---------------------------------------------------------------------------


def get_admin_stats(db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Compute platform-wide KPIs for the Admin Dashboard."""
    users = list_users_with_stats(db_path=db_path)
    vehicles = list_vehicles_rows(db_path=db_path)
    bookings = list_bookings_rows(db_path=db_path)
    blocked_dates = list_all_blocked_dates(db_path=db_path)

    users_by_role = {"user": 0, "admin": 0}
    for u in users:
        role = "admin" if u["role"] == "admin" else "user"
        users_by_role[role] = users_by_role.get(role, 0) + 1

    active_vehicles = sum(1 for v in vehicles if v["is_active"])
    inactive_vehicles = len(vehicles) - active_vehicles

    bookings_by_status = {"PENDING": 0, "CONFIRMED": 0, "CANCELLED": 0, "COMPLETED": 0}
    confirmed_revenue_chf = 0.0
    total_volume_chf = 0.0

    for b in bookings:
        st = b["status"]
        bookings_by_status[st] = bookings_by_status.get(st, 0) + 1
        price = float(b["total_price_chf"])
        if st in ("CONFIRMED", "COMPLETED"):
            confirmed_revenue_chf += price
        if st != "CANCELLED":
            total_volume_chf += price

    return {
        "total_users": len(users),
        "active_users": sum(1 for u in users if u["is_active"]),
        "users_by_role": users_by_role,
        "total_vehicles": len(vehicles),
        "active_vehicles": active_vehicles,
        "inactive_vehicles": inactive_vehicles,
        "total_bookings": len(bookings),
        "bookings_by_status": bookings_by_status,
        "confirmed_revenue_chf": round(confirmed_revenue_chf, 2),
        "total_volume_chf": round(total_volume_chf, 2),
    }


def admin_list_users(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    """Return all platform users with vehicle and booking counts."""
    return list_users_with_stats(db_path=db_path)


def admin_update_user(
    user_id: int,
    payload: AdminUserUpdate,
    admin_user: Dict[str, Any],
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Update a user's role or active status while preventing admin self-lockout."""
    target = get_user_by_id(user_id, db_path=db_path)
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "USER_NOT_FOUND", "message": f"User {user_id} was not found."},
        )

    if user_id == admin_user["user_id"]:
        if payload.role is not None and payload.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "error": "CANNOT_MODIFY_OWN_ADMIN_STATUS",
                    "message": "Administrators cannot demote their own admin role.",
                },
            )
        if payload.is_active is False:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "error": "CANNOT_MODIFY_OWN_ADMIN_STATUS",
                    "message": "Administrators cannot deactivate their own account.",
                },
            )

    updated = update_user_record(
        user_id=user_id,
        role=payload.role,
        is_active=payload.is_active,
        name=payload.name,
        db_path=db_path,
    )
    assert updated is not None
    return updated
