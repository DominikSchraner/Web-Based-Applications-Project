"""FastAPI entrypoint and REST routes for EasyDrive (Milestone 2)."""

from datetime import date
from typing import List, Optional
from fastapi import FastAPI, Query, status

from app.models import (
    Booking,
    BookingCreate,
    BookingStatusUpdate,
    Vehicle,
    VehicleCreate,
    VehicleUpdate,
)
from app import services
from app.storage import reset_store

app = FastAPI(
    title="EasyDrive — Peer-to-Peer Vehicle Rental API",
    description=(
        "REST API for EasyDrive (Web-based Applications HS26 — Milestone 2). "
        "Supports vehicle discovery, fleet management, and conflict-checked vehicle bookings."
    ),
    version="1.0.0",
)


@app.get("/", tags=["Health"])
def health_check() -> dict:
    """Root health endpoint returning service status and documentation links."""
    return {
        "service": "EasyDrive API",
        "version": "1.0.0",
        "status": "ok",
        "docs": "/docs",
        "openapi": "/openapi.json",
    }


@app.get("/api/v1/vehicles", response_model=List[Vehicle], tags=["Vehicles"])
def get_vehicles(
    location: Optional[str] = Query(default=None, description="Filter by city (e.g., Basel, Zurich)"),
    start_date: Optional[date] = Query(default=None, description="Desired start date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(default=None, description="Desired end date (YYYY-MM-DD)"),
    include_inactive: bool = Query(default=False, description="Include deactivated listings"),
) -> List[dict]:
    """List available vehicles with optional location and date-range availability filtering."""
    return services.list_available_vehicles(
        location=location,
        start_date=start_date,
        end_date=end_date,
        include_inactive=include_inactive,
    )


@app.get("/api/v1/vehicles/{vehicle_id}", response_model=Vehicle, tags=["Vehicles"])
def get_vehicle(vehicle_id: int) -> dict:
    """Retrieve full specifications for a single vehicle by ID."""
    return services.get_vehicle_by_id(vehicle_id)


@app.post(
    "/api/v1/vehicles",
    response_model=Vehicle,
    status_code=status.HTTP_201_CREATED,
    tags=["Vehicles"],
)
def create_vehicle_endpoint(payload: VehicleCreate) -> dict:
    """Create a new vehicle listing for an owner."""
    return services.create_vehicle(payload)


@app.put("/api/v1/vehicles/{vehicle_id}", response_model=Vehicle, tags=["Vehicles"])
def update_vehicle_endpoint(vehicle_id: int, payload: VehicleUpdate) -> dict:
    """Update a vehicle's daily rate, location, or active status."""
    return services.update_vehicle(vehicle_id, payload)


@app.delete("/api/v1/vehicles/{vehicle_id}", tags=["Vehicles"])
def delete_vehicle_endpoint(vehicle_id: int) -> dict:
    """Remove a vehicle listing if no PENDING or CONFIRMED bookings exist."""
    return services.delete_vehicle(vehicle_id)


@app.post(
    "/api/v1/bookings",
    response_model=Booking,
    status_code=status.HTTP_201_CREATED,
    tags=["Bookings"],
)
def create_booking_endpoint(payload: BookingCreate) -> dict:
    """Create a new booking after validating date ranges, conflicts, and server-side price."""
    return services.create_booking(payload)


@app.get("/api/v1/bookings", response_model=List[Booking], tags=["Bookings"])
def get_bookings(
    renter_id: Optional[int] = Query(default=None, description="Filter by renter user_id"),
    vehicle_id: Optional[int] = Query(default=None, description="Filter by vehicle_id"),
    status_filter: Optional[str] = Query(
        default=None, alias="status", description="Filter by status (PENDING, CONFIRMED, CANCELLED)"
    ),
) -> List[dict]:
    """List bookings filtered by renter, vehicle, or status."""
    return services.list_bookings(
        renter_id=renter_id, vehicle_id=vehicle_id, status_filter=status_filter
    )


@app.get("/api/v1/bookings/{booking_id}", response_model=Booking, tags=["Bookings"])
def get_booking(booking_id: int) -> dict:
    """Inspect a specific booking by ID."""
    return services.get_booking_by_id(booking_id)


@app.patch("/api/v1/bookings/{booking_id}", response_model=Booking, tags=["Bookings"])
def update_booking_status_endpoint(booking_id: int, payload: BookingStatusUpdate) -> dict:
    """Approve (CONFIRMED) or cancel (CANCELLED) a booking."""
    return services.update_booking_status(booking_id, payload)


@app.post("/api/v1/reset", tags=["Development"])
def reset_demo_data() -> dict:
    """Reset `data/store.json` back to the clean initial sample dataset for repeatable testing."""
    state = reset_store()
    return {
        "status": "reset",
        "vehicles_count": len(state["vehicles"]),
        "bookings_count": len(state["bookings"]),
    }
