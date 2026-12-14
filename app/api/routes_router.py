from __future__ import annotations

from fastapi import APIRouter, Request

from app.schemas.route_schemas import RouteRequest, RouteResponse

router = APIRouter(tags=["routes"])


@router.post("/routes", response_model=RouteResponse)
def compute_route(payload: RouteRequest, request: Request) -> RouteResponse:
    graph_service = request.app.state.graph_service
    result = graph_service.plan_route(
        start=payload.start,
        destination=payload.destination,
        optimize=payload.optimize,
    )
    return RouteResponse(
        from_node=result.from_node,
        to_node=result.to_node,
        path=result.path,
        distance_m=result.distance_m,
        time_sec=result.time_sec,
    )
