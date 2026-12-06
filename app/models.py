"""Pydantic domain schemas and input validation for EasyDrive."""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field, model_validator


RoleType = Literal["user", "admin"]
TransmissionType = Literal["automatic", "manual"]
FuelType = Literal["electric", "hybrid", "petrol", "diesel"]
BookingStatus = Literal["PENDING", "CONFIRMED", "CANCELLED", "COMPLETED"]
PaymentStatus = Literal["UNPAID", "PAID"]
HandoverPhase = Literal["CHECK_IN", "CHECK_OUT"]


# ---------------------------------------------------------------------------
# User & Auth Models (Unified Member Accounts + Admin)
# ---------------------------------------------------------------------------


class User(BaseModel):
    user_id: int
    name: str
    email: str
    role: RoleType = "user"
    is_active: bool = True
    drivers_license_number: Optional[str] = None
    drivers_license_image: Optional[str] = None
    has_drivers_license: bool = False
    created_at: Optional[str] = None


class AdminUserView(User):
    vehicles_count: int = 0
    bookings_count: int = 0


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, examples=["Sophie Brunner"])
    email: str = Field(..., min_length=5, max_length=120, examples=["sophie.brunner@example.ch"])
    password: str = Field(..., min_length=6, max_length=128, examples=["securepass123"])
    drivers_license_number: Optional[str] = Field(
        default=None,
        max_length=80,
        description="Optional driver's license number (can also be added later in profile or during checkout)",
    )
    drivers_license_image: Optional[str] = Field(
        default=None,
        description="Optional base64 data URL of driver's license photo",
    )

    @model_validator(mode="after")
    def validate_fields(self) -> "RegisterRequest":
        cleaned = self.email.strip()
        if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
            raise ValueError("Please enter a valid email address.")
        self.email = cleaned.lower()
        if self.drivers_license_number is not None:
            self.drivers_license_number = self.drivers_license_number.strip() or None
        if self.drivers_license_image is not None:
            self.drivers_license_image = self.drivers_license_image.strip() or None
        return self


class ProfileUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    drivers_license_number: Optional[str] = Field(default=None, max_length=80)
    drivers_license_image: Optional[str] = Field(default=None)

    @model_validator(mode="after")
    def normalize_optional_strings(self) -> "ProfileUpdate":
        if self.name is not None:
            cleaned_name = self.name.strip()
            if len(cleaned_name) < 2:
                raise ValueError("Name must be at least 2 characters long.")
            self.name = cleaned_name
        if self.drivers_license_number is not None:
            self.drivers_license_number = self.drivers_license_number.strip() or None
        if self.drivers_license_image is not None:
            self.drivers_license_image = self.drivers_license_image.strip() or None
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
# Booking & Mock Payment Models
# ---------------------------------------------------------------------------


