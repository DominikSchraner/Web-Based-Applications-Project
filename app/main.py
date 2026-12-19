"""FastAPI entrypoint, authentication dependencies, REST routes, and static UI serving for EasyDrive."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.auth import SESSION_COOKIE_NAME, SESSION_TTL_DAYS
from app.models import (
    AdminStats,
    AdminUserUpdate,
    AdminUserView,
    AuthResponse,
    BlockedDate,
    BlockedDateCreate,
    BookedRange,
    Booking,
    BookingCreate,
    BookingHandoverResponse,
    BookingStatusUpdate,
    HandoverProtocol,
    HandoverUpdate,
    LoginRequest,
    Message,
    MessageCreate,
    Notification,
    ProfileUpdate,
    RegisterRequest,
    Review,
    ReviewCreate,
    User,
    Vehicle,
    VehicleCreate,
    VehicleUpdate,
)
from app import services
from app.storage import get_db_backend_name, init_db, reset_store

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="EasyDrive — Peer-to-Peer Vehicle Rental API & Web App",
    description=(
        "Full-stack web application and REST API for EasyDrive. Supports unified user accounts "
        "(every registered user can both rent and list vehicles), optional profile driver's license "
        "with checkout fallback, mock credit card checkout, 1-on-1 booking chat, web-based in-person "
        "handover protocol with photo uploads, and a protected Admin Dashboard backed by SQLite."
    ),
    version="2.1.0",
)

# Ensure SQLite schema and demo seed data exist on startup
init_db()

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# Authentication Dependencies
# ---------------------------------------------------------------------------


def _extract_token(request: Request) -> Optional[str]:
    """Extract session token from Authorization Bearer header or HttpOnly session cookie."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token.strip()
    return None


def get_optional_user(request: Request) -> Optional[Dict[str, Any]]:
    """Resolve authenticated user if a valid token/cookie is present; otherwise return None."""
    token = _extract_token(request)
    return services.resolve_user_from_token(token)


def get_current_user(request: Request) -> Dict[str, Any]:
    """Require an authenticated, active user (401 if missing/invalid)."""
    user = get_optional_user(request)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "AUTHENTICATION_REQUIRED",
                "message": "Authentication is required. Please log in to continue.",
            },
        )
    return user


def require_admin(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Require an authenticated administrator (403 Forbidden for non-admin roles)."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "ADMIN_REQUIRED",
                "message": "Administrator privileges are required to access this resource.",
            },
        )
    return current_user


def _is_https_request(request: Request) -> bool:
    """Detect HTTPS directly or behind a TLS-terminating reverse proxy (e.g., Render)."""
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or forwarded_proto == "https"


def _set_session_cookie(response: Response, token: str, request: Request) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=_is_https_request(request),
        samesite="lax",
        max_age=SESSION_TTL_DAYS * 24 * 60 * 60,
        path="/",
    )


# ---------------------------------------------------------------------------
# Frontend & Health Routes
# ---------------------------------------------------------------------------


@app.get("/", include_in_schema=False)
def serve_frontend() -> Any:
    """Serve the EasyDrive web application (`app/static/index.html`)."""
    index_path = STATIC_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {
        "service": "EasyDrive API",
        "version": "2.1.0",
        "status": "ok",
        "docs": "/docs",
        "openapi": "/openapi.json",
    }


@app.get("/api/v1/health", tags=["Health"])
def health_check() -> dict:
    """Health endpoint returning service status and documentation links."""
    backend = get_db_backend_name()
    return {
        "service": "EasyDrive API",
        "version": "2.1.0",
        "database": backend,
        "storage": backend,
        "status": "ok",
        "docs": "/docs",
        "openapi": "/openapi.json",
    }


@app.get("/api/v1/users", response_model=List[User], tags=["Users"])
def get_users() -> List[dict]:
    """List public unified user profiles for demo switching."""
    return services.list_users()


# ---------------------------------------------------------------------------
# Authentication & Profile Routes
# ---------------------------------------------------------------------------


