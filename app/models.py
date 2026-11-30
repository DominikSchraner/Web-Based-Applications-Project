"""Pydantic domain schemas and input validation for EasyDrive."""

from datetime import date
from typing import Dict, Literal, Optional
from pydantic import BaseModel, Field, model_validator


RoleType = Literal["renter", "owner", "admin"]
SelfRegisterRole = Literal["renter", "owner"]
TransmissionType = Literal["automatic", "manual"]
FuelType = Literal["electric", "hybrid", "petrol", "diesel"]
BookingStatus = Literal["PENDING", "CONFIRMED", "CANCELLED", "COMPLETED"]


# ---------------------------------------------------------------------------
# User & Auth Models
# ---------------------------------------------------------------------------


class User(BaseModel):
    user_id: int
    name: str
    email: str
    role: RoleType
    is_active: bool = True
    created_at: Optional[str] = None


class AdminUserView(User):
    vehicles_count: int = 0
    bookings_count: int = 0


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, examples=["Sophie Brunner"])
    email: str = Field(..., min_length=5, max_length=120, examples=["sophie.brunner@example.ch"])
    password: str = Field(..., min_length=6, max_length=128, examples=["securepass123"])
    role: SelfRegisterRole = Field(default="renter", description="Initial account role: renter or owner")

    @model_validator(mode="after")
    def validate_email_format(self) -> "RegisterRequest":
        cleaned = self.email.strip()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Please enter a valid email address.")
        self.email = cleaned.lower()
        return self


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=120, examples=["anna.keller@example.ch"])
    password: str = Field(..., min_length=1, max_length=128, examples=["renter123"])


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: User


class AdminUserUpdate(BaseModel):
    role: Optional[RoleType] = None
    is_active: Optional[bool] = None
    name: Optional[str] = Field(default=None, min_length=2, max_length=100)


# ---------------------------------------------------------------------------
# Vehicle Models
# ---------------------------------------------------------------------------


class VehicleBase(BaseModel):
    owner_id: Optional[int] = Field(default=None, description="ID of the vehicle owner (User.user_id)")
    make: str = Field(..., min_length=1, max_length=60, examples=["VW"])
    model: str = Field(..., min_length=1, max_length=80, examples=["ID.3 Pro"])
    year: int = Field(..., ge=1990, le=2030, examples=[2024])
    license_plate: str = Field(..., min_length=3, max_length=20, examples=["BS-48291"])
    location: str = Field(..., min_length=2, max_length=80, examples=["Basel"])
    category: str = Field(
        default="Compact",
        min_length=2,
        max_length=40,
        description="Vehicle category (e.g., Electric, SUV, Convertible, Combi, Sports, Compact)",
    )
    transmission: TransmissionType = "automatic"
    fuel_type: FuelType = "electric"
    seats: int = Field(default=5, ge=1, le=9)
    daily_rate_chf: float = Field(..., gt=0, description="Daily rental rate in CHF (must be > 0)")
    is_active: bool = True
    rating: float = Field(default=5.0, ge=1.0, le=5.0)
    image_url: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=600)


class VehicleCreate(VehicleBase):
    pass


class VehicleUpdate(BaseModel):
    make: Optional[str] = Field(default=None, min_length=1, max_length=60)
    model: Optional[str] = Field(default=None, min_length=1, max_length=80)
    year: Optional[int] = Field(default=None, ge=1990, le=2030)
    license_plate: Optional[str] = Field(default=None, min_length=3, max_length=20)
    location: Optional[str] = Field(default=None, min_length=2, max_length=80)
    category: Optional[str] = Field(default=None, min_length=2, max_length=40)
    transmission: Optional[TransmissionType] = None
    fuel_type: Optional[FuelType] = None
    seats: Optional[int] = Field(default=None, ge=1, le=9)
    daily_rate_chf: Optional[float] = Field(default=None, gt=0)
    is_active: Optional[bool] = None
    rating: Optional[float] = Field(default=None, ge=1.0, le=5.0)
    image_url: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=600)


class Vehicle(VehicleBase):
    vehicle_id: int
    owner_id: int
    owner_name: Optional[str] = None
    active_bookings_count: Optional[int] = None


class BookedRange(BaseModel):
    booking_id: int
    start_date: date
    end_date: date
    status: BookingStatus


# ---------------------------------------------------------------------------
# Booking Models
# ---------------------------------------------------------------------------


class BookingCreate(BaseModel):
    vehicle_id: int = Field(..., description="Target vehicle ID to rent")
    renter_id: Optional[int] = Field(
        default=None, description="Renter user ID (auto-filled from authenticated session when omitted)"
    )
    start_date: date = Field(..., description="Start date of rental (YYYY-MM-DD)")
    end_date: date = Field(..., description="End date of rental (YYYY-MM-DD)")
    notes: Optional[str] = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_date_range(self) -> "BookingCreate":
        """Rule 2 (Valid Date Ranges): end_date must be strictly after start_date (min 1 day)."""
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date (minimum rental duration is 1 day).")
        return self


class BookingStatusUpdate(BaseModel):
    status: BookingStatus = Field(
        ..., description="New booking status (CONFIRMED, CANCELLED, or COMPLETED)"
    )


class Booking(BaseModel):
    booking_id: int
    vehicle_id: int
    renter_id: int
    start_date: date
    end_date: date
    rental_days: int
    total_price_chf: float
    status: BookingStatus
    notes: Optional[str] = None
    created_at: str
    vehicle_name: Optional[str] = None
    vehicle_location: Optional[str] = None
    owner_id: Optional[int] = None
    owner_name: Optional[str] = None
    renter_name: Optional[str] = None
    renter_email: Optional[str] = None


# ---------------------------------------------------------------------------
# Admin Analytics Model
# ---------------------------------------------------------------------------


class AdminStats(BaseModel):
    total_users: int
    active_users: int
    users_by_role: Dict[str, int]
    total_vehicles: int
    active_vehicles: int
    inactive_vehicles: int
    total_bookings: int
    bookings_by_status: Dict[str, int]
    confirmed_revenue_chf: float
    total_volume_chf: float