class BookingCreate(BaseModel):
    vehicle_id: int = Field(..., description="Target vehicle ID to rent")
    renter_id: Optional[int] = Field(
        default=None, description="Renter user ID (auto-filled from authenticated session when omitted)"
    )
    start_date: date = Field(..., description="Start date of rental (YYYY-MM-DD)")
    end_date: date = Field(..., description="End date of rental (YYYY-MM-DD)")
    notes: Optional[str] = Field(default=None, max_length=500)
    # Driver's license (required at checkout if not already stored in user profile)
    drivers_license_number: Optional[str] = Field(default=None, max_length=80)
    drivers_license_image: Optional[str] = Field(default=None)
    save_license_to_profile: bool = Field(
        default=False,
        description="If true and a license is provided at checkout, also save it to the user's profile.",
    )
    # Mock payment fields (saved directly to SQLite without real payment processing)
    payment_cardholder: Optional[str] = Field(default=None, max_length=120)
    payment_card_number: Optional[str] = Field(default=None, max_length=60)
    payment_expiry: Optional[str] = Field(default=None, max_length=20)
    payment_cvc: Optional[str] = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def validate_booking_create(self) -> "BookingCreate":
        """Rule 2 (Valid Date Ranges): end_date must be strictly after start_date (min 1 day)."""
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date (minimum rental duration is 1 day).")
        if self.drivers_license_number is not None:
            self.drivers_license_number = self.drivers_license_number.strip() or None
        if self.drivers_license_image is not None:
            self.drivers_license_image = self.drivers_license_image.strip() or None
        for attr in ("payment_cardholder", "payment_card_number", "payment_expiry", "payment_cvc"):
            val = getattr(self, attr)
            if val is not None:
                setattr(self, attr, val.strip() or None)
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
    drivers_license_number: Optional[str] = None
    drivers_license_image: Optional[str] = None
    payment_cardholder: Optional[str] = None
    payment_card_number: Optional[str] = None
    payment_expiry: Optional[str] = None
    payment_cvc: Optional[str] = None
    payment_status: PaymentStatus = "PAID"
    created_at: str
    vehicle_name: Optional[str] = None
    vehicle_location: Optional[str] = None
    owner_id: Optional[int] = None
    owner_name: Optional[str] = None
    renter_name: Optional[str] = None
    renter_email: Optional[str] = None
    messages_count: int = 0
    handover_checkin_confirmed: bool = False
    handover_checkout_confirmed: bool = False


# ---------------------------------------------------------------------------
# 1-on-1 Booking Chat Models
# ---------------------------------------------------------------------------


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=1000, description="Chat message text")

    @model_validator(mode="after")
    def strip_content(self) -> "MessageCreate":
        cleaned = self.content.strip()
        if not cleaned:
            raise ValueError("Message content cannot be empty.")
        self.content = cleaned
        return self


class Message(BaseModel):
    message_id: int
    booking_id: int
    sender_id: int
    sender_name: Optional[str] = None
    sender_party: Optional[str] = None  # "Host", "Renter", or "Admin"
    content: str
    created_at: str


# ---------------------------------------------------------------------------
# Manual In-Person Handover Protocol Models
# ---------------------------------------------------------------------------


class HandoverPhotoInput(BaseModel):
    label: str = Field(default="Condition photo", max_length=120)
    image_data: str = Field(..., min_length=10, description="Base64 data URL or image URL")


class HandoverPhoto(BaseModel):
    photo_id: str
    label: str
    image_data: str
    uploaded_by_id: int
    uploaded_by_name: str
    uploaded_by_party: str
    created_at: str


class HandoverUpdate(BaseModel):
    mileage_km: Optional[int] = Field(default=None, ge=0, le=2_000_000)
    condition_notes: Optional[str] = Field(default=None, max_length=1000)
    license_checked_by_host: Optional[bool] = None
    new_photos: List[HandoverPhotoInput] = Field(default_factory=list)
    confirm: bool = Field(
        default=False,
        description="Set true when the current party (renter or host) clicks Confirm Handover.",
    )


class HandoverProtocol(BaseModel):
    booking_id: int
    phase: HandoverPhase
    mileage_km: Optional[int] = None
    condition_notes: Optional[str] = None
    license_checked_by_host: bool = False
    photos: List[HandoverPhoto] = Field(default_factory=list)
    renter_confirmed: bool = False
    renter_confirmed_at: Optional[str] = None
    host_confirmed: bool = False
    host_confirmed_at: Optional[str] = None
    both_confirmed: bool = False
    updated_at: Optional[str] = None


class BookingHandoverResponse(BaseModel):
    booking_id: int
    booking_status: BookingStatus
    vehicle_name: Optional[str] = None
    renter_id: int
    renter_name: Optional[str] = None
    owner_id: Optional[int] = None
    owner_name: Optional[str] = None
    renter_drivers_license_number: Optional[str] = None
    renter_drivers_license_image: Optional[str] = None
    check_in: HandoverProtocol
    check_out: HandoverProtocol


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