@app.post(
    "/api/v1/auth/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Auth"],
)
def register_endpoint(payload: RegisterRequest, request: Request, response: Response) -> dict:
    """Register a unified user account (can both rent cars and list own vehicles)."""
    result = services.register_user(payload)
    _set_session_cookie(response, result["access_token"], request)
    return result


@app.post("/api/v1/auth/login", response_model=AuthResponse, tags=["Auth"])
def login_endpoint(payload: LoginRequest, request: Request, response: Response) -> dict:
    """Authenticate an existing account with email & password and issue a session token + cookie."""
    result = services.login_user(payload)
    _set_session_cookie(response, result["access_token"], request)
    return result


@app.post("/api/v1/auth/logout", tags=["Auth"])
def logout_endpoint(request: Request, response: Response) -> dict:
    """Log out the current session and clear the session cookie."""
    token = _extract_token(request)
    result = services.logout_session(token)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return result


@app.get("/api/v1/auth/me", response_model=User, tags=["Auth"])
def me_endpoint(current_user: Dict[str, Any] = Depends(get_current_user)) -> dict:
    """Return the currently authenticated user profile including optional driver's license data."""
    return current_user


@app.patch("/api/v1/auth/me", response_model=User, tags=["Auth"])
def update_profile_endpoint(
    payload: ProfileUpdate,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> dict:
    """Update authenticated user's profile name and optional driver's license details."""
    return services.update_my_profile(current_user, payload)


@app.post("/api/v1/auth/become-host", response_model=User, tags=["Auth"])
def become_host_endpoint(current_user: Dict[str, Any] = Depends(get_current_user)) -> dict:
    """Backwards-compatible endpoint: unified user accounts already have full hosting access."""
    return services.upgrade_to_host(current_user)


# ---------------------------------------------------------------------------
# Vehicle Routes
# ---------------------------------------------------------------------------


@app.get("/api/v1/vehicles", response_model=List[Vehicle], tags=["Vehicles"])
def get_vehicles(
    location: Optional[str] = Query(default=None, description="Filter by any Swiss city or town (e.g., Basel, Zurich, Bern, Geneva, Lucerne, Lugano, Lausanne)"),
    start_date: Optional[date] = Query(default=None, description="Desired start date (YYYY-MM-DD)"),
    end_date: Optional[date] = Query(default=None, description="Desired end date (YYYY-MM-DD)"),
    car_type: Optional[str] = Query(default=None, description="Filter by category (Electric, SUV, Convertible, Combi, Sports)"),
    include_inactive: bool = Query(default=False, description="Include deactivated listings"),
    category: Optional[str] = Query(
        default=None, description="Filter by category (compact, sedan, wagon, suv, van, luxury)"
    ),
    transmission: Optional[str] = Query(default=None, description="Filter by transmission (automatic, manual)"),
    fuel_type: Optional[str] = Query(
        default=None, description="Filter by fuel type (electric, hybrid, petrol, diesel)"
    ),
    min_seats: Optional[int] = Query(default=None, ge=1, le=9, description="Minimum number of seats"),
    min_daily_rate: Optional[float] = Query(default=None, ge=0, description="Minimum daily rate in CHF"),
    max_daily_rate: Optional[float] = Query(default=None, gt=0, description="Maximum daily rate in CHF"),
    owner_id: Optional[int] = Query(default=None, description="Filter by vehicle owner_id"),
    q: Optional[str] = Query(default=None, description="Free-text search across make, model, city, specs"),
    near_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0, description="Latitude for nearest-car proximity search"),
    near_lng: Optional[float] = Query(default=None, ge=-180.0, le=180.0, description="Longitude for nearest-car proximity search"),
    radius_km: Optional[float] = Query(default=None, gt=0, description="Optional preferred radius in km (falls back to nearest cars if none inside radius)"),
) -> List[dict]:
    """List available vehicles with optional city, proximity (Haversine distance), date-range, category, price, and specification filters."""
    return services.list_available_vehicles(
        location=location,
        start_date=start_date,
        end_date=end_date,
        car_type=car_type,
        include_inactive=include_inactive,
        category=category,
        transmission=transmission,
        fuel_type=fuel_type,
        min_seats=min_seats,
        min_daily_rate=min_daily_rate,
        max_daily_rate=max_daily_rate,
        owner_id=owner_id,
        q=q,
        near_lat=near_lat,
        near_lng=near_lng,
        radius_km=radius_km,
    )


