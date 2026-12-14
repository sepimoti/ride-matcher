from __future__ import annotations

import math
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class NodeSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    x: float
    y: float

    @field_validator("x", "y")
    @classmethod
    def validate_finite_coord(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Coordinates must be finite numbers.")
        return value


class EdgeSchema(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    from_node: str = Field(..., alias="from", min_length=1)
    to_node: str = Field(..., alias="to", min_length=1)
    distance_m: float = Field(..., alias="distanceM", gt=0)
    base_time_sec: float = Field(..., alias="baseTimeSec", gt=0)
    traffic_factor: float = Field(..., alias="trafficFactor", ge=1)

    @field_validator("distance_m", "base_time_sec", "traffic_factor")
    @classmethod
    def validate_finite_metric(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Edge numeric values must be finite.")
        return value


class MapDataSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nodes: list[NodeSchema]
    edges: list[EdgeSchema]

    @model_validator(mode="after")
    def validate_graph_integrity(self) -> MapDataSchema:
        node_ids: set[str] = set()
        for node in self.nodes:
            if node.id in node_ids:
                raise ValueError(f"Duplicate node id detected: '{node.id}'.")
            node_ids.add(node.id)

        seen_edges: set[tuple[str, str]] = set()
        for edge in self.edges:
            if edge.from_node not in node_ids:
                raise ValueError(
                    f"Edge ({edge.from_node} -> {edge.to_node}) references unknown 'from' node '{edge.from_node}'."
                )
            if edge.to_node not in node_ids:
                raise ValueError(
                    f"Edge ({edge.from_node} -> {edge.to_node}) references unknown 'to' node '{edge.to_node}'."
                )

            key = (edge.from_node, edge.to_node)
            if key in seen_edges:
                raise ValueError(
                    f"Duplicate directed edge detected: '{edge.from_node}' -> '{edge.to_node}'."
                )
            seen_edges.add(key)

        return self

class TrafficUpdateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    traffic_factor: float = Field(..., alias="trafficFactor", ge=1)

    @field_validator("traffic_factor")
    @classmethod
    def validate_finite_factor(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("trafficFactor must be a finite number.")
        return value


class EdgeResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_node: str = Field(..., alias="from")
    to_node: str = Field(..., alias="to")
    distance_m: float = Field(..., alias="distanceM")
    base_time_sec: float = Field(..., alias="baseTimeSec")
    traffic_factor: float = Field(..., alias="trafficFactor")
