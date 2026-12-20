"""Pydantic domain schemas and input validation for EasyDrive."""

from __future__ import annotations

from datetime import date
import re
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field, model_validator


RoleType = Literal["user", "admin"]
TransmissionType = Literal["automatic", "manual"]
FuelType = Literal["electric", "hybrid", "petrol", "diesel"]
BookingStatus = Literal["PENDING", "CONFIRMED", "CANCELLED", "COMPLETED"]
PaymentStatus = Literal["UNPAID", "PAID", "REFUNDED", "PARTIAL_REFUND"]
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
    is_host: bool = False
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
    pickup_address: Optional[str] = Field(default=None, max_length=160, examples=["Centralbahnplatz 1, 4051 Basel"])
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0, description="Vehicle pickup latitude")
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0, description="Vehicle pickup longitude")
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
    image_url: Optional[str] = Field(default=None, max_length=2_500_000)
    photos: List[str] = Field(default_factory=list, description="Gallery of vehicle photo URLs or data URLs")
    description: Optional[str] = Field(default=None, max_length=600)


class VehicleCreate(VehicleBase):
    pass


class VehicleUpdate(BaseModel):
    make: Optional[str] = Field(default=None, min_length=1, max_length=60)
    model: Optional[str] = Field(default=None, min_length=1, max_length=80)
    year: Optional[int] = Field(default=None, ge=1990, le=2030)
    license_plate: Optional[str] = Field(default=None, min_length=3, max_length=20)
    location: Optional[str] = Field(default=None, min_length=2, max_length=80)
    pickup_address: Optional[str] = Field(default=None, max_length=160)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)
    category: Optional[str] = Field(default=None, min_length=2, max_length=40)
    transmission: Optional[TransmissionType] = None
    fuel_type: Optional[FuelType] = None
    seats: Optional[int] = Field(default=None, ge=1, le=9)
    daily_rate_chf: Optional[float] = Field(default=None, gt=0)
    is_active: Optional[bool] = None
    rating: Optional[float] = Field(default=None, ge=1.0, le=5.0)
    image_url: Optional[str] = Field(default=None, max_length=2_500_000)
    photos: Optional[List[str]] = None
    description: Optional[str] = Field(default=None, max_length=600)


class Vehicle(VehicleBase):
    vehicle_id: int
    owner_id: int
    owner_name: Optional[str] = None
    active_bookings_count: Optional[int] = None
    reviews_count: int = 0
    distance_km: Optional[float] = None


class BookedRange(BaseModel):
    booking_id: Optional[int] = None
    block_id: Optional[int] = None
    start_date: date
    end_date: date
    status: str
    reason: Optional[str] = None


class BlockedDateCreate(BaseModel):
    start_date: date = Field(..., description="First blocked day (YYYY-MM-DD)")
    end_date: date = Field(..., description="End of blocked range (YYYY-MM-DD)")
    reason: Optional[str] = Field(default="Host unavailable", max_length=160)

    @model_validator(mode="after")
    def validate_block_range(self) -> "BlockedDateCreate":
        today = date.today()
        if self.start_date < today:
            raise ValueError(
                f"start_date cannot be in the past (earliest allowed date is {today.isoformat()})."
            )
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date.")
        return self


class BlockedDate(BaseModel):
    block_id: int
    vehicle_id: int
    start_date: date
    end_date: date
    reason: Optional[str] = None
    created_at: str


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
        """Rule 2 (Valid Date Ranges) & Payment Field Validation:
        - start_date cannot be in the past
        - end_date must be strictly after start_date (min 1 day)
        - payment_card_number, payment_expiry, and payment_cvc must be numeric in valid formats
        """
        today = date.today()
        if self.start_date < today:
            raise ValueError(
                f"Pick-up date cannot be in the past (earliest allowed date is {today.isoformat()})."
            )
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

        if self.payment_card_number is not None:
            if not re.fullmatch(r"[\d\s-]+", self.payment_card_number):
                raise ValueError("Card number must contain digits only.")
            digits_only = re.sub(r"\D", "", self.payment_card_number)
            if not (13 <= len(digits_only) <= 19):
                raise ValueError("Card number must contain between 13 and 19 digits.")

        if self.payment_expiry is not None:
            match = re.fullmatch(r"(0[1-9]|1[0-2])/(\d{2})", self.payment_expiry)
            if not match:
                raise ValueError("Card expiry must be numeric in MM/YY format (e.g., 12/28).")
            exp_month = int(match.group(1))
            exp_year = 2000 + int(match.group(2))
            if (exp_year, exp_month) < (today.year, today.month):
                raise ValueError("Card expiry date cannot be in the past.")

        if self.payment_cvc is not None:
            if not re.fullmatch(r"\d{3,4}", self.payment_cvc):
                raise ValueError("CVC must be 3 or 4 digits only.")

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
    refund_amount_chf: float = 0.0
    cancellation_policy_applied: Optional[str] = None
    cancelled_at: Optional[str] = None
    created_at: str
    vehicle_name: Optional[str] = None
    vehicle_location: Optional[str] = None
    owner_id: Optional[int] = None
    owner_name: Optional[str] = None
    renter_name: Optional[str] = None
    renter_email: Optional[str] = None
    messages_count: int = 0
    unread_messages_count: int = 0
    has_review: bool = False
    handover_checkin_confirmed: bool = False
    handover_checkout_confirmed: bool = False
    handover_checkin_renter_confirmed: bool = False
    handover_checkin_host_confirmed: bool = False
    handover_checkout_renter_confirmed: bool = False
    handover_checkout_host_confirmed: bool = False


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
    total_volume_chf: float = 0.0


# ---------------------------------------------------------------------------
# Post-Trip Reviews & Ratings Models
# ---------------------------------------------------------------------------


class ReviewCreate(BaseModel):
    rating: int = Field(..., ge=1, le=5, description="Star rating from 1 to 5")
    comment: Optional[str] = Field(default=None, max_length=800)


class Review(BaseModel):
    review_id: int
    booking_id: int
    vehicle_id: int
    renter_id: int
    renter_name: Optional[str] = None
    rating: int
    comment: Optional[str] = None
    created_at: str


# ---------------------------------------------------------------------------
# In-App Notifications Model
# ---------------------------------------------------------------------------


class Notification(BaseModel):
    notification_id: int
    user_id: int
    type: str
    title: str
    message: str
    booking_id: Optional[int] = None
    is_read: bool = False
    created_at: str
