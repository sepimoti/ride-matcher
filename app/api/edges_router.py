from __future__ import annotations

from fastapi import APIRouter, Request

from app.schemas.map_schemas import EdgeResponse, TrafficUpdateRequest

router = APIRouter(tags=["edges"])


@router.patch("/edges/{from_node}/{to_node}", response_model=EdgeResponse)
def update_edge_traffic(
    from_node: str,
    to_node: str,
    payload: TrafficUpdateRequest,
    request: Request,
) -> EdgeResponse:
    repository = request.app.state.map_repository
    updated = repository.update_edge_traffic_factor(
        from_node=from_node,
        to_node=to_node,
        traffic_factor=payload.traffic_factor,
    )
    return EdgeResponse(
        from_node=updated.from_node,
        to_node=updated.to_node,
        distance_m=updated.distance_m,
        base_time_sec=updated.base_time_sec,
        traffic_factor=updated.traffic_factor,
    )