@app.get("/api/v1/vehicles/{vehicle_id}", response_model=Vehicle, tags=["Vehicles"])
def get_vehicle(vehicle_id: int) -> dict:
    """Retrieve full specifications for a single vehicle by ID."""
    return services.get_vehicle_by_id(vehicle_id)


@app.get(
    "/api/v1/vehicles/{vehicle_id}/availability",
    response_model=List[BookedRange],
    tags=["Vehicles"],
)
def get_vehicle_availability_endpoint(vehicle_id: int) -> List[dict]:
    """Return active (PENDING/CONFIRMED) bookings and host-blocked dates for a vehicle."""
    return services.get_vehicle_availability(vehicle_id)


@app.post(
    "/api/v1/vehicles/{vehicle_id}/blocked-dates",
    response_model=BlockedDate,
    status_code=status.HTTP_201_CREATED,
    tags=["Vehicles"],
)
def add_vehicle_blocked_date_endpoint(
    vehicle_id: int,
    payload: BlockedDateCreate,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> dict:
    """Allow the vehicle owner (or admin) to block personal unavailability dates."""
    return services.add_vehicle_blocked_date(vehicle_id, payload, current_user=current_user)


@app.delete("/api/v1/vehicles/{vehicle_id}/blocked-dates/{block_id}", tags=["Vehicles"])
def delete_vehicle_blocked_date_endpoint(
    vehicle_id: int,
    block_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> dict:
    """Remove a host-blocked unavailability range from a vehicle."""
    return services.remove_vehicle_blocked_date(vehicle_id, block_id, current_user=current_user)


@app.get(
    "/api/v1/vehicles/{vehicle_id}/reviews",
    response_model=List[Review],
    tags=["Reviews"],
)
def get_vehicle_reviews_endpoint(vehicle_id: int) -> List[dict]:
    """Return all post-trip renter reviews for a vehicle."""
    return services.list_vehicle_reviews(vehicle_id)


@app.post(
    "/api/v1/vehicles",
    response_model=Vehicle,
    status_code=status.HTTP_201_CREATED,
    tags=["Vehicles"],
)
def create_vehicle_endpoint(
    payload: VehicleCreate,
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
) -> dict:
    """Create a new vehicle listing for any authenticated unified user."""
    return services.create_vehicle(payload, current_user=current_user)


@app.put("/api/v1/vehicles/{vehicle_id}", response_model=Vehicle, tags=["Vehicles"])
def update_vehicle_endpoint(
    vehicle_id: int,
    payload: VehicleUpdate,
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
) -> dict:
    """Update a vehicle's daily rate, location, specifications, or active status."""
    return services.update_vehicle(vehicle_id, payload, current_user=current_user)


@app.delete("/api/v1/vehicles/{vehicle_id}", tags=["Vehicles"])
def delete_vehicle_endpoint(
    vehicle_id: int,
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
) -> dict:
    """Remove a vehicle listing if no PENDING or CONFIRMED bookings exist (Rule 5)."""
    return services.delete_vehicle(vehicle_id, current_user=current_user)


# ---------------------------------------------------------------------------
# Booking, Mock Checkout, 1-on-1 Chat & Handover Protocol Routes
# ---------------------------------------------------------------------------


@app.post(
    "/api/v1/bookings",
    response_model=Booking,
    status_code=status.HTTP_201_CREATED,
    tags=["Bookings"],
)
def create_booking_endpoint(
    payload: BookingCreate,
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
) -> dict:
    """Create a booking with date/conflict checks, driver's license check, and mock payment persistence."""
    return services.create_booking(payload, current_user=current_user)


@app.get("/api/v1/bookings", response_model=List[Booking], tags=["Bookings"])
def get_bookings(
    renter_id: Optional[int] = Query(default=None, description="Filter by renter user_id"),
    vehicle_id: Optional[int] = Query(default=None, description="Filter by vehicle_id"),
    owner_id: Optional[int] = Query(default=None, description="Filter by vehicle owner user_id"),
    status_filter: Optional[str] = Query(
        default=None,
        alias="status",
        description="Filter by status (PENDING, CONFIRMED, CANCELLED, COMPLETED)",
    ),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
) -> List[dict]:
    """List bookings filtered by renter, vehicle, owner, or status (with unread chat counts)."""
    return services.list_bookings(
        renter_id=renter_id,
        vehicle_id=vehicle_id,
        owner_id=owner_id,
        status_filter=status_filter,
        viewer_user_id=current_user["user_id"] if current_user else None,
    )


@app.get("/api/v1/bookings/{booking_id}", response_model=Booking, tags=["Bookings"])
def get_booking(
    booking_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> dict:
    """Inspect a specific booking by ID (restricted to renter, vehicle owner, or admin — OWASP API1)."""
    return services.get_booking_by_id(booking_id, current_user=current_user)


@app.patch("/api/v1/bookings/{booking_id}", response_model=Booking, tags=["Bookings"])
def update_booking_status_endpoint(
    booking_id: int,
    payload: BookingStatusUpdate,
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
) -> dict:
    """Approve (CONFIRMED), cancel (CANCELLED with 24h refund policy), or complete (COMPLETED) a booking."""
    return services.update_booking_status(booking_id, payload, current_user=current_user)


@app.post(
    "/api/v1/bookings/{booking_id}/review",
    response_model=Review,
    status_code=status.HTTP_201_CREATED,
    tags=["Reviews"],
)
def create_booking_review_endpoint(
    booking_id: int,
    payload: ReviewCreate,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> dict:
    """Submit a 1–5 star post-trip review for a COMPLETED booking."""
    return services.create_booking_review(booking_id, payload, current_user=current_user)


@app.get(
    "/api/v1/notifications",
    response_model=List[Notification],
    tags=["Notifications"],
)
def get_notifications_endpoint(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[dict]:
    """Return in-app notifications for the authenticated user."""
    return services.list_user_notifications(current_user)


@app.post("/api/v1/notifications/{notification_id}/read", tags=["Notifications"])
def mark_notification_read_endpoint(
    notification_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> dict:
    return services.mark_user_notification_read(notification_id, current_user)


@app.post("/api/v1/notifications/read-all", tags=["Notifications"])
def mark_all_notifications_read_endpoint(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> dict:
    return services.mark_all_user_notifications_read(current_user)


@app.get("/api/v1/bookings/{booking_id}/messages", response_model=List[Message], tags=["Chat"])
def get_booking_messages_endpoint(
    booking_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[dict]:
    """Retrieve 1-on-1 text chat messages between renter and host for a booking."""
    return services.list_booking_messages(booking_id, current_user=current_user)


@app.post(
    "/api/v1/bookings/{booking_id}/messages",
    response_model=Message,
    status_code=status.HTTP_201_CREATED,
    tags=["Chat"],
)
def post_booking_message_endpoint(
    booking_id: int,
    payload: MessageCreate,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> dict:
    """Send a 1-on-1 text chat message on a requested or confirmed booking (no push notifications)."""
    return services.create_booking_message(booking_id, payload, current_user=current_user)


@app.get(
    "/api/v1/bookings/{booking_id}/handover",
    response_model=BookingHandoverResponse,
    tags=["Handover"],
)
def get_booking_handover_endpoint(
    booking_id: int,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> dict:
    """Retrieve in-person check-in and check-out handover protocol forms for a booking."""
    return services.get_booking_handover(booking_id, current_user=current_user)


@app.put(
    "/api/v1/bookings/{booking_id}/handover/{phase}",
    response_model=HandoverProtocol,
    tags=["Handover"],
)
def update_booking_handover_endpoint(
    booking_id: int,
    phase: str,
    payload: HandoverUpdate,
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> dict:
    """Save mileage, condition notes, check-in/check-out photos, license check, and confirm handover."""
    return services.update_booking_handover(booking_id, phase, payload, current_user=current_user)


# ---------------------------------------------------------------------------
# Admin Routes (Strictly role == "admin")
# ---------------------------------------------------------------------------


@app.get("/api/v1/admin/stats", response_model=AdminStats, tags=["Admin"])
def admin_stats_endpoint(_admin: Dict[str, Any] = Depends(require_admin)) -> dict:
    """Return platform-wide KPIs (users, vehicles, bookings by status, CHF volume & revenue)."""
    return services.get_admin_stats()


@app.get("/api/v1/admin/users", response_model=List[AdminUserView], tags=["Admin"])
def admin_users_endpoint(_admin: Dict[str, Any] = Depends(require_admin)) -> List[dict]:
    """List all users with their vehicle and booking counts."""
    return services.admin_list_users()


@app.patch("/api/v1/admin/users/{user_id}", response_model=User, tags=["Admin"])
def admin_update_user_endpoint(
    user_id: int,
    payload: AdminUserUpdate,
    admin_user: Dict[str, Any] = Depends(require_admin),
) -> dict:
    """Update a user's role or active status."""
    return services.admin_update_user(user_id, payload, admin_user=admin_user)


@app.get("/api/v1/admin/vehicles", response_model=List[Vehicle], tags=["Admin"])
def admin_vehicles_endpoint(_admin: Dict[str, Any] = Depends(require_admin)) -> List[dict]:
    """List all vehicles platform-wide including inactive listings."""
    return services.list_available_vehicles(include_inactive=True)


@app.patch("/api/v1/admin/vehicles/{vehicle_id}", response_model=Vehicle, tags=["Admin"])
def admin_update_vehicle_endpoint(
    vehicle_id: int,
    payload: VehicleUpdate,
    admin_user: Dict[str, Any] = Depends(require_admin),
) -> dict:
    """Toggle active status or update any vehicle platform-wide."""
    return services.update_vehicle(vehicle_id, payload, current_user=admin_user)


@app.delete("/api/v1/admin/vehicles/{vehicle_id}", tags=["Admin"])
def admin_delete_vehicle_endpoint(
    vehicle_id: int,
    admin_user: Dict[str, Any] = Depends(require_admin),
) -> dict:
    """Delete a vehicle platform-wide (still respects Rule 5 active booking protection)."""
    return services.delete_vehicle(vehicle_id, current_user=admin_user)


@app.get("/api/v1/admin/bookings", response_model=List[Booking], tags=["Admin"])
def admin_bookings_endpoint(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    _admin: Dict[str, Any] = Depends(require_admin),
) -> List[dict]:
    """List all bookings across all users with optional status filtering."""
    return services.list_bookings(status_filter=status_filter)


@app.patch("/api/v1/admin/bookings/{booking_id}", response_model=Booking, tags=["Admin"])
def admin_update_booking_endpoint(
    booking_id: int,
    payload: BookingStatusUpdate,
    admin_user: Dict[str, Any] = Depends(require_admin),
) -> dict:
    """Update any booking's status as an administrator."""
    return services.update_booking_status(booking_id, payload, current_user=admin_user)


# ---------------------------------------------------------------------------
# Development / Reset Route
# ---------------------------------------------------------------------------


@app.post("/api/v1/reset", tags=["Development"])
def reset_demo_data() -> dict:
    """Reset `data/easydrive.db` back to the clean initial seed dataset (including Admin & demo accounts)."""
    state = reset_store()
    return {
        "status": "reset",
        "database": "data/easydrive.db",
        "users_count": len(state["users"]),
        "vehicles_count": len(state["vehicles"]),
        "bookings_count": len(state["bookings"]),
    }
