"""Pydantic domain schemas and input validation for EasyDrive."""

from datetime import date
from typing import Literal, Optional
from pydantic import BaseModel, Field, model_validator


RoleType = Literal["renter", "owner", "admin"]
TransmissionType = Literal["automatic", "manual"]
FuelType = Literal["electric", "hybrid", "petrol", "diesel"]
BookingStatus = Literal["PENDING", "CONFIRMED", "CANCELLED", "COMPLETED"]


class User(BaseModel):
    user_id: int
    name: str
    email: str
    role: RoleType


class VehicleBase(BaseModel):
    owner_id: int = Field(..., description="ID of the vehicle owner (User.user_id)")
    make: str = Field(..., min_length=1, examples=["VW"])
    model: str = Field(..., min_length=1, examples=["ID.3 Pro"])
    year: int = Field(..., ge=1990, le=2030, examples=[2024])
    license_plate: str = Field(..., min_length=3, examples=["BS-48291"])
    location: str = Field(..., min_length=2, examples=["Basel"])
    transmission: TransmissionType = "automatic"
    fuel_type: FuelType = "electric"
    seats: int = Field(default=5, ge=1, le=9)
    daily_rate_chf: float = Field(..., gt=0, description="Daily rental rate in CHF (must be > 0)")
    is_active: bool = True
    category: str = Field(default="Compact", description="Vehicle category (e.g., Electric, SUV, Convertible, Combi)")
    rating: float = Field(default=5.0, ge=1.0, le=5.0)
    image_url: Optional[str] = Field(
        default="https://images.unsplash.com/photo-1549399542-7e3f8b79c341?auto=format&fit=crop&w=800&q=80",
        description="URL of the vehicle photo",
    )


class VehicleCreate(VehicleBase):
    pass


class VehicleUpdate(BaseModel):
    location: Optional[str] = Field(default=None, min_length=2)
    daily_rate_chf: Optional[float] = Field(default=None, gt=0)
    is_active: Optional[bool] = None
    category: Optional[str] = None
    image_url: Optional[str] = None


class Vehicle(VehicleBase):
    vehicle_id: int


class BookingCreate(BaseModel):
    vehicle_id: int = Field(..., description="Target vehicle ID to rent")
    renter_id: int = Field(..., description="Authenticated renter's user ID")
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
    status: BookingStatus = Field(..., description="New booking status (e.g., CONFIRMED or CANCELLED)")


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
