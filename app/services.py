"""Business logic, authentication, role checks, and domain rules for EasyDrive."""

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status

from app.auth import generate_session_token, hash_password, verify_password
from app.models import (
    AdminUserUpdate,
    BookingCreate,
    BookingStatusUpdate,
    LoginRequest,
    RegisterRequest,
    VehicleCreate,
    VehicleUpdate,
)
from app.storage import (
    DEFAULT_DB_PATH,
    create_session_record,
    create_user_record,
    delete_session_token,
    delete_vehicle_row,
    get_booking_row,
    get_user_by_email,
    get_user_by_id,
    get_user_by_session_token,
    get_vehicle_row,
    insert_booking_row,
    insert_vehicle_row,
    list_bookings_rows,
    list_users_with_stats,
    list_vehicles_rows,
    update_booking_status_row,
    update_user_record,
    update_vehicle_row,
)


def dates_overlap(start_a: date, end_a: date, start_b: date, end_b: date) -> bool:
    """Return True if two date intervals [start_a, end_a) and [start_b, end_b) overlap."""
    return start_a < end_b and start_b < end_a


# ---------------------------------------------------------------------------
# Authentication & User Services
# ---------------------------------------------------------------------------


def register_user(
    payload: RegisterRequest, db_path: Path = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Register a new renter or owner account and issue a session token."""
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
        role=payload.role,
        password_hash=pw_hash,
        is_active=True,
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
            "created_at": u.get("created_at"),
        }
        for u in list_users_with_stats(db_path=db_path)
    ]


def upgrade_to_host(
    current_user: Dict[str, Any], db_path: Path = DEFAULT_DB_PATH
) -> Dict[str, Any]:
    """Upgrade an authenticated renter account to the owner (host) role."""
    if current_user["role"] == "renter":
        updated = update_user_record(current_user["user_id"], role="owner", db_path=db_path)
        assert updated is not None
        return updated
    return current_user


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
            if has_conflict:
                continue

        results.append(vehicle)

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
    """Return active (PENDING or CONFIRMED) booked date ranges for a vehicle."""
    get_vehicle_by_id(vehicle_id, db_path=db_path)
    bookings = list_bookings_rows(db_path=db_path)
    ranges = [
        {
            "booking_id": b["booking_id"],
            "start_date": b["start_date"],
            "end_date": b["end_date"],
            "status": b["status"],
        }
        for b in bookings
        if b["vehicle_id"] == vehicle_id and b["status"] in ("PENDING", "CONFIRMED")
    ]
    ranges.sort(key=lambda item: item["start_date"])
    return ranges


def create_vehicle(
    payload: VehicleCreate,
    current_user: Optional[Dict[str, Any]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Create a new vehicle listing with role and ownership validation."""
    data = payload.model_dump()

    if current_user is not None:
        if current_user["role"] not in ("owner", "admin"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "HOST_ROLE_REQUIRED",
                    "message": "Only vehicle owners or admins can list vehicles. Upgrade your account to Host first.",
                },
            )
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
                    "message": "Please log in as an owner or provide owner_id.",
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
    return insert_vehicle_row(data, db_path=db_path)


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
# Booking Services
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

    # Rule 3: Server-Side Pricing Calculation
    rental_days = (payload.end_date - payload.start_date).days
    total_price_chf = round(rental_days * float(vehicle["daily_rate_chf"]), 2)

    new_booking: Dict[str, Any] = {
        "vehicle_id": payload.vehicle_id,
        "renter_id": resolved_renter_id,
        "start_date": payload.start_date.isoformat(),
        "end_date": payload.end_date.isoformat(),
        "rental_days": rental_days,
        "total_price_chf": total_price_chf,
        "status": "PENDING",
        "notes": payload.notes,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return insert_booking_row(new_booking, db_path=db_path)


def list_bookings(
    renter_id: Optional[int] = None,
    vehicle_id: Optional[int] = None,
    owner_id: Optional[int] = None,
    status_filter: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> List[Dict[str, Any]]:
    """List bookings with optional filters for renter_id, vehicle_id, owner_id, or status."""
    bookings = list_bookings_rows(db_path=db_path)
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
        results.append(b)
    return results


def get_booking_by_id(booking_id: int, db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Retrieve a single booking by ID or raise 404."""
    booking = get_booking_row(booking_id, db_path=db_path)
    if booking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "BOOKING_NOT_FOUND", "message": f"Booking {booking_id} was not found."},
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

    updated = update_booking_status_row(booking_id, target_status, db_path=db_path)
    assert updated is not None
    return updated


# ---------------------------------------------------------------------------
# Admin Services
# ---------------------------------------------------------------------------


def get_admin_stats(db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Compute platform-wide KPIs for the Admin Dashboard."""
    users = list_users_with_stats(db_path=db_path)
    vehicles = list_vehicles_rows(db_path=db_path)
    bookings = list_bookings_rows(db_path=db_path)

    users_by_role = {"renter": 0, "owner": 0, "admin": 0}
    for u in users:
        role = u["role"]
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
