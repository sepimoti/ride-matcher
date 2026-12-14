from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import DEFAULT_MAX_DETOUR_PCT


class RideCreateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    rider_id: str = Field(..., alias="riderId", min_length=1)
    start: tuple[float, float]
    destination: tuple[float, float]
    max_detour_pct: float = Field(DEFAULT_MAX_DETOUR_PCT, alias="maxDetourPct", ge=0)
    max_wait_sec: float = Field(..., alias="maxWaitSec", gt=0)

    @field_validator("start", "destination")
    @classmethod
    def validate_finite_point(cls, value: tuple[float, float]) -> tuple[float, float]:
        if not (math.isfinite(value[0]) and math.isfinite(value[1])):
            raise ValueError("Coordinates must be finite numbers.")
        return value

    @field_validator("max_detour_pct", "max_wait_sec")
    @classmethod
    def validate_finite_limits(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Limits must be finite numbers.")
        return value


class RideCreateResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    status: Literal["WAITING", "MATCHED", "EXPIRED"]
    created_at: float = Field(..., alias="createdAt")
    expires_at: float = Field(..., alias="expiresAt")


class StopActionResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    action: Literal["PICKUP", "DROPOFF"]
    rider_id: str = Field(..., alias="riderId")
    node_id: str = Field(..., alias="nodeId")


class RiderReportResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    rider_id: str = Field(..., alias="riderId")
    solo_time_sec: float = Field(..., alias="soloTimeSec")
    in_vehicle_time_sec: float = Field(..., alias="inVehicleTimeSec")
    detour_sec: float = Field(..., alias="detourSec")
    detour_pct: float = Field(..., alias="detourPct")


class SharedRideDetailsResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    shared_ride_id: str = Field(..., alias="sharedRideId")
    matched_at: float = Field(..., alias="matchedAt")
    stops: list[StopActionResponse]
    path: list[str]
    total_driving_time_sec: float = Field(..., alias="totalDrivingTimeSec")
    saved_time_sec: float = Field(..., alias="savedTimeSec")
    shared_time_sec: float = Field(..., alias="sharedTimeSec")
    score: float
    riders: list[RiderReportResponse]


class RideStatusResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    rider_id: str = Field(..., alias="riderId")
    from_node: str = Field(..., alias="from")
    to_node: str = Field(..., alias="to")
    solo_time_sec: float = Field(..., alias="soloTimeSec")
    max_detour_pct: float = Field(..., alias="maxDetourPct")
    max_wait_sec: float = Field(..., alias="maxWaitSec")
    status: Literal["WAITING", "MATCHED", "EXPIRED"]
    created_at: float = Field(..., alias="createdAt")
    expires_at: float = Field(..., alias="expiresAt")
    shared_ride_id: str | None = Field(None, alias="sharedRideId")
    shared_ride: SharedRideDetailsResponse | None = Field(None, alias="sharedRide")
