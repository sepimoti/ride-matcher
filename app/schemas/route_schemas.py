from __future__ import annotations

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RouteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: tuple[float, float]
    destination: tuple[float, float]
    optimize: Literal["distance", "time"] = "distance"

    @field_validator("start", "destination")
    @classmethod
    def validate_finite_point(cls, value: tuple[float, float]) -> tuple[float, float]:
        if not (math.isfinite(value[0]) and math.isfinite(value[1])):
            raise ValueError("Coordinates must be finite numbers.")
        return value


class RouteResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_node: str = Field(..., alias="from")
    to_node: str = Field(..., alias="to")
    path: list[str]
    distance_m: float = Field(..., alias="distanceM")
    time_sec: float = Field(..., alias="timeSec")
