"""Business logic and domain rule enforcement for EasyDrive (SQLite-backed)."""

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import HTTPException, status

from app.models import BookingCreate, BookingStatusUpdate, VehicleCreate, VehicleUpdate
from app.storage import DEFAULT_STORE_PATH, load_store, save_store


def dates_overlap(start_a: date, end_a: date, start_b: date, end_b: date) -> bool:
    """Return True if two date intervals [start_a, end_a) and [start_b, end_b) overlap."""
    return start_a < end_b and start_b < end_a


def list_users(store_path: Path = DEFAULT_STORE_PATH) -> List[Dict[str, Any]]:
    """Return all registered users from the SQLite database."""
    store = load_store(store_path)
    return store.get("users", [])


def list_available_vehicles(
    location: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    car_type: Optional[str] = None,
    include_inactive: bool = False,
    store_path: Path = DEFAULT_STORE_PATH,
) -> List[Dict[str, Any]]:
    """Filter vehicles by active status, city/location, car_type, and date-range availability."""
    if start_date and end_date and end_date <= start_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "INVALID_DATE_RANGE", "message": "end_date must be after start_date."},
        )

    store = load_store(store_path)
    vehicles = store.get("vehicles", [])
    bookings = store.get("bookings", [])

    results: List[Dict[str, Any]] = []
    for vehicle in vehicles:
        if not include_inactive and not vehicle.get("is_active", True):
            continue
        if location and location.strip():
            loc_query = location.strip().lower()
            if loc_query not in vehicle.get("location", "").lower() and loc_query not in vehicle.get("make", "").lower() and loc_query not in vehicle.get("model", "").lower():
                continue
        if car_type and car_type.strip().lower() not in ("", "any", "all"):
            ct_query = car_type.strip().lower()
            v_cat = str(vehicle.get("category", "")).lower()
            v_fuel = str(vehicle.get("fuel_type", "")).lower()
            if ct_query != v_cat and ct_query != v_fuel:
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


def get_vehicle_by_id(vehicle_id: int, store_path: Path = DEFAULT_STORE_PATH) -> Dict[str, Any]:
    """Retrieve a single vehicle by its ID or raise 404."""
    store = load_store(store_path)
    for vehicle in store.get("vehicles", []):
        if vehicle["vehicle_id"] == vehicle_id:
            return vehicle
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"error": "VEHICLE_NOT_FOUND", "message": f"Vehicle {vehicle_id} was not found."},
    )


def create_vehicle(payload: VehicleCreate, store_path: Path = DEFAULT_STORE_PATH) -> Dict[str, Any]:
    """Create a new vehicle listing for an existing owner in SQLite."""
    store = load_store(store_path)
    vehicles = store.get("vehicles", [])
    next_id = max((v["vehicle_id"] for v in vehicles), default=100) + 1

    new_vehicle = payload.model_dump()
    new_vehicle["vehicle_id"] = next_id
    vehicles.append(new_vehicle)
    store["vehicles"] = vehicles
    save_store(store, store_path)
    return new_vehicle


def update_vehicle(
    vehicle_id: int, payload: VehicleUpdate, store_path: Path = DEFAULT_STORE_PATH
) -> Dict[str, Any]:
    """Update an existing vehicle's mutable fields (rate, location, active status) in SQLite."""
    store = load_store(store_path)
    for vehicle in store.get("vehicles", []):
        if vehicle["vehicle_id"] == vehicle_id:
            updates = payload.model_dump(exclude_unset=True)
            vehicle.update(updates)
            save_store(store, store_path)
            return vehicle
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"error": "VEHICLE_NOT_FOUND", "message": f"Vehicle {vehicle_id} was not found."},
    )


def delete_vehicle(vehicle_id: int, store_path: Path = DEFAULT_STORE_PATH) -> Dict[str, Any]:
    """Rule 5 (Deletion Protection): Reject deletion if vehicle has PENDING or CONFIRMED bookings."""
    store = load_store(store_path)
    vehicles = store.get("vehicles", [])
    bookings = store.get("bookings", [])

    target_idx = next((i for i, v in enumerate(vehicles) if v["vehicle_id"] == vehicle_id), None)
    if target_idx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": "VEHICLE_NOT_FOUND", "message": f"Vehicle {vehicle_id} was not found."},
        )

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

    removed = vehicles.pop(target_idx)
    save_store(store, store_path)
    return {"deleted": True, "vehicle_id": removed["vehicle_id"]}


def create_booking(payload: BookingCreate, store_path: Path = DEFAULT_STORE_PATH) -> Dict[str, Any]:
    """
    Validate and create a new booking in SQLite enforcing:
    - Rule 1: No double-booking for overlapping PENDING or CONFIRMED bookings (409 Conflict)
    - Rule 3: Server-side total_price_chf calculation (rental_days * daily_rate_chf)
    - Rule 4: Self-booking restriction (owner cannot rent their own vehicle)
    """
    store = load_store(store_path)
    vehicles = store.get("vehicles", [])
    bookings = store.get("bookings", [])

    vehicle = next((v for v in vehicles if v["vehicle_id"] == payload.vehicle_id), None)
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
    if vehicle["owner_id"] == payload.renter_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "SELF_BOOKING_NOT_ALLOWED",
                "message": "Vehicle owners cannot create a booking for their own vehicle.",
            },
        )

    # Rule 1: No Double-Booking check against PENDING or CONFIRMED bookings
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

    next_booking_id = max((b["booking_id"] for b in bookings), default=9011)
    if next_booking_id < 9011:
        next_booking_id = 9012
    else:
        next_booking_id += 1

    new_booking: Dict[str, Any] = {
        "booking_id": next_booking_id,
        "vehicle_id": payload.vehicle_id,
        "renter_id": payload.renter_id,
        "start_date": payload.start_date.isoformat(),
        "end_date": payload.end_date.isoformat(),
        "rental_days": rental_days,
        "total_price_chf": total_price_chf,
        "status": "PENDING",
        "notes": payload.notes,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }

    bookings.append(new_booking)
    store["bookings"] = bookings
    save_store(store, store_path)
    return new_booking


def list_bookings(
    renter_id: Optional[int] = None,
    vehicle_id: Optional[int] = None,
    status_filter: Optional[str] = None,
    store_path: Path = DEFAULT_STORE_PATH,
) -> List[Dict[str, Any]]:
    """List bookings with optional filters for renter_id, vehicle_id, or status."""
    store = load_store(store_path)
    bookings = store.get("bookings", [])
    results = []
    for b in bookings:
        if renter_id is not None and b["renter_id"] != renter_id:
            continue
        if vehicle_id is not None and b["vehicle_id"] != vehicle_id:
            continue
        if status_filter is not None and b["status"].upper() != status_filter.upper():
            continue
        results.append(b)
    return results


def get_booking_by_id(booking_id: int, store_path: Path = DEFAULT_STORE_PATH) -> Dict[str, Any]:
    """Retrieve a single booking by ID or raise 404."""
    store = load_store(store_path)
    for booking in store.get("bookings", []):
        if booking["booking_id"] == booking_id:
            return booking
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"error": "BOOKING_NOT_FOUND", "message": f"Booking {booking_id} was not found."},
    )


def update_booking_status(
    booking_id: int, payload: BookingStatusUpdate, store_path: Path = DEFAULT_STORE_PATH
) -> Dict[str, Any]:
    """Approve (CONFIRMED), cancel (CANCELLED), or complete (COMPLETED) an existing booking."""
    store = load_store(store_path)
    bookings = store.get("bookings", [])
    for booking in bookings:
        if booking["booking_id"] == booking_id:
            if booking["status"] == "CANCELLED" and payload.status != "CANCELLED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "error": "INVALID_STATUS_TRANSITION",
                        "message": "A cancelled booking cannot be re-confirmed.",
                    },
                )
            booking["status"] = payload.status
            save_store(store, store_path)
            return booking

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"error": "BOOKING_NOT_FOUND", "message": f"Booking {booking_id} was not found."},
    )
